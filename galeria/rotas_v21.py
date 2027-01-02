"""v0.21.0 — A Pasta trancada por dentro: pastas (pessoas, estilos, pastas do HD e as suas), busca e lixeira própria.

Cada lista é uma "fonte" da linha do tempo, sempre com a senha aberta:
    trancada                         tudo
    trancada:pessoa:12               uma pessoa (com ou sem nome)
    trancada:estilo:manga            manga, desenho, print, foto, video
    trancada:hd:2:Fotos/Viagem       os arquivos desta pasta do HD (unidade 2)
    trancada:minha:3                 uma pasta sua
    trancada:busca:praia             a busca, só dentro dela
    trancada:conferir                o que a IA guardou e você ainda não conferiu, começando pelo que ela tem menos certeza
    trancada:lixeira                 o que você apagou por aqui (não aparece na Lixeira comum, que abre sem senha)
Com "trancada.foto" ou "trancada.video" no começo, só fotos ou só vídeos.
"""

from __future__ import annotations

import json
import logging
import re
from types import SimpleNamespace

from fastapi import HTTPException
from pydantic import BaseModel

from galeria import organizacao

log = logging.getLogger(__name__)

ESTILOS = {"manga": "Mangá e quadrinhos", "desenho": "Desenhos", "video": "Vídeos", "foto": "Fotos", "print": "Prints e sites"}
ESTILO = "COALESCE((SELECT pv.estilo FROM privacidade pv WHERE pv.midia_id = m.id), 'foto')"
NELA = f"{organizacao.BASE} AND m.trancada = 1 AND m.na_lixeira_em IS NULL"
NA_LIXEIRA = f"{organizacao.BASE} AND m.trancada = 1 AND m.na_lixeira_em IS NOT NULL"
CONFERIR = """EXISTS (SELECT 1 FROM privacidade_guardadas g WHERE g.midia_id = m.id AND g.liberada = 0)
              AND NOT EXISTS (SELECT 1 FROM privacidade_respostas pr WHERE pr.midia_id = m.id)"""
SEM_NOME_MINIMO = 4            # pessoa sem nome só vira pasta se aparecer pelo menos tantas vezes
MAX_PASTAS_HD = 80


class PedidoPasta(BaseModel):
    nome: str | None = None
    frase: str | None = None
    ids: list[int] = []


class PedidoItens(BaseModel):
    ids: list[int]
    sim: bool | None = True        # None: esquece (desfazer)


def separar(fonte: str) -> tuple[str | None, str, str]:
    """'trancada.video:pessoa:12' -> ('video', 'pessoa', '12')"""
    cabeca, _, resto = fonte.partition(":")
    tipo = cabeca[9:] or None
    vista, _, valor = resto.partition(":")
    if cabeca[:8] != "trancada" or tipo not in (None, "foto", "video"):
        raise HTTPException(400, "Lista desconhecida.")
    return tipo, vista, valor


def eh_trancada(fonte: str | None) -> bool:
    return bool(fonte) and fonte.partition(":")[0] in ("trancada", "trancada.foto", "trancada.video")


