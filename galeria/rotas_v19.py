"""v0.19.0 — Endereços da tela para: legenda da foto, linha do tempo das pessoas e placa de vídeo nas IAs."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi import HTTPException
from pydantic import BaseModel

from galeria import ia, legenda, linha_pessoa, placa
from galeria.config import carregar_config


class PedidoNascimento(BaseModel):
    nascimento: str | None = None


def registrar(app, s: SimpleNamespace) -> None:
    estado, consultar = s.estado, s.consultar

    # ======================================================================== legenda

    @app.get("/api/midias/{midia_id}/frase")
    def frase_da_foto(midia_id: int):
        s.buscar_midia(midia_id)
        e = estado()
        config = carregar_config(e.pastas)
        if not config.get("ia_ligada"):
            return {"texto": None, "buscas": [], "motivo": "sem_ia"}
        with e.trava:
            return legenda.da_midia(e.con, midia_id, config.get("nome_usuario") or "")

    @app.delete("/api/midias/{midia_id}/frase")
    def frase_errada(midia_id: int):
        """Você disse que está errada: não aparece mais nesta foto."""
        r = frase_da_foto(midia_id)
        if r["texto"]:
            s.escrever(lambda con: con.execute("INSERT OR REPLACE INTO legendas_negadas (midia_id, texto) VALUES (?, ?)", (midia_id, r["texto"])))
        return {"feito": True}

    @app.post("/api/midias/{midia_id}/frase")
    def frase_de_volta(midia_id: int):
        s.buscar_midia(midia_id)
        s.escrever(lambda con: con.execute("DELETE FROM legendas_negadas WHERE midia_id = ?", (midia_id,)))
        return frase_da_foto(midia_id)

    # ======================================================================== linha do tempo da pessoa

    def pessoa_ou_erro(pessoa_id: int) -> None:
        if not 0 < pessoa_id < 2 ** 63 or not consultar("SELECT 1 FROM pessoas WHERE id = ?", (pessoa_id,)):
            raise HTTPException(404, "Pessoa não encontrada.")

    @app.get("/api/pessoas/{pessoa_id}/linha")
    def linha(pessoa_id: int):
        pessoa_ou_erro(pessoa_id)
        e = estado()
        with e.trava:
            return linha_pessoa.montar(e.con, pessoa_id)

    @app.patch("/api/pessoas/{pessoa_id}/nascimento")
    def mudar_nascimento(pessoa_id: int, pedido: PedidoNascimento):
        pessoa_ou_erro(pessoa_id)
        try:
            valor = linha_pessoa.conferir_nascimento(pedido.nascimento)
        except ValueError:
            raise HTTPException(400, "Confira a data de nascimento.")
        s.escrever(lambda con: con.execute("UPDATE pessoas SET nascimento = ? WHERE id = ?", (valor, pessoa_id)))
        return linha(pessoa_id)

    # ======================================================================== placa de vídeo

    def situacao_da_placa() -> dict:
        e = estado()
        config = carregar_config(e.pastas)
        ias = []
        for nome, arquivo, _ in ia.modelos_da_placa(config):
            m = placa.PLACA.medida(arquivo)
            ias.append({"nome": nome, "medida": bool(m), "vale": bool(m and m["vale"]), "motivo": m["motivo"] if m else "",
                        "vezes": round(m["processador"] / m["placa"], 1) if m and m["placa"] and m["processador"] else None})
        medindo = bool(consultar("SELECT 1 FROM tarefas WHERE tipo = 'medir_placa' AND status IN ('pendente', 'rodando') LIMIT 1"))
        return {"existe": placa.PLACA.existe(), "placas": placa.nomes_das_placas(), "ligada": config.get("ia_placa", True) is not False,
                "livre": placa.PLACA.livre(), "medindo": medindo, "ias": ias}

    @app.get("/api/ia/placa")
    def ver_placa():
        return situacao_da_placa()

    @app.post("/api/ia/placa/medir")
    def medir_placa():
        if not placa.PLACA.existe():
            raise HTTPException(409, "Este PC não tem uma placa de vídeo que rode IA.")
        placa.PLACA.esquecer()
        estado().motor.enfileirar("medir_placa", {}, prioridade=3)
        return situacao_da_placa()
