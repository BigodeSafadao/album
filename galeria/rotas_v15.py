"""v0.15.0 — Endereços da tela para: aprimorar fotos com IA e receber fotos do celular pela internet."""

from __future__ import annotations

import os
from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.responses import FileResponse
from PIL import Image
from pydantic import BaseModel

from galeria import aprimorar
from galeria.banco import conectar
from galeria.config import carregar_config, salvar_config
from galeria.desempenho import DESEMPENHO, MODOS, Teste
from galeria.geracao import caminho_disponivel
from galeria.miniaturas import caminho_miniatura
from galeria.recepcao.caixa import Recusado
from galeria.recepcao.conectores import Falhou
from galeria.recepcao.servico import Recepcao


class PedidoAprimorar(BaseModel):
    segundo_plano: bool | None = None
    gb: float | None = None


class PedidoDesempenho(BaseModel):
    modo: str | None = None
    continuar: bool | None = None      # trabalhar mesmo com jogo aberto


class PedidoRecepcao(BaseModel):
    ligada: bool | None = None
    porta: int | None = None
    alcance: str | None = None         # pc | rede


class PedidoAparelho(BaseModel):
    nome: str


class PedidoConector(BaseModel):
    tipo: str
    dados: dict = {}
    ligado: bool = False


def registrar(app, s: SimpleNamespace) -> None:
    estado, consultar = s.estado, s.consultar
    guardados: dict = {"pedidos": None}

    def pedidos() -> aprimorar.Pedidos:
        if guardados["pedidos"] is None:
            e = estado()
            aprimorar.MOTOR.guardar_em = e.pastas.raiz / "aprimorar.json"
            guardados["pedidos"] = aprimorar.Pedidos(
                lambda: conectar(e.pastas.arquivo_banco), e.pastas.raiz,
                lambda con, i: caminho_disponivel(con, i, s.raizes()), lambda: carregar_config(e.pastas),
                e.motor.exiftool_caminho, e.motor.focar)
        return guardados["pedidos"]

    def fechar() -> None:
        if DESEMPENHO.teste is not None:
            DESEMPENHO.teste.parar.set()
        if guardados["pedidos"] is not None:
            guardados["pedidos"].encerrar()
    s.fechar_aprimorar = fechar

    def da_midia(m: dict) -> dict | None:
        r = consultar("SELECT largura, altura, versao FROM aprimoradas WHERE midia_id = ? AND erro IS NULL", (m["id"],))
        if not r or not aprimorar.caminho(estado().pastas.raiz, m["hash"]).exists():
            return None
        return r[0]
    s.aprimorada_de = da_midia

    def foto(midia_id: int) -> dict:
        m = s.buscar_midia(midia_id)
        if m["tipo"] != "foto":
            raise HTTPException(400, "Só dá para aprimorar fotos.")
        return m

    @app.post("/api/midias/{midia_id}/aprimorar")
    def aprimorar_foto(midia_id: int):
        m = foto(midia_id)
        pronta = da_midia(m)
        if pronta and pronta["versao"] >= aprimorar.VERSAO:
            return {"fase": "pronta", "fracao": 1.0, **pronta}
        if DESEMPENHO.testando():
            raise HTTPException(409, "O teste de desempenho está rodando. Espere ele terminar.")
        s.original_ou_erro(midia_id)
        return {**pedidos().pedir(midia_id), "aviso": aviso_de(m)}

    def aviso_de(m: dict) -> str | None:
        """Borrada ou pequena demais: avisa que a IA faz pouco por ela."""
        try:
            previa = caminho_miniatura(estado().pastas.miniaturas, m["hash"], "p")
            with Image.open(previa) as img:
                return aprimorar.aviso(img, m["largura"], m["altura"])
        except Exception:  # noqa: BLE001 (sem prévia: sem aviso)
            return None

    # ======================================================================== desempenho

    def desempenho() -> dict:
        config = carregar_config(estado().pastas)
        return {**DESEMPENHO.publico(), "espera": estado().motor.por_que_espera(), "placa_ligada": config.get("ia_placa", True) is not False,
                "tela_cheia": config.get("pausar_em_tela_cheia", True) is not False}

    @app.get("/api/desempenho")
    def ver_desempenho():
        return desempenho()

    @app.patch("/api/desempenho")
    def mudar_desempenho(pedido: PedidoDesempenho):
        if pedido.modo is not None:
            if pedido.modo not in MODOS:
                raise HTTPException(400, "Modo desconhecido.")
            config = carregar_config(estado().pastas)
            config["desempenho"] = pedido.modo
            salvar_config(estado().pastas, config)
            DESEMPENHO.mudar_modo(pedido.modo)
        if pedido.continuar is not None:
            estado().motor.mudar_com_jogo(pedido.continuar)
        return desempenho()

    @app.post("/api/desempenho/teste")
    def comecar_teste():
        if guardados["pedidos"] is not None and guardados["pedidos"].atual is not None:
            raise HTTPException(409, "Espere a foto que está sendo aprimorada terminar.")
        if not DESEMPENHO.testando():
            m = estado().motor
            DESEMPENHO.teste = Teste(DESEMPENHO, m.parar_para_teste, m.acordar.set)
            DESEMPENHO.decidir()
        return desempenho()

    @app.delete("/api/desempenho/teste")
    def cancelar_teste():
        if DESEMPENHO.teste is not None:
            DESEMPENHO.teste.parar.set()
        return desempenho()

    @app.get("/api/midias/{midia_id}/aprimorar")
    def andamento(midia_id: int):
        foto(midia_id)
        return pedidos().estado(midia_id)

    @app.delete("/api/midias/{midia_id}/aprimorar")
    def desistir(midia_id: int, apagar: bool = False):
        foto(midia_id)
        pedidos().cancelar(midia_id)
        if apagar:
            s.escrever(aprimorar.apagar, estado().pastas.raiz, midia_id)
        return {"ok": True}

    @app.get("/api/midias/{midia_id}/aprimorada")
    def ver_aprimorada(midia_id: int):
        m = foto(midia_id)
        arq = aprimorar.caminho(estado().pastas.raiz, m["hash"])
        if not arq.exists():
            raise HTTPException(404, "Esta foto ainda não foi aprimorada.")
        return FileResponse(arq, media_type="image/jpeg", headers={"Cache-Control": "no-store" if m["trancada"] else "private, max-age=86400"})

    @app.post("/api/midias/{midia_id}/aprimorada/salvar")
    def salvar_aprimorada(midia_id: int):
        """Vira uma foto nova no álbum (a original continua igual)."""
        m = foto(midia_id)
        if m["trancada"]:
            raise HTTPException(409, "Foto da pasta trancada: a cópia ficaria fora dela. Tire da pasta trancada antes.")
        arq = aprimorar.caminho(estado().pastas.raiz, m["hash"])
        if not arq.exists():
            raise HTTPException(404, "Esta foto ainda não foi aprimorada.")
        with Image.open(arq) as img:
            img.load()
            exif = None
            try:
                with Image.open(s.original_ou_erro(midia_id)) as o:
                    exif = o.getexif()
                    exif.get_ifd(0x8769)
                    exif.get_ifd(0x8825)
            except Exception:  # noqa: BLE001 (RAW, HD desconectado: vai só a data)
                exif = None
            base = os.path.splitext(m["nome_original"] or f"foto {midia_id}")[0]
            return s.guardar(img, "Aprimoradas", f"{base} (aprimorada).jpg", exif, m["data_local"])

    def resumo() -> dict:
        e = estado()
        config = carregar_config(e.pastas)
        with e.trava:
            c = aprimorar.contar(e.con)
        return {**c, "segundo_plano": bool(config.get("aprimorar_auto")),
                "gb": float(config.get("aprimorar_gb") or aprimorar.LIMITE_GB),
                "medidas": {k: round(v, 3) if v < 1e6 else None for k, v in aprimorar.MOTOR.medidas.items()}, "nucleos": aprimorar.MOTOR.fios, "bloco": aprimorar.MOTOR.bloco,
                "onde": {True: "placa de vídeo", False: "processador", None: None}[aprimorar.MOTOR.placa]}

    @app.get("/api/aprimorar")
    def ver():
        return resumo()

    @app.patch("/api/aprimorar")
    def mudar(pedido: PedidoAprimorar):
        config = carregar_config(estado().pastas)
        if pedido.segundo_plano is not None:
            config["aprimorar_auto"] = pedido.segundo_plano
        if pedido.gb is not None:
            if not 1 <= pedido.gb <= 2000:
                raise HTTPException(400, "Escolha de 1 a 2000 GB.")
            config["aprimorar_gb"] = pedido.gb
        salvar_config(estado().pastas, config)
        return resumo()

    @app.delete("/api/aprimorar")
    def apagar_todas():
        return {"apagadas": s.escrever(aprimorar.apagar, estado().pastas.raiz), **resumo()}

    # ======================================================================== recepção (celular pela internet) — vem desligada

    def recepcao() -> Recepcao:
        if guardados.get("recepcao") is None:
            e = estado()
            guardados["recepcao"] = Recepcao(e.pastas.raiz, lambda: conectar(e.pastas.arquivo_banco),
                                             lambda: s.destino_importacao()["pasta"], s.hash_conhecido, s.registrar_importados)
        return guardados["recepcao"]
    s.recepcao = recepcao

    def tentar(f, *a):
        try:
            return f(*a)
        except Falhou as erro:
            raise HTTPException(409, str(erro))
        except Recusado as erro:
            raise HTTPException(erro.codigo, str(erro))
        except OSError as erro:
            raise HTTPException(409, str(erro))

    @app.get("/api/recepcao")
    def ver_recepcao():
        return recepcao().publico()

    @app.patch("/api/recepcao")
    def mudar_recepcao(pedido: PedidoRecepcao):
        tentar(recepcao().mudar, pedido.ligada, pedido.porta, pedido.alcance)
        return recepcao().publico()

    @app.post("/api/recepcao/aparelhos")
    def novo_aparelho(pedido: PedidoAparelho):
        """A chave aparece só nesta resposta."""
        return tentar(recepcao().caixa.criar_aparelho, pedido.nome)

    @app.delete("/api/recepcao/aparelhos/{aparelho_id}")
    def tirar_aparelho(aparelho_id: int):
        recepcao().caixa.remover_aparelho(aparelho_id)
        return recepcao().publico()

    @app.post("/api/recepcao/conectores")
    def novo_conector(pedido: PedidoConector):
        tentar(recepcao().guardar_conector, pedido.tipo, pedido.dados, pedido.ligado)
        return recepcao().publico()

    @app.put("/api/recepcao/conectores/{conector_id}")
    def mudar_conector(conector_id: int, pedido: PedidoConector):
        tentar(recepcao().guardar_conector, pedido.tipo, pedido.dados, pedido.ligado, conector_id)
        return recepcao().publico()

    @app.post("/api/recepcao/conectores/{conector_id}/testar")
    def testar_conector(conector_id: int):
        return {"texto": tentar(recepcao().testar, conector_id)}

    @app.delete("/api/recepcao/conectores/{conector_id}")
    def tirar_conector(conector_id: int):
        recepcao().remover_conector(conector_id)
        return recepcao().publico()

    @app.post("/api/recepcao/recolher")
    def recolher_agora():
        return {**recepcao().recolher(), **recepcao().publico()}