def registrar(app, s: SimpleNamespace) -> None:
    consultar, escrever = s.consultar, s.escrever

    def com_senha() -> None:
        if not s.destrancada():
            raise HTTPException(403, "Pasta trancada: digite a senha.")

    def pasta_ou_erro(valor) -> dict:
        r = consultar("SELECT * FROM trancada_pastas WHERE id = ?", (int(valor),)) if str(valor).isdigit() and len(str(valor)) < 18 else None
        if not r:
            raise HTTPException(404, "Esta pasta não existe mais.")
        return r[0]

    def nomes_dos_hds() -> dict[int, str]:
        """"D: (Fotos)" quando está ligado; só o nome quando não está."""
        raizes = s.raizes()
        letra = {u: r[:2] for u, r in raizes.items() if r and r[1:2] == ":"}
        return {u["id"]: f"{letra[u['id']]} ({u['nome']})" if u["id"] in letra else u["nome"]
                for u in consultar("SELECT id, COALESCE(apelido, rotulo, 'HD') AS nome FROM unidades")}

    def ids_da_busca(frase: str) -> list[int]:
        """A mesma busca do app, comparando só o que está aqui dentro."""
        return s.resultados_ia("busca:" + frase, True)

    def ids_da_pasta(pasta: dict) -> list[int]:
        """As que você pôs primeiro, depois as que a IA achou."""
        itens = consultar("SELECT midia_id, sim FROM trancada_pasta_itens WHERE pasta_id = ?", (pasta["id"],))
        suas, fora = [r["midia_id"] for r in itens if r["sim"]], {r["midia_id"] for r in itens}
        if not pasta["frase"]:
            return suas
        try:
            achadas = ids_da_busca(pasta["frase"])
        except HTTPException:                     # IA desligada ou ainda abrindo: pelo menos as suas aparecem
            achadas = []
        return suas + [i for i in achadas if i not in fora]

    def filtro(fonte: str) -> tuple[str, tuple]:
        com_senha()
        tipo, vista, valor = separar(fonte)
        so = f" AND m.tipo {'=' if tipo == 'video' else '<>'} 'video'" if tipo else ""
        if vista == "":
            return NELA + so, ()
        if vista == "lixeira":
            return NA_LIXEIRA + so, ()
        if vista == "conferir":
            return f"{NELA}{so} AND {CONFERIR}", ()
        if vista == "pessoa" and valor.isdigit() and len(valor) < 18:
            return f"{NELA}{so} AND {ESTILO} = 'foto' AND m.id IN (SELECT r.midia_id FROM rostos r WHERE r.pessoa_id = ? AND r.w > 0)", (int(valor),)
        if vista == "estilo" and valor in ESTILOS:
            if valor in ("foto", "video"):
                return f"{NELA}{so} AND m.tipo {'=' if valor == 'video' else '<>'} 'video' AND {ESTILO} = 'foto'", ()
            return f"{NELA}{so} AND {ESTILO} = ?", (valor,)
        if vista == "hd":
            bib, _, rel = valor.partition(":")
            if bib.isdigit() and len(bib) < 18:
                rel = rel.strip("/")
                comeco = rel + "/" if rel else ""
                return (f"""{NELA}{so} AND EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id AND a.backup_id IS NULL AND a.unidade_id = ?
                            AND substr(a.caminho_relativo, 1, ?) = ? AND instr(substr(a.caminho_relativo, ?), '/') = 0)""",
                        (int(bib), len(comeco), comeco, len(comeco) + 1))
        if vista in ("minha", "busca"):
            ids = ids_da_pasta(pasta_ou_erro(valor)) if vista == "minha" else ids_da_busca(valor)
            return f"{NELA}{so} AND m.id IN (SELECT value FROM json_each(?))", (json.dumps(ids),)
        raise HTTPException(400, "Lista desconhecida.")

    def por_relevancia(fonte: str) -> list[int] | None:
        """A ordem da busca (a mais parecida primeiro), ou None quando a lista vai por data."""
        _, vista, valor = separar(fonte)
        if vista == "busca":
            return ids_da_busca(valor)
        if vista == "conferir":
            return [r["id"] for r in consultar(f"""SELECT m.id FROM midias m LEFT JOIN privacidade p ON p.midia_id = m.id
                                                   WHERE {NELA} AND {CONFERIR} ORDER BY COALESCE(p.nota, 0), m.id""")]
        return ids_da_pasta(pasta_ou_erro(valor)) if vista == "minha" else None

    s.filtro_trancada, s.relevancia_trancada = filtro, por_relevancia

    def contar(fonte: str) -> dict:
        """Quantos itens e a capa (a mais nova com miniatura)."""
        f, params = filtro(fonte)
        r = consultar(f"SELECT COUNT(*) AS n, SUM(m.tipo = 'video') AS videos FROM midias m WHERE {f}", params)[0]
        capa = consultar(f"SELECT m.id FROM midias m WHERE {f} AND m.miniatura_status = 'ok' ORDER BY m.data_local DESC, m.id DESC LIMIT 1", params) if r["n"] else []
        return {"n": r["n"], "videos": r["videos"] or 0, "capa": capa[0]["id"] if capa else None}

    @app.get("/api/trancada/pastas")
    def pastas(tipo: str | None = None):
        com_senha()
        if tipo not in (None, "foto", "video"):
            raise HTTPException(400, "Use foto ou video.")
        cab, so = f"trancada.{tipo}" if tipo else "trancada", f" AND m.tipo {'=' if tipo == 'video' else '<>'} 'video'" if tipo else ""
        pessoas = consultar(f"""SELECT r.pessoa_id AS id, pe.nome, COUNT(DISTINCT m.id) AS n, MAX(r.id) AS rosto
                                FROM rostos r JOIN midias m ON m.id = r.midia_id JOIN pessoas pe ON pe.id = r.pessoa_id
                                WHERE r.w > 0 AND pe.oculta = 0 AND {NELA}{so} AND {ESTILO} = 'foto'
                                GROUP BY r.pessoa_id HAVING pe.nome IS NOT NULL OR n >= ? ORDER BY pe.nome IS NULL, n DESC LIMIT 200""", (SEM_NOME_MINIMO,))
        estilos = [{"id": k, "nome": nome, "fonte": f"{cab}:estilo:{k}", **contar(f"{cab}:estilo:{k}")} for k, nome in ESTILOS.items()]
        # As pastas do HD onde eles estão de verdade, as mais cheias primeiro.
        no_hd: dict[tuple, dict] = {}
        for r in consultar(f"""SELECT m.id, a.unidade_id AS bib, a.caminho_relativo AS c FROM midias m JOIN arquivos a ON a.midia_id = m.id AND a.backup_id IS NULL
                               WHERE {NELA}{so} ORDER BY m.data_local DESC, m.id DESC"""):
            pasta = r["c"].rpartition("/")[0]
            x = no_hd.setdefault((r["bib"], pasta), {"ids": set(), "capa": r["id"]})
            x["ids"].add(r["id"])
        hds = nomes_dos_hds()
        lista = sorted(no_hd.items(), key=lambda x: -len(x[1]["ids"]))
        lixo = contar("trancada:lixeira")["n"]
        return {"total": contar(cab), "pessoas": [{**p, "fonte": f"{cab}:pessoa:{p['id']}"} for p in pessoas], "estilos": [e for e in estilos if e["n"]],
                "lixeira": lixo, "conferir": contar(f"{cab}:conferir")["n"], "no_hd_total": len(lista),
                "no_hd": [{"nome": pasta.rpartition("/")[2] or hds.get(bib, "HD"), "onde": " › ".join([hds.get(bib, "HD"), *pasta.split("/")[:-1]]) if pasta else "",
                           "n": len(x["ids"]), "capa": x["capa"], "fonte": f"{cab}:hd:{bib}:{pasta}"} for (bib, pasta), x in lista[:MAX_PASTAS_HD]]}

    @app.get("/api/trancada/minhas")
    def minhas(tipo: str | None = None):
        """As pastas suas. Separada das outras porque a IA pode levar uns segundos para abrir na primeira busca."""
        com_senha()
        if tipo not in (None, "foto", "video"):
            raise HTTPException(400, "Use foto ou video.")
        cab = f"trancada.{tipo}" if tipo else "trancada"
        return [{"id": p["id"], "nome": p["nome"], "frase": p["frase"], "fonte": f"{cab}:minha:{p['id']}", **contar(f"{cab}:minha:{p['id']}")}
                for p in consultar("SELECT * FROM trancada_pastas ORDER BY nome COLLATE NOCASE")]

    @app.get("/api/trancada/lista")
    def uma_lista(fonte: str):
        """Cabeçalho de uma lista: nome, quantos e se a IA ainda está refinando a busca."""
        com_senha()
        tipo, vista, valor = separar(fonte)
        r = {**contar(fonte), "nome": "Tudo", "vista": vista, "tipo": tipo, "refinando": False, "onde": None}
        frase = None
        if vista == "pessoa":
            p = consultar("SELECT nome FROM pessoas WHERE id = ?", (int(valor),))
            r["nome"], r["sem_nome"] = (p[0]["nome"] if p and p[0]["nome"] else "Pessoa sem nome"), not (p and p[0]["nome"])
        elif vista == "estilo":
            r["nome"] = ESTILOS[valor]
        elif vista == "lixeira":
            r["nome"] = "Lixeira da Pasta trancada"
        elif vista == "conferir":
            r["nome"] = "Conferir a IA"
        elif vista == "hd":
            bib, _, rel = valor.partition(":")
            hd = nomes_dos_hds().get(int(bib), "HD")
            r["nome"], r["onde"] = rel.rpartition("/")[2] or "HD", " › ".join([hd, *rel.split("/")])
        elif vista == "minha":
            p = pasta_ou_erro(valor)
            r["nome"], r["frase"], frase = p["nome"], p["frase"], p["frase"]
        elif vista == "busca":
            r["nome"], frase = valor, valor
        r["refinando"] = bool(frase) and s.busca_refinando("trancada busca:" + frase)
        return r

    # ======================================================================== pastas suas

    def arrumar(texto: str | None, maximo: int) -> str | None:
        return re.sub(r"\s+", " ", texto or "").strip()[:maximo] or None

    def por(con, pasta_id: int, ids: list[int], sim: bool | None) -> int:
        ids = [r[0] for r in con.execute("SELECT id FROM midias WHERE trancada = 1 AND id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))]
        con.executemany("DELETE FROM trancada_pasta_itens WHERE pasta_id = ? AND midia_id = ?", [(pasta_id, i) for i in ids])
        if sim is not None:
            con.executemany("INSERT INTO trancada_pasta_itens (pasta_id, midia_id, sim) VALUES (?, ?, ?)", [(pasta_id, i, int(sim)) for i in ids])
        return len(ids)

    @app.post("/api/trancada/pastas")
    def criar_pasta(pedido: PedidoPasta):
        com_senha()
        nome, frase = arrumar(pedido.nome, 60), arrumar(pedido.frase, 200)
        if not nome:
            raise HTTPException(400, "Dê um nome para a pasta.")
        if consultar("SELECT 1 FROM trancada_pastas WHERE nome = ? COLLATE NOCASE", (nome,)):
            raise HTTPException(409, f"Já existe uma pasta {nome}.")

        def fazer(con):
            novo = con.execute("INSERT INTO trancada_pastas (nome, frase) VALUES (?, ?)", (nome, frase)).lastrowid
            por(con, novo, pedido.ids, True)
            return novo
        novo = escrever(fazer)
        return {"id": novo, "nome": nome, "frase": frase, "fonte": f"trancada:minha:{novo}"}

    @app.patch("/api/trancada/pastas/{pasta_id}")
    def mudar_pasta(pasta_id: int, pedido: PedidoPasta):
        com_senha()
        p = pasta_ou_erro(pasta_id)
        nome = arrumar(pedido.nome, 60) or p["nome"]
        frase = arrumar(pedido.frase, 200) if "frase" in pedido.model_fields_set else p["frase"]
        if consultar("SELECT 1 FROM trancada_pastas WHERE nome = ? COLLATE NOCASE AND id <> ?", (nome, pasta_id)):
            raise HTTPException(409, f"Já existe uma pasta {nome}.")
        escrever(lambda con: con.execute("UPDATE trancada_pastas SET nome = ?, frase = ? WHERE id = ?", (nome, frase, pasta_id)))
        return pasta_ou_erro(pasta_id)

    @app.delete("/api/trancada/pastas/{pasta_id}")
    def apagar_pasta(pasta_id: int):
        """Some só a pasta. Os itens continuam na Pasta trancada."""
        com_senha()
        pasta_ou_erro(pasta_id)
        escrever(lambda con: con.execute("DELETE FROM trancada_pastas WHERE id = ?", (pasta_id,)))
        return {"ok": True}

    @app.post("/api/trancada/pastas/{pasta_id}/itens")
    def itens_da_pasta(pasta_id: int, pedido: PedidoItens):
        com_senha()
        pasta_ou_erro(pasta_id)
        return {"feitas": escrever(por, pasta_id, pedido.ids, pedido.sim)}
