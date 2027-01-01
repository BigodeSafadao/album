"""Etapa 5: momentos especiais.

O app olha as datas das fotos de câmera/celular (não entram prints nem imagens baixadas) e encontra:
- eventos: um dia (ou parte dele) com muitas fotos;
- passeios: vários dias seguidos com fotos (viagem, fim de semana fora);
- feriados e datas populares do Brasil (Natal, Carnaval, Dia das Mães...);
- datas especiais suas (aniversários, casamento...), que você cadastra;
- "Neste dia": fotos do mesmo dia em anos anteriores;
- retrospectivas: um resumo de cada ano, escolhido pelo app.

Nada no HD muda: momentos são só uma forma de olhar as fotos. Sem GPS ainda (Etapa 6),
então o app não sabe se um passeio foi longe: só que foram vários dias seguidos com fotos.
"""

from __future__ import annotations

import logging
from bisect import bisect_left, bisect_right
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from galeria.organizacao import FILTROS, LIMPA

log = logging.getLogger(__name__)

# Fotos que contam para momentos: tiradas por câmera/celular (ou sem marca, mas com data de dentro do arquivo),
# com data confiável. Ficam de fora prints, imagens da internet e as de data duvidosa.
MOMENTAVEL = ("(m.origem = 'camera' OR (m.origem = 'desconhecida' AND m.origem_data IN ('exif', 'video', 'manual'))) "
              "AND m.data_local IS NOT NULL AND (m.confianca_data >= 40 OR m.origem_data = 'manual')")
BASE_MOMENTOS = f"{FILTROS['fotos']} AND {MOMENTAVEL}"
BASE_LIMPA = f"{BASE_MOMENTOS} AND {LIMPA}"       # sem as íntimas: o que o app mostra por conta própria

INTERVALO_NOVO_EVENTO = timedelta(hours=5)   # mais que isso sem fotos: começa outro momento
MINIMO_EVENTO = 8                            # fotos para virar momento num dia comum
MINIMO_DATA_ESPECIAL = 3                     # num feriado ou data especial, menos já vale
MINIMO_PASSEIO = 15
MAXIMO_PASSEIO = timedelta(days=21)

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
DIAS = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"]


# ======================================================================== feriados

def pascoa(ano: int) -> date:
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = (h + l - 7 * m + 114) % 31 + 1
    return date(ano, mes, dia)


def _segundo_domingo(ano: int, mes: int) -> date:
    d = date(ano, mes, 1)
    primeiro = d + timedelta(days=(6 - d.weekday()) % 7)
    return primeiro + timedelta(days=7)


def feriados(ano: int) -> dict[date, str]:
    """Feriados nacionais e datas populares do Brasil."""
    p = pascoa(ano)
    dias = {
        date(ano, 1, 1): "Ano Novo", date(ano, 4, 21): "Tiradentes", date(ano, 5, 1): "Dia do Trabalho",
        date(ano, 6, 12): "Dia dos Namorados", date(ano, 6, 24): "São João", date(ano, 9, 7): "Independência",
        date(ano, 10, 12): "Dia das Crianças", date(ano, 11, 2): "Finados",
        date(ano, 11, 15): "Proclamação da República", date(ano, 11, 20): "Consciência Negra",
        date(ano, 12, 24): "Natal", date(ano, 12, 25): "Natal", date(ano, 12, 31): "Réveillon",
        p - timedelta(days=2): "Sexta-feira Santa", p: "Páscoa", p + timedelta(days=60): "Corpus Christi",
        _segundo_domingo(ano, 5): "Dia das Mães", _segundo_domingo(ano, 8): "Dia dos Pais",
    }
    for n in range(50, 46, -1):                      # sábado a terça de Carnaval
        dias[p - timedelta(days=n)] = "Carnaval"
    return dias


# ======================================================================== nomes

def _dia(d: date, com_ano: bool = True) -> str:
    return f"{d.day} de {MESES[d.month - 1]}" + (f" de {d.year}" if com_ano else "")


def nome_do_dia(d: date) -> str:
    return f"{DIAS[d.weekday()]}, {_dia(d)}"


def nome_do_intervalo(a: date, b: date) -> str:
    if a == b:
        return _dia(a)
    if a.year != b.year:
        return f"{_dia(a)} a {_dia(b)}"
    if a.month != b.month:
        return f"{_dia(a, False)} a {_dia(b)}"
    return f"{a.day} a {_dia(b)}"


