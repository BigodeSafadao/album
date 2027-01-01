"""v0.18.0 — Endereços da tela para: Início (histórias, lembrança do dia) e Privacidade (fotos íntimas)."""

from __future__ import annotations

import logging
import threading
from datetime import date
from types import SimpleNamespace

from fastapi import HTTPException
from pydantic import BaseModel

from galeria import inicio, organizacao, privacidade
from galeria.config import carregar_config, salvar_config

log = logging.getLogger(__name__)


class PedidoInicio(BaseModel):
    nome: str


class PedidoPrivacidade(BaseModel):
    ligada: bool


class PedidoIntimas(BaseModel):
    ids: list[int]
    sim: bool | None = None


VISTAS = {
    "conferir": "p.motivo = 'ia'",
    "intimas": "p.motivo = 'voce' AND p.fora = 1",
    "nao": "p.motivo = 'voce' AND p.fora = 0",
    "pasta": "p.motivo IN ('pasta', 'cuidado')",
}


def registrar(app, s: SimpleNamespace) -> None:
    estado, consultar = s.estado, s.consultar
    espera: dict = {"timer": None}

    def refazer() -> None:
        """As suas respostas ensinam as parecidas: refaz a conta um pouco depois da última, para não travar os cliques."""
        def agora():
            try:
                estado().motor.enfileirar("privacidade", {}, prioridade=2)
            except Exception:  # noqa: BLE001 (o app está fechando)
                log.debug("privacidade: não deu para refazer agora", exc_info=True)
        if espera["timer"] is not None:
            espera["timer"].cancel()
        espera["timer"] = threading.Timer(2.5, agora)
        espera["timer"].daemon = True
        espera["timer"].start()

    def resumo() -> dict:
        e = estado()
        config = carregar_config(e.pastas)
        with e.trava:
            sit = privacidade.situacao(e.con, config)
        base = f"FROM privacidade p JOIN midias m ON m.id = p.midia_id WHERE {organizacao.BASE} AND {organizacao.SEM_LIXEIRA}"
        contagem = {k: consultar(f"SELECT COUNT(*) AS n {base} AND {v}")[0]["n"] for k, v in VISTAS.items()}
        nao_lidos = consultar(f"""SELECT m.tipo, COUNT(*) AS n FROM midias m WHERE {organizacao.BASE} AND {organizacao.SEM_LIXEIRA}
                                  AND NOT EXISTS (SELECT 1 FROM privacidade p WHERE p.midia_id = m.id) GROUP BY m.tipo""")
        return {"situacao": sit, "ligada": privacidade.ligada(config), **contagem, "nao_lidos": {r["tipo"]: r["n"] for r in nao_lidos}}

    @app.get("/api/privacidade")
    def ver_privacidade():
        return resumo()

    @app.patch("/api/privacidade")
    def mudar_privacidade(pedido: PedidoPrivacidade):
        config = carregar_config(estado().pastas)
        config["privacidade"] = pedido.ligada
        salvar_config(estado().pastas, config)
        refazer()
        return resumo()

    @app.get("/api/privacidade/fotos")
    def fotos_da_privacidade(vista: str = "conferir", inicio: int = 0, n: int = 60):
        if vista not in VISTAS:
            raise HTTPException(400, "Lista desconhecida.")
        n = max(1, min(n, 500))
        linhas = consultar(f"""SELECT m.id, m.tipo, p.nota FROM privacidade p JOIN midias m ON m.id = p.midia_id
                               WHERE {organizacao.BASE} AND {organizacao.SEM_LIXEIRA} AND {VISTAS[vista]}
                               ORDER BY p.nota DESC, m.id LIMIT ? OFFSET ?""", (n, max(0, inicio)))
        return {"fotos": [{"id": r["id"], "video": r["tipo"] == "video", "nota": round(r["nota"] * 100)} for r in linhas]}

    @app.get("/api/privacidade/ids")
    def ids_confirmadas():
        """Todas as que você confirmou (para mandar de uma vez para a Pasta trancada)."""
        return [r["id"] for r in consultar(f"""SELECT m.id FROM privacidade p JOIN midias m ON m.id = p.midia_id
                                               WHERE {organizacao.BASE} AND {organizacao.SEM_LIXEIRA} AND {VISTAS['intimas']}""")]

    @app.post("/api/privacidade/responder")
    def responder(pedido: PedidoIntimas):
        n = s.escrever(privacidade.responder, pedido.ids[:5000], pedido.sim)
        refazer()
        return {"feitas": n}

    @app.get("/api/inicio")
    def tela_inicio(hoje: str | None = None):
        try:
            dia = date.fromisoformat(hoje[:10]) if hoje else date.today()
        except ValueError:
            raise HTTPException(400, "Data inválida (use AAAA-MM-DD).")
        e = estado()
        config = carregar_config(e.pastas)
        with e.trava:
            sit = privacidade.situacao(e.con, config)
            # Ainda sem as notas: melhor esperar um minuto do que mostrar uma foto íntima.
            conteudo = {"lembranca": None, "historias": [], "recentes": [], "datas": [], "tem_datas": False} if sit == "preparando" \
                else inicio.montar(e.con, dia)
        return {"nome": config.get("nome_usuario") or "", "privacidade": sit, **conteudo}

    @app.patch("/api/inicio")
    def mudar_nome(pedido: PedidoInicio):
        config = carregar_config(estado().pastas)
        config["nome_usuario"] = pedido.nome.strip()[:40]
        salvar_config(estado().pastas, config)
        return {"nome": config["nome_usuario"]}
