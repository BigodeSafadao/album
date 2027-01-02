"""v0.22.0 — Trazer de um backup, devolver a Pasta trancada e código de recuperação novo."""

from __future__ import annotations

import logging
import threading
import time
from types import SimpleNamespace

from fastapi import HTTPException
from pydantic import BaseModel

from galeria import backup, caminhos, cofre, organizacao, restaurar, trancada
from galeria.banco import conectar

log = logging.getLogger(__name__)


class PedidoTrazer(BaseModel):
    serial: str
    pasta: str
    segredo: str = ""                 # a senha da Pasta trancada ou o código de recuperação


class PedidoDevolver(BaseModel):
    serial: str


class PedidoCodigo(BaseModel):
    senha: str


def registrar(app, s: SimpleNamespace) -> None:
    estado, consultar = s.estado, s.consultar
    tentativas = {"erros": 0, "ate": 0.0}

    @app.get("/api/restaurar")
    def backups_encontrados():
        return restaurar.procurar(estado().detector())

    @app.post("/api/restaurar")
    def trazer(pedido: PedidoTrazer):
        """Troca a organização deste PC pela do backup. As fotos dos discos não mudam."""
        alvo = s.disco_conectado(pedido.serial)
        if not pedido.pasta or pedido.pasta != backup.limpar_nome(pedido.pasta) or pedido.pasta in (".", ".."):
            raise HTTPException(400, "Pasta inválida.")
        if time.time() < tentativas["ate"]:
            raise HTTPException(429, f"Muitas tentativas erradas. Espere {int(tentativas['ate'] - time.time()) + 1} segundos.")
        e = estado()
        with s.trava_inicio:
            if s.backup_estado["progresso"].rodando:
                raise HTTPException(409, "Espere o backup em andamento terminar.")
            pausado = e.motor.pausado.is_set()
            e.motor.pausar()
            try:
                fim = time.time() + 25
                while e.motor.tarefa_atual is not None or e.motor.ajudantes:          # o motor solta a tarefa ao ver a pausa
                    if time.time() > fim:
                        raise HTTPException(409, "O app está no meio de uma leitura. Tente de novo daqui a um minuto.")
                    time.sleep(0.2)
                with e.trava, e.motor.trava:
                    r = restaurar.trazer(e.con, e.pastas, caminhos.juntar(alvo.raiz, pedido.pasta), pedido.segredo)
                tentativas["erros"] = 0
            except cofre.NaoAbre as erro:
                tentativas["erros"] += 1
                if tentativas["erros"] >= 5:
                    tentativas.update(erros=0, ate=time.time() + 30)
                raise HTTPException(401, str(erro))
            except restaurar.NaoDeu as erro:
                raise HTTPException(400, str(erro))
            finally:
                if not pausado:
                    e.motor.retomar()
        e.porteiro.fechar()
        e.motor.depois_de_trazer()
        return r

    @app.get("/api/restaurar/trancadas")
    def trancadas_perdidas():
        """Quantas da Pasta trancada perderam o original e podem ser devolvidas pelas cópias."""
        e = estado()
        with e.trava:
            return {"faltam": len(restaurar.faltando(e.con, s.raizes()))}

    @app.post("/api/restaurar/trancadas")
    def devolver(pedido: PedidoDevolver):
        if not s.destrancada():
            raise HTTPException(403, "Pasta trancada: digite a senha.")
        alvo, e, mapa = s.disco_conectado(pedido.serial), estado(), s.raizes()
        with s.trava_inicio:
            if s.backup_estado["progresso"].rodando:
                raise HTTPException(409, "Já tem um backup em andamento.")
            prog, parar = backup.Progresso(rodando=True, fase="devolvendo", inicio=time.time()), threading.Event()
            s.backup_estado.update(progresso=prog, parar=parar)

        def rodar():
            con = conectar(e.pastas.arquivo_banco)
            try:
                r = restaurar.devolver_trancadas(con, mapa, alvo.raiz, prog, parar)
                prog.fase = "pronto"
                prog.mensagem = (f"{r['devolvidas']} item(ns) devolvido(s) em “{restaurar.PASTA_DEVOLVIDAS}”, no disco {alvo.letra}:. "
                                 "Adicione essa pasta em Meus HDs, se o disco inteiro ainda não estiver no álbum.")
            except backup.Cancelado:
                prog.fase, prog.mensagem = "cancelado", "Interrompido. Dá para continuar depois."
            except Exception as erro:  # noqa: BLE001
                log.exception("Devolver a Pasta trancada falhou")
                prog.fase, prog.mensagem = "erro", str(erro)
            finally:
                prog.rodando, prog.fim = False, time.time()
                con.close()
        threading.Thread(target=rodar, name="devolver-trancadas", daemon=True).start()
        return prog.como_dict()

    @app.post("/api/trancada/codigo")
    def codigo_novo(pedido: PedidoCodigo):
        if not s.destrancada():
            raise HTTPException(403, "Pasta trancada: digite a senha.")
        return {"codigo": s.escrever(lambda con: s.erro_de_senha(lambda: trancada.novo_codigo_de_recuperacao(con, pedido.senha)))}

    @app.get("/api/backup/trancadas")
    def protecao_da_trancada():
        """Quantas da Pasta trancada têm cópia em outro disco (aberta ou com senha)."""
        e = estado()
        with e.trava:
            c = cofre.ler(e.con)
            tem = trancada.tem_senha(e.con)
        r = consultar(f"""SELECT COUNT(*) AS total, SUM(EXISTS (SELECT 1 FROM cofre_copias k WHERE k.midia_id = m.id)
                              OR (SELECT COUNT(DISTINCT a.unidade_id) FROM arquivos a WHERE a.midia_id = m.id AND a.status = 'ok') > 1) AS com
                          FROM midias m WHERE {organizacao.FILTROS['trancada']}""")[0]
        return {"total": r["total"], "com_backup": r["com"] or 0, "tem_senha": tem, "pronto": bool(c and "por_senha" in c),
                "codigo_serve": bool(c and "por_codigo" in c)}
