"""v0.18.0 — A tela Início: a lembrança do dia, as histórias, as datas que estão chegando e as fotos recentes.

Só entram fotos de câmera com data confiável e fora das íntimas (organizacao.LIMPA). O sorteio é o mesmo o dia inteiro e muda no outro.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from galeria import momentos
from galeria.organizacao import LIMPA

POR_HISTORIA, MINIMO_HISTORIA, MAXIMO_HISTORIAS = 18, 4, 9
BASE = f"{momentos.BASE_LIMPA} AND m.tipo = 'foto' AND m.miniatura_status = 'ok'"


def _fotos(con, onde: str, params: tuple = ()) -> list[tuple]:
    return [(r["id"], momentos._ler(r["data_local"]), r["favorito"], "foto") for r in con.execute(
        f"SELECT m.id, m.data_local, m.favorito FROM midias m WHERE {BASE} AND {onde} ORDER BY m.data_local, m.id", params)]


def _espalhar(fotos: list[tuple], quantas: int = POR_HISTORIA) -> list[tuple]:
    fotos = momentos._sem_rajadas(fotos)
    passo = max(1.0, len(fotos) / quantas)
    return [fotos[int(i * passo)] for i in range(min(quantas, len(fotos)))]


def _historia(chave: str, titulo: str, subtitulo: str, fotos: list[tuple], minimo: int = MINIMO_HISTORIA) -> dict | None:
    fotos = _espalhar(fotos)
    if len(fotos) < minimo:
        return None
    return {"chave": chave, "titulo": titulo, "subtitulo": subtitulo, "capa_id": momentos._capa(momentos.Grupo(fotos)), "ids": [f[0] for f in fotos]}


def historias(con, hoje: date) -> list[dict]:
    sorte = random.Random(hoje.toordinal())
    saida: list[dict | None] = []
    dia = momentos.neste_dia(con, hoje)
    quando = "Neste dia" if dia["modo"] == "dia" else "Nesta semana"
    for a in dia["anos"][:4]:
        ids = set(a["ids"])
        fotos = [f for f in _fotos(con, "CAST(substr(m.data_local, 1, 4) AS INTEGER) = ?", (a["ano"],)) if f[0] in ids]
        saida.append(_historia(f"dia-{a['ano']}", a["rotulo"], f"{quando}, em {a['ano']}", fotos, 1))
    saida.append(_historia("recentes", "Últimas semanas", "O que você fotografou", _fotos(
        con, "m.data_local >= ? AND m.data_local < ?", ((hoje - timedelta(days=30)).isoformat(), (hoje + timedelta(days=1)).isoformat()))))
    guardados = [m for m in momentos.listar(con) if m["quantidade"] >= 8 and m["fim"][:10] < (hoje - timedelta(days=60)).isoformat()]
    sorte.shuffle(guardados)
    achados = 0
    for m in guardados[:30]:
        h = _historia(f"momento-{m['id']}", m["titulo"], "Para relembrar", _fotos(con, "m.data_local BETWEEN ? AND ?", (m["inicio"], m["fim"])), 6)
        ja = {i for x in saida if x for i in x["ids"]}
        if h and sum(i in ja for i in h["ids"]) < 0.3 * len(h["ids"]):          # o mesmo passeio não vira duas histórias
            saida.append(h)
            achados += 1
        if achados == 3:
            break
    anos = [a["ano"] for a in momentos.anos_com_fotos(con) if a["ano"] < hoje.year]
    if anos:
        ano = anos[0] if hoje.month == 1 else sorte.choice(anos)          # em janeiro, o ano que acabou
        ids = set(momentos.retrospectiva(con, ano, tamanho=POR_HISTORIA)["ids"])
        saida.append(_historia(f"ano-{ano}", f"Seu {ano}", "O ano em fotos", [f for f in _fotos(
            con, "m.data_local >= ? AND m.data_local < ?", (f"{ano}-01-01", f"{ano + 1}-01-01")) if f[0] in ids]))
    return [h for h in saida if h][:MAXIMO_HISTORIAS]


def lembranca(con, hoje: date, lista: list[dict]) -> dict | None:
    """Uma foto só, grande. De preferência deste mesmo dia e com gente; senão, uma antiga sorteada."""
    sorte = random.Random(hoje.toordinal() * 7)
    ids = [i for h in lista if h["chave"].startswith("dia-") for i in h["ids"]]
    marcas = ",".join("?" * len(ids))
    ordem = "(EXISTS (SELECT 1 FROM rostos r WHERE r.midia_id = m.id)) * 2 + m.favorito DESC, m.id"
    linhas = con.execute(f"SELECT m.id, m.data_local FROM midias m WHERE {BASE} AND m.id IN ({marcas}) ORDER BY {ordem} LIMIT 12", ids).fetchall() if ids else []
    if not linhas:
        linhas = con.execute(f"""SELECT m.id, m.data_local FROM midias m WHERE {BASE} AND m.data_local < ?
                                 AND EXISTS (SELECT 1 FROM rostos r WHERE r.midia_id = m.id) ORDER BY m.id""",
                             ((hoje - timedelta(days=300)).isoformat(),)).fetchall()
    if not linhas:
        linhas = con.execute(f"SELECT m.id, m.data_local FROM midias m WHERE {BASE} ORDER BY m.id LIMIT 3000").fetchall()
    if not linhas:
        return None
    r = sorte.choice(linhas)
    lugar = con.execute("SELECT l.cidade FROM midia_lugar x JOIN lugares l ON l.celula = x.celula WHERE x.midia_id = ?", (r["id"],)).fetchone()
    anos = hoje.year - int(r["data_local"][:4])
    mesmo_dia = r["data_local"][5:10] == hoje.isoformat()[5:]
    return {"id": r["id"], "data": r["data_local"][:10], "cidade": lugar[0] if lugar else None, "anos": anos, "mesmo_dia": mesmo_dia}


def montar(con, hoje: date) -> dict:
    lista = historias(con, hoje)
    recentes = [r[0] for r in con.execute(
        f"SELECT m.id FROM midias m WHERE {BASE} AND m.data_local >= ? AND m.data_local < ? ORDER BY m.data_local DESC LIMIT 60",
        ((hoje - timedelta(days=14)).isoformat(), (hoje + timedelta(days=1)).isoformat()))]
    return {"lembranca": lembranca(con, hoje, lista), "historias": lista, "recentes": recentes,
            "datas": momentos.proximas_datas(con, hoje, dias=45), "tem_datas": bool(con.execute("SELECT 1 FROM datas_especiais LIMIT 1").fetchone())}


__all__ = ["montar", "historias", "lembranca", "LIMPA"]
