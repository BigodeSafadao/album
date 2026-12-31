"""Datas pela pasta (pedido do Wesley): fotos cuja data veio só do "arquivo" (pouco confiável) ganham uma
sugestão pelo nome da pasta onde estão — "Natal 2019", "Aniversário 15-03-2018", "2019-08-10 Praia",
"Julho 2017", "Carnaval 2020"... O app só sugere; você confirma (e pode desfazer).

Pastas só com o ano ("2019") não viram sugestão: as fotos podem ser de qualquer dia do ano.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from datetime import date, timedelta

from galeria.momentos import pascoa

MESES = {
    "janeiro": 1, "jan": 1, "january": 1, "fevereiro": 2, "fev": 2, "february": 2, "feb": 2,
    "marco": 3, "mar": 3, "march": 3, "abril": 4, "abr": 4, "april": 4, "apr": 4, "maio": 5, "mai": 5, "may": 5,
    "junho": 6, "jun": 6, "june": 6, "julho": 7, "jul": 7, "july": 7, "agosto": 8, "ago": 8, "august": 8, "aug": 8,
    "setembro": 9, "set": 9, "september": 9, "sep": 9, "sept": 9, "outubro": 10, "out": 10, "october": 10,
    "oct": 10, "novembro": 11, "nov": 11, "november": 11, "dezembro": 12, "dez": 12, "december": 12, "dec": 12,
}
# Abreviações que também são palavras comuns ("mar" de praia, "set", "out", "may") não valem sozinhas.
AMBIGUOS = {"mar", "set", "out", "may", "dez", "mai"}
NOMES_MES = ["", "janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
             "outubro", "novembro", "dezembro"]


def _segundo_domingo(ano: int, mes: int) -> date:
    d = date(ano, mes, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(days=7)


# Festas e datas populares: nome (sem acento, minúsculo) -> função ano -> (data, precisão)
FESTAS = [
    (r"natal", lambda a: (date(a, 12, 25), "dia")),
    (r"vespera de natal|ceia de natal", lambda a: (date(a, 12, 24), "dia")),
    (r"reveillon|virada do ano", lambda a: (date(a, 12, 31), "dia")),
    (r"ano novo", lambda a: (date(a, 1, 1), "dia")),
    (r"carnaval", lambda a: (pascoa(a) - timedelta(days=47), "dia")),
    (r"pascoa", lambda a: (pascoa(a), "dia")),
    (r"dia das maes", lambda a: (_segundo_domingo(a, 5), "dia")),
    (r"dia dos pais", lambda a: (_segundo_domingo(a, 8), "dia")),
    (r"dia dos namorados", lambda a: (date(a, 6, 12), "dia")),
    (r"dia das criancas", lambda a: (date(a, 10, 12), "dia")),
    (r"halloween", lambda a: (date(a, 10, 31), "dia")),
    (r"festa junina|arraia|sao joao", lambda a: (date(a, 6, 1), "mes")),
    (r"independencia|7 de setembro|sete de setembro", lambda a: (date(a, 9, 7), "dia")),
]


def _normal(texto: str) -> str:
    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[_\-.,/()\[\]]+", " ", t).strip()


def _ano_ok(a: int) -> bool:
    return 1980 <= a <= date.today().year


def _data(a: int, m: int, d: int) -> date | None:
    try:
        x = date(a, m, d)
    except ValueError:
        return None
    return x if _ano_ok(a) and x <= date.today() else None


def ler(nome: str) -> dict | None:
    """Data que o nome de uma pasta indica: {"data": "AAAA-MM-DD", "precisao": "dia"|"mes", "motivo": texto}."""
    original = nome.strip()
    bruto = original.lower()
    t = _normal(original)
    # 1) data completa: 2019-03-15, 2019.03.15, 20190315
    for m in re.finditer(r"(?<!\d)((?:19|20)\d{2})[-_. ]?(\d{2})[-_. ]?(\d{2})(?!\d)", bruto):
        d = _data(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            return {"data": d.isoformat(), "precisao": "dia", "motivo": original}
    # 2) data brasileira: 15-03-2019, 15.03.2019, 15/03/2019
    for m in re.finditer(r"(?<!\d)(\d{1,2})[-_. /](\d{1,2})[-_. /]((?:19|20)\d{2})(?!\d)", bruto):
        d = _data(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if d:
            return {"data": d.isoformat(), "precisao": "dia", "motivo": original}
    # 3) "15 de março de 2019", "15 marco 2019"
    nomes_mes = "|".join(sorted((k for k in MESES if k not in AMBIGUOS), key=len, reverse=True))
    m = re.search(rf"(?<!\d)(\d{{1,2}}) (?:de )?({nomes_mes})\b (?:de )?((?:19|20)\d{{2}})(?!\d)", t)
    if m:
        d = _data(int(m.group(3)), MESES[m.group(2)], int(m.group(1)))
        if d:
            return {"data": d.isoformat(), "precisao": "dia", "motivo": original}
    # 4) festa + ano: "Natal 2019", "Carnaval de 2020"
    for padrao, quando in FESTAS:
        m = re.search(rf"\b(?:{padrao})\b(?: de| do)? ((?:19|20)\d{{2}})(?!\d)", t) or \
            re.search(rf"(?<!\d)((?:19|20)\d{{2}}) (?:{padrao})\b", t)
        if m and _ano_ok(int(m.group(1))):
            d, precisao = quando(int(m.group(1)))
            if d <= date.today():
                return {"data": d.isoformat(), "precisao": precisao, "motivo": original}
    # 5) mês + ano: "Julho 2017", "julho de 2017", "2017-07"
    m = re.search(rf"\b({nomes_mes})\b (?:de )?((?:19|20)\d{{2}})(?!\d)", t)
    if m and len(m.group(1)) >= 3:
        d = _data(int(m.group(2)), MESES[m.group(1)], 1)
        if d:
            return {"data": d.isoformat(), "precisao": "mes", "motivo": original}
    m = re.search(r"(?<!\d)((?:19|20)\d{2})[-_.](\d{2})(?![-_.]?\d)", bruto)
    if m and 1 <= int(m.group(2)) <= 12:
        d = _data(int(m.group(1)), int(m.group(2)), 1)
        if d:
            return {"data": d.isoformat(), "precisao": "mes", "motivo": original}
    return None


def descrever(sugestao: dict) -> str:
    d = date.fromisoformat(sugestao["data"])
    if sugestao["precisao"] == "mes":
        return f"{NOMES_MES[d.month]} de {d.year}"
    return f"{d.day} de {NOMES_MES[d.month]} de {d.year}"


def _sugerir_para(caminho_pasta: str) -> dict | None:
    """Olha a pasta e, se não disser nada, a pasta de cima (ex.: "Natal 2019/Celular")."""
    partes = [p for p in caminho_pasta.split("/") if p]
    for nome in reversed(partes[-2:]):
        s = ler(nome)
        if s:
            return s
    return None


def sugestoes(con: sqlite3.Connection, filtro_revisar: str, limite: int = 200) -> list[dict]:
    """Pastas com fotos de data pouco confiável cujo nome indica a data. Uma sugestão por pasta."""
    ignoradas = {r[0] for r in con.execute("SELECT pasta FROM datas_pasta_ignoradas")}
    grupos: dict[str, dict] = {}
    for r in con.execute(
            f"""SELECT m.id, m.data_local,
                       (SELECT a.unidade_id || ':' || a.caminho_relativo FROM arquivos a
                         WHERE a.midia_id = m.id AND a.backup_id IS NULL ORDER BY a.id LIMIT 1) AS onde
                FROM midias m WHERE {filtro_revisar} ORDER BY m.data_local"""):
        if not r["onde"] or "/" not in r["onde"]:
            continue
        pasta = r["onde"].rsplit("/", 1)[0]
        g = grupos.setdefault(pasta, {"ids": [], "datas": []})
        g["ids"].append(r["id"])
        g["datas"].append(r["data_local"])
    saida = []
    for pasta, g in grupos.items():
        if pasta in ignoradas:
            continue
        s = _sugerir_para(pasta.split(":", 1)[1])
        if not s:
            continue
        # Só as que estão fora do dia (ou do mês) sugerido.
        corte = 10 if s["precisao"] == "dia" else 7
        fora = [i for i, d in zip(g["ids"], g["datas"]) if (d or "")[:corte] != s["data"][:corte]]
        if not fora:
            continue
        datas = sorted(d for d in g["datas"] if d)
        saida.append({"pasta": pasta, "nome": pasta.split(":", 1)[1].rsplit("/", 1)[-1] or pasta,
                      "caminho": pasta.split(":", 1)[1], "sugestao": {**s, "texto": descrever(s)},
                      "quantidade": len(fora), "ids": fora, "exemplos": fora[:6],
                      "hoje_de": datas[0][:10] if datas else None, "hoje_ate": datas[-1][:10] if datas else None})
    saida.sort(key=lambda x: -x["quantidade"])
    return saida[:limite]


def aplicar(con: sqlite3.Connection, ids: list[int], dia: str, precisao: str,
            fuso_padrao: str = "America/Sao_Paulo") -> dict:
    """Muda o DIA (ou o mês) das fotos, mantendo a hora de cada uma (a ordem dentro do dia continua).
    Só no app: o arquivo no HD não muda. Devolve as datas anteriores (para o Desfazer)."""
    from datetime import datetime
    from galeria.organizacao import CAMPOS_DATA, _lotes, _marcas, _utc
    alvo = date.fromisoformat(dia)
    linhas = [dict(r) for lote in _lotes(ids) for r in con.execute(
        f"SELECT id, {', '.join(CAMPOS_DATA)} FROM midias WHERE id IN ({_marcas(lote)})", lote)]
    for r in linhas:
        hora = (r["data_local"] or "")[11:19] or "12:00:00"
        nova = f"{alvo.isoformat()}T{hora}"
        utc = _utc(datetime.fromisoformat(nova), r["fuso"], fuso_padrao)
        con.execute("""UPDATE midias SET data_local = ?, data_utc = ?, origem_data = 'manual',
                       confianca_data = ?, precisao_data = ?, atualizada_em = datetime('now', 'localtime')
                       WHERE id = ?""", (nova, utc, 100 if precisao == "dia" else 80, precisao, r["id"]))
    return {"alteradas": len(linhas), "anteriores": linhas}
