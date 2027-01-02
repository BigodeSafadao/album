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
    ligada: bool | None = None
    sozinha: bool | None = None
    devolver: bool = False


class PedidoIntimas(BaseModel):
    ids: list[int] = []
    vista: str | None = None           # em vez de ids: a lista inteira (ou um grupo dela)
    grupo: str | None = None
    sim: bool | None = None


VISTAS = {
    "conferir": "p.motivo = 'ia'",
    "intimas": "p.motivo = 'voce' AND p.fora = 1",
    "nao": "p.motivo = 'voce' AND p.fora = 0",
    "pasta": "p.motivo IN ('pasta', 'cuidado')",
}


ESTILOS = {"manga": "Mangá e quadrinhos", "desenho": "Desenhos", "video": "Vídeos", "print": "Prints e sites", "foto": "Fotos sem nome"}
DA_PESSOA = "EXISTS (SELECT 1 FROM rostos r WHERE r.midia_id = m.id AND r.w > 0 AND r.pessoa_id = ?)"
COM_PESSOA = """EXISTS (SELECT 1 FROM rostos r JOIN pessoas pe ON pe.id = r.pessoa_id
                        WHERE r.midia_id = m.id AND r.w > 0 AND pe.nome IS NOT NULL AND pe.oculta = 0)"""
# Uma foto de mangá com um "rosto" achado por engano continua sendo mangá: pessoa só vale para foto e vídeo de verdade.
REAL = "COALESCE(p.estilo, 'foto') = 'foto'"


def filtro_do_grupo(grupo: str | None) -> tuple[str, tuple]:
    if not grupo:
        return "1", ()
    if grupo.startswith("pessoa:") and grupo[7:].isdigit() and len(grupo) < 26:
        return f"{REAL} AND {DA_PESSOA}", (int(grupo[7:]),)
    if grupo == "video":
        return f"m.tipo = 'video' AND {REAL} AND NOT {COM_PESSOA}", ()
    if grupo == "foto":
        return f"m.tipo <> 'video' AND {REAL} AND NOT {COM_PESSOA}", ()
    if grupo in ESTILOS:
        return "p.estilo = ?", (grupo,)
    raise HTTPException(400, "Grupo desconhecido.")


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

    s.refazer_privacidade = refazer

    def base_() -> str:
        """Com a Pasta trancada aberta, entram também as que estão lá."""
        visivel = "m.na_lixeira_em IS NULL" if s.destrancada() else organizacao.SEM_LIXEIRA
        return f"FROM privacidade p JOIN midias m ON m.id = p.midia_id WHERE {organizacao.BASE} AND {visivel}"

    def resumo() -> dict:
        from galeria import quadros, trancada
        e = estado()
        config = carregar_config(e.pastas)
        with e.trava:
            sit = privacidade.situacao(e.con, config)
            tem_senha, lidos = trancada.tem_senha(e.con), quadros.contar(e.con)
        base = base_()
        guardadas = consultar(f"SELECT COUNT(*) AS n FROM midias m WHERE {organizacao.FILTROS['trancada']}")[0]["n"]
        contagem = {k: consultar(f"SELECT COUNT(*) AS n {base} AND {v}")[0]["n"] for k, v in VISTAS.items()}
        nao_lidos = consultar(f"""SELECT m.tipo, COUNT(*) AS n FROM midias m WHERE {organizacao.BASE} AND {organizacao.SEM_LIXEIRA}
                                  AND NOT EXISTS (SELECT 1 FROM privacidade p WHERE p.midia_id = m.id) GROUP BY m.tipo""")
        return {"situacao": sit, "ligada": privacidade.ligada(config), "sozinha": privacidade.sozinha(config), "tem_senha": tem_senha,
                "aberta": s.destrancada(), "guardadas": guardadas, "videos": lidos, **contagem, "nao_lidos": {r["tipo"]: r["n"] for r in nao_lidos}}

    @app.get("/api/privacidade")
    def ver_privacidade():
        return resumo()

    @app.patch("/api/privacidade")
    def mudar_privacidade(pedido: PedidoPrivacidade):
        config = carregar_config(estado().pastas)
        if pedido.ligada is not None:
            config["privacidade"] = pedido.ligada
        if pedido.sozinha is not None:
            config["privacidade_sozinha"] = pedido.sozinha
        if pedido.devolver:
            config["privacidade_sozinha"] = False
            s.escrever(privacidade.devolver_tudo)
        salvar_config(estado().pastas, config)
        refazer()
        return resumo()

    @app.get("/api/privacidade/fotos")
    def fotos_da_privacidade(vista: str = "conferir", inicio: int = 0, n: int = 60, grupo: str | None = None):
        if vista not in VISTAS:
            raise HTTPException(400, "Lista desconhecida.")
        n = max(1, min(n, 500))
        filtro, params = filtro_do_grupo(grupo)
        linhas = consultar(f"""SELECT m.id, m.tipo, p.nota {base_()} AND {VISTAS[vista]} AND {filtro}
                               ORDER BY p.nota DESC, m.id LIMIT ? OFFSET ?""", (*params, n, max(0, inicio)))
        return {"fotos": [{"id": r["id"], "video": r["tipo"] == "video", "nota": round(r["nota"] * 100)} for r in linhas]}

    @app.get("/api/privacidade/grupos")
    def grupos_da_privacidade(vista: str = "conferir"):
        """Primeiro as pessoas que você nomeou, depois os estilos."""
        if vista not in VISTAS:
            raise HTTPException(400, "Lista desconhecida.")
        pessoas = consultar(f"""SELECT r.pessoa_id AS id, pe.nome, COUNT(DISTINCT m.id) AS n, MAX(r.id) AS rosto
                                {base_().replace(" WHERE ", " JOIN rostos r ON r.midia_id = m.id AND r.w > 0 JOIN pessoas pe ON pe.id = r.pessoa_id WHERE ", 1)}
                                AND {VISTAS[vista]} AND {REAL} AND pe.nome IS NOT NULL AND pe.oculta = 0 GROUP BY r.pessoa_id ORDER BY n DESC""")
        saida = [{"id": f"pessoa:{p['id']}", "nome": p["nome"], "n": p["n"], "rosto": p["rosto"]} for p in pessoas]
        for g, nome in ESTILOS.items():
            filtro, params = filtro_do_grupo(g)
            n = consultar(f"SELECT COUNT(*) AS n {base_()} AND {VISTAS[vista]} AND {filtro}", params)[0]["n"]
            if n:
                saida.append({"id": g, "nome": nome, "n": n, "rosto": None})
        return saida

    @app.get("/api/privacidade/ids")
    def ids_confirmadas():
        """Todas as que você confirmou (para mandar de uma vez para a Pasta trancada)."""
        return [r["id"] for r in consultar(f"""SELECT m.id FROM privacidade p JOIN midias m ON m.id = p.midia_id
                                               WHERE {organizacao.BASE} AND {organizacao.SEM_LIXEIRA} AND {VISTAS['intimas']}""")]

    @app.post("/api/privacidade/responder")
    def responder(pedido: PedidoIntimas):
        ids = pedido.ids[:5000]
        if pedido.vista:
            if pedido.vista not in VISTAS:
                raise HTTPException(400, "Lista desconhecida.")
            filtro, params = filtro_do_grupo(pedido.grupo)
            ids = [r["id"] for r in consultar(f"SELECT m.id {base_()} AND {VISTAS[pedido.vista]} AND {filtro} LIMIT 20000", params)]
        n = s.escrever(privacidade.responder, ids, pedido.sim)
        refazer()
        return {"feitas": n, "ids": ids}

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