# ======================================================================== datas especiais

def _ocorrencia(especial: dict, ano: int) -> date | None:
    try:
        return date(ano, especial["mes"], especial["dia"])
    except ValueError:                               # 29 de fevereiro em ano comum
        return date(ano, 2, 28) if especial["mes"] == 2 and especial["dia"] == 29 else None


def titulo_especial(especial: dict, ano: int) -> str:
    nome = especial["nome"].strip()
    if especial.get("ano") and especial["tipo"] in ("aniversario", "casamento") and ano > especial["ano"]:
        anos = ano - especial["ano"]
        return f"{nome} ({anos} {'ano' if anos == 1 else 'anos'}) · {ano}"
    return f"{nome} · {ano}"


# ======================================================================== encontrar momentos

@dataclass
class Grupo:
    fotos: list = field(default_factory=list)     # (id, datetime, favorito, tipo)

    @property
    def inicio(self) -> datetime:
        return self.fotos[0][1]

    @property
    def fim(self) -> datetime:
        return self.fotos[-1][1]

    def dias(self) -> set[date]:
        return {f[1].date() for f in self.fotos}


def _ler(valor: str) -> datetime:
    return datetime.fromisoformat(valor[:19])


def _fotos(con: sqlite3.Connection) -> list[tuple]:
    return [(r["id"], _ler(r["data_local"]), r["favorito"], r["tipo"]) for r in con.execute(
        f"SELECT m.id, m.data_local, m.favorito, m.tipo FROM midias m WHERE {BASE_MOMENTOS} ORDER BY m.data_local, m.id")]


def _agrupar(fotos: list[tuple]) -> list[Grupo]:
    grupos: list[Grupo] = []
    for f in fotos:
        if not grupos or f[1] - grupos[-1].fim > INTERVALO_NOVO_EVENTO:
            grupos.append(Grupo())
        grupos[-1].fotos.append(f)
    # Passeio: fotos à noite e de novo na manhã seguinte (ou dias seguidos) viram um momento só.
    juntos: list[Grupo] = []
    for g in grupos:
        ant = juntos[-1] if juntos else None
        if (ant and len(ant.fotos) >= 3 and len(g.fotos) >= 3
                and g.inicio - ant.fim < timedelta(hours=16)
                and (g.inicio.date() - ant.fim.date()).days == 1
                and g.fim - ant.inicio <= MAXIMO_PASSEIO):
            ant.fotos.extend(g.fotos)
        else:
            juntos.append(g)
    return juntos


