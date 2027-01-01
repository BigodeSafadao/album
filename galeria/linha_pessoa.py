"""v0.19.0 — A linha do tempo de uma pessoa: um capítulo por ano, com o rosto dela naquele ano, a idade, com quem e onde.

As contagens valem para todas as fotos dela; as que aparecem sozinhas são só as que não são íntimas (organizacao.LIMPA).
Foto com data duvidosa (só a data do arquivo) não entra em ano nenhum: poria o rosto no ano errado.
"""

from __future__ import annotations

from datetime import date

from galeria import organizacao
from galeria.lugares import sem_acento

VISIVEL = f"{organizacao.BASE} AND {organizacao.SEM_LIXEIRA}"
CERTA = "m.data_local IS NOT NULL AND (m.confianca_data >= 40 OR m.origem_data = 'manual')"
POR_ANO, RETRATOS, ROSTO_MINIMO = 12, 36, 0.0016      # (área do rosto na foto)


def _espalhar(lista: list, quantos: int) -> list:
    passo = max(1.0, len(lista) / quantos)
    return [lista[int(i * passo)] for i in range(min(quantos, len(lista)))]


def idade_em(nascimento: str | None, ano: int) -> int | None:
    """Quantos anos a pessoa fez naquele ano."""
    n = ano - int(nascimento[:4]) if nascimento else -1
    return n if 0 <= n <= 120 else None


def sugestao_de_nascimento(con, nome: str | None) -> str | None:
    """Você já cadastrou "Aniversário da Ana" com o ano em Datas especiais? Aproveita."""
    alvo = set(sem_acento(nome).split()[:1])
    if not alvo:
        return None
    for r in con.execute("SELECT nome, dia, mes, ano FROM datas_especiais WHERE tipo = 'aniversario' AND ano IS NOT NULL"):
        if alvo & set(sem_acento(r["nome"]).split()):
            return f"{r['ano']:04d}-{r['mes']:02d}-{r['dia']:02d}"
    return None


def montar(con, pessoa_id: int) -> dict:
    p = con.execute("SELECT nome, nascimento FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()
    linhas = con.execute(
        f"""SELECT r.id AS rosto, m.id, m.data_local AS quando, m.favorito, r.w * r.h AS area, COALESCE(r.nota, 0.7) * r.w * r.h AS q,
                   ({CERTA}) AS certa, {organizacao.LIMPA} AS limpa
            FROM rostos r JOIN midias m ON m.id = r.midia_id
            WHERE r.pessoa_id = ? AND r.w > 0 AND {VISIVEL} ORDER BY m.data_local, m.id""", (pessoa_id,)).fetchall()
    fotos: dict[int, dict] = {}
    for r in linhas:                                   # dois rostos dela na mesma foto (espelho): vale o maior
        if r["id"] not in fotos or r["q"] > fotos[r["id"]]["q"]:
            fotos[r["id"]] = dict(r)
    por_ano: dict[int, list[dict]] = {}
    for f in fotos.values():
        if f["certa"]:
            por_ano.setdefault(int(f["quando"][:4]), []).append(f)
    com: dict[int, dict[int, int]] = {}
    nomes: dict[int, str] = {}
    for r in con.execute(f"""SELECT DISTINCT m.id, substr(m.data_local, 1, 4) AS ano, o.pessoa_id AS quem, p.nome
                             FROM rostos r JOIN midias m ON m.id = r.midia_id JOIN rostos o ON o.midia_id = m.id AND o.w > 0
                             JOIN pessoas p ON p.id = o.pessoa_id
                             WHERE r.pessoa_id = ?1 AND r.w > 0 AND o.pessoa_id <> ?1 AND p.nome IS NOT NULL AND p.oculta = 0
                               AND {CERTA} AND {VISIVEL}""", (pessoa_id,)):
        c = com.setdefault(int(r["ano"]), {})
        c[r["quem"]] = c.get(r["quem"], 0) + 1
        nomes[r["quem"]] = r["nome"]
    lugares: dict[int, dict[str, int]] = {}
    for r in con.execute(f"""SELECT DISTINCT m.id, substr(m.data_local, 1, 4) AS ano, g.cidade
                             FROM rostos r JOIN midias m ON m.id = r.midia_id JOIN midia_lugar l ON l.midia_id = m.id AND l.lat IS NOT NULL
                             JOIN lugares g ON g.celula = l.celula
                             WHERE r.pessoa_id = ? AND r.w > 0 AND g.cidade IS NOT NULL AND {CERTA} AND {VISIVEL}""", (pessoa_id,)):
        c = lugares.setdefault(int(r["ano"]), {})
        c[r["cidade"]] = c.get(r["cidade"], 0) + 1
    mais = lambda d, n: [k for k, _ in sorted(d.items(), key=lambda x: -x[1])[:n]]  # noqa: E731
    anos, retratos = [], []
    for ano in sorted(por_ano):
        todas = por_ano[ano]
        boas = [f for f in todas if f["limpa"] and f["area"] >= ROSTO_MINIMO]
        mostrar = [f for f in todas if f["limpa"]]
        # Um retrato por mês, o melhor de cada.
        meses: dict[str, dict] = {}
        for f in boas:
            m = f["quando"][:7]
            if m not in meses or f["q"] > meses[m]["q"]:
                meses[m] = f
        retratos += [{"rosto": f["rosto"], "id": f["id"], "ano": ano, "mes": int(m[5:7]), "idade": idade_em(p["nascimento"], ano)}
                     for m, f in sorted(meses.items())]
        favoritas = [f for f in mostrar if f["favorito"]][:POR_ANO // 2]
        resto = _espalhar([f for f in mostrar if not f["favorito"]], POR_ANO - len(favoritas))
        escolhidas = sorted(favoritas + resto, key=lambda f: (f["quando"], f["id"]))
        capa = max(boas, key=lambda f: f["q"], default=None)
        anos.append({"ano": ano, "idade": idade_em(p["nascimento"], ano), "fotos": len(todas), "rosto": capa["rosto"] if capa else None,
                     "capa_id": capa["id"] if capa else escolhidas[0]["id"] if escolhidas else None, "ids": [f["id"] for f in escolhidas],
                     "com": [{"id": i, "nome": nomes[i], "fotos": com[ano][i]} for i in mais(com.get(ano, {}), 3)],
                     "lugares": mais(lugares.get(ano, {}), 2)})
    # Muitos meses: espalha, mas todo ano mantém pelo menos um.
    if len(retratos) > RETRATOS:
        por = max(1, RETRATOS // len(anos))
        retratos = [r for a in anos for r in _espalhar([x for x in retratos if x["ano"] == a["ano"]], por)]
    return {"nascimento": p["nascimento"], "sugestao": None if p["nascimento"] else sugestao_de_nascimento(con, p["nome"]),
            "anos": anos, "retratos": retratos, "sem_data": sum(1 for f in fotos.values() if not f["certa"])}


def conferir_nascimento(texto: str | None) -> str | None:
    if not texto:
        return None
    d = date.fromisoformat(texto[:10])
    if not date(1870, 1, 1) <= d <= date.today():
        raise ValueError("fora do possível")
    return d.isoformat()
