"""Pastas (Etapa 4.2): navegar pelas pastas das bibliotecas, como no Explorador, só que com as fotos."""

from __future__ import annotations

import sqlite3

from galeria.organizacao import FILTROS, filtro_de_pasta


def listar(con: sqlite3.Connection, biblioteca_id: int | None = None, rel: str = "") -> dict:
    """Sem biblioteca: as bibliotecas. Com: as subpastas de 'rel' (caminho na unidade), cada uma com
    quantas fotos/vídeos tem (contando as de dentro), a mais recente como capa e quantas estão direto nela."""
    if biblioteca_id is None:
        pastas = []
        for b in con.execute("SELECT id, nome, caminho_relativo FROM bibliotecas ORDER BY nome COLLATE NOCASE"):
            filtro, params = filtro_de_pasta("a", b["id"], "")
            r = con.execute(
                f"""SELECT COUNT(DISTINCT m.id) AS n, (SELECT m2.id FROM midias m2 JOIN arquivos a2
                        ON a2.midia_id = m2.id AND a2.status = 'ok' AND a2.biblioteca_id = ?
                        WHERE {FILTROS['fotos'].replace('m.', 'm2.')} ORDER BY m2.data_local DESC LIMIT 1) AS capa
                    FROM midias m JOIN arquivos a ON a.midia_id = m.id AND a.status = 'ok' AND {filtro}
                    WHERE {FILTROS['fotos']}""", (b["id"], *params)).fetchone()
            pastas.append({"nome": b["nome"], "biblioteca_id": b["id"], "caminho": b["caminho_relativo"] or "",
                           "quantidade": r["n"], "capa_id": r["capa"]})
        return {"biblioteca": None, "caminho": "", "trilha": [], "pastas": pastas, "aqui": 0, "total": 0}

    bib = con.execute("SELECT id, nome, caminho_relativo FROM bibliotecas WHERE id = ?", (biblioteca_id,)).fetchone()
    if bib is None:
        raise KeyError("Biblioteca não encontrada.")
    base = (bib["caminho_relativo"] or "").strip("/")
    rel = rel.strip("/")
    if base and rel != base and not rel.startswith(base + "/"):
        rel = base
    filtro, params = filtro_de_pasta("a", biblioteca_id, rel)
    linhas = con.execute(
        f"""SELECT a.caminho_relativo, m.id, m.data_local FROM arquivos a JOIN midias m ON m.id = a.midia_id
            WHERE a.status = 'ok' AND {filtro} AND {FILTROS['fotos']}""", params).fetchall()
    prefixo = rel + "/" if rel else ""
    filhas: dict[str, dict] = {}
    aqui, vistos = 0, set()
    for r in linhas:
        resto = r["caminho_relativo"][len(prefixo):]
        if "/" in resto:
            nome = resto.split("/", 1)[0]
            f = filhas.setdefault(nome, {"ids": set(), "capa": None, "data": ""})
            f["ids"].add(r["id"])
            if (r["data_local"] or "") >= f["data"]:
                f["data"], f["capa"] = r["data_local"] or "", r["id"]
        elif r["id"] not in vistos:
            aqui += 1
        vistos.add(r["id"])
    trilha = [{"nome": bib["nome"], "caminho": base}]
    if rel != base:
        partes = rel[len(base):].strip("/").split("/")
        for i in range(len(partes)):
            trilha.append({"nome": partes[i], "caminho": "/".join(([base] if base else []) + partes[:i + 1])})
    return {
        "biblioteca": {"id": bib["id"], "nome": bib["nome"], "base": base},
        "caminho": rel, "trilha": trilha, "aqui": aqui, "total": len(vistos),
        "pastas": [{"nome": n, "caminho": prefixo + n, "biblioteca_id": biblioteca_id,
                    "quantidade": len(f["ids"]), "capa_id": f["capa"]}
                   for n, f in sorted(filhas.items(), key=lambda x: x[0].casefold())],
    }