def _capa(g: Grupo, limpas: set[int] | None = None) -> int:
    fotos = [f for f in g.fotos if f[3] != "video"] or g.fotos
    if limpas is not None:                      # a capa nunca é uma íntima, se houver outra
        fotos = [f for f in fotos if f[0] in limpas] or fotos
    favoritas = [f for f in fotos if f[2]]
    return (favoritas or [fotos[len(fotos) // 2]])[len(favoritas) // 2 if favoritas else 0][0]


def encontrar(con: sqlite3.Connection) -> list[dict]:
    """Os momentos de agora (ainda sem comparar com os guardados)."""
    especiais = [dict(r) for r in con.execute("SELECT * FROM datas_especiais")]
    cache_feriados: dict[int, dict[date, str]] = {}
    saida = []
    limpas = {r[0] for r in con.execute(f"SELECT m.id FROM midias m WHERE {LIMPA}")}
    for g in _agrupar(_fotos(con)):
        dias = g.dias()
        anos = {d.year for d in dias}
        por_dia: dict[date, int] = {}
        for f in g.fotos:
            por_dia[f[1].date()] = por_dia.get(f[1].date(), 0) + 1

        def marcante(d: date | None) -> bool:
            """O dia tem fotos de verdade neste momento (não só uma ponta de um passeio)."""
            n_dia = por_dia.get(d, 0) if d else 0
            return n_dia >= MINIMO_DATA_ESPECIAL and n_dia >= 0.25 * len(g.fotos)

        especial = None
        for e in especiais:
            for ano in anos:
                if marcante(_ocorrencia(e, ano)):
                    especial = (e, ano)
        feriado = None
        if not especial:
            contagem: dict[str, int] = {}
            for d, n_dia in por_dia.items():
                nome = cache_feriados.setdefault(d.year, feriados(d.year)).get(d)
                if nome and marcante(d):
                    contagem[nome] = contagem.get(nome, 0) + n_dia
            if contagem:
                feriado = max(contagem, key=contagem.get)
        n = len(g.fotos)
        minimo = MINIMO_DATA_ESPECIAL if (especial or feriado) else MINIMO_EVENTO
        if n < minimo:
            continue
        a, b = g.inicio.date(), g.fim.date()
        passeio = (b - a).days >= 1 and n >= MINIMO_PASSEIO
        if especial:
            tipo, titulo, ref = "especial", titulo_especial(especial[0], especial[1]), f"especial:{especial[0]['id']}"
        elif feriado:
            ano = max(anos, key=lambda y: sum(1 for d in dias if d.year == y))
            tipo, titulo, ref = "feriado", f"{feriado} {ano}", f"feriado:{feriado}"
        elif passeio:
            fim_de_semana = (b - a).days <= 2 and {5, 6} <= {(a + timedelta(days=i)).weekday() for i in range((b - a).days + 1)}
            tipo, ref = "passeio", None
            titulo = ("Fim de semana · " if fim_de_semana else "Passeio · ") + nome_do_intervalo(a, b)
        elif a != b:
            tipo, titulo, ref = "evento", nome_do_intervalo(a, b), None
        else:
            tipo, titulo, ref = "evento", nome_do_dia(a), None
        saida.append({"tipo": tipo, "titulo": titulo, "referencia": ref, "quantidade": n, "capa": _capa(g, limpas),
                      "inicio": g.inicio.isoformat(timespec="seconds"), "fim": g.fim.isoformat(timespec="seconds")})
    return saida


def atualizar(con: sqlite3.Connection) -> dict:
    """Recalcula os momentos e atualiza os guardados, mantendo o que você mudou (nome, capa, escondido)."""
    novos = encontrar(con)
    usados: set[int] = set()
    criados = alterados = 0
    con.execute("BEGIN IMMEDIATE")
    try:
        # Lidos já com a vez de gravar: um título que você acabou de editar não é sobrescrito.
        guardados = [dict(r) for r in con.execute("SELECT * FROM momentos ORDER BY inicio")]
        for n in novos:
            par = next((g for g in guardados if g["id"] not in usados
                        and g["inicio"] <= n["fim"] and n["inicio"] <= g["fim"]), None)
            if par is None:
                con.execute("""INSERT INTO momentos (tipo, titulo, inicio, fim, quantidade, capa_midia_id, referencia)
                               VALUES (?, ?, ?, ?, ?, ?, ?)""",
                            (n["tipo"], n["titulo"], n["inicio"], n["fim"], n["quantidade"], n["capa"], n["referencia"]))
                criados += 1
                continue
            usados.add(par["id"])
            capa = par["capa_midia_id"]
            capa_ok = capa and con.execute(
                f"SELECT 1 FROM midias m WHERE m.id = ? AND {BASE_LIMPA} AND m.data_local BETWEEN ? AND ?",
                (capa, n["inicio"], n["fim"])).fetchone()
            valores = (n["tipo"], par["titulo"] if par["titulo_editado"] else n["titulo"], n["inicio"], n["fim"],
                       n["quantidade"], capa if capa_ok else n["capa"], n["referencia"])
            if valores != (par["tipo"], par["titulo"], par["inicio"], par["fim"], par["quantidade"],
                           par["capa_midia_id"], par["referencia"]):
                con.execute("""UPDATE momentos SET tipo = ?, titulo = ?, inicio = ?, fim = ?, quantidade = ?,
                               capa_midia_id = ?, referencia = ?, atualizado_em = datetime('now', 'localtime')
                               WHERE id = ?""", (*valores, par["id"]))
                alterados += 1
        sobras = [g for g in guardados if g["id"] not in usados]
        for g in sobras:
            if g["titulo_editado"]:
                con.execute("UPDATE momentos SET quantidade = 0 WHERE id = ?", (g["id"],))
            else:
                con.execute("DELETE FROM momentos WHERE id = ?", (g["id"],))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    if criados or alterados or sobras:
        log.info("Momentos: %d novo(s), %d atualizado(s), %d removido(s)", criados, alterados, len(sobras))
    return {"momentos": len(novos), "criados": criados, "alterados": alterados, "removidos": len(sobras)}


def listar(con: sqlite3.Connection, incluir_ocultos: bool = False) -> list[dict]:
    filtro = "" if incluir_ocultos else "AND oculto = 0"
    return [dict(r) for r in con.execute(
        f"""SELECT id, tipo, titulo, inicio, fim, quantidade, capa_midia_id AS capa_id, oculto, titulo_editado
            FROM momentos WHERE quantidade > 0 {filtro} ORDER BY inicio DESC""")]


# ======================================================================== neste dia

def _sem_rajadas(fotos: list[tuple], segundos: int = 4) -> list[tuple]:
    """Tira as fotos tiradas quase ao mesmo tempo (rajada): fica a primeira (ou a favorita)."""
    saida: list[tuple] = []
    for f in fotos:
        if saida and (f[1] - saida[-1][1]).total_seconds() < segundos:
            if f[2] and not saida[-1][2]:
                saida[-1] = f
            continue
        saida.append(f)
    return saida


def neste_dia(con: sqlite3.Connection, hoje: date, limite_por_ano: int = 40) -> dict:
    """Fotos do mesmo dia em anos anteriores. Se não houver nenhuma, olha a semana (3 dias antes e depois)."""
    def buscar(dias: list[date]) -> dict[int, list[tuple]]:
        chaves = sorted({d.strftime("%m-%d") for d in dias})
        linhas = con.execute(
            f"""SELECT m.id, m.data_local, m.favorito, m.tipo FROM midias m
                WHERE {BASE_LIMPA} AND substr(m.data_local, 6, 5) IN ({','.join('?' * len(chaves))})
                AND CAST(substr(m.data_local, 1, 4) AS INTEGER) < ? ORDER BY m.data_local""",
            (*chaves, hoje.year)).fetchall()
        por_ano: dict[int, list[tuple]] = {}
        for r in linhas:
            por_ano.setdefault(int(r["data_local"][:4]), []).append(
                (r["id"], _ler(r["data_local"]), r["favorito"], r["tipo"]))
        return por_ano

    modo = "dia"
    por_ano = buscar([hoje])
    if not por_ano:
        modo = "semana"
        por_ano = buscar([hoje + timedelta(days=i) for i in range(-3, 4)])
    anos = []
    for ano in sorted(por_ano, reverse=True):
        fotos = _sem_rajadas(por_ano[ano])
        if len(fotos) > limite_por_ano:                 # espalhado pelo dia
            passo = len(fotos) / limite_por_ano
            fotos = [fotos[int(i * passo)] for i in range(limite_por_ano)]
        ha = hoje.year - ano
        anos.append({"ano": ano, "rotulo": f"Há {ha} {'ano' if ha == 1 else 'anos'}",
                     "ids": [f[0] for f in fotos], "total": len(por_ano[ano]),
                     "capa_id": _capa(Grupo(fotos))})
    return {"modo": modo, "data": hoje.isoformat(), "anos": anos}


# ======================================================================== retrospectiva

def anos_com_fotos(con: sqlite3.Connection, minimo: int = 20) -> list[dict]:
    return [dict(r) for r in con.execute(
        f"""SELECT CAST(substr(m.data_local, 1, 4) AS INTEGER) AS ano, COUNT(*) AS total
            FROM midias m WHERE {BASE_LIMPA} GROUP BY 1 HAVING COUNT(*) >= ? ORDER BY 1 DESC""", (minimo,))]


def retrospectiva(con: sqlite3.Connection, ano: int, tamanho: int = 40) -> dict:
    """As fotos que resumem o ano: as favoritas primeiro, um pouco de cada momento e de cada mês."""
    fotos = [(r["id"], _ler(r["data_local"]), r["favorito"], r["tipo"]) for r in con.execute(
        f"""SELECT m.id, m.data_local, m.favorito, m.tipo FROM midias m
            WHERE {BASE_LIMPA} AND m.data_local >= ? AND m.data_local < ? ORDER BY m.data_local""",
        (f"{ano}-01-01", f"{ano + 1}-01-01"))]
    if not fotos:
        return {"ano": ano, "ids": [], "total": 0}
    momentos = [dict(r) for r in con.execute(
        "SELECT id, titulo, inicio, fim, quantidade FROM momentos WHERE oculto = 0 AND quantidade > 0 "
        "AND inicio >= ? AND inicio < ? ORDER BY quantidade DESC", (f"{ano}-01-01", f"{ano + 1}-01-01"))]
    limpas = _sem_rajadas(fotos)
    escolhidas: dict[int, tuple] = {f[0]: f for f in limpas if f[2]}          # favoritas
    # Até 3 de cada momento (os maiores primeiro), espalhadas dentro do momento.
    tempos = [f[1] for f in limpas]          # já em ordem de data: busca binária em vez de varrer o ano todo
    for mo in momentos:
        dentro = [f for f in limpas[bisect_left(tempos, _ler(mo["inicio"])):bisect_right(tempos, _ler(mo["fim"]))]
                  if f[3] != "video"]
        for i in range(min(3, len(dentro))):
            f = dentro[int((i + 0.5) * len(dentro) / min(3, len(dentro)))]
            escolhidas.setdefault(f[0], f)
    # Completa com um pouco de cada mês (proporcional), até o tamanho.
    por_mes: dict[int, list[tuple]] = {}
    for f in limpas:
        if f[3] != "video":
            por_mes.setdefault(f[1].month, []).append(f)
    while len(escolhidas) < min(tamanho, len(limpas)):
        antes = len(escolhidas)
        for mes in sorted(por_mes, key=lambda m: -len(por_mes[m])):
            sobra = [f for f in por_mes[mes] if f[0] not in escolhidas]
            if sobra:
                f = sobra[len(sobra) // 2]
                escolhidas[f[0]] = f
            if len(escolhidas) >= tamanho:
                break
        if len(escolhidas) == antes:
            break
    prioridade = list(escolhidas.values())          # favoritas, depois momentos, depois meses
    if len(prioridade) > tamanho:
        passo = len(prioridade) / tamanho if sum(1 for f in prioridade if f[2]) > tamanho else 1
        prioridade = [prioridade[int(i * passo)] for i in range(tamanho)]
    lista = sorted(prioridade, key=lambda f: f[1])
    meses: dict[int, int] = {}
    dias: dict[date, int] = {}
    for f in fotos:
        meses[f[1].month] = meses.get(f[1].month, 0) + 1
        dias[f[1].date()] = dias.get(f[1].date(), 0) + 1
    mes_top = max(meses, key=meses.get)
    dia_top = max(dias, key=dias.get)
    return {
        "ano": ano, "ids": [f[0] for f in lista], "capa_id": _capa(Grupo(lista)),
        "total": len(fotos), "videos": sum(1 for f in fotos if f[3] == "video"),
        "favoritas": sum(1 for f in fotos if f[2]), "momentos": len(momentos), "dias_com_fotos": len(dias),
        "mes_mais": {"mes": MESES[mes_top - 1], "fotos": meses[mes_top]},
        "dia_mais": {"data": dia_top.isoformat(), "nome": _dia(dia_top), "fotos": dias[dia_top]},
        "maiores_momentos": [{"id": m["id"], "titulo": m["titulo"], "quantidade": m["quantidade"]} for m in momentos[:5]],
    }


# ======================================================================== próximas datas especiais

def proximas_datas(con: sqlite3.Connection, hoje: date, dias: int = 45) -> list[dict]:
    saida = []
    for e in (dict(r) for r in con.execute("SELECT * FROM datas_especiais")):
        for ano in (hoje.year, hoje.year + 1):
            d = _ocorrencia(e, ano)
            if d and d >= hoje:
                break
        else:
            continue
        falta = (d - hoje).days
        if falta > dias:
            continue
        chave = f"{e['mes']:02d}-{e['dia']:02d}"
        fotos = con.execute(f"SELECT COUNT(*) FROM midias m WHERE {BASE_MOMENTOS} AND substr(m.data_local, 6, 5) = ?",
                            (chave,)).fetchone()[0]
        saida.append({**e, "data": d.isoformat(), "faltam": falta, "titulo": titulo_especial(e, d.year).split(" · ")[0],
                      "fotos_anteriores": fotos})
    return sorted(saida, key=lambda x: x["faltam"])
