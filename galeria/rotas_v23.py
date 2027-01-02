"""v0.23.0 — Arrumação de 5 minutos (poucas perguntas por vez, de tipos variados) e corrigir a IA dentro da Pasta trancada."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

from fastapi import HTTPException
from pydantic import BaseModel

from galeria import organizacao, privacidade, trancada
from galeria.banco import lembrar
from galeria.config import carregar_config

ORDEM = ("quem", "iguais", "pessoa", "intima", "item")
FOTOS_MINIMO = 5                  # pessoa sem nome em menos fotos que isso não vale a pergunta
POR_ASSUNTO = 5                   # no máximo tantas dúvidas da mesma pessoa (ou item) por vez
DIAS_PULADA = 21


class PedidoPular(BaseModel):
    chave: str
    desfazer: bool = False


class PedidoCorrigir(BaseModel):
    ids: list[int]
    sim: bool | None = None       # True: é mesmo. False: não é, volta para Fotos. None: desfazer
    da_ia: list[int] = []         # ao desfazer: as que a IA tinha guardado


def registrar(app, s: SimpleNamespace) -> None:
    estado, consultar = s.estado, s.consultar
    contagem: dict = {"quando": 0.0, "por_tipo": None}

    def montar() -> dict[str, list[dict]]:
        puladas = {r["chave"] for r in consultar("SELECT chave FROM arrumar_puladas WHERE quando > datetime('now', 'localtime', ?)",
                                                 (f"-{DIAS_PULADA} days",))}
        r: dict[str, list[dict]] = {k: [] for k in ORDEM}

        def por(tipo: str, chave: str, **dados) -> None:
            if chave not in puladas:
                r[tipo].append({"tipo": tipo, "chave": chave, **dados})
        pessoas = s.listar_pessoas_visiveis()
        for p in pessoas:
            if p["nome"] is None and p["fotos"] >= FOTOS_MINIMO:
                por("quem", f"quem:{p['id']}", id=p["id"], fotos=p["fotos"])
        for p in pessoas:
            if p["nome"]:
                for f in s.duvidas_da_pessoa(p["id"], POR_ASSUNTO)["fila"]:
                    por("pessoa", f"pessoa:{p['id']}:{f['id']}", id=p["id"], nome=p["nome"], rosto=f["id"], midia_id=f["midia_id"])
        for i in s.listar_itens():
            if i["duvidas"]:
                for f in s.duvidas_do_item(i["id"], POR_ASSUNTO)["fila"]:
                    por("item", f"item:{i['id']}:{f['id']}", id=i["id"], nome=i["nome"], midia_id=f["midia_id"])
        for g in s.grupos_iguais():
            fotos = [{k: f[k] for k in ("id", "largura", "altura", "tamanho", "melhor", "certa")} for f in g["fotos"]]
            por("iguais", "iguais:" + "-".join(str(f["id"]) for f in sorted(fotos, key=lambda f: f["id"])), fotos=fotos)
        if privacidade.ligada(carregar_config(estado().pastas)):
            for f in consultar(f"""SELECT m.id, m.tipo FROM privacidade p JOIN midias m ON m.id = p.midia_id
                                   WHERE p.motivo IN ('pasta', 'cuidado') AND {organizacao.BASE} AND {organizacao.SEM_LIXEIRA}
                                   ORDER BY p.nota DESC, m.id LIMIT 400"""):
                por("intima", f"intima:{f['id']}", midia_id=f["id"], video=f["tipo"] == "video")
        return r

    @app.get("/api/arrumar")
    def arrumar(n: int = 20):
        """As próximas perguntas, alternando os tipos. n=0: só quantas há."""
        if n > 0 or contagem["por_tipo"] is None or time.time() - contagem["quando"] > 600:
            tudo = lembrar(estado().con, "arrumar", montar)            # (sem a trava: pode levar um segundo, e o app não para)
            contagem.update(quando=time.time(), por_tipo={k: len(v) for k, v in tudo.items()})
        if n <= 0:
            return {"total": sum(contagem["por_tipo"].values()), "por_tipo": contagem["por_tipo"], "lista": []}
        filas, lista = {k: list(v) for k, v in tudo.items()}, []
        while len(lista) < min(max(n, 0), 50) and any(filas.values()):
            for k in ORDEM:
                if filas[k] and len(lista) < n:
                    lista.append(filas[k].pop(0))
        for x in lista:
            if x["tipo"] == "quem":
                x["rostos"] = s.resumo_pessoa({"id": x["id"]})["rostos"]
        return {"total": sum(map(len, tudo.values())), "por_tipo": {k: len(v) for k, v in tudo.items()}, "lista": lista}

    @app.post("/api/arrumar/pular")
    def pular(pedido: PedidoPular):
        chave = pedido.chave[:2000]
        if pedido.desfazer:
            s.escrever(lambda con: con.execute("DELETE FROM arrumar_puladas WHERE chave = ?", (chave,)))
        else:
            s.escrever(lambda con: con.execute("INSERT OR REPLACE INTO arrumar_puladas (chave) VALUES (?)", (chave,)))
        return {"ok": True}

    # ======================================================================== corrigir a IA dentro da Pasta trancada

    @app.post("/api/trancada/corrigir")
    def corrigir(pedido: PedidoCorrigir):
        """Ensina a IA sem sair da Pasta trancada. "Não é" também tira de lá."""
        if not s.destrancada():
            raise HTTPException(403, "Pasta trancada: digite a senha.")
        ids = [r["id"] for r in consultar("SELECT id FROM midias WHERE id IN (SELECT value FROM json_each(?))" +
                                          ("" if pedido.sim is None else " AND trancada = 1"), (json.dumps(pedido.ids[:20000]),))]

        def fazer(con) -> list[int]:
            da_ia = [r[0] for r in con.execute("""SELECT midia_id FROM privacidade_guardadas WHERE liberada = 0
                                                  AND midia_id IN (SELECT value FROM json_each(?))""", (json.dumps(ids),))]
            privacidade.responder(con, ids, pedido.sim)
            if pedido.sim is False:
                trancada.destrancar(con, ids)
            elif pedido.sim is None:
                trancada.trancar(con, ids)
                con.executemany("""INSERT INTO privacidade_guardadas (midia_id, liberada) SELECT id, 0 FROM midias WHERE id = ?
                                   ON CONFLICT (midia_id) DO UPDATE SET liberada = 0""", [(i,) for i in set(pedido.da_ia) & set(ids)])
            return da_ia
        da_ia = s.escrever(fazer)
        s.refazer_privacidade()                 # as parecidas mudam na próxima conta
        return {"feitas": len(ids), "da_ia": da_ia}
