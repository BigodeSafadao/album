"""API do app (Regra 10): a tela só conversa com o motor por aqui."""

from __future__ import annotations

import contextvars
from datetime import date as date_, datetime, timedelta
import html
import itertools
import json
import logging
import mimetypes
import random
import re
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable

from types import SimpleNamespace

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel

from galeria import NOME_APP, __version__, atualizacao, caminhos
from galeria import itens as itens_mod
from galeria.banco import abrir_banco, conectar, fazer_backup, lembrar, versao_atual
from galeria.config import Pastas, carregar_config, obter_pastas, salvar_config
from galeria.geracao import caminho_disponivel
from galeria.miniaturas import caminho_miniatura, caminho_previa_video, caminho_video, gerar_miniaturas
from galeria.videos import comando_assistir, faixas, gerar_previa, legenda_webvtt, pode_copiar
from galeria import backup as backup_mod, celular as celular_mod, datas_pasta, detalhes as detalhes_mod, ia, quase_iguais as iguais_mod, rostos as rostos_mod, texto as texto_mod, ferramentas, filme as filme_mod, momentos, organizacao, pastas as pastas_app, series, trancada
from galeria import videos as videos_mod
from galeria import rotas_v14, rotas_v15, rotas_v18, rotas_v19, rotas_v21, rotas_v22, rotas_v23
from galeria import varredura
from galeria.varredura import VIDEO_LONGO_IGNORADO, padrao_da_pasta, pasta_do_padrao
from galeria.motor import Motor
from galeria.sistema import mandar_para_lixeira
from galeria.tipos import pasta_ignorada
from galeria.unidades import UnidadeDetectada, cadastrar_unidade, detectar_unidades, sincronizar_unidades

log = logging.getLogger(__name__)

PASTA_WEB = Path(__file__).parent / "web"
VERSAO_API = 20
COOKIE_TRANCADA = "album_trancada"
# Este pedido veio de quem abriu a pasta trancada com a senha? (vale só durante o pedido)
DESBLOQUEADO: contextvars.ContextVar[bool] = contextvars.ContextVar("desbloqueado", default=False)

# No Windows o registro às vezes diz que .js é "text/plain", e o navegador recusa o script.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")

# Mídias que aparecem na linha do tempo: com arquivo conhecido, fora da lixeira e do arquivo,
# sem o vídeo das Live Photos e sem o RAW empilhado atrás do JPG.
VISIVEL = organizacao.FILTROS["fotos"]
# Bits do campo "marcas" de cada item da linha do tempo.
MARCA_LIVE, MARCA_PILHA, MARCA_FAVORITO, MARCA_SEM_MINIATURA = 1, 2, 4, 8
LIMITE_BAIXAR = 5000


class _SaidaZip:
    """Destino do ZIP que vai direto para a resposta, sem arquivo temporário no disco."""

    def __init__(self):
        self.partes: list[bytes] = []

    def write(self, dados) -> int:
        self.partes.append(bytes(dados))
        return len(dados)

    def flush(self) -> None:
        pass

    def pegar(self) -> bytes:
        dados = b"".join(self.partes)
        self.partes.clear()
        return dados


def _sem_prefixo_longo(caminho: str) -> str:
    return caminho[4:] if caminho.startswith("\\\\?\\") else caminho


# Só o próprio PC conversa com o app. Barra o truque "DNS rebinding" (um site que se faz
# passar por 127.0.0.1 para mexer no app pelo navegador).
HOSTS_PERMITIDOS = ["127.0.0.1", "localhost", "testserver"]


class Estado:
    def __init__(self, pastas: Pastas, detector, iniciar_motor: bool, pasta_backup_extra: Path | None = None):
        self.pastas = pastas
        self.detector = detector
        self.con: sqlite3.Connection = abrir_banco(pastas)
        self.trava = threading.RLock()             # a mesma tarefa pode pedir de novo (listar_itens)
        self.porteiro = trancada.Porteiro()
        self.motor = Motor(pastas, detector=detector, vigiar_pastas=iniciar_motor,
                           pasta_backup_extra=pasta_backup_extra)
        if iniciar_motor:
            self.motor.iniciar()
        else:
            self.motor.atualizar_unidades()


class PedidoPastaPrograma(BaseModel):
    unidade_id: int
    caminho: str


class PedidoBackup(BaseModel):
    serial: str
    pasta: str = backup_mod.PASTA_PADRAO


class PedidoRenomearMusica(BaseModel):
    novo: str


class PedidoEscolhaMusica(BaseModel):
    chave: str
    musica: str | None = None          # None = aleatória; "" = sem música


class PedidoFilme(BaseModel):
    fonte: str | None = None           # "momento:12", "album:3", "periodo:1", "retrospectiva:2025"...
    ids: list[int] | None = None       # ou os itens escolhidos (seleção, Neste dia)
    chave: str | None = None           # onde está a música escolhida (padrão: a fonte)
    titulo: str = ""
    subtitulo: str = ""
    qualidade: str = "whatsapp"
    segundos: float = 3.0              # quanto cada foto fica na tela
    musica: str | None = None          # sobrepõe a escolhida: nome, "" (sem) ou None (a escolhida/aleatória)
    ordem_manual: bool = False         # ids já escolhidos e na ordem que o usuário arrumou


class PedidoLixeiraDias(BaseModel):
    dias: int


class PedidoDestinoBackup(BaseModel):
    automatico: bool


class PedidoVerificar(BaseModel):
    backup_id: int


class PedidoPessoa(BaseModel):
    nome: str | None = None
    oculta: bool | None = None
    capa_rosto_id: int | None = None
    juntar_se_existir: bool = False    # já existe alguém com esse nome: junta as duas


class PedidoItem(BaseModel):
    nome: str
    ids: list[int] = []                # exemplos ("é")


class PedidoResposta(BaseModel):
    ids: list[int]
    sim: bool | None = None            # True = é, False = não é, None = desfazer a resposta
    talvez: bool = False               # "?": guardar para olhar com calma (não ensina nada)


class PedidoPar(BaseModel):
    a: int
    b: int
    resposta: str                      # "nao", "talvez" ou "desfazer" ("sim" é juntar)


class PedidoSeparar(BaseModel):
    rostos: list[int]
    nome: str | None = None


class PedidoFotosPessoa(BaseModel):
    ids: list[int]                     # fotos
    sim: bool = True
    nome: str | None = None            # com nome e sem pessoa: cria (ou usa a que já tem esse nome)
    tirar_de: int | None = None        # "não é a Ana, é a Bia"


class PedidoJuntar(BaseModel):
    outra: int                         # a outra pessoa vem para esta (e some)


class PedidoRosto(BaseModel):
    pessoa_id: int | None = None       # None = "não é essa pessoa" (o rosto fica sem ninguém)
    nova: bool = False                 # cria uma pessoa nova só com este rosto


class PedidoIA(BaseModel):
    ligada: bool | None = None
    rostos: bool | None = None
    texto: bool | None = None          # Etapa 7.3: ler o texto dentro das fotos
    reforco: bool | None = None        # v0.13.0: o modelo grande da busca
    sozinha: bool | None = None        # v0.13.0: juntar sozinha as pessoas repetidas de que tem certeza
    pasta_modelos: str | None = None   # "" = padrão (D:\AppFotos\modelos)
    placa: bool | None = None          # usar a placa de vídeo


class PedidoSegundoPlano(BaseModel):
    ligado: bool | None = None         # fechar a janela deixa o app rodando (ícone perto do relógio)
    com_windows: bool | None = None    # abrir sozinho (só o ícone) quando o Windows liga


class PedidoIguais(BaseModel):
    ids: list[int] = []                # as fotos do grupo
    melhor: int | None = None          # a que fica
    todas: bool = False                # em todos os grupos, ficar só com a melhor
    confirmar: bool = False


class PedidoCelular(BaseModel):
    caminho: str                       # o aparelho (como /api/celular/aparelhos devolve)
    destino: str | None = None         # pasta no PC (padrão: "Fotos do celular" no HD das fotos)


class PedidoConfirmar(BaseModel):
    confirmar: bool = False


class PedidoCadastro(BaseModel):
    apelido: str | None = None


class PedidoBaixar(BaseModel):
    ids: list[int]


class PedidoAcao(BaseModel):
    ids: list[int]
    acao: str


class PedidoMidia(BaseModel):
    descricao: str | None = None


class PedidoAlbum(BaseModel):
    nome: str | None = None
    descricao: str | None = None
    capa_midia_id: int | None = None
    ids: list[int] = []


class PedidoIds(BaseModel):
    ids: list[int] = []
    confirmar: bool = False
    trancada: bool = False


class PedidoBiblioteca(BaseModel):
    caminho: str
    nome: str | None = None
    padroes_exclusao: list[str] = []


class PedidoOpcoesBiblioteca(BaseModel):
    nome: str | None = None
    pastas_excluidas: list[str] | None = None     # caminhos dentro da biblioteca ("Animes/Jogo")
    ignorar_videos_min: float | None = None       # 0 ou None = lê todos


class PedidoData(BaseModel):
    ids: list[int]
    modo: str                                     # definir | deslocar | confirmar
    data: str | None = None                       # "2023-05-14T15:30"
    segundos: int = 0
    mesmo_horario: bool = False
    so_dia: bool = False


class PedidoSugestaoData(BaseModel):
    pasta: str                                    # "uid:caminho/da/pasta"


class PedidoDesfazerData(BaseModel):
    anteriores: list[dict]


class PedidoSenha(BaseModel):
    senha: str | None = None
    nova: str | None = None
    codigo: str | None = None


class PedidoCopias(BaseModel):
    arquivo_ids: list[int] = []
    confirmar: bool = False


class PedidoLimparCache(BaseModel):
    refazer_miniaturas: bool = False     # apaga e refaz as miniaturas das fotos dos HDs ligados
    apagar_videos: bool = False          # também as cópias convertidas dos vídeos


class PedidoLimpeza(BaseModel):
    incluir_suas: bool = False
    confirmar: bool = False


class PedidoMomento(BaseModel):
    titulo: str | None = None
    oculto: bool | None = None
    capa_midia_id: int | None = None


class PedidoDataEspecial(BaseModel):
    nome: str
    tipo: str = "aniversario"
    dia: int
    mes: int
    ano: int | None = None


class PedidoPeriodo(BaseModel):
    nome: str
    inicio: str
    fim: str | None = None


class PedidoAutomatico(BaseModel):
    ligado: bool


class PedidoMarcador(BaseModel):
    ids: list[int] = []
    nome: str | None = None


def criar_app(pastas: Pastas | None = None, detector: Callable[[], list[UnidadeDetectada]] | None = None,
              iniciar_motor: bool = True, pasta_backup_extra: Path | None = None) -> FastAPI:
    pastas = pastas or obter_pastas()
    detector = detector or detectar_unidades
    ferramentas_v14 = SimpleNamespace()          # preenchido lá embaixo; as rotas antigas também usam

    @asynccontextmanager
    async def ciclo(app: FastAPI):
        app.state.estado = Estado(pastas, detector, iniciar_motor, pasta_backup_extra)
        app.state.estado.motor.janela_aberta = lambda: app.state.vida["conexoes"] > 0 or not app.state.vida["vista"]
        log.info("%s %s iniciado. Dados em %s", NOME_APP, __version__, pastas.raiz)
        parar_auto = threading.Event()
        if iniciar_motor:
            def tentar_backup():
                try:
                    app.state.backup_automatico()
                except Exception:  # noqa: BLE001
                    log.exception("Backup automático falhou")

            # HD de backup ligado: espera alguns segundos (a letra do disco se acomodar) e começa.
            app.state.estado.motor.ao_chegar.append(lambda _seriais: threading.Timer(15, tentar_backup).start())

            def de_tempos_em_tempos():
                if parar_auto.wait(120):                 # deixa o app abrir com calma
                    return
                while True:
                    tentar_backup()
                    if parar_auto.wait(6 * 3600):
                        return
            threading.Thread(target=de_tempos_em_tempos, name="backup-automatico", daemon=True).start()

            def completar_ia():
                espera = 20
                while not parar_auto.wait(espera):
                    espera = 900
                    try:
                        app.state.baixar_reforco_sozinho()
                    except Exception:  # noqa: BLE001
                        log.exception("Não consegui começar o download do modelo grande")
            threading.Thread(target=completar_ia, name="completar-ia", daemon=True).start()
        # v0.9.0: atualização pela internet (o aviso aparece sozinho quando sai versão nova no GitHub).
        e_ = app.state.estado

        def backup_antes():
            with e_.trava:
                fazer_backup(e_.con, e_.pastas, "antes-da-atualizacao")
        app.state.atualizador = atualizacao.Atualizador(
            pastas, carregar_config(pastas), backup_banco=backup_antes,
            ocupado=lambda: ("Espere terminar a importação do celular e tente de novo."
                             if celular_estado["progresso"].rodando else None))
        if iniciar_motor:
            app.state.atualizador.iniciar_vigia()
            try:
                ferramentas_v14.recepcao().iniciar()       # só faz algo se você tiver ligado
            except Exception:  # noqa: BLE001
                log.exception("A recepção do celular não ligou")
        try:
            yield
        finally:
            parar_auto.set()
            app.state.atualizador.parar()
            ferramentas_v14.fechar_videos()
            ferramentas_v14.fechar_aprimorar()
            ferramentas_v14.recepcao().encerrar()
            app.state.estado.motor.encerrar()
            app.state.estado.con.close()

    app = FastAPI(title=NOME_APP, version=__version__, lifespan=ciclo)

    @app.exception_handler(OverflowError)
    async def numero_grande_demais(_req: Request, _erro: OverflowError):
        # Um id enorme (maior que o banco aceita) é só um pedido inválido, não um erro do app.
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": "Número grande demais."}, status_code=400)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS_PERMITIDOS)

    def estado() -> Estado:
        return app.state.estado

    def consultar(sql: str, params=()) -> list[dict]:
        e = estado()
        with e.trava:
            return [dict(r) for r in e.con.execute(sql, params).fetchall()]

    def raizes() -> dict[int, str]:
        """{unidade_id: raiz} das unidades conectadas (usa o que o motor já detectou)."""
        e = estado()
        conectadas = {serial: u.raiz for serial, u in e.motor.unidades.items()}
        return {r["id"]: conectadas[r["serial"]] for r in consultar("SELECT id, serial FROM unidades")
                if r["serial"] in conectadas}

    def buscar_midia(midia_id: int) -> dict:
        linhas = consultar("SELECT * FROM midias WHERE id = ?", (midia_id,))
        # Foto da pasta trancada sem a senha: para o app, ela não existe (nem miniatura, nem original).
        if not linhas or (linhas[0]["trancada"] and not DESBLOQUEADO.get()):
            raise HTTPException(404, "Mídia não encontrada.")
        return linhas[0]

    def visiveis_sem_senha(ids: list[int]) -> list[int]:
        """As trancadas desta lista."""
        token = DESBLOQUEADO.set(False)
        try:
            livres = set(visiveis(ids))
        finally:
            DESBLOQUEADO.reset(token)
        return [i for i in ids if i not in livres]

    def visiveis(ids: list[int]) -> list[int]:
        """Tira da lista as fotos trancadas, a não ser que a pasta trancada esteja aberta."""
        ids = list(dict.fromkeys(int(i) for i in ids))
        if DESBLOQUEADO.get() or not ids:
            return ids
        trancadas: set[int] = set()
        for i in range(0, len(ids), 500):
            lote = ids[i:i + 500]
            trancadas.update(r["id"] for r in consultar(
                f"SELECT id FROM midias WHERE trancada = 1 AND id IN ({','.join('?' * len(lote))})", lote))
        return [i for i in ids if i not in trancadas]

    def original_ou_erro(midia_id: int) -> str:
        e = estado()
        mapa = raizes()
        with e.trava:
            caminho = caminho_disponivel(e.con, midia_id, mapa)
        if caminho:
            return caminho
        onde = consultar(
            """SELECT COALESCE(u.apelido, u.rotulo, 'HD') AS hd, a.status FROM arquivos a
               JOIN unidades u ON u.id = a.unidade_id WHERE a.midia_id = ? ORDER BY a.status = 'ok' DESC LIMIT 1""",
            (midia_id,),
        )
        if onde and onde[0]["status"] == "ok":
            raise HTTPException(409, f"O original está no HD '{onde[0]['hd']}', que está desconectado.")
        raise HTTPException(404, "O arquivo original não foi encontrado.")

    CACHE_ETERNO = {"Cache-Control": "public, max-age=31536000, immutable"}

    # ------------------------------------------------------------------ geral

    @app.get("/api/saude")
    def saude():
        e = estado()
        with e.trava:
            versao_banco = versao_atual(e.con)
        return {
            "app": NOME_APP,
            "versao": __version__,
            "versao_api": VERSAO_API,
            "versao_banco": versao_banco,
            "pasta_dados": str(e.pastas.raiz),
            "pasta_miniaturas": str(e.pastas.miniaturas),
            "exiftool": e.motor.exiftool_versao,
            "ffmpeg": e.motor.ffmpeg_versao,
        }

    @app.post("/api/banco/backup")
    def backup_manual():
        e = estado()
        with e.trava:
            destino = fazer_backup(e.con, e.pastas, "manual")
        return {"arquivo": str(destino)}

    # ------------------------------------------------------------------ unidades

    def resumo_por_unidade() -> dict[int, dict]:
        """Por HD: pastas no álbum, fotos, quantas só existem nele e cópias de backup guardadas nele."""
        r: dict[int, dict] = {}
        pega = lambda u: r.setdefault(u, {"bibliotecas": 0, "disco_inteiro": False, "fotos": 0, "so_aqui": 0,
                                          "copias_backup": 0, "e_destino_backup": False})
        for b in consultar("SELECT unidade_id, COUNT(*) AS n, MAX(caminho_relativo = '') AS inteiro "
                           "FROM bibliotecas GROUP BY unidade_id"):
            pega(b["unidade_id"]).update(bibliotecas=b["n"], disco_inteiro=bool(b["inteiro"]))
        visivel = ferramentas.VISIVEL
        for x in consultar(f"""SELECT a.unidade_id, COUNT(DISTINCT m.id) AS n FROM midias m
                               JOIN arquivos a ON a.midia_id = m.id AND a.backup_id IS NULL
                               WHERE {visivel} GROUP BY a.unidade_id"""):
            pega(x["unidade_id"])["fotos"] = x["n"]
        for x in consultar(f"""SELECT u, COUNT(*) AS n FROM (SELECT m.id, MIN(a.unidade_id) AS u FROM midias m
                               JOIN arquivos a ON a.midia_id = m.id AND a.backup_id IS NULL WHERE {visivel}
                               GROUP BY m.id HAVING COUNT(DISTINCT a.unidade_id) = 1) GROUP BY u"""):
            pega(x["u"])["so_aqui"] = x["n"]
        for x in consultar("SELECT unidade_id, COUNT(*) AS n FROM arquivos WHERE backup_id IS NOT NULL "
                           "AND status = 'ok' GROUP BY unidade_id"):
            pega(x["unidade_id"])["copias_backup"] = x["n"]
        for x in consultar("SELECT DISTINCT unidade_id FROM backups"):
            pega(x["unidade_id"])["e_destino_backup"] = True
        return r

    @app.get("/api/unidades")
    def listar_unidades():
        e = estado()
        with e.trava:
            lista = sincronizar_unidades(e.con, e.detector())
        ids = {x["serial"]: x["id"] for x in consultar("SELECT id, serial FROM unidades")}
        resumo_hd = resumo_por_unidade()
        for u in lista:
            u["id"] = ids.get(u["serial"])
            u.update(resumo_hd.get(u["id"], {"bibliotecas": 0, "disco_inteiro": False, "fotos": 0, "so_aqui": 0,
                                             "copias_backup": 0, "e_destino_backup": False}))
            u["sistema"] = (u.get("letra") or "").upper() == os.environ.get("SystemDrive", "C:")[:1].upper()
        return lista

    @app.post("/api/unidades/{serial}/disco-inteiro")
    def adicionar_disco_inteiro(serial: str):
        """Põe o HD inteiro no álbum. Pastas dele que já estavam no álbum viram parte do disco inteiro
        (sem ler tudo de novo: favoritos, álbuns e o que já foi lido continuam)."""
        e = estado()
        alvo = next((u for u in e.detector() if u.serial == serial), None)
        if alvo is None:
            raise HTTPException(404, "Este HD não está conectado agora.")
        with e.trava:
            e.con.execute("BEGIN IMMEDIATE")
            try:
                unidade_id = cadastrar_unidade(e.con, alvo, None)
                internas = [dict(b) for b in e.con.execute(
                    "SELECT * FROM bibliotecas WHERE unidade_id = ?", (unidade_id,))]
                if any(b["caminho_relativo"] == "" for b in internas):
                    raise HTTPException(409, "O disco inteiro já está no álbum.")
                padroes: list[str] = []
                for b in internas:
                    for p in json.loads(b["padroes_exclusao"] or "[]"):
                        pasta = pasta_do_padrao(p)
                        novo = padrao_da_pasta(f"{b['caminho_relativo']}/{pasta}") if pasta is not None else p
                        if novo not in padroes:
                            padroes.append(novo)
                limites = {b["ignorar_videos_min"] for b in internas}
                limite = limites.pop() if len(limites) == 1 else None
                u = e.con.execute("SELECT apelido, rotulo FROM unidades WHERE id = ?", (unidade_id,)).fetchone()
                nome = f"{u['apelido'] or alvo.rotulo or 'Disco'} ({alvo.letra}:)"
                bib_id = e.con.execute(
                    "INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome, padroes_exclusao, ignorar_videos_min) "
                    "VALUES (?, '', ?, ?, ?)", (unidade_id, nome, json.dumps(padroes, ensure_ascii=False), limite)
                ).lastrowid
                for b in internas:
                    e.con.execute("UPDATE arquivos SET biblioteca_id = ? WHERE biblioteca_id = ?", (bib_id, b["id"]))
                    e.con.execute("DELETE FROM varreduras WHERE biblioteca_id = ?", (b["id"],))
                    e.con.execute("DELETE FROM bibliotecas WHERE id = ?", (b["id"],))
                e.con.execute("COMMIT")
            except BaseException:
                e.con.execute("ROLLBACK")
                raise
        e.motor.atualizar_unidades()
        e.motor._reconfigurar_vigia()
        e.motor.enfileirar("varrer_biblioteca", {"biblioteca_id": bib_id}, prioridade=2)
        return {"id": bib_id, "nome": nome, "juntou": [b["nome"] for b in internas]}

    @app.post("/api/unidades/{serial}/tirar-do-album")
    def tirar_disco_do_album(serial: str, pedido: PedidoConfirmar):
        """Tira TODAS as pastas deste HD do álbum. Nada é apagado do HD e as outras pastas não mudam.
        Fotos que também estão em outro HD continuam. Sem 'confirmar': só conta o que aconteceria."""
        e = estado()
        linhas = consultar("SELECT id, COALESCE(apelido, rotulo, 'HD') AS nome FROM unidades WHERE serial = ?", (serial,))
        if not linhas:
            raise HTTPException(404, "Este HD não está no app.")
        uid = linhas[0]["id"]
        bibs = consultar("SELECT id, nome FROM bibliotecas WHERE unidade_id = ? ORDER BY nome", (uid,))
        info = resumo_por_unidade().get(uid, {})
        plano = {"hd": linhas[0]["nome"], "pastas": [b["nome"] for b in bibs], "fotos": info.get("fotos", 0),
                 "somem": info.get("so_aqui", 0), "continuam": info.get("fotos", 0) - info.get("so_aqui", 0),
                 "copias_backup": info.get("copias_backup", 0)}
        if not pedido.confirmar:
            return plano
        with e.trava:
            e.con.execute("BEGIN IMMEDIATE")
            try:
                for b in bibs:
                    e.con.execute("DELETE FROM arquivos WHERE biblioteca_id = ?", (b["id"],))
                    e.con.execute("DELETE FROM varreduras WHERE biblioteca_id = ?", (b["id"],))
                    e.con.execute("DELETE FROM bibliotecas WHERE id = ?", (b["id"],))
                e.con.execute("COMMIT")
            except BaseException:
                e.con.execute("ROLLBACK")
                raise
        e.motor._reconfigurar_vigia()
        e.motor.enfileirar("series", {})
        e.motor.enfileirar("momentos", {})
        return {**plano, "removidas": len(bibs)}

    @app.post("/api/unidades/{serial}/cadastrar")
    def cadastrar(serial: str, pedido: PedidoCadastro):
        e = estado()
        alvo = next((u for u in e.detector() if u.serial == serial), None)
        if alvo is None:
            raise HTTPException(404, "Unidade não está conectada agora.")
        with e.trava:
            unidade_id = cadastrar_unidade(e.con, alvo, pedido.apelido)
        return {"id": unidade_id, "serial": serial}

    # ------------------------------------------------------------------ explorar pastas

    @app.get("/api/explorar")
    def explorar(caminho: str = ""):
        e = estado()
        if not caminho:
            return {
                "caminho": "", "pai": None,
                "pastas": [{"nome": f"{u.rotulo or 'Unidade'} ({u.letra}:)", "caminho": u.raiz}
                           for u in e.detector()],
            }
        try:
            entradas = sorted(
                (x for x in os.scandir(caminho) if x.is_dir(follow_symlinks=False) and not pasta_ignorada(x.name)
                 and not x.name.startswith(".")),
                key=lambda x: x.name.casefold(),
            )
        except (OSError, ValueError) as erro:
            raise HTTPException(400, f"Não consegui abrir a pasta: {erro}")
        pai = os.path.dirname(caminho.rstrip("\\/"))
        return {
            "caminho": caminho,
            "pai": pai if pai and pai != caminho else "",
            "pastas": [{"nome": x.name, "caminho": x.path} for x in entradas[:2000]],
        }

    # ------------------------------------------------------------------ bibliotecas

    # ------------------------------------------------------------------ pastas de jogo/programa (v0.8.1)

    @app.get("/api/pastas-programa")
    def pastas_de_programa():
        """Pastas que o app reconheceu como jogo ou programa (as imagens delas não entram no álbum)."""
        e = estado()
        with e.trava:
            linhas = e.con.execute(
                """SELECT p.unidade_id, p.caminho_relativo, p.tipo, p.liberada, p.achada_em,
                          u.apelido, u.rotulo, u.ultima_letra, u.conectada
                   FROM pastas_programa p JOIN unidades u ON u.id = p.unidade_id
                   ORDER BY p.liberada, p.caminho_relativo COLLATE NOCASE""").fetchall()
            saida = []
            for r in linhas:
                prefixo = r["caminho_relativo"] + "/"
                n = e.con.execute(
                    """SELECT COUNT(*) FROM arquivos WHERE unidade_id = ? AND substr(caminho_relativo, 1, ?) = ?
                       AND status = 'ignorado' AND erro LIKE ? || '%'""",
                    (r["unidade_id"], len(prefixo), prefixo, varredura.PASTA_DE_PROGRAMA)).fetchone()[0]
                saida.append({**dict(r), "imagens": n,
                              "hd": r["apelido"] or r["rotulo"] or "HD", "letra": r["ultima_letra"]})
        return {"pastas": saida, "total_imagens": sum(p["imagens"] for p in saida if not p["liberada"])}

    @app.post("/api/pastas-programa/liberar")
    def liberar_pasta_programa(pedido: PedidoPastaPrograma):
        """"Isso é foto, mostrar de novo": a pasta (e as de dentro) volta para o álbum, e o app lembra."""
        e = estado()
        prefixo = pedido.caminho + "/"
        if not 0 < pedido.unidade_id < 2 ** 62:
            raise HTTPException(404, "Pasta não encontrada.")
        with e.trava:
            e.con.execute("BEGIN IMMEDIATE")
            try:
                cur = e.con.execute("UPDATE pastas_programa SET liberada = 1 WHERE unidade_id = ? AND caminho_relativo = ?",
                                    (pedido.unidade_id, pedido.caminho))
                if not cur.rowcount:
                    raise HTTPException(404, "Pasta não encontrada.")
                # as de dentro também (ex.: a pasta game/ dentro do jogo)
                e.con.execute("""UPDATE pastas_programa SET liberada = 1 WHERE unidade_id = ?
                                 AND substr(caminho_relativo, 1, ?) = ?""", (pedido.unidade_id, len(prefixo), prefixo))
                voltam = e.con.execute(
                    """UPDATE arquivos SET status = 'pendente', erro = NULL WHERE unidade_id = ?
                       AND substr(caminho_relativo, 1, ?) = ? AND status = 'ignorado' AND erro LIKE ? || '%'""",
                    (pedido.unidade_id, len(prefixo), prefixo, varredura.PASTA_DE_PROGRAMA)).rowcount
                e.con.execute("COMMIT")
            except BaseException:
                e.con.execute("ROLLBACK")      # nunca deixar o banco preso numa gravação pela metade
                raise
        e.motor.enfileirar("processar_pendentes", {})
        bibs = e.con.execute("SELECT id FROM bibliotecas WHERE unidade_id = ? AND ativa = 1",
                             (pedido.unidade_id,)).fetchall()
        for b in bibs:          # o que nunca chegou a entrar (a varredura pulou) entra agora
            e.motor.enfileirar("varrer_biblioteca", {"biblioteca_id": b["id"]}, prioridade=1)
        return {"voltam": voltam}

    @app.post("/api/pastas-programa/ignorar")
    def ignorar_pasta_programa(pedido: PedidoPastaPrograma):
        """Desfaz o "isso é foto": a pasta volta a ser ignorada na próxima varredura (que já começa)."""
        e = estado()
        if not 0 < pedido.unidade_id < 2 ** 62:
            raise HTTPException(404, "Pasta não encontrada.")
        with e.trava:
            cur = e.con.execute("UPDATE pastas_programa SET liberada = 0 WHERE unidade_id = ? AND caminho_relativo = ?",
                                (pedido.unidade_id, pedido.caminho))
            if not cur.rowcount:
                raise HTTPException(404, "Pasta não encontrada.")
            bibs = e.con.execute("SELECT id FROM bibliotecas WHERE unidade_id = ? AND ativa = 1",
                                 (pedido.unidade_id,)).fetchall()
        for b in bibs:
            e.motor.enfileirar("varrer_biblioteca", {"biblioteca_id": b["id"]}, prioridade=2)
        return {"ok": True}

    @app.get("/api/bibliotecas")
    def listar_bibliotecas():
        e = estado()
        conectadas = {u.serial for u in e.detector()}
        bibs = consultar(
            """SELECT b.*, u.serial, u.apelido AS unidade_apelido, u.rotulo AS unidade_rotulo,
                      u.ultima_letra
               FROM bibliotecas b JOIN unidades u ON u.id = b.unidade_id ORDER BY b.nome"""
        )
        for b in bibs:
            b["conectada"] = b["serial"] in conectadas
            b["padroes_exclusao"] = json.loads(b["padroes_exclusao"] or "[]")
            b["pastas_excluidas"] = [x for x in map(pasta_do_padrao, b["padroes_exclusao"]) if x]
            contagem = consultar(
                "SELECT status, COUNT(*) AS n FROM arquivos WHERE biblioteca_id = ? GROUP BY status", (b["id"],)
            )
            b["arquivos"] = {c["status"]: c["n"] for c in contagem}
            ultima = consultar(
                "SELECT * FROM varreduras WHERE biblioteca_id = ? ORDER BY id DESC LIMIT 1", (b["id"],)
            )
            b["ultima"] = ultima[0] if ultima else None
        return bibs

    @app.post("/api/bibliotecas")
    def adicionar_biblioteca(pedido: PedidoBiblioteca):
        e = estado()
        caminho = pedido.caminho.strip().strip('"')
        if not os.path.isdir(caminho):
            raise HTTPException(400, "Essa pasta não existe.")
        candidatas = [(u, caminhos.relativo(u.raiz, caminho)) for u in e.detector()]
        candidatas = [(u, r) for u, r in candidatas if r is not None]
        if not candidatas:
            raise HTTPException(400, "A pasta não está em nenhuma unidade reconhecida.")
        unidade, rel = max(candidatas, key=lambda x: len(x[0].raiz))
        with e.trava:
            unidade_id = cadastrar_unidade(e.con, unidade, None)
            existentes = e.con.execute(
                "SELECT id, caminho_relativo, nome FROM bibliotecas WHERE unidade_id = ?", (unidade_id,)
            ).fetchall()
            for b in existentes:
                outra = b["caminho_relativo"]
                if outra == rel:
                    raise HTTPException(409, f"Essa pasta já é a biblioteca '{b['nome']}'.")
                if not outra or rel.startswith(outra + "/"):
                    raise HTTPException(409, f"Essa pasta já está dentro da biblioteca '{b['nome']}'.")
                if not rel or outra.startswith(rel + "/"):
                    raise HTTPException(
                        409, f"A biblioteca '{b['nome']}' fica dentro desta pasta. Remova-a antes."
                    )
            nome = (pedido.nome or rel.rsplit("/", 1)[-1] or f"{unidade.rotulo or 'Unidade'} ({unidade.letra}:)").strip()
            cur = e.con.execute(
                "INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome, padroes_exclusao) VALUES (?, ?, ?, ?)",
                (unidade_id, rel, nome, json.dumps(pedido.padroes_exclusao, ensure_ascii=False)),
            )
            bib_id = cur.lastrowid
        e.motor.atualizar_unidades()
        e.motor._reconfigurar_vigia()
        e.motor.enfileirar("varrer_biblioteca", {"biblioteca_id": bib_id}, prioridade=2)
        return {"id": bib_id, "nome": nome}

    @app.delete("/api/bibliotecas/{bib_id}")
    def remover_biblioteca(bib_id: int):
        """Tira a pasta do app. NADA é apagado do disco, e as mídias (com álbuns,
        favoritos etc.) ficam guardadas: se a pasta voltar, tudo reaparece."""
        e = estado()
        with e.trava:
            e.con.execute("BEGIN IMMEDIATE")
            try:
                e.con.execute("DELETE FROM arquivos WHERE biblioteca_id = ?", (bib_id,))
                e.con.execute("DELETE FROM varreduras WHERE biblioteca_id = ?", (bib_id,))
                cur = e.con.execute("DELETE FROM bibliotecas WHERE id = ?", (bib_id,))
                e.con.execute("COMMIT")
            except BaseException:
                e.con.execute("ROLLBACK")
                raise
        if cur.rowcount == 0:
            raise HTTPException(404, "Biblioteca não encontrada.")
        e.motor._reconfigurar_vigia()
        return {"removida": bib_id}

    @app.patch("/api/bibliotecas/{bib_id}")
    def opcoes_biblioteca(bib_id: int, pedido: PedidoOpcoesBiblioteca):
        """Nome, subpastas que o app não deve ler e "ignorar vídeos longos". Nada no HD muda:
        o que sai do app por causa disso volta se você desfizer a opção."""
        e = estado()
        linhas = consultar("SELECT * FROM bibliotecas WHERE id = ?", (bib_id,))
        if not linhas:
            raise HTTPException(404, "Biblioteca não encontrada.")
        bib = linhas[0]
        base = (bib["caminho_relativo"] or "").strip("/")
        varrer_de_novo = processar = False
        with e.trava:
            e.con.execute("BEGIN IMMEDIATE")
            try:
                if "nome" in pedido.model_fields_set and (pedido.nome or "").strip():
                    e.con.execute("UPDATE bibliotecas SET nome = ? WHERE id = ?", (pedido.nome.strip()[:200], bib_id))
                if pedido.pastas_excluidas is not None:
                    padroes = json.loads(bib["padroes_exclusao"] or "[]")
                    outros = [p for p in padroes if pasta_do_padrao(p) is None]
                    antes = {pasta_do_padrao(p) for p in padroes} - {None}
                    depois = {x.replace("\\", "/").strip("/") for x in pedido.pastas_excluidas if x.strip("/\\ ")}
                    for pasta in depois - antes:
                        rel = f"{base}/{pasta}" if base else pasta
                        filtro, params = organizacao.filtro_de_pasta("arquivos", bib_id, rel)
                        # Some do app (os registros dos arquivos), nada no disco. Fotos, álbuns e favoritos
                        # continuam guardados no banco e voltam se você desfizer a exclusão.
                        e.con.execute(f"DELETE FROM arquivos WHERE {filtro}", params)
                    varrer_de_novo = bool(antes - depois)
                    e.con.execute("UPDATE bibliotecas SET padroes_exclusao = ? WHERE id = ?",
                                  (json.dumps(outros + [padrao_da_pasta(p) for p in sorted(depois)],
                                              ensure_ascii=False), bib_id))
                if "ignorar_videos_min" in pedido.model_fields_set:
                    minutos = pedido.ignorar_videos_min if pedido.ignorar_videos_min and pedido.ignorar_videos_min > 0 else None
                    e.con.execute("UPDATE bibliotecas SET ignorar_videos_min = ? WHERE id = ?", (minutos, bib_id))
                    # Volta a ler os que tinham sido ignorados (se o limite mudou, valem as novas regras)...
                    processar = e.con.execute(
                        "UPDATE arquivos SET status = 'pendente', erro = NULL WHERE biblioteca_id = ? "
                        "AND status = 'ignorado' AND erro LIKE ?", (bib_id, VIDEO_LONGO_IGNORADO + "%")).rowcount > 0
                    if minutos:
                        # ...e tira do app os vídeos já lidos que passam do limite.
                        n = e.con.execute(
                            """UPDATE arquivos SET status = 'ignorado', midia_id = NULL, erro = ?
                               WHERE biblioteca_id = ? AND status = 'ok' AND midia_id IN
                               (SELECT id FROM midias WHERE tipo = 'video' AND duracao_ms > ?)""",
                            (f"{VIDEO_LONGO_IGNORADO} (mais de {minutos:g} min)", bib_id, minutos * 60_000)).rowcount
                        log.info("Biblioteca %s: %d vídeo(s) longo(s) ignorado(s)", bib_id, n)
                e.con.execute("COMMIT")
            except BaseException:
                e.con.execute("ROLLBACK")
                raise
        if varrer_de_novo:
            e.motor.enfileirar("varrer_biblioteca", {"biblioteca_id": bib_id}, prioridade=2)
        if processar:
            e.motor.enfileirar("processar_pendentes", {})
        e.motor.enfileirar("series", {})
        return next(b for b in listar_bibliotecas() if b["id"] == bib_id)

    @app.get("/api/pastas")
    def ver_pastas(biblioteca: int | None = None, caminho: str = ""):
        """Pastas das bibliotecas, com quantas fotos cada uma tem. Sem 'biblioteca': as bibliotecas."""
        e = estado()
        with e.trava:
            try:
                return pastas_app.listar(e.con, biblioteca, caminho)
            except KeyError as erro:
                raise HTTPException(404, str(erro))

    # A janela do app mantém esta conexão aberta enquanto está aberta. Sem janela preta, é assim que o motor sabe
    # que a janela foi fechada (ver __main__.vigiar_janela). Um comentário a cada 10 s mantém a conexão viva.
    app.state.vida = {"conexoes": 0, "vista": False,
                      "ocupado": lambda: bool(celular_estado["progresso"].rodando)}

    @app.get("/api/vida")
    async def vida(pedido: Request):
        import asyncio

        async def manter():
            app.state.vida["conexoes"] += 1
            app.state.vida["vista"] = True
            try:
                yield "retry: 3000\n\n"
                if pedido.query_params.get("teste"):      # só nos testes: responde e encerra
                    yield f": conexoes {app.state.vida['conexoes']}\n\n"
                    return
                while not await pedido.is_disconnected():
                    yield ": vivo\n\n"
                    for _ in range(10):                      # 10 s, mas solta logo se o motor está fechando
                        if getattr(app.state, "saindo", False):
                            return
                        await asyncio.sleep(1)
            finally:
                app.state.vida["conexoes"] -= 1
        return StreamingResponse(manter(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    # ------------------------------------------------------------------ atualização do app (v0.9.0)

    def atualizador() -> atualizacao.Atualizador:
        return app.state.atualizador

    @app.get("/api/atualizacao")
    def atualizacao_estado():
        return atualizador().publico()

    @app.post("/api/atualizacao/procurar")
    def atualizacao_procurar():
        return atualizador().procurar()

    @app.post("/api/atualizacao/instalar")
    def atualizacao_instalar(pedido: Request):
        at = atualizador()
        at.encerrar = getattr(app.state, "encerrar", None)
        at.porta = pedido.url.port
        try:
            return at.instalar()
        except atualizacao.FalhaAtualizacao as erro:
            raise HTTPException(409, str(erro))

    @app.post("/api/atualizacao/resultado-visto")
    def atualizacao_resultado_visto():
        atualizador().resultado_visto()
        return {"ok": True}

    @app.post("/api/atualizacao/automatica")
    def atualizacao_automatica(p: PedidoAutomatico):
        e = estado()
        config = carregar_config(e.pastas)
        config["atualizacao_automatica"] = bool(p.ligado)
        salvar_config(e.pastas, config)
        atualizador().automatico = bool(p.ligado)
        return atualizador().publico()

    @app.post("/api/atualizar")
    def atualizar_tudo():
        """Botão "Atualizar" da barra de cima: HDs novos, varrer tudo de novo e tentar outra vez os erros."""
        return estado().motor.atualizar_tudo()

    @app.post("/api/bibliotecas/{bib_id}/varrer")
    def varrer_agora(bib_id: int):
        e = estado()
        e.motor.enfileirar("varrer_biblioteca", {"biblioteca_id": bib_id}, prioridade=2)
        return {"ok": True}

    # ------------------------------------------------------------------ motor

    @app.get("/api/motor/estado")
    def estado_motor():
        return estado().motor.estado()

    @app.post("/api/motor/pausar")
    def pausar():
        estado().motor.pausar()
        return {"pausado": True}

    @app.post("/api/motor/retomar")
    def retomar():
        estado().motor.retomar()
        return {"pausado": False}

    # ------------------------------------------------------------------ mídias (prévia até a Etapa 3)

    @app.get("/api/midias/resumo")
    def resumo():
        visiveis = "EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id AND a.backup_id IS NULL)"
        total = consultar(f"SELECT tipo, COUNT(*) AS n FROM midias m WHERE {visiveis} GROUP BY tipo")
        por_origem = consultar(f"SELECT origem, COUNT(*) AS n FROM midias m WHERE {visiveis} GROUP BY origem")
        por_data = consultar(f"SELECT origem_data, COUNT(*) AS n FROM midias m WHERE {visiveis} GROUP BY origem_data")
        arquivos = consultar("SELECT status, COUNT(*) AS n FROM arquivos GROUP BY status")
        copias = consultar(
            "SELECT COUNT(*) AS n FROM (SELECT midia_id FROM arquivos WHERE status = 'ok' "
            "GROUP BY midia_id HAVING COUNT(*) > 1)"
        )
        revisar = consultar(f"SELECT COUNT(*) AS n FROM midias m WHERE {visiveis} AND confianca_data < 40")
        miniaturas = consultar(f"SELECT miniatura_status AS s, COUNT(*) AS n FROM midias m WHERE {visiveis} GROUP BY 1")
        videos = consultar(f"SELECT video_status AS s, COUNT(*) AS n FROM midias m WHERE {visiveis} "
                           "AND tipo = 'video' GROUP BY 1")
        grupos = consultar(f"""SELECT (SELECT COUNT(*) FROM midias m WHERE {visiveis} AND live_de IS NOT NULL) AS live,
                                     (SELECT COUNT(DISTINCT pilha_id) FROM midias m WHERE {visiveis}
                                      AND pilha_id IS NOT NULL) AS pilhas""")
        return {
            "por_tipo": {r["tipo"]: r["n"] for r in total},
            "por_origem": {r["origem"]: r["n"] for r in por_origem},
            "por_origem_data": {r["origem_data"]: r["n"] for r in por_data},
            "arquivos": {r["status"]: r["n"] for r in arquivos},
            "midias_com_copias": copias[0]["n"],
            "datas_para_revisar": revisar[0]["n"],
            "miniaturas": {r["s"]: r["n"] for r in miniaturas},
            "videos": {r["s"]: r["n"] for r in videos},
            "live_photos": grupos[0]["live"],
            "pilhas": grupos[0]["pilhas"],
        }

    @app.get("/api/midias")
    def listar_midias(limite: int = 100, deslocamento: int = 0, ordem: str = "data", tudo: bool = False):
        """Mídias para a tela. Por padrão esconde o vídeo das Live Photos e os RAW empilhados."""
        limite = max(1, min(limite, 500))
        ordem_sql = {"data": "m.data_local IS NULL, m.data_local DESC, m.id DESC",
                     "recentes": "m.id DESC"}.get(ordem, "m.data_local DESC")
        filtro = "" if tudo else "AND m.live_de IS NULL AND m.pilha_principal = 1"
        linhas = consultar(
            f"""SELECT m.*, (SELECT a.caminho_relativo FROM arquivos a WHERE a.midia_id = m.id
                             ORDER BY a.status = 'ok' DESC LIMIT 1) AS caminho,
                       (SELECT COUNT(*) FROM arquivos a WHERE a.midia_id = m.id AND a.status = 'ok') AS copias,
                       (SELECT v.id FROM midias v WHERE v.live_de = m.id LIMIT 1) AS live_video_id,
                       (SELECT COUNT(*) FROM midias p WHERE p.pilha_id = m.id) AS pilha_qtd
                FROM midias m WHERE EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id AND a.backup_id IS NULL)
                AND m.trancada = 0 {filtro}
                ORDER BY {ordem_sql} LIMIT ? OFFSET ?""",
            (limite, deslocamento),
        )
        return linhas

    # ------------------------------------------------------------------ linha do tempo (Etapa 3)

    def fonte_ou_erro(fonte: str) -> tuple[str, tuple]:
        if rotas_v21.eh_trancada(fonte):
            return ferramentas_v14.filtro_trancada(fonte)          # confere a senha
        if fonte.startswith(("busca:", "parecidas:", "item:", "colecao:")):
            ids = resultados_ia(fonte)
            return (f"{organizacao.BASE} AND {organizacao.SEM_LIXEIRA} AND m.id IN (SELECT value FROM json_each(?))",
                    (json.dumps(ids),))
        try:
            return organizacao.filtro_da_fonte(fonte)
        except organizacao.FonteInvalida as erro:
            raise HTTPException(400, str(erro))

    def coluna_da_linha(fonte: str, ordem: str | None) -> tuple[str, str, str, tuple]:
        """Qual data agrupa a linha do tempo e em que ordem -> (coluna, sentido dos meses, ORDER BY, parâmetros).
        Normal: data da foto, mais nova primeiro. Lixeira em "sai primeiro": o dia em que entrou na lixeira,
        o mais antigo primeiro. Busca e parecidas em "relevancia": um grupo só, a mais parecida primeiro."""
        if not ordem:
            return "m.data_local", "DESC", "m.data_local DESC, m.id DESC", ()
        if ordem == "saida" and fonte in ("lixeira", "trancada:lixeira"):
            col = "replace(m.na_lixeira_em, ' ', 'T')"
            return col, "ASC", f"{col} ASC, m.id ASC", ()
        if ordem == "relevancia" and rotas_v21.eh_trancada(fonte) and (ids := ferramentas_v14.relevancia_trancada(fonte)) is not None:
            return "NULL", "ASC", "instr(?, ',' || m.id || ',')", ("," + ",".join(map(str, ids)) + ",",)
        if ordem == "relevancia" and fonte.startswith(("busca:", "parecidas:", "item:", "colecao:")):
            posicoes = "," + ",".join(map(str, resultados_ia(fonte))) + ","
            return "NULL", "ASC", "instr(?, ',' || m.id || ',')", (posicoes,)
        raise HTTPException(400, "Ordem inválida.")

    @app.get("/api/linha/meses")
    def linha_meses(fonte: str = "fotos", ordem: str | None = None):
        """Quantas mídias cada mês tem (o mais novo primeiro). '' = sem data. Base da barra de datas.
        fonte: fotos, favoritos, arquivo, lixeira ou album:ID (a mesma linha do tempo serve para todos)."""
        filtro_fonte, params_fonte = fonte_ou_erro(fonte)
        col, sentido, _, _ = coluna_da_linha(fonte, ordem)
        meses = consultar(f"""SELECT COALESCE(substr({col}, 1, 7), '') AS mes, COUNT(*) AS n
                               FROM midias m WHERE {filtro_fonte} GROUP BY 1 ORDER BY 1 {sentido}""", params_fonte)
        r = {"total": sum(x["n"] for x in meses), "meses": [[x["mes"], x["n"]] for x in meses]}
        if fonte in ("lixeira", "trancada:lixeira"):       # para o contador de dias de cada item (1 até o prazo)
            r["prazo_lixeira"] = int(carregar_config(estado().pastas).get("lixeira_dias") or 0)
        return r

    @app.get("/api/linha/itens")
    def linha_itens(meses: str, fonte: str = "fotos", ordem: str | None = None):
        """Itens de alguns meses, em formato compacto:
        [id, data_local, largura, altura, é_vídeo, duração_ms, cor_média, marcas]
        e, na Lixeira, mais um: quando foi para a lixeira (para contar os dias)."""
        filtro_fonte, params_fonte = fonte_ou_erro(fonte)
        lixeira = fonte in ("lixeira", "trancada:lixeira")
        col, _, ordenar, params_ordem = coluna_da_linha(fonte, ordem)
        resposta = {}
        for mes in [x for x in meses.split(",")][:24]:
            if mes == "":
                filtro, params = f"{col} IS NULL", ()
            elif len(mes) == 7 and mes[4] == "-" and mes.replace("-", "").isdigit():
                filtro, params = f"{col} >= ? AND {col} < ?", (mes, mes + "~")
            else:
                raise HTTPException(400, f"Mês inválido: {mes!r}")
            linhas = consultar(
                f"""SELECT m.id, {col} AS data_local, m.largura, m.altura, m.tipo, m.duracao_ms, m.cor_media,
                           m.favorito, m.pilha_id, m.miniatura_status, m.na_lixeira_em,
                           EXISTS (SELECT 1 FROM midias v WHERE v.live_de = m.id) AS live
                    FROM midias m WHERE {filtro} AND {filtro_fonte}
                    ORDER BY {ordenar}""",
                (*params, *params_fonte, *params_ordem),
            )
            resposta[mes] = [
                [r["id"], r["data_local"], r["largura"], r["altura"], 1 if r["tipo"] == "video" else 0,
                 r["duracao_ms"], r["cor_media"],
                 (MARCA_LIVE if r["live"] else 0) | (MARCA_PILHA if r["pilha_id"] else 0)
                 | (MARCA_FAVORITO if r["favorito"] else 0)
                 | (MARCA_SEM_MINIATURA if r["miniatura_status"] == "erro" else 0)]
                + ([r["na_lixeira_em"]] if lixeira else [])
                for r in linhas
            ]
        return resposta

    @app.get("/api/midias/{midia_id}/detalhes")
    def detalhes(midia_id: int):
        """Tudo para o painel de informações do visualizador."""
        m = buscar_midia(midia_id)
        mapa = raizes()
        arquivos = consultar(
            """SELECT a.unidade_id, a.caminho_relativo, a.status, a.tamanho,
                      COALESCE(b.nome, CASE WHEN a.backup_id IS NOT NULL THEN 'Backup' END) AS biblioteca,
                      COALESCE(u.apelido, u.rotulo, 'HD') AS unidade, u.ultima_letra
               FROM arquivos a JOIN unidades u ON u.id = a.unidade_id
               LEFT JOIN bibliotecas b ON b.id = a.biblioteca_id
               WHERE a.midia_id = ? ORDER BY a.status = 'ok' DESC, a.id""",
            (midia_id,),
        )
        for a in arquivos:
            raiz = mapa.get(a.pop("unidade_id"))
            a["conectada"] = raiz is not None
            a["caminho"] = (_sem_prefixo_longo(caminhos.juntar(raiz, a["caminho_relativo"])) if raiz
                            else a["caminho_relativo"])
        live = consultar("SELECT id FROM midias WHERE live_de = ? LIMIT 1", (midia_id,))
        pilha = consultar("SELECT id, formato, nome_original, pilha_principal FROM midias WHERE pilha_id = ? "
                          "ORDER BY pilha_principal DESC, id", (m["pilha_id"],)) if m["pilha_id"] else []
        m["arquivos"] = arquivos
        m["albuns"] = consultar("SELECT a.id, a.nome, a.serie, am.rotulo FROM albuns a "
                                "JOIN album_midias am ON am.album_id = a.id "
                                "WHERE am.midia_id = ? AND a.oculto = 0 ORDER BY a.nome", (midia_id,))
        m["marcadores"] = consultar("SELECT k.id, k.nome FROM marcadores k JOIN midia_marcadores mm "
                                    "ON mm.marcador_id = k.id WHERE mm.midia_id = ? ORDER BY k.nome", (midia_id,))
        m["live_video_id"] = live[0]["id"] if live else None
        m["lugar"] = ferramentas_v14.lugar_da_midia(midia_id)
        m["aprimorada"] = ferramentas_v14.aprimorada_de(m) if m["tipo"] == "foto" else None
        m["pilha"] = pilha
        m["original_disponivel"] = any(a["conectada"] and a["status"] == "ok" for a in arquivos)
        return m

    # ------------------------------------------------------------------ organização (Etapa 4)

    def escrever(funcao, *args):
        e = estado()
        with e.trava:
            e.con.execute("BEGIN IMMEDIATE")
            try:
                r = funcao(e.con, *args)
                e.con.execute("COMMIT")
                return r
            except BaseException:
                e.con.execute("ROLLBACK")
                raise

    @app.post("/api/midias/acao")
    def acao_em_midias(pedido: PedidoAcao):
        """favoritar, desfavoritar, arquivar, desarquivar, lixeira, restaurar — para várias de uma vez."""
        if pedido.acao not in organizacao.ACOES:
            raise HTTPException(400, f"Ação desconhecida: {pedido.acao}")
        ids = visiveis(pedido.ids)
        if pedido.acao in ("arquivar", "desarquivar"):
            # Arquivar não faz sentido na pasta trancada. A lixeira faz: ela tem a própria (rotas_v21), que também pede a senha.
            presas = set(visiveis_sem_senha(ids))
            ids = [i for i in ids if i not in presas]
        r = {"alteradas": escrever(organizacao.aplicar_acao, ids, pedido.acao)}
        if pedido.acao in ("lixeira", "restaurar", "arquivar", "desarquivar"):
            estado().motor.enfileirar("momentos", {})
        return r

    @app.patch("/api/midias/{midia_id}")
    def mudar_midia(midia_id: int, pedido: PedidoMidia):
        buscar_midia(midia_id)
        if "descricao" in pedido.model_fields_set:
            escrever(organizacao.mudar_descricao, midia_id, pedido.descricao)
        return buscar_midia(midia_id)

    @app.get("/api/albuns")
    def listar_albuns():
        e = estado()
        with e.trava:
            return organizacao.listar_albuns(e.con)

    def album_ou_404(album_id: int) -> dict:
        for a in listar_albuns():
            if a["id"] == album_id:
                return a
        raise HTTPException(404, "Álbum não encontrado.")

    @app.post("/api/albuns")
    def criar_album(pedido: PedidoAlbum):
        album_id = escrever(organizacao.criar_album, pedido.nome or "", pedido.ids)
        return album_ou_404(album_id)

    @app.get("/api/albuns/{album_id}")
    def ver_album(album_id: int):
        return album_ou_404(album_id)

    @app.get("/api/albuns/{album_id}/itens")
    def itens_do_album(album_id: int):
        """Itens na ordem do álbum (séries: episódio 1, 2, 3...), no formato da linha do tempo + o nome."""
        album_ou_404(album_id)
        e = estado()
        with e.trava:
            linhas = organizacao.itens_em_ordem(e.con, album_id)
        return [[r["id"], r["data_local"], r["largura"], r["altura"], 1 if r["tipo"] == "video" else 0,
                 r["duracao_ms"], r["cor_media"],
                 (MARCA_FAVORITO if r["favorito"] else 0) | (MARCA_SEM_MINIATURA if r["miniatura_status"] == "erro" else 0),
                 r["rotulo"] or r["nome_original"], r["nome_original"]] for r in linhas]

    @app.patch("/api/albuns/{album_id}")
    def mudar_album(album_id: int, pedido: PedidoAlbum):
        album_ou_404(album_id)
        campos = {k: v for k, v in pedido.model_dump().items() if k in pedido.model_fields_set and k != "ids"}
        if "nome" in campos:
            campos["nome"] = (campos["nome"] or "").strip()[:200] or "Álbum sem nome"
        if "descricao" in campos and campos["descricao"]:
            campos["descricao"] = campos["descricao"][:5000]
        if campos.get("capa_midia_id") is not None and not consultar(
                "SELECT 1 FROM midias WHERE id = ?", (campos["capa_midia_id"],)):
            raise HTTPException(400, "Essa foto não existe mais.")
        if campos:
            sets = ", ".join(f"{k} = ?" for k in campos)
            escrever(lambda con: con.execute(
                f"UPDATE albuns SET {sets}, atualizado_em = datetime('now', 'localtime') WHERE id = ?",
                [*campos.values(), album_id]))
        return album_ou_404(album_id)

    @app.delete("/api/albuns/{album_id}")
    def apagar_album(album_id: int):
        """Apaga só o álbum. As fotos continuam no app e no HD. Álbum automático de série
        fica escondido (para não ser criado de novo)."""
        album = album_ou_404(album_id)
        if album.get("serie"):
            escrever(lambda con: (con.execute("UPDATE albuns SET oculto = 1 WHERE id = ?", (album_id,)),
                                  con.execute("DELETE FROM album_midias WHERE album_id = ?", (album_id,))))
        else:
            escrever(lambda con: con.execute("DELETE FROM albuns WHERE id = ?", (album_id,)))
        return {"ok": True}

    @app.post("/api/albuns/series/atualizar")
    def atualizar_series():
        e = estado()
        with e.trava:
            return series.atualizar_albuns(e.con)

    # ------------------------------------------------------------------ datas (Etapa 4.2)

    @app.post("/api/midias/data")
    def corrigir_data(pedido: PedidoData):
        """Corrige a data de várias de uma vez (só no app; o arquivo no HD não muda)."""
        from galeria.config import carregar_config
        fuso = carregar_config(estado().pastas).get("fuso_padrao", "America/Sao_Paulo")
        try:
            r = escrever(organizacao.corrigir_datas, visiveis(pedido.ids), pedido.modo, pedido.data,
                         pedido.segundos, pedido.mesmo_horario, pedido.so_dia, fuso)
        except ValueError as erro:
            raise HTTPException(400, str(erro))
        estado().motor.enfileirar("momentos", {})
        return r

    @app.post("/api/midias/data/desfazer")
    def desfazer_data(pedido: PedidoDesfazerData):
        r = {"restauradas": escrever(organizacao.restaurar_datas, pedido.anteriores)}
        estado().motor.enfileirar("momentos", {})
        return r

    @app.get("/api/datas/sugestoes")
    def sugestoes_de_data():
        """Pastas cujo nome indica a data ("Natal 2019") com fotos de data pouco confiável."""
        e = estado()
        with e.trava:
            lista = datas_pasta.sugestoes(e.con, organizacao.FILTROS["revisar"])
        for s in lista:
            s.pop("ids", None)
        return lista

    def sugestao_ou_erro(pasta: str) -> dict:
        e = estado()
        with e.trava:
            s = next((x for x in datas_pasta.sugestoes(e.con, organizacao.FILTROS["revisar"], limite=10 ** 6)
                      if x["pasta"] == pasta), None)
        if s is None:
            raise HTTPException(404, "Sugestão não encontrada (talvez já aplicada).")
        return s

    @app.post("/api/datas/sugestoes/aplicar")
    def aplicar_sugestao_de_data(pedido: PedidoSugestaoData):
        s = sugestao_ou_erro(pedido.pasta)
        fuso = carregar_config(estado().pastas).get("fuso_padrao", "America/Sao_Paulo")
        r = escrever(datas_pasta.aplicar, visiveis(s["ids"]), s["sugestao"]["data"], s["sugestao"]["precisao"], fuso)
        estado().motor.enfileirar("momentos", {})
        return {**r, "texto": s["sugestao"]["texto"], "pasta": s["nome"]}

    @app.post("/api/datas/sugestoes/ignorar")
    def ignorar_sugestao_de_data(pedido: PedidoSugestaoData):
        if len(pedido.pasta) > 2000 or ":" not in pedido.pasta:
            raise HTTPException(400, "Pasta inválida.")
        escrever(lambda con: con.execute("INSERT OR IGNORE INTO datas_pasta_ignoradas (pasta) VALUES (?)",
                                         (pedido.pasta,)))
        return {"ignorada": pedido.pasta}

    # ------------------------------------------------------------------ momentos (Etapa 5)

    def hoje_local(texto: str | None) -> date_:
        if texto:
            try:
                return date_.fromisoformat(texto[:10])
            except ValueError:
                raise HTTPException(400, "Data inválida (use AAAA-MM-DD).")
        return date_.today()

    def recalcular_momentos() -> dict:
        e = estado()
        with e.trava:
            return momentos.atualizar(e.con)

    def periodos_com_capa(con) -> list[dict]:
        saida = []
        for p in con.execute("SELECT * FROM periodos ORDER BY inicio DESC"):
            filtro, params = organizacao.filtro_da_fonte(f"periodo:{p['id']}")
            r = con.execute(f"""SELECT COUNT(*) AS n, (SELECT m.id FROM midias m WHERE {filtro}
                                ORDER BY m.favorito DESC, m.data_local DESC LIMIT 1) AS capa
                                FROM midias m WHERE {filtro}""", (*params, *params)).fetchone()
            saida.append({**dict(p), "quantidade": r["n"], "capa_id": r["capa"]})
        return saida

    @app.get("/api/momentos")
    def tela_momentos(hoje: str | None = None):
        """Tudo da tela Momentos: Neste dia, próximas datas especiais, retrospectivas, períodos e momentos."""
        dia = hoje_local(hoje)
        e = estado()
        with e.trava:
            retros = []
            for a in momentos.anos_com_fotos(e.con):
                r = momentos.retrospectiva(e.con, a["ano"], tamanho=12)
                retros.append({"ano": a["ano"], "total": a["total"], "capa_id": r.get("capa_id")})
            return {
                "neste_dia": momentos.neste_dia(e.con, dia),
                "proximas": momentos.proximas_datas(e.con, dia),
                "retrospectivas": retros,
                "periodos": periodos_com_capa(e.con),
                "momentos": momentos.listar(e.con),
            }

    @app.get("/api/momentos/neste-dia")
    def so_neste_dia(hoje: str | None = None):
        e = estado()
        with e.trava:
            return momentos.neste_dia(e.con, hoje_local(hoje))

    @app.post("/api/momentos/atualizar")
    def atualizar_momentos():
        return recalcular_momentos()

    def momento_ou_404(momento_id: int) -> dict:
        linhas = consultar("SELECT id, tipo, titulo, inicio, fim, quantidade, capa_midia_id AS capa_id, oculto, "
                           "titulo_editado, referencia FROM momentos WHERE id = ?", (momento_id,))
        if not linhas:
            raise HTTPException(404, "Momento não encontrado.")
        return linhas[0]

    @app.get("/api/momentos/{momento_id}")
    def ver_momento(momento_id: int):
        return momento_ou_404(momento_id)

    @app.patch("/api/momentos/{momento_id}")
    def mudar_momento(momento_id: int, pedido: PedidoMomento):
        momento_ou_404(momento_id)
        mudancas, valores = [], []
        if pedido.titulo is not None:
            titulo = pedido.titulo.strip()[:200]
            if not titulo:
                raise HTTPException(400, "O nome não pode ficar vazio.")
            mudancas += ["titulo = ?", "titulo_editado = 1"]
            valores.append(titulo)
        if pedido.oculto is not None:
            mudancas.append("oculto = ?")
            valores.append(1 if pedido.oculto else 0)
        if pedido.capa_midia_id is not None:
            if not consultar("SELECT 1 FROM midias WHERE id = ?", (pedido.capa_midia_id,)):
                raise HTTPException(400, "Essa foto não existe mais.")
            mudancas.append("capa_midia_id = ?")
            valores.append(pedido.capa_midia_id)
        if mudancas:
            escrever(lambda con: con.execute(f"UPDATE momentos SET {', '.join(mudancas)}, "
                                             "atualizado_em = datetime('now', 'localtime') WHERE id = ?",
                                             (*valores, momento_id)))
        return momento_ou_404(momento_id)

    @app.post("/api/momentos/{momento_id}/album")
    def momento_vira_album(momento_id: int):
        """Guarda o momento como um álbum seu (aí você pode tirar e pôr fotos à vontade)."""
        mo = momento_ou_404(momento_id)
        filtro, params = organizacao.filtro_da_fonte(f"momento:{momento_id}")
        ids = [r["id"] for r in consultar(f"SELECT m.id FROM midias m WHERE {filtro} ORDER BY m.data_local", params)]

        def criar(con):
            album_id = con.execute("INSERT INTO albuns (nome, capa_midia_id) VALUES (?, ?)",
                                   (mo["titulo"], mo["capa_id"])).lastrowid
            organizacao.adicionar_ao_album(con, album_id, ids)
            return album_id
        return {"album_id": escrever(criar), "fotos": len(ids)}

    @app.get("/api/retrospectiva/{ano}")
    def ver_retrospectiva(ano: int):
        e = estado()
        with e.trava:
            r = momentos.retrospectiva(e.con, ano)
        if r["ids"]:
            linhas = {x["id"]: x for x in consultar(
                f"SELECT id, data_local, largura, altura, tipo, duracao_ms, cor_media, favorito FROM midias "
                f"WHERE id IN ({','.join('?' * len(r['ids']))})", r["ids"])}
            # No formato da linha do tempo, para o visualizador andar entre as escolhidas.
            r["itens"] = [[i, linhas[i]["data_local"], linhas[i]["largura"], linhas[i]["altura"],
                           1 if linhas[i]["tipo"] == "video" else 0, linhas[i]["duracao_ms"], linhas[i]["cor_media"],
                           MARCA_FAVORITO if linhas[i]["favorito"] else 0] for i in r["ids"] if i in linhas]
        return r

    EXT_MUSICA = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".ogg": "audio/ogg",
                  ".opus": "audio/ogg", ".wav": "audio/wav", ".flac": "audio/flac", ".webm": "audio/webm"}

    def musicas_da_pasta() -> list[Path]:
        pasta = estado().pastas.musicas
        try:
            return sorted((p for p in pasta.iterdir() if p.is_file() and p.suffix.lower() in EXT_MUSICA),
                          key=lambda p: p.name.lower())
        except OSError:
            return []

    RE_CHAVE = re.compile(r"^[a-z\-]{2,20}(:\d{1,12})?$")

    def chave_ou_erro(chave: str | None) -> str | None:
        if chave is None:
            return None
        if not RE_CHAVE.match(chave):
            raise HTTPException(400, "Chave inválida.")
        return chave

    def musica_escolhida(chave: str | None) -> str | None:
        """None = aleatória; '' = sem música; nome = essa música (se ainda existir na pasta)."""
        if not chave:
            return None
        r = consultar("SELECT musica FROM musica_escolhida WHERE chave = ?", (chave,))
        if not r:
            return None
        nome = r[0]["musica"]
        return nome if nome == "" or nome in {p.name for p in musicas_da_pasta()} else None

    @app.get("/api/musicas")
    def listar_musicas(chave: str | None = None):
        """Músicas que o usuário colocou na pasta 'musicas' (se não houver, a apresentação gera a sua) e,
        com 'chave' (ex.: momento:12), a música escolhida para ali."""
        return {"pasta": str(estado().pastas.musicas), "musicas": [p.name for p in musicas_da_pasta()],
                "escolhida": musica_escolhida(chave_ou_erro(chave))}

    @app.patch("/api/musicas/{nome}")
    def renomear_musica(nome: str, pedido: PedidoRenomearMusica):
        """Dá nome a uma música (o arquivo na pasta de músicas do app; a extensão continua a mesma).
        Momentos que usavam o nome antigo continuam com a mesma música."""
        atual = next((p for p in musicas_da_pasta() if p.name == nome), None)
        if atual is None:
            raise HTTPException(404, "Música não encontrada.")
        base = backup_mod.limpar_nome(re.sub(r"\.[A-Za-z0-9]{2,5}$", "", (pedido.novo or "").strip()), 100)
        if not (pedido.novo or "").strip() or base == "sem nome":
            raise HTTPException(400, "Escreva o nome da música.")
        novo = base + atual.suffix.lower()
        if novo == atual.name:
            return {"nome": novo}
        destino = atual.with_name(novo)
        if destino.exists() and destino.name.lower() != atual.name.lower():
            raise HTTPException(409, "Já existe uma música com esse nome.")
        try:
            atual.rename(destino)
        except OSError as erro:
            raise HTTPException(400, f"Não consegui renomear: {erro}")
        escrever(lambda con: con.execute("UPDATE musica_escolhida SET musica = ? WHERE musica = ?", (novo, atual.name)))
        return {"nome": novo}

    @app.put("/api/musicas/escolha")
    def escolher_musica(pedido: PedidoEscolhaMusica):
        chave = chave_ou_erro(pedido.chave)
        if pedido.musica not in (None, "") and pedido.musica not in {p.name for p in musicas_da_pasta()}:
            raise HTTPException(404, "Essa música não está na pasta de músicas.")

        def gravar(con):
            if pedido.musica is None:
                con.execute("DELETE FROM musica_escolhida WHERE chave = ?", (chave,))
            else:
                con.execute("INSERT INTO musica_escolhida (chave, musica) VALUES (?, ?) "
                            "ON CONFLICT (chave) DO UPDATE SET musica = excluded.musica", (chave, pedido.musica))
        escrever(gravar)
        return {"chave": chave, "escolhida": musica_escolhida(chave)}

    @app.get("/api/musicas/{nome}")
    def tocar_musica(nome: str):
        for p in musicas_da_pasta():
            if p.name == nome:
                return FileResponse(p, media_type=EXT_MUSICA[p.suffix.lower()], headers={"Cache-Control": "no-cache"})
        raise HTTPException(404, "Música não encontrada.")

    @app.post("/api/musicas/abrir-pasta")
    def abrir_pasta_musicas():
        pasta = estado().pastas.musicas
        pasta.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", os.path.normpath(str(pasta))])
        return {"pasta": str(pasta)}

    # ------------------------------------------------------------------ vídeo de um momento (MP4 com música)

    filme_estado = {"progresso": filme_mod.Progresso(), "parar": threading.Event()}

    MAX_MANUAL = 150

    def itens_do_filme(fonte: str | None, ids: list[int] | None, ordem_manual: bool = False) -> list[dict]:
        """Os itens (em ordem de data) de uma fonte ou de uma lista de ids, respeitando a pasta trancada."""
        campos = "m.id, m.tipo, m.hash, m.formato, m.orientacao, m.duracao_ms, m.favorito, m.data_local"
        if fonte and fonte.startswith("retrospectiva:"):
            try:
                ano = int(fonte.split(":", 1)[1])
            except ValueError:
                raise HTTPException(400, "Ano inválido.")
            e = estado()
            with e.trava:
                ids = momentos.retrospectiva(e.con, ano)["ids"]
            fonte = None
        if fonte:
            filtro, params = fonte_ou_erro(fonte)
            return consultar(f"SELECT {campos} FROM midias m WHERE {filtro} ORDER BY m.data_local, m.id LIMIT 5000",
                             params)
        validos = [i for i in (ids or []) if 0 < i < 2 ** 63][:5000]
        if not validos:
            raise HTTPException(400, "Escolha o que vai no vídeo.")
        saida = []
        for lote in itertools.batched(validos, 500):
            saida += consultar(
                f"""SELECT {campos} FROM midias m WHERE m.id IN ({",".join("?" * len(lote))})
                    AND {organizacao.BASE} AND m.na_lixeira_em IS NULL
                    {"" if DESBLOQUEADO.get() else "AND m.trancada = 0"}""", lote)
        if ordem_manual:
            posicao = {i: k for k, i in enumerate(dict.fromkeys(validos))}
            return sorted(saida, key=lambda r: posicao[r["id"]])[:MAX_MANUAL]
        return sorted(saida, key=lambda r: (r["data_local"] or "", r["id"]))

    def segundos_validos(s: float) -> float:
        if not (1.5 <= s <= 10):
            raise HTTPException(400, "Cada foto fica entre 1,5 e 10 segundos.")
        return s

    def montar_itens_filme(linhas: list[dict], segundos: float, manual: bool = False) -> list[filme_mod.Item]:
        e = estado()
        mapa = raizes()
        itens = []
        for r in (linhas if manual else filme_mod.escolher(linhas)):
            caminho = None
            with e.trava:
                caminho = caminho_disponivel(e.con, r["id"], mapa)
            if r["tipo"] == "video":
                if not caminho or not e.motor.ffmpeg:
                    continue                         # vídeo em HD desligado: fica de fora
                dur = min(filme_mod.MAX_VIDEO, max(1.5, (r["duracao_ms"] or 4000) / 1000))
                info = videos_mod.analisar_video(e.motor.ffmpeg, caminho)
                itens.append(filme_mod.Item(r["id"], "video", r["hash"], r["formato"], r["orientacao"], dur, caminho,
                                            bool(info.audio)))
            else:
                if not caminho and not caminho_miniatura(e.pastas.miniaturas, r["hash"], "p").exists():
                    continue                         # HD desligado e sem prévia: ficaria um quadro cinza
                itens.append(filme_mod.Item(r["id"], "foto", r["hash"], r["formato"], r["orientacao"], segundos,
                                            caminho))
        return itens

    def duracao_musica(caminho: str) -> float:
        try:
            return videos_mod.analisar_video(estado().motor.ffmpeg, caminho).duracao or 0.0
        except Exception:  # noqa: BLE001
            return 0.0

    def trilha_do_filme(escolha: str | None, total: float) -> list[tuple[str, float]]:
        """Músicas em sequência até cobrir o vídeo: a escolhida desde o começo (ou uma aleatória num ponto
        qualquer), depois as outras em ordem aleatória."""
        if escolha == "":
            return []
        todas = musicas_da_pasta()
        if not todas:
            return []
        primeira = next((p for p in todas if p.name == escolha), None)
        inicio = 0.0
        if primeira is None:
            primeira = random.choice(todas)
            d = duracao_musica(str(primeira))
            inicio = d * random.uniform(0, 0.35) if d > 60 else 0.0
        trilha, coberto = [(str(primeira), inicio)], duracao_musica(str(primeira)) - inicio
        resto = [p for p in todas if p != primeira]
        random.shuffle(resto)
        for p in resto:
            if coberto >= total + 3:
                break
            trilha.append((str(p), 0.0))
            coberto += duracao_musica(str(p)) - 3
        return trilha

    @app.post("/api/filme/plano")
    def plano_do_filme(pedido: PedidoFilme):
        """Quanto o vídeo vai ter (itens, duração, tamanho) antes de gerar."""
        if pedido.qualidade not in filme_mod.QUALIDADES:
            raise HTTPException(400, "Qualidade inválida.")
        segundos = segundos_validos(pedido.segundos)
        manual = pedido.ordem_manual and pedido.ids is not None
        linhas = itens_do_filme(None if manual else pedido.fonte, pedido.ids, manual)
        escolhidos = linhas if manual else filme_mod.escolher(linhas)
        videos = sum(1 for r in escolhidos if r["tipo"] == "video")
        dur = filme_mod.T_TITULO + sum(
            min(filme_mod.MAX_VIDEO, max(1.5, (r["duracao_ms"] or 4000) / 1000)) if r["tipo"] == "video" else segundos
            for r in escolhidos) - len(escolhidos) * filme_mod.T_TRANSICAO
        escolha = pedido.musica if pedido.musica is not None else musica_escolhida(
            chave_ou_erro(pedido.chave or pedido.fonte))
        return {"total": len(linhas), "itens": len(escolhidos), "fotos": len(escolhidos) - videos, "videos": videos,
                "resumido": len(escolhidos) < len(linhas), "duracao": round(max(0.0, dur), 1),
                "tamanho": filme_mod.tamanho_estimado(max(0.0, dur), pedido.qualidade),
                "musica": escolha, "tem_musicas": bool(musicas_da_pasta()),
                "pasta": str(pasta_dos_videos()), "qualidades": {k: v["nome"] for k, v in filme_mod.QUALIDADES.items()},
                "rodando": filme_estado["progresso"].rodando,
                # para a grade "Escolher as fotos": todos os itens (em ordem de data) e os que entram
                "todos": [[r["id"], 1 if r["tipo"] == "video" else 0] for r in linhas[:1000]],
                "escolhidos": [r["id"] for r in escolhidos], "max_manual": MAX_MANUAL}

    def pasta_dos_videos() -> Path:
        personalizada = carregar_config(estado().pastas).get("pasta_videos")
        return Path(personalizada) if personalizada else filme_mod.pasta_padrao()

    @app.post("/api/filme")
    def gerar_filme(pedido: PedidoFilme):
        with trava_inicio:
            if filme_estado["progresso"].rodando:
                raise HTTPException(409, "Já tem um vídeo sendo feito.")
            filme_estado["progresso"] = filme_mod.Progresso(rodando=True, fase="preparando", inicio=time.time())
        try:
            return _gerar_filme(pedido)
        except BaseException:
            filme_estado["progresso"].rodando = False
            raise

    def _gerar_filme(pedido: PedidoFilme):
        e = estado()
        if not e.motor.ffmpeg:
            raise HTTPException(503, "O FFmpeg não foi encontrado.")
        if pedido.qualidade not in filme_mod.QUALIDADES:
            raise HTTPException(400, "Qualidade inválida.")
        segundos = segundos_validos(pedido.segundos)
        titulo = (pedido.titulo or "").strip()[:80] or "Momentos"
        subtitulo = (pedido.subtitulo or "").strip()[:120]
        escolha = pedido.musica if pedido.musica is not None else musica_escolhida(
            chave_ou_erro(pedido.chave or pedido.fonte))
        manual = pedido.ordem_manual and pedido.ids is not None
        linhas = itens_do_filme(None if manual else pedido.fonte, pedido.ids, manual)
        prog = filme_mod.Progresso(rodando=True, fase="preparando", titulo=titulo, inicio=time.time())
        parar = threading.Event()
        filme_estado.update(progresso=prog, parar=parar)
        destino = filme_mod.nome_livre(pasta_dos_videos(), backup_mod.limpar_nome(f"{titulo}.mp4", 100))

        def rodar():
            try:
                itens = montar_itens_filme(linhas, segundos, manual)
                if not itens:
                    raise ValueError("Nenhuma foto ou vídeo disponível agora (o HD está conectado?).")
                trilha = trilha_do_filme(escolha, filme_mod.duracao_total(itens))
                arquivo = filme_mod.gerar(itens, titulo, subtitulo, pedido.qualidade, trilha, e.motor.ffmpeg,
                                          e.pastas.miniaturas, e.motor.exiftool_caminho, destino, prog, parar,
                                          e.motor.codificadores)
                prog.arquivo, prog.bytes = str(arquivo), arquivo.stat().st_size
                prog.fase = "pronto"
                prog.mensagem = f"Vídeo salvo em {arquivo}"
                log.info("Vídeo gerado: %s (%d itens, %.0f s)", arquivo, len(itens), prog.duracao)
            except filme_mod.Cancelado:
                prog.fase, prog.mensagem = "cancelado", "Vídeo cancelado."
            except Exception as erro:  # noqa: BLE001
                log.exception("Falha ao gerar o vídeo")
                prog.fase, prog.mensagem = "erro", str(erro)
            finally:
                prog.rodando = False
                prog.fim = time.time()

        threading.Thread(target=rodar, name="video-do-momento", daemon=True).start()
        return prog.como_dict()

    @app.get("/api/filme/estado")
    def estado_do_filme():
        return filme_estado["progresso"].como_dict()

    @app.post("/api/filme/cancelar")
    def cancelar_filme():
        filme_estado["parar"].set()
        return filme_estado["progresso"].como_dict()

    def ultimo_filme() -> Path:
        p = filme_estado["progresso"]
        if p.fase != "pronto" or not p.arquivo or not os.path.exists(p.arquivo):
            raise HTTPException(404, "Nenhum vídeo pronto.")
        return Path(p.arquivo)

    @app.get("/api/filme/arquivo")
    def baixar_filme():
        arq = ultimo_filme()
        return FileResponse(arq, media_type="video/mp4", filename=arq.name)

    @app.post("/api/filme/mostrar")
    def mostrar_filme():
        arq = ultimo_filme()
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(str(arq))])
        return {"arquivo": str(arq)}

    # ------------------------------------------------------------------ aviso ao abrir o app

    @app.get("/api/avisos")
    def avisos_do_dia(hoje: str | None = None):
        """O que vale lembrar hoje: fotos de "Neste dia" e datas especiais de hoje ou dos próximos 7 dias."""
        dia = hoje_local(hoje)
        e = estado()
        with e.trava:
            nd = momentos.neste_dia(e.con, dia)
            datas = momentos.proximas_datas(e.con, dia, dias=7)
        anos = nd.get("anos") or []
        return {"data": dia.isoformat(), "neste_dia": {"modo": nd.get("modo"), "anos": [
                    {"ano": a["ano"], "rotulo": a["rotulo"], "quantidade": len(a["ids"]), "ids": a["ids"][:40],
                     "capa": a["ids"][len(a["ids"]) // 2] if a["ids"] else None} for a in anos[:3]]},
                "datas": [{k: d[k] for k in ("id", "nome", "tipo", "titulo", "faltam", "data") if k in d}
                          for d in datas]}

    @app.get("/api/ids")

    def ids_da_fonte(fonte: str = "fotos", limite: int = 3000):
        """Os itens de uma tela, do mais antigo ao mais novo (para a apresentação de slides)."""
        filtro, params = fonte_ou_erro(fonte)
        return [[r["id"], 1 if r["tipo"] == "video" else 0, r["largura"], r["altura"], r["duracao_ms"]]
                for r in consultar(f"""SELECT m.id, m.tipo, m.largura, m.altura, m.duracao_ms FROM midias m
                                      WHERE {filtro} ORDER BY m.data_local, m.id LIMIT ?""",
                                   (*params, max(1, min(limite, 20000))))]

    @app.get("/api/datas-especiais")
    def listar_datas_especiais():
        e = estado()
        with e.trava:
            proximas = {p["id"]: p for p in momentos.proximas_datas(e.con, date_.today(), dias=366)}
        return [{**d, "faltam": proximas.get(d["id"], {}).get("faltam")}
                for d in consultar("SELECT * FROM datas_especiais ORDER BY mes, dia")]

    def validar_especial(p: PedidoDataEspecial) -> tuple:
        nome = p.nome.strip()[:120]
        if not nome:
            raise HTTPException(400, "Escreva o nome (ex.: Aniversário da Mãe).")
        if p.tipo not in ("aniversario", "casamento", "outro"):
            raise HTTPException(400, "Tipo deve ser aniversario, casamento ou outro.")
        try:
            date_(2024, p.mes, p.dia)                # 2024 é bissexto: aceita 29/02
        except ValueError:
            raise HTTPException(400, "Dia e mês não existem.")
        if p.ano is not None and not (1900 <= p.ano <= date_.today().year):
            raise HTTPException(400, "Ano inválido.")
        return nome, p.tipo, p.dia, p.mes, p.ano

    @app.post("/api/datas-especiais")
    def criar_data_especial(pedido: PedidoDataEspecial):
        valores = validar_especial(pedido)
        novo = escrever(lambda con: con.execute(
            "INSERT INTO datas_especiais (nome, tipo, dia, mes, ano) VALUES (?, ?, ?, ?, ?)", valores).lastrowid)
        recalcular_momentos()
        return {"id": novo}

    @app.patch("/api/datas-especiais/{especial_id}")
    def mudar_data_especial(especial_id: int, pedido: PedidoDataEspecial):
        valores = validar_especial(pedido)
        escrever(lambda con: con.execute(
            "UPDATE datas_especiais SET nome = ?, tipo = ?, dia = ?, mes = ?, ano = ? WHERE id = ?",
            (*valores, especial_id)))
        recalcular_momentos()
        return {"id": especial_id}

    @app.delete("/api/datas-especiais/{especial_id}")
    def apagar_data_especial(especial_id: int):
        escrever(lambda con: con.execute("DELETE FROM datas_especiais WHERE id = ?", (especial_id,)))
        recalcular_momentos()
        return {"ok": True}

    @app.get("/api/periodos")
    def listar_periodos():
        e = estado()
        with e.trava:
            return periodos_com_capa(e.con)

    def validar_periodo(p: PedidoPeriodo) -> tuple:
        nome = p.nome.strip()[:120]
        if not nome:
            raise HTTPException(400, "Escreva o nome do período (ex.: Faculdade).")
        try:
            inicio = date_.fromisoformat(p.inicio[:10])
            fim = date_.fromisoformat(p.fim[:10]) if p.fim else None
        except ValueError:
            raise HTTPException(400, "Data inválida.")
        if fim and fim < inicio:
            raise HTTPException(400, "O fim vem antes do começo.")
        return nome, inicio.isoformat(), fim.isoformat() if fim else None

    @app.post("/api/periodos")
    def criar_periodo(pedido: PedidoPeriodo):
        valores = validar_periodo(pedido)
        return {"id": escrever(lambda con: con.execute(
            "INSERT INTO periodos (nome, inicio, fim) VALUES (?, ?, ?)", valores).lastrowid)}

    @app.patch("/api/periodos/{periodo_id}")
    def mudar_periodo(periodo_id: int, pedido: PedidoPeriodo):
        valores = validar_periodo(pedido)
        escrever(lambda con: con.execute("UPDATE periodos SET nome = ?, inicio = ?, fim = ? WHERE id = ?",
                                         (*valores, periodo_id)))
        return {"id": periodo_id}

    @app.delete("/api/periodos/{periodo_id}")
    def apagar_periodo(periodo_id: int):
        escrever(lambda con: con.execute("DELETE FROM periodos WHERE id = ?", (periodo_id,)))
        return {"ok": True}

    # ------------------------------------------------------------------ marcadores (Etapa 4.2)

    @app.get("/api/marcadores")
    def listar_marcadores():
        e = estado()
        with e.trava:
            return organizacao.listar_marcadores(e.con)

    @app.post("/api/marcadores")
    def marcar(pedido: PedidoMarcador):
        try:
            marcador_id, n = escrever(organizacao.marcar, visiveis(pedido.ids), pedido.nome or "")
        except ValueError as erro:
            raise HTTPException(400, str(erro))
        return {"id": marcador_id, "nome": (pedido.nome or "").strip(), "marcadas": n}

    @app.post("/api/marcadores/{marcador_id}/remover")
    def desmarcar(marcador_id: int, pedido: PedidoMarcador):
        return {"removidas": escrever(organizacao.desmarcar, marcador_id, pedido.ids)}

    @app.patch("/api/marcadores/{marcador_id}")
    def renomear_marcador(marcador_id: int, pedido: PedidoMarcador):
        nome = (pedido.nome or "").strip()[:80]
        if not nome:
            raise HTTPException(400, "Escreva o nome do marcador.")
        try:
            escrever(lambda con: con.execute("UPDATE marcadores SET nome = ? WHERE id = ?", (nome, marcador_id)))
        except sqlite3.IntegrityError:
            raise HTTPException(409, f"Já existe um marcador chamado “{nome}”.")
        return {"id": marcador_id, "nome": nome}

    @app.delete("/api/marcadores/{marcador_id}")
    def apagar_marcador(marcador_id: int):
        """Apaga o marcador. As fotos continuam no app e no HD."""
        escrever(lambda con: con.execute("DELETE FROM marcadores WHERE id = ?", (marcador_id,)))
        return {"ok": True}

    @app.post("/api/albuns/{album_id}/adicionar")
    def adicionar_ao_album(album_id: int, pedido: PedidoIds):
        album_ou_404(album_id)
        return {"adicionadas": escrever(organizacao.adicionar_ao_album, album_id, visiveis(pedido.ids))}

    @app.post("/api/albuns/{album_id}/remover")
    def remover_do_album(album_id: int, pedido: PedidoIds):
        album_ou_404(album_id)
        return {"removidas": escrever(organizacao.remover_do_album, album_id, pedido.ids)}

    @app.post("/api/lixeira/excluir")
    def excluir_para_sempre(pedido: PedidoIds):
        """Sem 'confirmar': só diz o que aconteceria. Com 'confirmar': manda os arquivos para a
        Lixeira do Windows (exceção à Regra 1, pedida pelo Wesley)."""
        e = estado()
        mapa = raizes()
        permitidos = visiveis(pedido.ids)          # as da pasta trancada, só com a senha
        return escrever(lambda con: organizacao.excluir_para_sempre(
            con, permitidos, mapa, e.pastas.miniaturas, mandar_para_lixeira,
            pedido.confirmar))

    @app.get("/api/lixeira/info")
    def info_lixeira():
        """Quantos dias as coisas ficam na lixeira do app e quantas saem nos próximos dias."""
        dias = int(carregar_config(estado().pastas).get("lixeira_dias") or 0)
        r = {"dias": dias, "itens": consultar(
            f"SELECT COUNT(*) AS n FROM midias m WHERE {organizacao.FILTROS['lixeira']}")[0]["n"], "esta_semana": 0}
        if dias > 0:
            r["esta_semana"] = consultar(
                f"""SELECT COUNT(*) AS n FROM midias m WHERE {organizacao.FILTROS['lixeira']}
                    AND na_lixeira_em <= datetime('now', 'localtime', ?)""", (f"-{max(0, dias - 7)} days",))[0]["n"]
        return r

    @app.patch("/api/lixeira/info")
    def mudar_dias_lixeira(pedido: PedidoLixeiraDias):
        if pedido.dias not in (0, 7, 15, 30, 60, 90):
            raise HTTPException(400, "Escolha 7, 15, 30, 60 ou 90 dias (ou 0 para nunca).")
        e = estado()
        config = carregar_config(e.pastas)
        config["lixeira_dias"] = pedido.dias
        salvar_config(e.pastas, config)
        if pedido.dias:
            e.motor.enfileirar("lixeira_automatica", {}, prioridade=-3)
        return info_lixeira()

    @app.post("/api/lixeira/esvaziar")
    def esvaziar_lixeira(pedido: PedidoIds):
        """A Lixeira comum não mostra o que foi apagado na Pasta trancada, então também não apaga. De lá, só com a senha."""
        if pedido.trancada and not DESBLOQUEADO.get():
            raise HTTPException(403, "Pasta trancada: digite a senha.")
        ids = [r["id"] for r in consultar("SELECT id FROM midias WHERE na_lixeira_em IS NOT NULL AND trancada = ?", (int(pedido.trancada),))]
        return excluir_para_sempre(PedidoIds(ids=ids, confirmar=pedido.confirmar))

    @app.post("/api/midias/{midia_id}/mostrar-na-pasta")
    def mostrar_na_pasta(midia_id: int):
        """Abre o Explorador do Windows com o arquivo original já selecionado."""
        buscar_midia(midia_id)
        caminho = original_ou_erro(midia_id)
        if sys.platform != "win32":
            raise HTTPException(501, "Disponível só no Windows.")
        subprocess.Popen(["explorer", "/select,", os.path.normpath(_sem_prefixo_longo(caminho))])
        return {"ok": True}

    pedidos_baixar: dict[str, tuple[float, list[tuple[str, str]], list[str]]] = {}

    @app.post("/api/baixar")
    def preparar_baixar(pedido: PedidoBaixar):
        """1º passo para baixar várias mídias num ZIP: confere os originais e devolve um código."""
        ids = visiveis(pedido.ids)
        if not ids:
            raise HTTPException(400, "Nenhuma mídia escolhida.")
        if len(ids) > LIMITE_BAIXAR:
            raise HTTPException(400, f"Escolha no máximo {LIMITE_BAIXAR} mídias por vez.")
        e = estado()
        mapa = raizes()
        itens, faltando, usados = [], [], set()
        for midia_id in ids:
            with e.trava:
                caminho = caminho_disponivel(e.con, midia_id, mapa)
                linha = e.con.execute("SELECT nome_original FROM midias WHERE id = ?", (midia_id,)).fetchone()
            nome = (linha["nome_original"] if linha else None) or f"midia-{midia_id}"
            if not caminho:
                faltando.append(nome)
                continue
            base, ext = os.path.splitext(nome)
            for n in itertools.count(1):
                candidato = nome if n == 1 else f"{base} ({n}){ext}"
                if candidato.lower() not in usados:
                    usados.add(candidato.lower())
                    break
            itens.append((candidato, caminho))
        if not itens:
            raise HTTPException(409, "Nenhum original disponível agora (HD desconectado?).")
        agora = time.time()
        for k in [k for k, (t, _, _) in pedidos_baixar.items() if agora - t > 3600]:
            pedidos_baixar.pop(k, None)
        codigo = secrets.token_urlsafe(12)
        pedidos_baixar[codigo] = (agora, itens, faltando)
        return {"codigo": codigo, "quantidade": len(itens), "faltando": len(faltando)}

    @app.get("/api/baixar/{codigo}")
    def baixar(codigo: str):
        """2º passo: o ZIP (sem compressão: fotos e vídeos já são comprimidos) gerado enquanto baixa."""
        if codigo not in pedidos_baixar:
            raise HTTPException(404, "Este download expirou. Selecione de novo.")
        _, itens, faltando = pedidos_baixar[codigo]
        faltando = list(faltando)

        def gerar():
            saida = _SaidaZip()
            with zipfile.ZipFile(saida, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
                for nome, caminho in itens:
                    try:
                        info = zipfile.ZipInfo.from_file(caminho, nome, strict_timestamps=False)
                        with open(caminho, "rb") as origem, z.open(info, "w", force_zip64=True) as destino:
                            while bloco := origem.read(1 << 20):
                                destino.write(bloco)
                                yield saida.pegar()
                    except (OSError, ValueError) as erro:
                        log.warning("Não entrou no ZIP: %s (%s)", caminho, erro)
                        faltando.append(nome)
                    yield saida.pegar()
                if faltando:
                    z.writestr("LEIA - arquivos que faltaram.txt",
                               "Estes originais não estavam acessíveis (HD desconectado ou arquivo movido):\r\n"
                               + "\r\n".join(faltando))
            yield saida.pegar()

        nome_zip = f"{NOME_APP} - {len(itens)} itens - {time.strftime('%Y-%m-%d %H%M')}.zip"
        from urllib.parse import quote
        simples = nome_zip.replace("Á", "A").encode("ascii", "ignore").decode()
        return StreamingResponse(gerar(), media_type="application/zip", headers={
            "Content-Disposition": f"attachment; filename=\"{simples}\"; filename*=UTF-8''{quote(nome_zip)}"})

    @app.get("/api/midias/{midia_id}/miniatura")
    def miniatura(midia_id: int, tamanho: str = "m"):
        """Miniatura ('m') ou prévia ('p'). Funciona com o HD desconectado (Regra 4)."""
        if tamanho not in ("m", "p"):
            raise HTTPException(400, "tamanho deve ser 'm' ou 'p'")
        e = estado()
        m = buscar_midia(midia_id)
        caminho = caminho_miniatura(e.pastas.miniaturas, m["hash"], tamanho)
        if not caminho.exists():
            # Ainda não gerada: tenta agora mesmo, se o original estiver acessível.
            mapa = raizes()
            with e.trava:
                original = caminho_disponivel(e.con, midia_id, mapa)
            if not original:
                raise HTTPException(404, "Miniatura ainda não gerada e o original não está acessível.")
            try:
                dados = gerar_miniaturas(original, m["tipo"], m["formato"], m["orientacao"], m["duracao_ms"],
                                         m["hash"], e.pastas.miniaturas, e.motor.exiftool_caminho, e.motor.ffmpeg)
            except Exception as erro:  # noqa: BLE001
                raise HTTPException(404, f"Não consegui gerar a miniatura: {erro}")
            with e.trava:
                e.con.execute("UPDATE midias SET miniatura_status = 'ok', miniatura_erro = NULL, cor_media = ? "
                              "WHERE id = ?", (dados["cor_media"], midia_id))
        return FileResponse(caminho, media_type="image/webp",
                            headers={"Cache-Control": "no-store"} if m["trancada"] else CACHE_ETERNO)

    @app.get("/api/midias/{midia_id}/quadros")
    def quadros_do_video(midia_id: int, folha: bool = False):
        """A prévia do vídeo inteiro: 12 (ou 24) quadros numa folha só. Sem ?folha, diz quantos são."""
        from galeria.quadros import caminho_quadros
        m = buscar_midia(midia_id)
        r = consultar("SELECT quantos, colunas FROM video_quadros WHERE midia_id = ? AND quantos > 0", (midia_id,))
        arquivo = caminho_quadros(estado().pastas.miniaturas, m["hash"])
        if not r or not arquivo.exists():
            if folha:
                raise HTTPException(404, "Ainda sem quadros.")
            return {"quantos": 0, "colunas": 0}
        if not folha:
            return {"quantos": r[0]["quantos"], "colunas": r[0]["colunas"]}
        return FileResponse(arquivo, media_type="image/webp", headers={"Cache-Control": "no-store"} if m["trancada"] else CACHE_ETERNO)

    vagas_previa = threading.Semaphore(2)   # no máximo 2 prévias sendo feitas ao mesmo tempo

    @app.get("/api/midias/{midia_id}/previa-video")
    def previa_video(midia_id: int):
        """Primeiros segundos do vídeo (sem som), feitos na 1ª vez que você passa o mouse e guardados."""
        e = estado()
        m = buscar_midia(midia_id)
        if m["tipo"] != "video":
            raise HTTPException(400, "Esta mídia não é um vídeo.")
        destino = caminho_previa_video(e.pastas.miniaturas, m["hash"])
        if not destino.exists():
            if not e.motor.ffmpeg:
                raise HTTPException(404, "FFmpeg não encontrado.")
            mapa = raizes()
            with e.trava:
                fonte = caminho_disponivel(e.con, midia_id, mapa)
            if not fonte:  # HD desconectado: usa a cópia para assistir, se houver
                copia = caminho_video(e.pastas.miniaturas, m["hash"])
                fonte = str(copia) if copia.exists() else None
            if not fonte:
                raise HTTPException(404, "O original não está acessível agora.")
            with vagas_previa:
                if not destino.exists():
                    try:
                        gerar_previa(e.motor.ffmpeg, fonte, str(destino))
                    except Exception as erro:  # noqa: BLE001
                        raise HTTPException(404, str(erro))
        return FileResponse(destino, media_type="video/mp4", headers=CACHE_ETERNO)

    @app.get("/api/midias/{midia_id}/original")
    def original(midia_id: int, baixar: bool = False):
        m = buscar_midia(midia_id)
        caminho = original_ou_erro(midia_id)
        tipo = m["mime"] or "application/octet-stream"
        if m["tipo"] == "video" and tipo == "video/quicktime":
            tipo = "video/mp4"  # o navegador toca MOV com H.264 se for anunciado como MP4
        return FileResponse(caminho, media_type=tipo, filename=m["nome_original"],
                            content_disposition_type="attachment" if baixar else "inline")

    @app.get("/api/midias/{midia_id}/video")
    def video(midia_id: int):
        """O vídeo para assistir no app: o original (se o navegador toca) ou a cópia convertida."""
        e = estado()
        m = buscar_midia(midia_id)
        if m["tipo"] != "video":
            raise HTTPException(400, "Esta mídia não é um vídeo.")
        if m["video_status"] == "ok":
            convertido = caminho_video(e.pastas.miniaturas, m["hash"])
            if convertido.exists():
                return FileResponse(convertido, media_type="video/mp4", headers=CACHE_ETERNO)
        if m["video_status"] in ("compativel", "ok"):
            return original(midia_id)
        if m["video_status"] == "erro":
            raise HTTPException(409, f"Este vídeo não pôde ser preparado: {m['video_erro']}")
        if m["video_status"] == "longo":
            # A tela então usa /assistir (preparado na hora, sem cópia no disco).
            raise HTTPException(409, "Vídeo longo num formato que o navegador não toca: preparando na hora.")
        raise HTTPException(409, "O vídeo ainda está sendo preparado para tocar no app.")

    # ------------------------------------------------------------------ assistir sem cópia (vídeos longos)

    cache_faixas: dict[str, dict] = {}
    transmissao = {"proc": None}
    trava_transmissao = threading.Lock()

    def fonte_do_video(midia_id: int) -> tuple[dict, str]:
        m = buscar_midia(midia_id)
        if m["tipo"] != "video":
            raise HTTPException(400, "Esta mídia não é um vídeo.")
        if not estado().motor.ffmpeg:
            raise HTTPException(409, "FFmpeg não encontrado: não dá para preparar este vídeo.")
        return m, original_ou_erro(midia_id)

    def faixas_de(midia_id: int) -> tuple[dict, str, dict]:
        m, caminho = fonte_do_video(midia_id)
        if m["hash"] not in cache_faixas:
            r = subprocess.run([estado().motor.ffmpeg, "-hide_banner", "-nostdin", "-i", caminho],
                               capture_output=True, timeout=120,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                dados = faixas(r.stderr.decode("utf-8", "replace"))
            except ValueError as erro:
                raise HTTPException(409, str(erro))
            if len(cache_faixas) > 300:
                cache_faixas.clear()
            cache_faixas[m["hash"]] = dados
        return m, caminho, cache_faixas[m["hash"]]

    @app.get("/api/midias/{midia_id}/faixas")
    def faixas_do_video(midia_id: int):
        """Duração, se dá para tocar sem reconverter, faixas de áudio (idiomas) e legendas."""
        m, _, dados = faixas_de(midia_id)
        m2 = buscar_midia(midia_id)
        return {**dados, "copiar": pode_copiar(dados["video"]), "direto": ferramentas_v14.direto(m2, dados["conteiner"], dados), "duracao": dados["duracao"] or (m["duracao_ms"] or 0) / 1000}

    def parar_transmissao() -> None:
        with trava_transmissao:
            proc, transmissao["proc"] = transmissao["proc"], None
        if proc is not None and proc.poll() is None:
            proc.kill()

    @app.post("/api/assistir/parar")
    def parar_assistir():
        parar_transmissao()
        ferramentas_v14.parar_video()
        return {"ok": True}

    @app.get("/api/midias/{midia_id}/assistir")
    async def assistir(midia_id: int, t: float = 0, audio: int | None = None, modo: str = "converter"):
        """O vídeo preparado na hora (MP4 em pedaços), a partir de 't' segundos. Só um por vez:
        abrir outro (ou fechar o visualizador) para o anterior. Nada é gravado no disco."""
        import anyio

        m, caminho, dados = await anyio.to_thread.run_sync(faixas_de, midia_id)
        if modo not in ("copiar", "converter"):
            raise HTTPException(400, "modo deve ser 'copiar' ou 'converter'")
        if audio is None:
            audio = dados["audio_padrao"]
        elif not (0 <= audio < len(dados["audios"])):
            raise HTTPException(400, "Faixa de áudio inexistente.")
        def abrir():
            cmd = comando_assistir(estado().motor.ffmpeg, caminho, max(0.0, t), audio, modo, dados["video"],
                                   estado().motor.codificadores)
            parar_transmissao()
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), bufsize=0)
            with trava_transmissao:
                transmissao["proc"] = proc
            erros: list[bytes] = []
            threading.Thread(target=lambda: erros.append(proc.stderr.read()), daemon=True).start()
            return cmd, proc, erros

        cmd, proc, erros = abrir()
        primeiro = await anyio.to_thread.run_sync(proc.stdout.read, 65536, abandon_on_cancel=True)
        if not primeiro and "h264_nvenc" in cmd:
            # A placa de vídeo não aceitou: usa o processador daqui em diante.
            videos_mod._nvenc_falhou = True
            cmd, proc, erros = abrir()
            primeiro = await anyio.to_thread.run_sync(proc.stdout.read, 65536, abandon_on_cancel=True)
        if not primeiro:
            await anyio.to_thread.run_sync(proc.wait)
            await anyio.sleep(0.05)
            detalhe = b"".join(erros).decode("utf-8", "replace").strip()[-300:]
            log.warning("Não consegui preparar o vídeo %s (%s): %s", midia_id, modo, detalhe)
            raise HTTPException(500, f"Não consegui preparar este vídeo ({detalhe or 'sem detalhes'}).")

        async def pedacos():
            try:
                yield primeiro
                while True:
                    bloco = await anyio.to_thread.run_sync(proc.stdout.read, 262144, abandon_on_cancel=True)
                    if not bloco:
                        break
                    yield bloco
            finally:
                if proc.poll() is None:
                    proc.kill()
                with trava_transmissao:
                    if transmissao["proc"] is proc:
                        transmissao["proc"] = None

        return StreamingResponse(pedacos(), media_type="video/mp4", headers={"Cache-Control": "no-store"})

    @app.get("/api/midias/{midia_id}/legenda/{indice}")
    def legenda(midia_id: int, indice: int):
        """Uma faixa de legenda em WebVTT (guardada junto das miniaturas depois da 1ª vez)."""
        e = estado()
        m, caminho, dados = faixas_de(midia_id)
        if not (0 <= indice < len(dados["legendas"])) or not dados["legendas"][indice]["texto"]:
            raise HTTPException(404, "Esta legenda não existe ou é uma imagem (não dá para mostrar).")
        destino = e.pastas.miniaturas / "legendas" / f"{m['hash']}-{indice}.vtt"
        if not destino.exists():
            try:
                texto = legenda_webvtt(e.motor.ffmpeg, caminho, indice)
            except ValueError as erro:
                raise HTTPException(409, str(erro))
            destino.parent.mkdir(parents=True, exist_ok=True)
            temporario = destino.with_suffix(f".{os.getpid()}.tmp")
            temporario.write_text(texto, encoding="utf-8")
            os.replace(temporario, destino)
        return FileResponse(destino, media_type="text/vtt; charset=utf-8")

    # ------------------------------------------------------------------ pasta trancada (Etapa 4.3)

    def com_sessao(resposta: dict, token: str) -> Response:
        r = Response(json.dumps(resposta, ensure_ascii=False), media_type="application/json")
        r.set_cookie(COOKIE_TRANCADA, token, httponly=True, samesite="strict", path="/")
        return r

    def erro_de_senha(funcao):
        try:
            return funcao()
        except trancada.MuitasTentativas as erro:
            raise HTTPException(429, str(erro))
        except (trancada.SenhaErrada, ValueError) as erro:
            raise HTTPException(400 if not isinstance(erro, trancada.SenhaErrada) else 401, str(erro))

    @app.get("/api/trancada/estado")
    def estado_trancada():
        e = estado()
        with e.trava:
            tem = trancada.tem_senha(e.con)
        r = {"tem_senha": tem, "aberta": DESBLOQUEADO.get()}
        if r["aberta"]:
            r["itens"] = consultar(f"SELECT COUNT(*) AS n FROM midias m WHERE {organizacao.FILTROS['trancada']}")[0]["n"]
        return r

    @app.post("/api/trancada/criar")
    def criar_senha_trancada(pedido: PedidoSenha):
        e = estado()
        codigo = escrever(lambda con: erro_de_senha(lambda: trancada.criar_senha(con, pedido.senha or "")))
        if carregar_config(e.pastas).get("ia_ligada"):
            e.motor.enfileirar("privacidade", {}, prioridade=2)          # com a senha, a IA já pode guardar sozinha
        return com_sessao({"codigo": codigo}, e.porteiro.criar_sessao())

    @app.post("/api/trancada/abrir")
    def abrir_trancada(pedido: PedidoSenha):
        e = estado()
        with e.trava:
            token = erro_de_senha(lambda: e.porteiro.abrir(e.con, pedido.senha or ""))
        return com_sessao({"aberta": True}, token)

    @app.post("/api/trancada/fechar")
    def fechar_trancada(pedido: Request):
        estado().porteiro.fechar(pedido.cookies.get(COOKIE_TRANCADA))
        r = Response(json.dumps({"aberta": False}), media_type="application/json")
        r.delete_cookie(COOKIE_TRANCADA, path="/")
        return r

    @app.post("/api/trancada/recuperar")
    def recuperar_senha(pedido: PedidoSenha):
        e = estado()
        token, codigo = escrever(lambda con: erro_de_senha(
            lambda: e.porteiro.recuperar(con, pedido.codigo or "", pedido.nova or "")))
        return com_sessao({"codigo": codigo}, token)

    @app.post("/api/trancada/trocar")
    def trocar_senha(pedido: PedidoSenha):
        e = estado()
        escrever(lambda con: erro_de_senha(lambda: e.porteiro.trocar(con, pedido.senha or "", pedido.nova or "")))
        return {"ok": True}

    @app.post("/api/trancada/mover")
    def mover_para_trancada(pedido: PedidoIds):
        """Esconde as fotos na pasta trancada (o arquivo continua no mesmo lugar do HD)."""
        e = estado()
        with e.trava:
            if not trancada.tem_senha(e.con):
                raise HTTPException(409, "Crie a senha da pasta trancada primeiro.")
        return {"trancadas": escrever(trancada.trancar, visiveis(pedido.ids))}

    @app.post("/api/trancada/tirar")
    def tirar_da_trancada(pedido: PedidoIds):
        if not DESBLOQUEADO.get():
            raise HTTPException(403, "Pasta trancada: digite a senha.")
        from galeria import privacidade
        escrever(privacidade.liberar, pedido.ids)
        return {"liberadas": escrever(trancada.destrancar, pedido.ids)}

    # ------------------------------------------------------------------ ferramentas (Etapa 4.3)

    @app.get("/api/copias/resumo")
    def resumo_copias():
        e = estado()
        with e.trava:
            return ferramentas.resumo_copias(e.con)

    @app.get("/api/copias")
    def listar_copias(tipo: str = "mesmo_hd", limite: int = 60, deslocamento: int = 0):
        if tipo not in ("mesmo_hd", "hds_diferentes", "todas"):
            raise HTTPException(400, "tipo deve ser mesmo_hd, hds_diferentes ou todas")
        e = estado()
        mapa = raizes()
        with e.trava:
            return ferramentas.listar_copias(e.con, mapa, tipo, max(1, min(limite, 200)), max(0, deslocamento))

    @app.post("/api/copias/apagar")
    def apagar_copias(pedido: PedidoCopias):
        """Manda as cópias escolhidas para a Lixeira do Windows (2ª exceção da Regra 1, pedida pelo
        Wesley). Sem 'confirmar' só diz o que faria. Nunca apaga a última cópia de uma foto."""
        e = estado()
        mapa = raizes()
        return escrever(lambda con: ferramentas.apagar_copias(con, pedido.arquivo_ids, mapa, mandar_para_lixeira,
                                                              pedido.confirmar))

    @app.post("/api/copias/limpar-mesmo-hd")
    def limpar_copias_mesmo_hd(pedido: PedidoCopias):
        """Todas as cópias extras dentro do mesmo HD (fica uma por HD: cópias em outro HD são backup)."""
        e = estado()
        mapa = raizes()
        with e.trava:
            extras = ferramentas.copias_a_mais_no_mesmo_hd(e.con)
        return escrever(lambda con: ferramentas.apagar_copias(con, extras, mapa, mandar_para_lixeira, pedido.confirmar))

    # ------------------------------------------------------------------ backup organizado num disco escolhido

    backup_estado = {"progresso": backup_mod.Progresso(), "parar": threading.Event(), "thread": None}
    # Dois cliques ao mesmo tempo não podem começar dois backups (ou dois vídeos) juntos: a conferência
    # "já tem um rodando?" e a marcação "começou" acontecem juntas, sob esta trava.
    trava_inicio = threading.Lock()

    def pasta_de_backup(texto: str) -> str:
        pasta = backup_mod.limpar_nome((texto or "").strip().strip("\\/"), 80)
        if not pasta or pasta in (".", "..") or pasta == "sem nome":
            raise HTTPException(400, "Escolha um nome para a pasta do backup.")
        return pasta

    def disco_conectado(serial: str):
        alvo = next((u for u in estado().detector() if u.serial == serial), None)
        if alvo is None:
            raise HTTPException(404, "Este disco não está conectado agora.")
        return alvo

    def espaco_livre(raiz: str, padrao: int | None) -> int | None:
        try:
            return shutil.disk_usage(raiz).free
        except OSError:
            return padrao

    @app.get("/api/backup/destinos")
    def destinos_de_backup():
        mapa = raizes()
        destinos = consultar(
            """SELECT b.*, u.serial, COALESCE(u.apelido, u.rotulo, 'HD') AS unidade, u.ultima_letra,
                      (SELECT COUNT(*) FROM arquivos a WHERE a.backup_id = b.id AND a.status = 'ok') AS copias,
                      (SELECT COUNT(*) FROM cofre_copias k WHERE k.backup_id = b.id) AS copias_trancadas
               FROM backups b JOIN unidades u ON u.id = b.unidade_id ORDER BY b.id""")
        for d in destinos:
            d["conectado"] = d["unidade_id"] in mapa
            d["ultimo_resumo"] = json.loads(d["ultimo_resumo"]) if d["ultimo_resumo"] else None
            d["ultima_verificacao_resumo"] = (json.loads(d["ultima_verificacao_resumo"])
                                              if d["ultima_verificacao_resumo"] else None)
        discos = []
        info = resumo_por_unidade()
        ids = {x["serial"]: x["id"] for x in consultar("SELECT id, serial FROM unidades")}
        for u in estado().detector():
            i = info.get(ids.get(u.serial), {})
            discos.append({"serial": u.serial, "letra": u.letra, "nome": u.rotulo or "Disco", "tipo": u.tipo,
                           "livre": espaco_livre(u.raiz, u.livre), "total": u.tamanho_total,
                           "originais": i.get("fotos", 0)})
        # Recomendado: o disco com menos fotos originais (de preferência nenhuma) e mais espaço livre.
        if discos:
            melhor = min(discos, key=lambda d: (d["originais"] > 0, d["originais"], -(d["livre"] or 0)))
            melhor["recomendado"] = True
        return {"destinos": destinos, "discos": discos, "pasta_padrao": backup_mod.PASTA_PADRAO,
                "estado": backup_estado["progresso"].como_dict()}

    @app.post("/api/backup/plano")
    def plano_de_backup(pedido: PedidoBackup):
        """O que seria copiado para este disco (nada é copiado ainda)."""
        alvo = disco_conectado(pedido.serial)
        pasta = pasta_de_backup(pedido.pasta)
        linhas = consultar("SELECT id FROM unidades WHERE serial = ?", (pedido.serial,))
        uid = linhas[0]["id"] if linhas else None
        bid = None
        if uid is not None:
            b = consultar("SELECT id FROM backups WHERE unidade_id = ? AND caminho_relativo = ?", (uid, pasta))
            bid = b[0]["id"] if b else None
        mapa = raizes()
        if uid is not None:
            mapa[uid] = alvo.raiz
        e = estado()
        with e.trava:
            plano = backup_mod.planejar(e.con, uid, bid, mapa)
        plano.pop("_fila", None)
        plano.pop("_fila_trancada", None)
        livre = espaco_livre(alvo.raiz, alvo.livre)
        plano.update(destino=caminhos.juntar(alvo.raiz, pasta).removeprefix("\\\\?\\"), livre=livre,
                     cabe=livre is None or plano["bytes_a_copiar"] + backup_mod.FOLGA_BYTES <= livre,
                     existente=bid is not None)
        return plano

    @app.post("/api/backup/iniciar")
    def iniciar_backup(pedido: PedidoBackup):
        alvo = disco_conectado(pedido.serial)
        pasta = pasta_de_backup(pedido.pasta)
        with trava_inicio:
            if backup_estado["progresso"].rodando:
                raise HTTPException(409, "Já tem um backup em andamento.")
            backup_estado["progresso"] = backup_mod.Progresso(rodando=True, fase="conferindo", inicio=time.time())
        try:
            return _iniciar_backup(alvo, pasta)
        except BaseException:
            backup_estado["progresso"].rodando = False
            raise

    VERIFICAR_POR_VEZ = 2 * 1024 ** 3      # backup automático: relê até 2 GB de cópias antigas por vez

    def _iniciar_backup(alvo, pasta: str, automatico: bool = False):
        e = estado()
        with e.trava:
            uid = cadastrar_unidade(e.con, alvo, None)
            e.con.execute("INSERT OR IGNORE INTO backups (unidade_id, caminho_relativo) VALUES (?, ?)", (uid, pasta))
            bid = e.con.execute("SELECT id FROM backups WHERE unidade_id = ? AND caminho_relativo = ?",
                                (uid, pasta)).fetchone()[0]
        e.motor.atualizar_unidades()
        mapa = raizes()
        mapa[uid] = alvo.raiz
        prog = backup_mod.Progresso(rodando=True, fase="conferindo", backup_id=bid, inicio=time.time(),
                                    destino=caminhos.juntar(alvo.raiz, pasta).removeprefix("\\\\?\\"))
        parar = threading.Event()
        backup_estado.update(progresso=prog, parar=parar)

        def rodar():
            con = conectar(e.pastas.arquivo_banco)
            try:
                r = backup_mod.executar(con, bid, uid, pasta, mapa, prog, parar, carregar_config(e.pastas))
                prog.mensagem = (f"{'Backup automático: ' if automatico else ''}{r['copiados']} arquivo(s) copiado(s)"
                                 + (f", {r['erros']} com problema" if r["erros"] else ""))
                if automatico:
                    # De pouco em pouco, relê as cópias mais antigas para achar alguma que estragou no disco.
                    v = backup_mod.verificar(con, bid, mapa[uid], prog, parar, VERIFICAR_POR_VEZ)
                    if v["quantas_estragadas"] or v["quantas_sumidas"]:
                        prog.mensagem += (f"; {v['quantas_estragadas']} cópia(s) estragada(s) e {v['quantas_sumidas']}"
                                          " sumida(s) — serão copiadas de novo")
                prog.fase = "pronto"
                log.info("Backup em %s: %s", prog.destino, r)
            except backup_mod.Cancelado:
                prog.fase = "cancelado"
                prog.mensagem = "Backup pausado. O que já foi copiado está guardado; dá para continuar depois."
            except Exception as erro:  # noqa: BLE001
                log.exception("Backup falhou")
                prog.fase = "erro"
                prog.mensagem = str(erro)
            finally:
                prog.rodando = False
                prog.fim = time.time()
                con.close()

        t = threading.Thread(target=rodar, name="backup-organizado", daemon=True)
        backup_estado["thread"] = t
        t.start()
        return prog.como_dict()

    @app.post("/api/backup/verificar")
    def verificar_backup(pedido: PedidoVerificar):
        """Relê TODAS as cópias de um backup e confere com os originais."""
        linhas = consultar("""SELECT b.*, u.serial FROM backups b JOIN unidades u ON u.id = b.unidade_id
                              WHERE b.id = ?""", (pedido.backup_id,))
        if not linhas:
            raise HTTPException(404, "Backup não encontrado.")
        dest = linhas[0]
        raiz = raizes().get(dest["unidade_id"])
        if not raiz:
            raise HTTPException(409, "Ligue o disco do backup para verificar.")
        with trava_inicio:
            if backup_estado["progresso"].rodando:
                raise HTTPException(409, "Já tem um backup em andamento.")
            prog = backup_mod.Progresso(rodando=True, fase="verificando", backup_id=dest["id"], inicio=time.time(),
                                        destino=caminhos.juntar(raiz, dest["caminho_relativo"]).removeprefix("\\\\?\\"))
            parar = threading.Event()
            backup_estado.update(progresso=prog, parar=parar)
        e = estado()

        def rodar():
            con = conectar(e.pastas.arquivo_banco)
            try:
                v = backup_mod.verificar(con, dest["id"], raiz, prog, parar)
                prog.fase = "pronto"
                if v["quantas_estragadas"] or v["quantas_sumidas"]:
                    prog.mensagem = (f"{v['boas']} cópias boas; {v['quantas_estragadas']} estragada(s) e "
                                     f"{v['quantas_sumidas']} sumida(s). Faça o backup de novo para refazê-las.")
                else:
                    prog.mensagem = f"Todas as {v['boas']} cópias conferidas estão perfeitas."
            except backup_mod.Cancelado:
                prog.fase, prog.mensagem = "cancelado", "Verificação interrompida."
            except Exception as erro:  # noqa: BLE001
                log.exception("Verificação do backup falhou")
                prog.fase, prog.mensagem = "erro", str(erro)
            finally:
                prog.rodando = False
                prog.fim = time.time()
                con.close()
        threading.Thread(target=rodar, name="verificar-backup", daemon=True).start()
        return prog.como_dict()

    @app.patch("/api/backup/destinos/{backup_id}")
    def mudar_destino_backup(backup_id: int, pedido: PedidoDestinoBackup):
        n = escrever(lambda con: con.execute("UPDATE backups SET automatico = ? WHERE id = ?",
                                             (1 if pedido.automatico else 0, backup_id)).rowcount)
        if not n:
            raise HTTPException(404, "Backup não encontrado.")
        return {"id": backup_id, "automatico": pedido.automatico}

    def backup_automatico() -> dict | None:
        """Se um disco de backup (com "automático" ligado) estiver conectado e houver algo novo,
        começa o backup sozinho. Chamado quando um HD chega e de tempos em tempos."""
        if backup_estado["progresso"].rodando:
            return None
        mapa = raizes()
        e = estado()
        for d in consultar("""SELECT b.*, u.serial FROM backups b JOIN unidades u ON u.id = b.unidade_id
                              WHERE b.automatico = 1 ORDER BY b.ultimo_em IS NOT NULL, b.ultimo_em"""):
            if d["unidade_id"] not in mapa:
                continue
            with e.trava:
                plano = backup_mod.planejar(e.con, d["unidade_id"], d["id"], mapa)
            antigas = consultar("""SELECT COUNT(*) AS n FROM arquivos WHERE backup_id = ? AND status = 'ok'
                                   AND (verificado_em IS NULL OR verificado_em < datetime('now', 'localtime', '-60 days'))""",
                                (d["id"],))[0]["n"]
            limite = (datetime.now() - timedelta(days=backup_mod.DIAS_ENTRE_BANCOS)).isoformat(timespec="seconds")
            banco_velho = not d["banco_em"] or d["banco_em"] < limite
            if not (plano["a_copiar"] or plano["copias_sumidas"] or antigas or banco_velho):
                continue
            alvo = next((u for u in e.detector() if u.serial == d["serial"]), None)
            if alvo is None:
                continue
            with trava_inicio:
                if backup_estado["progresso"].rodando:
                    return None
                backup_estado["progresso"] = backup_mod.Progresso(rodando=True, fase="conferindo", inicio=time.time())
            try:
                log.info("Backup automático em %s (%d novos)", alvo.raiz, plano["a_copiar"])
                return _iniciar_backup(alvo, d["caminho_relativo"], automatico=True)
            except BaseException:
                backup_estado["progresso"].rodando = False
                raise
        return None

    app.state.backup_automatico = backup_automatico

    # ------------------------------------------------------------------ importar do celular (iPhone e Android)

    celular_estado = {"progresso": celular_mod.Progresso(), "parar": threading.Event(), "lista": None,
                      "aparelho": None, "pendentes": []}

    def destino_importacao() -> dict:
        """Onde as fotos do celular vão parar: a pasta escolhida, ou "Fotos do celular" dentro da 1ª pasta
        do álbum que estiver conectada (assim entram no álbum na hora)."""
        e = estado()
        escolhida = carregar_config(e.pastas).get("pasta_importacao")
        mapa = raizes()
        if escolhida:
            return {"pasta": escolhida, "escolhida": True}
        for b in consultar("""SELECT b.unidade_id, b.caminho_relativo FROM bibliotecas b WHERE b.ativa = 1
                              ORDER BY b.caminho_relativo = '' DESC, b.id"""):
            raiz = mapa.get(b["unidade_id"])
            if raiz:
                base = caminhos.juntar(raiz, b["caminho_relativo"]) if b["caminho_relativo"] else raiz
                return {"pasta": os.path.join(base.removeprefix("\\\\?\\"), "Fotos do celular"), "escolhida": False}
        return {"pasta": str(Path.home() / "Pictures" / "Fotos do celular"), "escolhida": False}

    def aparelho_ou_erro(caminho: str) -> dict:
        try:
            lista = celular_mod.acesso().aparelhos()
        except Exception as erro:  # noqa: BLE001
            raise HTTPException(503, f"Não consegui procurar o celular: {erro}")
        ap = next((a for a in lista if a["caminho"] == caminho), None)
        if ap is None:
            raise HTTPException(404, "O celular não está mais conectado. Conecte e desbloqueie.")
        ap["tipo"] = celular_mod.tipo_de(ap["nome"])
        return ap

    @app.get("/api/celular/aparelhos")
    def aparelhos_conectados():
        try:
            lista = celular_mod.acesso().aparelhos()
        except Exception as erro:  # noqa: BLE001
            raise HTTPException(503, f"Não consegui procurar o celular: {erro}")
        for a in lista:
            a["tipo"] = celular_mod.tipo_de(a["nome"])
            a["ja_importados"] = consultar("SELECT COUNT(*) AS n FROM importados WHERE aparelho = ?",
                                           (a["nome"],))[0]["n"]
        return {"aparelhos": lista, "destino": destino_importacao(), "estado": celular_estado["progresso"].como_dict()}

    def comecar_celular(fase: str, ap: dict) -> tuple:
        with trava_inicio:
            if celular_estado["progresso"].rodando:
                raise HTTPException(409, "Já tem uma importação em andamento.")
            prog = celular_mod.Progresso(rodando=True, fase=fase, aparelho=ap["nome"], inicio=time.time())
            parar = threading.Event()
            celular_estado.update(progresso=prog, parar=parar)
        return prog, parar

    @app.post("/api/celular/analisar")
    def analisar_celular(pedido: PedidoCelular):
        """Lista o que tem no celular e quanto ainda não veio (em segundo plano: pode levar um minuto)."""
        ap = aparelho_ou_erro(pedido.caminho)
        prog, parar = comecar_celular("listando", ap)
        e = estado()

        def rodar():
            try:
                arquivos = celular_mod.acesso().arquivos(ap)
                with e.trava:
                    pendentes = celular_mod.novos(e.con, ap, arquivos)
                celular_estado.update(aparelho=ap, pendentes=pendentes)
                r = celular_mod.resumo(pendentes)
                prog.total, prog.bytes_total = r["arquivos"], r["bytes"]
                prog.mensagem = json.dumps({**r, "no_celular": len([a for a in arquivos if celular_mod.extensao(a["c"]) in celular_mod.EXT_MIDIA])})
                prog.fase = "analisado"
            except Exception as erro:  # noqa: BLE001
                log.exception("Falha ao listar o celular")
                prog.fase, prog.mensagem = "erro", str(erro)
            finally:
                prog.rodando = False
                prog.fim = time.time()
        threading.Thread(target=rodar, name="celular-analisar", daemon=True).start()
        return prog.como_dict()

    @app.post("/api/celular/importar")
    def importar_celular(pedido: PedidoCelular):
        """Copia o que ainda não veio (da última análise). Nada é apagado do celular."""
        ap = celular_estado.get("aparelho")
        if not ap or ap["caminho"] != pedido.caminho:
            raise HTTPException(409, "Analise o celular primeiro.")
        pendentes = list(celular_estado.get("pendentes") or [])
        if not pendentes:
            raise HTTPException(400, "Nada novo para importar.")
        destino = (pedido.destino or "").strip() or destino_importacao()["pasta"]
        if not os.path.isabs(destino) or "\x00" in destino:
            raise HTTPException(400, "Escolha uma pasta do PC (ex.: D:\\Fotos do celular).")
        try:
            os.makedirs(destino, exist_ok=True)
        except OSError as erro:
            raise HTTPException(400, f"Não consegui usar essa pasta: {erro}")
        if pedido.destino:
            config = carregar_config(estado().pastas)
            config["pasta_importacao"] = destino
            salvar_config(estado().pastas, config)
        prog, parar = comecar_celular("copiando", ap)
        prog.destino = destino
        e = estado()

        def rodar():
            con = conectar(e.pastas.arquivo_banco)
            try:
                criados = celular_mod.importar(con, celular_mod.acesso(), ap, pendentes, destino, prog, parar,
                                               lambda h: hash_conhecido(con, h))
                registrar_importados(criados, destino)
                celular_estado["pendentes"] = []
                prog.fase = "pronto"
                prog.mensagem = ((f"{prog.novos} {'foto ou vídeo novo guardado' if prog.novos == 1 else 'fotos e vídeos novos guardados'} em {destino}"
                                  if prog.novos else "Nenhuma foto nova")
                                 + (f"; {prog.ja_tinha} já {'estava' if prog.ja_tinha == 1 else 'estavam'} no álbum" if prog.ja_tinha else "")
                                 + (f"; {len(prog.erros)} não {'veio' if len(prog.erros) == 1 else 'vieram'} (tente de novo)" if prog.erros else ""))
                log.info("Importação do celular %s: %s", ap["nome"], prog.mensagem)
            except celular_mod.Cancelado:
                prog.fase, prog.mensagem = "cancelado", "Importação parada. O que já veio ficou guardado; dá para continuar."
            except Exception as erro:  # noqa: BLE001
                log.exception("Falha ao importar do celular")
                prog.fase, prog.mensagem = "erro", str(erro)
            finally:
                prog.rodando = False
                prog.fim = time.time()
                con.close()
        threading.Thread(target=rodar, name="celular-importar", daemon=True).start()
        return prog.como_dict()

    def hash_conhecido(con, h: str) -> bool:
        """Esta foto já está no álbum (ou você a excluiu para sempre)?"""
        return bool(con.execute(
            """SELECT 1 FROM midias m WHERE m.hash = ? AND EXISTS (SELECT 1 FROM arquivos a
               WHERE a.midia_id = m.id AND a.backup_id IS NULL)
               UNION SELECT 1 FROM exclusoes WHERE hash = ?""", (h, h)).fetchone())

    def registrar_importados(criados: list[str], destino: str) -> None:
        """Faz as fotos novas entrarem no álbum na hora (ou cria uma pasta do álbum para o destino)."""
        if not criados:
            return
        e = estado()
        destino_norm = os.path.normcase(os.path.abspath(destino))
        for u in e.detector():
            raiz = os.path.normcase(os.path.abspath(u.raiz))
            if not (destino_norm == raiz or destino_norm.startswith(raiz.rstrip("\\/") + os.sep)):
                continue
            with e.trava:
                uid = cadastrar_unidade(e.con, u, None)
                rel = os.path.relpath(os.path.abspath(destino), os.path.abspath(u.raiz)).replace("\\", "/")
                rel = "" if rel == "." else rel
                dentro = [b for b in e.con.execute(
                    "SELECT id, caminho_relativo FROM bibliotecas WHERE unidade_id = ? AND ativa = 1", (uid,))
                    if b["caminho_relativo"] == "" or rel == b["caminho_relativo"]
                    or rel.startswith(b["caminho_relativo"] + "/")]
                if dentro:
                    from galeria.varredura import atualizar_caminhos
                    atualizar_caminhos(e.con, uid, u.raiz, criados)
                else:
                    nome = "Fotos do celular"
                    e.con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, ?, ?)",
                                  (uid, rel, nome))
            e.motor.atualizar_unidades()
            e.motor._reconfigurar_vigia()
            if not dentro:
                bid = consultar("SELECT id FROM bibliotecas WHERE unidade_id = ? AND caminho_relativo = ?",
                                (uid, rel))[0]["id"]
                e.motor.enfileirar("varrer_biblioteca", {"biblioteca_id": bid}, prioridade=2)
            e.motor.enfileirar("processar_pendentes", {}, prioridade=2)
            return
        log.warning("Importação: %s não está em nenhum HD conhecido; as fotos ficaram lá, fora do álbum.", destino)

    @app.get("/api/celular/estado")
    def estado_celular():
        return celular_estado["progresso"].como_dict()

    @app.post("/api/celular/cancelar")
    def cancelar_celular():
        celular_estado["parar"].set()
        return celular_estado["progresso"].como_dict()

    # ------------------------------------------------------------------ IA (Etapa 7): busca por texto e parecidas

    ia_estado = {"download": ia.Download(), "resultados": {}}

    def _ler_busca(modelo: str, frase: str):
        import numpy as np
        try:
            linhas = consultar("SELECT vetor FROM ia_buscas WHERE modelo = ? AND frase = ?", (modelo, frase))
        except Exception:  # noqa: BLE001 (é só um atalho: sem ele a busca calcula de novo)
            return None
        return np.frombuffer(linhas[0]["vetor"], dtype=np.float32) if linhas else None

    def _guardar_busca(modelo: str, frase: str, vetor) -> None:
        import numpy as np

        def fazer(con):
            con.execute("""INSERT INTO ia_buscas (modelo, frase, vetor) VALUES (?, ?, ?)
                           ON CONFLICT (modelo, frase) DO UPDATE SET vetor = excluded.vetor""",
                        (modelo, frase, np.asarray(vetor, dtype=np.float32).tobytes()))
            con.execute("DELETE FROM ia_buscas WHERE rowid NOT IN (SELECT rowid FROM ia_buscas ORDER BY rowid DESC LIMIT 4000)")
        try:
            escrever(fazer)
        except Exception:  # noqa: BLE001
            log.debug("não guardei a busca", exc_info=True)

    for b in (ia.BUSCADOR, ia.BUSCADOR2):
        b.ler, b.guardar = _ler_busca, _guardar_busca

    def estado_ia() -> dict:
        e = estado()
        config = carregar_config(e.pastas)
        pronto = ia.modelo_pronto(config)
        with e.trava:
            c = ia.contar(e.con)
            cr = rostos_mod.contar(e.con)
            ct = texto_mod.contar(e.con)
            c2 = ia.contar(e.con, ia.CLIP2)
            cp, cd = detalhes_mod.contar(e.con), rostos_mod.contar_de_perto(e.con)
        try:
            from galeria.placa import PLACA
            onde = "placa de vídeo" if PLACA.existe() and config.get("ia_placa", True) and any(m["vale"] for m in PLACA.medidas.values()) \
                else "processador"
        except Exception:  # noqa: BLE001
            onde = None
        return {"ligada": bool(config.get("ia_ligada")), "pasta_modelos": str(ia.pasta_modelos(config)),
                "pasta_escolhida": bool((config.get("pasta_modelos") or "").strip()), "placa": config.get("ia_placa", True) is not False,
                "modelo": {"nome": ia.CLIP["nome"], "pronto": pronto, "bytes": ia.CLIP["bytes"]},
                "rostos_ligado": config.get("ia_rostos", True) is not False,
                "modelo_rostos": {"nome": ia.ROSTOS["nome"], "pronto": ia.modelo_pronto(config, ia.ROSTOS),
                                  "bytes": ia.ROSTOS["bytes"]},
                "texto_ligado": ia.texto_ligado(config),
                "modelo_texto": {"nome": "PP-OCRv5 (latin)", "pronto": ia.texto_pronto(config),
                                 "bytes": ia.TEXTO_DET["bytes"] + ia.TEXTO_REC["bytes"]},
                "textos": ct, "partes": cp, "de_perto": cd,
                "reforco_ligado": ia.reforco_ligado(config), "reforco": c2, "sozinha": config.get("ia_sozinha", True) is not False,
                "modelo_reforco": {"nome": ia.CLIP2["nome"], "pronto": ia.modelo_pronto(config, ia.CLIP2), "bytes": ia.CLIP2["bytes"]},
                "faltam_bytes": sum(m["bytes"] for m in ia.modelos_necessarios(config) if not ia.modelo_pronto(config, m)),
                "onde": onde, "fotos": c, "rostos": cr, "download": ia_estado["download"].como_dict()}

    @app.get("/api/ia")
    def ver_ia():
        return estado_ia()

    @app.patch("/api/ia")
    def mudar_ia(pedido: PedidoIA):
        e = estado()
        config = carregar_config(e.pastas)
        if pedido.pasta_modelos is not None:
            pasta = pedido.pasta_modelos.strip()
            if pasta and (not os.path.isabs(pasta) or "\x00" in pasta):
                raise HTTPException(400, "Escolha uma pasta do PC (ex.: D:\\AppFotos\\modelos).")
            if ia_estado["download"].rodando:
                raise HTTPException(409, "Espere o download terminar (ou cancele) para mudar a pasta.")
            config["pasta_modelos"] = pasta
            ia.BUSCADOR.soltar()
        if pedido.placa is not None:
            config["ia_placa"] = pedido.placa
            log.info("Placa de vídeo nas IAs: %s pela tela", "ligada" if pedido.placa else "desligada")
            if pedido.placa:
                e.motor.enfileirar("medir_placa", {}, prioridade=3)
        if pedido.ligada is not None:
            config["ia_ligada"] = pedido.ligada
            if not pedido.ligada:
                ia.BUSCADOR.soltar()
        if pedido.rostos is not None:
            config["ia_rostos"] = pedido.rostos
        if pedido.texto is not None:
            config["ia_texto"] = pedido.texto
        if pedido.reforco is not None:
            config["ia_reforco"] = pedido.reforco
            if not pedido.reforco:
                ia.BUSCADOR2.soltar()
        if pedido.sozinha is not None:
            config["ia_sozinha"] = pedido.sozinha
        salvar_config(e.pastas, config)
        if config.get("ia_ligada") and ia.texto_ligado(config) and ia.texto_pronto(config):
            e.motor.enfileirar("texto", {}, prioridade=-4)
        if config.get("ia_ligada") and ia.modelo_pronto(config):
            e.motor.enfileirar("ia", {}, prioridade=-2)
        if config.get("ia_ligada") and config.get("ia_rostos", True) is not False and ia.modelo_pronto(config, ia.ROSTOS):
            e.motor.enfileirar("rostos", {}, prioridade=-2)
        return estado_ia()

    @app.post("/api/ia/baixar")
    def baixar_modelos():
        e = estado()
        config = carregar_config(e.pastas)
        with trava_inicio:
            if ia_estado["download"].rodando:
                raise HTTPException(409, "O download já está em andamento.")
            d = ia.Download(rodando=True, fase="baixando", inicio=time.time())
            ia_estado["download"] = d

        def rodar():
            try:
                ia.baixar(config, d, ia.modelos_necessarios(config),
                          url_base=getattr(app.state, "ia_url_base", ia.URL_HF))
                d.fase, d.mensagem = "pronto", "Modelos baixados e conferidos."
                ia.BUSCADOR.soltar()
                def comecar():
                    if carregar_config(e.pastas).get("ia_ligada"):
                        e.motor.enfileirar("ia", {}, prioridade=-2)
                        e.motor.enfileirar("rostos", {}, prioridade=-2)
                        e.motor.enfileirar("texto", {}, prioridade=-4)
                comecar()
                if ia.reforco_ligado(config) and not ia.modelo_pronto(config, ia.CLIP2):
                    # O modelo grande vem por último: a IA já trabalha com o primeiro enquanto ele baixa.
                    d.fase, d.mensagem, d.inicio, d.bytes_feitos = "baixando", "Modelo grande da busca", time.time(), 0
                    ia.baixar(config, d, [ia.CLIP2], url_base=getattr(app.state, "ia_url_base", ia.URL_HF))
                    d.fase, d.mensagem = "pronto", "Modelos baixados e conferidos."
                    ia.BUSCADOR2.soltar()
                    comecar()
            except ia.Cancelado:
                d.fase, d.mensagem = "cancelado", "Download parado. Da próxima vez continua de onde parou."
            except Exception as erro:  # noqa: BLE001
                log.exception("Falha ao baixar os modelos de IA")
                d.fase = "erro"
                d.mensagem = (f"Não consegui baixar: {erro}. Confira a internet e tente de novo "
                              "(continua de onde parou).")
            finally:
                d.rodando = False
        threading.Thread(target=rodar, name="ia-baixar", daemon=True).start()
        return d.como_dict()

    def baixar_reforco_sozinho() -> None:
        """Com a IA ligada e espaço de sobra, o modelo grande baixa sem você precisar pedir."""
        config = carregar_config(estado().pastas)
        if (not config.get("ia_ligada") or not ia.modelo_pronto(config) or not ia.reforco_ligado(config)
                or ia.modelo_pronto(config, ia.CLIP2) or ia_estado["download"].rodando or ia_estado.get("cancelou")):
            return
        pasta = ia.pasta_modelos(config)
        livre = espaco_livre(str(pasta if pasta.exists() else pasta.parent), None)
        if livre is not None and livre < 12_000_000_000:
            log.info("IA: pouco espaço livre para o modelo grande (%.1f GB).", livre / 1e9)
            return
        log.info("IA: baixando o modelo grande da busca (~4,6 GB).")
        baixar_modelos()
    app.state.baixar_reforco_sozinho = baixar_reforco_sozinho

    @app.post("/api/ia/cancelar")
    def cancelar_download_ia():
        ia_estado["cancelou"] = True                 # não recomeça sozinho até abrir o app de novo
        ia_estado["download"].parar.set()
        return ia_estado["download"].como_dict()

    refinando: dict[str, str] = {}

    def vetor_do_reforco(config: dict, valor: str):
        """O vetor da busca no modelo grande. Se ele está fechado (abrir leva uns segundos), devolve None, abre em segundo
        plano e a tela pergunta de novo: a primeira resposta sai na hora, com o modelo rápido."""
        texto = ia.limpar_texto(valor, canonicalizar=False)[:200]
        ajuste = ia.ajuste_busca(config)
        try:
            return ia.vetor_da_busca(config, texto, ajuste, ia.BUSCADOR2, so_rapido=True)[0]
        except ia.NaoGuardada:
            pass
        except Exception:  # noqa: BLE001 (o modelo rápido já respondeu)
            log.warning("IA (modelo grande): falha na busca", exc_info=True)
            refinando[valor] = "falhou"
            return None
        if refinando.get(valor) is None:
            if len(refinando) > 200:
                refinando.clear()
            refinando[valor] = "abrindo"

            def abrir():
                try:
                    with ia.na_frente():
                        ia.vetor_da_busca(config, texto, ajuste, ia.BUSCADOR2)
                    refinando.pop(valor, None)
                except Exception:  # noqa: BLE001
                    log.warning("IA (modelo grande): não abriu", exc_info=True)
                    refinando[valor] = "falhou"
                    ia.BUSCADOR2.soltar()
            threading.Thread(target=abrir, name="ia-refinar", daemon=True).start()
        return None

    def resultados_ia(fonte: str, so_trancadas: bool = False) -> list[int]:
        """Ids da busca (mais parecida primeiro). Guarda as últimas buscas para a tela rolar sem recalcular.
        so_trancadas: compara só as da pasta trancada entre si (a busca de dentro dela)."""
        if fonte.startswith("item:"):              # item ensinado: funciona mesmo com a IA desligada depois
            return ids_do_item(item_ou_erro(fonte[5:])["id"])
        e = estado()
        config = carregar_config(e.pastas)
        if not config.get("ia_ligada"):
            raise HTTPException(409, "A busca usa a inteligência artificial: ligue em Ferramentas → Inteligência artificial.")
        tipo, _, valor = fonte.partition(":")
        clip_pronto = ia.modelo_pronto(config)
        if tipo == "busca" and not clip_pronto:
            # Sem o modelo da busca, ainda dá para achar pelo texto escrito nas fotos (Etapa 7.3).
            with e.trava:
                ids_texto = texto_mod.buscar(e.con, valor)
            if ids_texto:
                return ids_texto
        if not clip_pronto:
            raise HTTPException(409, "Baixe os modelos de IA em Ferramentas → Inteligência artificial.")
        with e.trava:
            detalhes_mod.PARTES_NA_MEMORIA.carregar(e.con)
            tem_reforco = ia.reforco_pronto(config) and len(ia.INDICE2.carregar(e.con)[0]) >= detalhes_mod.MINIMO
            assinatura = (tem_reforco and ia.INDICE2.assinatura, ia.INDICE.carregar(e.con) and ia.INDICE.assinatura, detalhes_mod.PARTES_NA_MEMORIA.assinatura, texto_mod.assinatura(e.con),
                          json.dumps(ia.ajuste_busca(config), sort_keys=True))
        cache = ia_estado["resultados"]
        vetor2 = None
        nela = None
        if so_trancadas:
            fonte = "trancada " + fonte                # guardada à parte: a busca comum nunca lê esta resposta
            nela = {r["id"] for r in consultar("SELECT id FROM midias WHERE trancada = 1 AND na_lixeira_em IS NULL")}
            assinatura = (*assinatura, hash(frozenset(nela)))
        if fonte in cache and cache[fonte][0] == assinatura:
            if not cache[fonte][2]:
                return cache[fonte][1]
            vetor2 = vetor_do_reforco(config, valor)        # a resposta rápida já saiu: o modelo grande ficou pronto?
            if vetor2 is None:
                if refinando.get(valor) == "falhou":        # fica a resposta do modelo rápido, e a tela para de esperar
                    cache[fonte] = (*cache[fonte][:2], False)
                return cache[fonte][1]
        falta_refinar = False
        if tipo in ("busca", "colecao"):
            texto = ia.limpar_texto(valor, canonicalizar=False)[:200]
            if not texto:
                raise HTTPException(400, "Escreva o que procurar.")
            ajuste = ia.ajuste_busca(config)
            try:
                with ia.na_frente():             # a leitura das fotos espera: o processador é todo da busca
                    vetor, _ = ia.vetor_da_busca(config, texto, ajuste)
            except Exception as erro:  # noqa: BLE001
                log.exception("IA: falha ao entender o texto")
                ia.BUSCADOR.soltar()                     # abre de novo na próxima busca
                raise HTTPException(500, f"A IA não conseguiu ler o texto: {erro}")
            with e.trava:
                ids_todos, notas = ia.INDICE.todas_as_notas(e.con, vetor)
                inteira = float(notas.max()) if len(notas) else None
                notas = detalhes_mod.notas_da_busca(e.con, ids_todos, notas, vetor)
                ids2, matriz2 = ia.INDICE2.carregar(e.con) if tem_reforco else ((), None)
            if tem_reforco:
                vetor2 = vetor2 if vetor2 is not None else vetor_do_reforco(config, valor)
                falta_refinar = vetor2 is None and refinando.get(valor) != "falhou"
                if vetor2 is not None:
                    notas = detalhes_mod.somar_reforco(ids_todos, notas, ids2, matriz2 @ vetor2.astype("float32"))
            with e.trava:
                ids_texto = texto_mod.buscar(e.con, valor) if tipo == "busca" else []      # (coleção: só o que aparece)
            # Fotos com essas palavras ESCRITAS (prints, documentos) vêm primeiro; depois as que a IA acha que
            # mostram aquilo (só as que se destacam da biblioteca).
            maximo, dentro = ia.MAX_RESULTADOS, None
            if nela is not None:
                import numpy as np
                dentro = np.isin(np.asarray(ids_todos), np.fromiter(nela, dtype=np.int64, count=len(nela)))
                inteira, maximo = None, 4 * maximo
                ids_texto = [i for i in ids_texto if i in nela]
            ja = set(ids_texto)
            ids = ids_texto + [i for i in ia.cortar_busca(ids_todos, notas, ajuste, maximo, inteira, dentro) if i not in ja]
        elif tipo == "parecidas" and valor.isdigit() and int(valor) < 2 ** 63:
            with e.trava:
                linha = e.con.execute("SELECT vetor FROM ia_vetores WHERE midia_id = ? AND modelo = ? AND vetor IS NOT NULL",
                                      (int(valor), ia.CLIP["nome"])).fetchone()
                if linha is None:
                    raise HTTPException(404, "A IA ainda não leu esta foto.")
                import numpy as np
                vetor = np.frombuffer(linha[0], dtype=np.float16).astype(np.float32)
                prox = ia.INDICE.mais_proximas(e.con, vetor, ia.MAX_PARECIDAS)
            ids = [i for i, nota in prox if nota >= ia.MINIMO_PARECIDA or i == int(valor)]
        else:
            raise HTTPException(400, "Busca inválida.")
        if len(cache) > 100:
            cache.pop(next(iter(cache)))
        cache[fonte] = (assinatura, ids, falta_refinar)
        return ids

    @app.post("/api/busca/preparar")
    def preparar_busca():
        """Clicou na caixa de busca: abre o modelo de texto enquanto a pessoa escreve."""
        config = carregar_config(estado().pastas)
        if not config.get("ia_ligada") or not ia.modelo_pronto(config):
            return {"ok": True}
        abrir_estes = [b for b in (ia.BUSCADOR, ia.BUSCADOR2) if b.textual is None and (b is ia.BUSCADOR or ia.reforco_pronto(config))]
        if not abrir_estes or ia_estado.get("abrindo"):
            return {"ok": True}
        ia_estado["abrindo"] = True

        def abrir():
            try:
                with ia.na_frente():
                    for b in abrir_estes:
                        b.preparar(config)
            except Exception:  # noqa: BLE001 (a busca em si mostra o erro)
                log.warning("IA: não consegui abrir o modelo de texto antes da hora", exc_info=True)
            finally:
                ia_estado["abrindo"] = False
        threading.Thread(target=abrir, name="ia-preparar", daemon=True).start()
        return {"ok": True}

    @app.get("/api/busca")
    def buscar(q: str):
        """Resumo da busca (a tela mostra as fotos pela linha do tempo com fonte "busca:<texto>").
        Também devolve as pessoas cujo nome bate com o texto (ex.: "ana" -> Ana Paula)."""
        alvo = _sem_acento(q)
        pessoas = [p for p in listar_pessoas_visiveis() if p["nome"] and alvo and alvo in _sem_acento(p["nome"])][:8]
        for p in pessoas:      # "Ana" ou "Ana Paula" -> é a pessoa (a tela mostra as fotos dela em vez da busca)
            nome = _sem_acento(p["nome"])
            p["exata"] = alvo == nome or alvo == nome.split(" ")[0]
        exatas = [p for p in pessoas if p["exata"]]
        locais = ferramentas_v14.cidades(q, 8)
        achados = [i for i in listar_itens() if alvo and alvo in _sem_acento(i["nome"])][:8]
        item = next((i for i in achados if _sem_acento(i["nome"]) == alvo), None)
        if len(exatas) == 1:
            return {"q": q, "total": exatas[0]["fotos"], "fotos": None, "pessoas": pessoas, "pessoa": exatas[0], "itens": achados, "lugares": locais}
        if item:                                    # "minha moto" -> as fotos do item que você ensinou
            return {"q": q, "total": item["fotos"], "fotos": None, "pessoas": pessoas, "itens": achados, "item": item, "lugares": locais}
        try:
            ids = resultados_ia("busca:" + q)
        except HTTPException as erro:
            if (pessoas or achados or locais) and erro.status_code == 409:      # sem IA, o nome da pessoa ainda acha as fotos dela
                return {"q": q, "total": 0, "fotos": None, "pessoas": pessoas, "itens": achados, "sem_ia": erro.detail, "lugares": locais}
            raise
        e = estado()
        with e.trava:
            c = ia.contar(e.con)
            ids_texto = texto_mod.buscar(e.con, q)
        no_texto = len(consultar(
            f"SELECT 1 FROM midias m WHERE {organizacao.BASE} AND {organizacao.SEM_LIXEIRA} "
            "AND m.id IN (SELECT value FROM json_each(?))", (json.dumps(ids_texto),))) if ids_texto else 0
        guardado = ia_estado["resultados"].get("busca:" + q)
        return {"q": q, "refinando": bool(guardado and guardado[2]), "no_texto": no_texto, "total": len(consultar(
            f"SELECT 1 FROM midias m WHERE {organizacao.BASE} AND {organizacao.SEM_LIXEIRA} "
            "AND m.id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))), "fotos": c, "pessoas": pessoas, "itens": achados, "lugares": locais}

    # ------------------------------------------------------------------ o que a IA faz sozinha (v0.13.0)

    @app.get("/api/colecoes")
    def colecoes():
        """As coleções que a IA montou. Devolve o que já está pronto e, se algo mudou, refaz em segundo plano."""
        config = carregar_config(estado().pastas)
        prontas = consultar(f"""SELECT c.nome, c.frase, c.fotos, c.capa FROM ia_colecoes c JOIN midias m ON m.id = c.capa
                               WHERE m.na_lixeira_em IS NULL AND m.trancada = 0 AND {organizacao.LIMPA} ORDER BY c.posicao""")
        if config.get("ia_ligada") and ia.modelo_pronto(config) and not ia_estado.get("colecoes_rodando"):
            e = estado()
            with e.trava:
                marca = (len(ia.INDICE.carregar(e.con)[0]) // 200, len(ia.INDICE2.carregar(e.con)[0]) // 1000,
                         len(detalhes_mod.PARTES_NA_MEMORIA.carregar(e.con)[0]) // 1000, ia.reforco_pronto(config),
                         e.con.execute("SELECT COUNT(*), SUM(fora) FROM privacidade").fetchone()[:])
            if marca != ia_estado.get("colecoes_marca"):
                ia_estado["colecoes_rodando"] = True
                threading.Thread(target=refazer_colecoes, args=(config, marca), name="ia-colecoes", daemon=True).start()
        return {"colecoes": prontas}

    def refazer_colecoes(config: dict, marca) -> None:
        try:
            achadas, falta = [], False
            for nome, frase in ia.COLECOES:
                try:                                    # só com o que já está guardado: não abre o modelo à toa
                    vetor, _ = ia.vetor_da_busca(config, frase, ia.ajuste_busca(config), so_rapido=True)
                except ia.NaoGuardada:
                    falta = True
                    continue
                with estado().trava:
                    _, notas = ia.INDICE.todas_as_notas(estado().con, vetor)
                if not len(notas) or float(notas.max()) < ia.NOTA_COLECAO:      # nem a melhor convence: não inventa coleção
                    continue
                ids = so_visiveis(resultados_ia("colecao:" + frase))
                if len(ids) >= 8:
                    limpas = {r["id"] for r in consultar(f"SELECT m.id FROM midias m WHERE {organizacao.LIMPA} AND m.id IN (SELECT value FROM json_each(?))",
                                                         (json.dumps(ids),))}
                    capa = next((i for i in ids if i in limpas), None)          # a capa nunca é uma íntima
                    if capa is not None:
                        achadas.append((nome, frase, len(ids), capa))
            achadas.sort(key=lambda c: -c[2])

            def gravar(con):
                con.execute("DELETE FROM ia_colecoes")
                con.executemany("INSERT INTO ia_colecoes (nome, frase, fotos, capa, posicao) VALUES (?, ?, ?, ?, ?)",
                                [(*c, k) for k, c in enumerate(achadas)])
            escrever(gravar)
            ia_estado["colecoes_marca"] = None if falta else marca
        except Exception:  # noqa: BLE001
            log.exception("IA: falha ao montar as coleções")
            ia_estado["colecoes_marca"] = marca
        finally:
            ia_estado["colecoes_rodando"] = False

    @app.get("/api/ia/acoes")
    def acoes_da_ia():
        """O diário: pessoas repetidas que a IA juntou sem perguntar."""
        linhas = consultar("""SELECT a.id, a.pessoa_id, a.feito_em, a.dados, p.nome FROM ia_acoes a JOIN pessoas p ON p.id = a.pessoa_id
                              WHERE a.desfeita = 0 AND a.tipo = 'juntou' ORDER BY a.id DESC LIMIT 100""")
        for x in linhas:
            d = json.loads(x.pop("dados"))
            x["quantos"], x["rostos"] = len(d["rostos"]), d["rostos"][:4]
        with estado().trava:
            limiar = rostos_mod.limiar_aprendido(estado().con)
        return {"acoes": linhas, "limiar_rosto": limiar, "limiar_padrao": rostos_mod.LIMIAR}

    @app.post("/api/ia/acoes/{acao_id}/desfazer")
    def desfazer_acao_da_ia(acao_id: int):
        nova = escrever(lambda con: rostos_mod.desfazer_acao(con, acao_id))
        if nova is None:
            raise HTTPException(404, "Isso já foi desfeito ou mudou depois.")
        return {"id": nova}

    # ------------------------------------------------------------------ fotos quase iguais (Etapa 7.4, v0.13.0)

    def grupos_iguais() -> list[dict]:
        e = estado()
        with e.trava:
            return iguais_mod.grupos(e.con)

    @app.get("/api/iguais/resumo")
    def resumo_iguais():
        g = grupos_iguais()
        return {"grupos": len(g), "a_mais": sum(len(x["fotos"]) - 1 for x in g),
                "bytes": sum(f["tamanho"] for x in g for f in x["fotos"] if f["certa"])}

    @app.get("/api/iguais")
    def listar_iguais(limite: int = 40, deslocamento: int = 0):
        g = grupos_iguais()
        ini = max(0, deslocamento)
        pagina = g[ini:ini + max(1, min(limite, 200))]
        e = estado()
        for x in pagina:
            for f in x["fotos"]:
                with e.trava:
                    a = e.con.execute("""SELECT a.caminho_relativo, COALESCE(u.apelido, u.rotulo, 'HD') FROM arquivos a
                                         JOIN unidades u ON u.id = a.unidade_id WHERE a.midia_id = ? ORDER BY a.status = 'ok' DESC, a.id
                                         LIMIT 1""", (f["id"],)).fetchone()
                f["caminho"], f["hd"] = (a[0], a[1]) if a else ("", "")
        return {"total": len(g), "grupos": pagina}

    @app.post("/api/iguais/limpar")
    def limpar_iguais(pedido: PedidoIguais):
        """Fica a melhor; as outras vão para a lixeira DO APP (30 dias para voltar). Sem confirmar, só diz o que faria."""
        g = grupos_iguais()
        if pedido.todas:
            planos = [(x["fotos"][0]["id"], [f["id"] for f in x["fotos"] if f["certa"]]) for x in g]
        else:
            x = next((x for x in g if pedido.melhor in {f["id"] for f in x["fotos"]}), None)
            if x is None:
                raise HTTPException(404, "Este grupo mudou. Atualize a tela.")
            do_grupo = {f["id"] for f in x["fotos"]}
            planos = [(pedido.melhor, [i for i in dict.fromkeys(pedido.ids) if i in do_grupo and i != pedido.melhor])]
        tamanhos = {f["id"]: f["tamanho"] for x in g for f in x["fotos"]}
        saem = [i for _, outras in planos for i in outras]
        resposta = {"para_olhar": sum(any(not f["melhor"] and not f["certa"] for f in x["fotos"]) for x in g), "fotos": len(saem), "bytes": sum(tamanhos[i] for i in saem), "ids": saem}
        if not pedido.confirmar or not saem:
            return resposta

        def fazer(con):
            for melhor, outras in planos:
                if outras:
                    iguais_mod.passar_para_a_melhor(con, melhor, outras)
            return organizacao.aplicar_acao(con, saem, "lixeira")
        resposta["feitas"] = escrever(fazer)
        estado().motor.enfileirar("momentos", {})
        return resposta

    @app.post("/api/iguais/nao")
    def nao_sao_iguais(pedido: PedidoIguais):
        if not pedido.ids or len(pedido.ids) > 500:
            raise HTTPException(400, "Escolha as fotos do grupo.")
        return {"mudou": escrever(lambda con: iguais_mod.nao_sao_iguais(con, conferir_ids(pedido.ids)))}

    # ------------------------------------------------------------------ segundo plano (v0.13.0)

    def estado_segundo_plano() -> dict:
        config = carregar_config(estado().pastas)
        b = getattr(app.state, "bandeja", None)
        return {"ligado": config.get("segundo_plano", True) is not False, "com_windows": bool(config.get("abrir_com_windows")),
                "icone": bool(b and b.viva), "windows": sys.platform == "win32"}

    @app.get("/api/segundo-plano")
    def ver_segundo_plano():
        return estado_segundo_plano()

    @app.patch("/api/segundo-plano")
    def mudar_segundo_plano(pedido: PedidoSegundoPlano):
        config = carregar_config(estado().pastas)
        if pedido.ligado is not None:
            config["segundo_plano"] = pedido.ligado
        if pedido.com_windows is not None:
            ajustar = getattr(app.state, "abrir_com_windows", None)
            if ajustar is not None and not ajustar(pedido.com_windows):
                raise HTTPException(500, "O Windows não deixou mudar isso agora. Tente de novo.")
            config["abrir_com_windows"] = pedido.com_windows
        salvar_config(estado().pastas, config)
        return estado_segundo_plano()

    # ------------------------------------------------------------------ itens ensinados (v0.10.0)

    def item_ou_erro(item_id) -> dict:
        texto = str(item_id)
        if not (texto.isascii() and texto.isdigit()) or not 0 < int(texto) < 2 ** 63:
            raise HTTPException(404, "Item não encontrado.")
        linhas = consultar("SELECT id, nome FROM itens WHERE id = ?", (int(texto),))
        if not linhas:
            raise HTTPException(404, "Item não encontrado.")
        return linhas[0]

    def resultado_do_item(item_id: int) -> dict:
        e = estado()
        with e.trava:
            return itens_mod.resultado(e.con, item_id)

    def ids_do_item(item_id: int) -> list[int]:
        r = resultado_do_item(item_id)
        return r["confirmadas"] + r["auto"]

    def so_visiveis(ids: list[int]) -> list[int]:
        """Tira lixeira, pasta trancada e arquivos que saíram do app, mantendo a ordem."""
        if not ids:
            return []
        ok = {r["id"] for r in consultar(f"SELECT m.id FROM midias m WHERE {VISIVEL} AND m.id IN (SELECT value FROM json_each(?))",
                                         (json.dumps(ids),))}
        return [i for i in ids if i in ok]

    def info_do_item(item: dict) -> dict:
        r = resultado_do_item(item["id"])
        confirmadas, auto = so_visiveis(r["confirmadas"]), so_visiveis(r["auto"])
        todas = confirmadas + auto
        return {"id": item["id"], "nome": item["nome"], "fotos": len(todas), "confirmadas": len(confirmadas),
                "automaticas": len(auto), "duvidas": len(so_visiveis(r["duvidas"])), "talvez": len(so_visiveis(r["talvez"])), "exemplos": len(r["confirmadas"]),
                "exemplos_lidos": r["lidos"], "minimo": itens_mod.MINIMO_EXEMPLOS, "capa": todas[0] if todas else None}

    def listar_itens() -> list[dict]:
        e = estado()
        with e.trava:
            return [dict(i) for i in lembrar(e.con, "itens", lambda: [
                info_do_item(i) for i in consultar("SELECT id, nome FROM itens ORDER BY nome COLLATE NOCASE")])]

    def nome_do_item(nome: str) -> str:
        limpo = re.sub(r"\s+", " ", nome or "").strip()[:60]
        if not limpo:
            raise HTTPException(400, "Dê um nome ao item (ex.: Minha moto).")
        return limpo

    def item_com_nome(nome: str, menos: int = 0) -> dict | None:
        return next((i for i in consultar("SELECT id, nome FROM itens WHERE id != ?", (menos,))
                     if _sem_acento(i["nome"]) == _sem_acento(nome)), None)

    def conferir_ids(ids: list[int]) -> list[int]:
        if any(not 0 < i < 2 ** 63 for i in ids):
            raise HTTPException(400, "Foto inválida.")
        return ids

    @app.get("/api/itens")
    def itens():
        return {"itens": listar_itens()}

    @app.post("/api/itens")
    def ensinar_item(pedido: PedidoItem):
        """Cria o item (ou usa o que já tem esse nome) e guarda as fotos como exemplos."""
        nome, ids = nome_do_item(pedido.nome), conferir_ids(pedido.ids)
        igual = item_com_nome(nome)

        def fazer(con):
            iid = igual["id"] if igual else con.execute("INSERT INTO itens (nome) VALUES (?)", (nome,)).lastrowid
            itens_mod.responder(con, iid, ids, True)
            return iid
        return info_do_item(item_ou_erro(escrever(fazer)))

    @app.get("/api/itens/{item_id}")
    def item(item_id: int):
        return info_do_item(item_ou_erro(item_id))

    @app.patch("/api/itens/{item_id}")
    def renomear_item(item_id: int, pedido: PedidoItem):
        item_ou_erro(item_id)
        nome = nome_do_item(pedido.nome)
        if item_com_nome(nome, item_id):
            raise HTTPException(409, f"Já existe um item chamado {nome}.")
        escrever(lambda con: con.execute("UPDATE itens SET nome = ? WHERE id = ?", (nome, item_id)))
        return info_do_item(item_ou_erro(item_id))

    @app.delete("/api/itens/{item_id}")
    def apagar_item(item_id: int):
        item_ou_erro(item_id)
        escrever(lambda con: con.execute("DELETE FROM itens WHERE id = ?", (item_id,)))
        return {"ok": True}

    @app.post("/api/itens/{item_id}/responder")
    def responder_item(item_id: int, pedido: PedidoResposta):
        item_ou_erro(item_id)
        ids = conferir_ids(pedido.ids)
        return {"mudou": escrever(lambda con: itens_mod.responder(con, item_id, ids, pedido.sim, pedido.talvez))}

    @app.get("/api/itens/{item_id}/duvidas")
    def duvidas_do_item(item_id: int, n: int = 12, talvez: bool = False):
        """talvez=true: as que você marcou com "?" para olhar com calma."""
        item_ou_erro(item_id)
        r = resultado_do_item(item_id)
        guardadas = so_visiveis(r["talvez"])
        ids = guardadas if talvez else so_visiveis(r["duvidas"])
        return {"total": len(ids), "talvez": len(guardadas), "fila": [{"id": i, "midia_id": i} for i in ids[:max(1, min(n, 100))]]}

    @app.get("/api/pessoas/{pessoa_id}/duvidas")
    def duvidas_da_pessoa(pessoa_id: int, n: int = 12, talvez: bool = False):
        pessoa_ou_erro(pessoa_id)
        e = estado()
        with e.trava:
            guardadas = rostos_mod.em_duvida(e.con, pessoa_id)
            fila = guardadas if talvez else rostos_mod.duvidas(e.con, pessoa_id)
        ok = set(so_visiveis([f["midia_id"] for f in fila + guardadas]))
        fila = [{"id": f["rosto_id"], "midia_id": f["midia_id"]} for f in fila if f["midia_id"] in ok]
        return {"total": len(fila), "talvez": sum(g["midia_id"] in ok for g in guardadas), "fila": fila[:max(1, min(n, 100))]}

    @app.post("/api/pessoas/{pessoa_id}/responder")
    def responder_pessoa(pessoa_id: int, pedido: PedidoResposta):
        """"É" / "não é" para rostos (ids = rostos)."""
        pessoa_ou_erro(pessoa_id)
        ids = conferir_ids(pedido.ids)
        mudou = escrever(lambda con: sum(rostos_mod.responder(con, pessoa_id, i, pedido.sim, pedido.talvez) for i in ids))
        if mudou and pedido.sim:
            estado().motor.enfileirar("agrupar_rostos", {}, prioridade=-2)   # o exemplo novo pode achar outros
        return {"mudou": mudou}

    # ------------------------------------------------------------------ a mesma pessoa separada em duas (v0.11.0)

    def resumo_pessoa(p: dict) -> dict:
        e = estado()
        with e.trava:
            return {**p, "rostos": rostos_mod.melhores(e.con, p["id"])}

    @app.get("/api/pessoas/parecidas")
    def pessoas_parecidas(n: int = 12, talvez: bool = False):
        """Pares que podem ser a mesma pessoa. "a" é a que fica (com nome, ou a que tem mais fotos)."""
        e = estado()
        with e.trava:
            guardados = [{"a": r[0], "b": r[1]} for r in e.con.execute(
                "SELECT a, b FROM pessoas_diferentes WHERE talvez = 1 ORDER BY rowid")]
            pares = guardados if talvez else rostos_mod.pares_parecidos(e.con)
        vis = {p["id"]: p for p in listar_pessoas_visiveis()}
        pares = [p for p in pares if p["a"] in vis and p["b"] in vis]
        fila = []
        for p in pares[:max(0, min(n, 50))]:
            a, b = sorted((vis[p["a"]], vis[p["b"]]), key=lambda x: (x["nome"] is None, -x["fotos"]))
            fila.append({"a": resumo_pessoa(a), "b": resumo_pessoa(b)})
        return {"total": len(pares), "talvez": sum(g["a"] in vis and g["b"] in vis for g in guardados), "fila": fila}

    @app.post("/api/pessoas/parecidas/resposta")
    def responder_parecidas(pedido: PedidoPar):
        pessoa_ou_erro(pedido.a)
        pessoa_ou_erro(pedido.b)
        if pedido.a == pedido.b or pedido.resposta not in ("nao", "talvez", "desfazer"):
            raise HTTPException(400, "Resposta inválida.")
        valor = {"nao": False, "talvez": True, "desfazer": None}[pedido.resposta]
        escrever(lambda con: rostos_mod.responder_par(con, pedido.a, pedido.b, valor))
        return {"ok": True}

    @app.post("/api/pessoas/{pessoa_id}/separar")
    def separar_pessoa(pessoa_id: int, pedido: PedidoSeparar):
        """Desfaz uma junção: esses rostos voltam a ser uma pessoa à parte."""
        pessoa_ou_erro(pessoa_id)
        nova = escrever(lambda con: rostos_mod.separar(con, pessoa_id, conferir_ids(pedido.rostos), pedido.nome))
        if nova is None:
            raise HTTPException(404, "Esses rostos não estão mais nesta pessoa.")
        return {"id": nova}

    @app.get("/api/pessoas/{pessoa_id}/rostos")
    def rostos_da_pessoa(pessoa_id: int, n: int = 6):
        return {"rostos": resumo_pessoa({"id": pessoa_ou_erro(pessoa_id)["id"]})["rostos"][:max(1, min(n, 6))]}

    def marcar_pessoa(pessoa_id: int | None, pedido: PedidoFotosPessoa) -> dict:
        ids = so_visiveis(conferir_ids(pedido.ids))
        nome = re.sub(r"\s+", " ", pedido.nome or "").strip()[:60]
        if pessoa_id is None and not nome:
            raise HTTPException(400, "Diga quem é.")
        if pessoa_id is None:
            pessoa_id = next((p["id"] for p in consultar("SELECT id, nome FROM pessoas WHERE nome IS NOT NULL")
                              if _sem_acento(p["nome"]) == _sem_acento(nome)), None)
        if not ids:
            raise HTTPException(400, "Nenhuma foto escolhida.")

        def fazer(con):
            alvo = pessoa_id or con.execute("INSERT INTO pessoas (nome) VALUES (?)", (nome,)).lastrowid
            if pedido.tirar_de and pedido.tirar_de != alvo:
                # "Não é a Ana, é a Bia": o rosto que era da Ana nesta foto é exatamente o da Bia.
                for m in ids:
                    for (r,) in con.execute("SELECT id FROM rostos WHERE midia_id = ? AND pessoa_id = ?", (m, pedido.tirar_de)).fetchall():
                        if rostos_mod.responder(con, pedido.tirar_de, r, False):
                            rostos_mod.responder(con, alvo, r, True)
                rostos_mod.limpar_pessoas_vazias(con)
            return alvo, rostos_mod.marcar_fotos(con, alvo, ids, pedido.sim)
        alvo, resumo = escrever(fazer)
        estado().motor.enfileirar("agrupar_rostos", {}, prioridade=-2)
        return {"id": alvo, **resumo}

    @app.post("/api/pessoas/marcar")
    def marcar_pessoa_nova(pedido: PedidoFotosPessoa):
        return marcar_pessoa(None, pedido)

    @app.post("/api/pessoas/{pessoa_id}/fotos")
    def marcar_fotos_da_pessoa(pessoa_id: int, pedido: PedidoFotosPessoa):
        pessoa_ou_erro(pessoa_id)
        return marcar_pessoa(pessoa_id, pedido)

    @app.get("/api/midias/{midia_id}/em-volta")
    def em_volta(midia_id: int, n: int = 10):
        """Fotos tiradas até 15 minutos antes ou depois: ajudam a reconhecer quem é."""
        buscar_midia(midia_id)
        return {"ids": [r["id"] for r in consultar(
            f"""SELECT m.id FROM midias m JOIN midias o ON o.id = ?
                WHERE m.id != o.id AND {VISIVEL} AND m.miniatura_status = 'ok'
                  AND m.data_local BETWEEN strftime('%Y-%m-%dT%H:%M:%S', o.data_local, '-15 minutes')
                                       AND strftime('%Y-%m-%dT%H:%M:%S', o.data_local, '+15 minutes')
                ORDER BY ABS(julianday(m.data_local) - julianday(o.data_local)) LIMIT ?""", (midia_id, max(1, min(n, 30))))]}

    # ------------------------------------------------------------------ pessoas (Etapa 7.2)

    def _sem_acento(texto: str) -> str:
        import unicodedata
        t = unicodedata.normalize("NFKD", (texto or "").strip().lower())
        return "".join(ch for ch in t if not unicodedata.combining(ch))

    VISIVEL = f"{organizacao.BASE} AND {organizacao.SEM_LIXEIRA}"

    def listar_pessoas_visiveis(ocultas: bool = False, so: int | None = None) -> list[dict]:
        """Pessoas com pelo menos uma foto visível (fora da lixeira e da pasta trancada), com a quantidade de fotos
        e o rosto da capa (o escolhido, ou o maior e mais nítido). Somado aqui em Python: 80 mil rostos em ~0,1 s."""
        e = estado()
        filtro_pessoa = "AND r.pessoa_id = ?" if so else ""
        with e.trava:
            pessoas_ = {r["id"]: dict(r) for r in e.con.execute(
                f"SELECT id, nome, oculta, capa_rosto_id FROM pessoas {'WHERE id = ?' if so else ''}", (so,) if so else ())}
            linhas = e.con.execute(
                f"""SELECT r.id, r.pessoa_id, r.midia_id, COALESCE(r.nota, 0) * r.w * r.h AS q
                    FROM rostos r JOIN midias m ON m.id = r.midia_id
                    WHERE r.pessoa_id IS NOT NULL {filtro_pessoa} AND {VISIVEL}""", (so,) if so else ()).fetchall()
        fotos: dict[int, set] = {}
        melhor: dict[int, tuple] = {}
        capa_ok: set = set()
        for rid, pid, mid, q in linhas:
            p = pessoas_.get(pid)
            if p is None:
                continue
            fotos.setdefault(pid, set()).add(mid)
            if rid == p["capa_rosto_id"]:
                capa_ok.add(pid)
            if pid not in melhor or q > melhor[pid][0]:
                melhor[pid] = (q, rid)
        saida = []
        for pid, mids in fotos.items():
            p = pessoas_[pid]
            if p["oculta"] and not ocultas:
                continue
            saida.append({"id": pid, "nome": p["nome"], "oculta": p["oculta"], "fotos": len(mids),
                          "capa": p["capa_rosto_id"] if pid in capa_ok else melhor[pid][1]})
        saida.sort(key=lambda x: (x["nome"] is None, -x["fotos"], x["id"]))
        return saida

    def pessoa_ou_erro(pessoa_id: int) -> dict:
        if not 0 < pessoa_id < 2 ** 63:
            raise HTTPException(404, "Pessoa não encontrada.")
        linhas = consultar("SELECT * FROM pessoas WHERE id = ?", (pessoa_id,))
        if not linhas:
            raise HTTPException(404, "Pessoa não encontrada.")
        return linhas[0]

    @app.get("/api/pessoas")
    def pessoas(ocultas: bool = False):
        todas = listar_pessoas_visiveis(True)
        lista = todas if ocultas else [p for p in todas if not p["oculta"]]
        total_ocultas = None if ocultas else sum(1 for p in todas if p["oculta"])
        e = estado()
        with e.trava:
            c = rostos_mod.contar(e.con)
        return {"pessoas": lista, "ocultas": total_ocultas, "leitura": c}

    @app.get("/api/pessoas/{pessoa_id}")
    def pessoa(pessoa_id: int):
        p = pessoa_ou_erro(pessoa_id)
        info = next(iter(listar_pessoas_visiveis(True, so=pessoa_id)), None)
        return {**p, "fotos": info["fotos"] if info else 0, "capa": info["capa"] if info else None}

    @app.patch("/api/pessoas/{pessoa_id}")
    def mudar_pessoa(pessoa_id: int, pedido: PedidoPessoa):
        pessoa_ou_erro(pessoa_id)
        if pedido.nome is not None:
            nome = re.sub(r"\s+", " ", pedido.nome).strip()[:60] or None
            if nome:
                igual = next((p for p in consultar("SELECT id, nome FROM pessoas WHERE id != ? AND nome IS NOT NULL",
                                                   (pessoa_id,)) if _sem_acento(p["nome"]) == _sem_acento(nome)), None)
                if igual and not pedido.juntar_se_existir:
                    raise HTTPException(409, {"mensagem": f"Já existe {igual['nome']}. Juntar as duas?", "outra": igual["id"],
                                              "nome": igual["nome"]})
                if igual:
                    juntar(igual["id"], pessoa_id)
                    return {"juntou_em": igual["id"]}
            escrever(lambda con: con.execute("UPDATE pessoas SET nome = ? WHERE id = ?", (nome, pessoa_id)))
        if pedido.oculta is not None:
            escrever(lambda con: con.execute("UPDATE pessoas SET oculta = ? WHERE id = ?", (1 if pedido.oculta else 0, pessoa_id)))
        if pedido.capa_rosto_id is not None:
            if not consultar("SELECT 1 FROM rostos WHERE id = ? AND pessoa_id = ?", (pedido.capa_rosto_id, pessoa_id)):
                raise HTTPException(400, "Esse rosto não é dessa pessoa.")
            escrever(lambda con: con.execute("UPDATE pessoas SET capa_rosto_id = ? WHERE id = ?",
                                             (pedido.capa_rosto_id, pessoa_id)))
        return pessoa(pessoa_id)

    def juntar(destino: int, outra: int) -> list[int]:
        vieram = escrever(lambda con: rostos_mod.juntar(con, destino, outra))
        estado().motor.enfileirar("agrupar_rostos", {}, prioridade=-2)       # os novos exemplos podem achar outros rostos
        return vieram

    @app.post("/api/pessoas/{pessoa_id}/juntar")
    def juntar_pessoas(pessoa_id: int, pedido: PedidoJuntar):
        pessoa_ou_erro(pessoa_id)
        pessoa_ou_erro(pedido.outra)
        if pedido.outra == pessoa_id:
            raise HTTPException(400, "Escolha outra pessoa.")
        vieram = juntar(pessoa_id, pedido.outra)
        return {**pessoa(pessoa_id), "vieram": vieram}

    @app.get("/api/ia/diagnostico-busca", response_class=HTMLResponse)
    def diagnostico_busca(q: str, z: float | None = None, faixa: float | None = None,
                          frases: str | None = None, n: int = 160, traduzir: bool = True):
        """Página para calibrar a busca: as fotos com a nota da IA e onde o corte cai. Só no PC (como o app)."""
        e = estado()
        config = carregar_config(e.pastas)
        if not config.get("ia_ligada") or not ia.modelo_pronto(config):
            raise HTTPException(409, "IA desligada ou modelo da busca não baixado.")
        ajuste = ia.ajuste_busca(config)
        if z is not None:
            ajuste["z"] = ajuste["z_forte"] = z
        if faixa is not None:
            ajuste["faixa"] = ajuste["faixa_forte"] = faixa
        if frases:
            fs = [f for f in frases.split("|") if "{}" in f]
            if fs:
                ajuste["frases"] = fs
        ajuste["traduzir"] = traduzir
        texto = ia.limpar_texto(q, canonicalizar=False)[:200]
        vetor, entendido = ia.vetor_da_busca(config, texto, ajuste)
        with e.trava:
            ids, notas = ia.INDICE.todas_as_notas(e.con, vetor)
        import numpy as np
        if not len(ids):
            return HTMLResponse("<p>Sem fotos lidas pela IA.</p>")
        media, desvio = float(notas.mean()), float(notas.std()) or 1e-6
        ficam = set(ia.cortar_busca(ids, notas, ajuste))
        ordem = np.argsort(-notas)[:max(1, min(n, 600))]
        cel = []
        for k, i in enumerate(ordem):
            mid, nota = int(ids[i]), float(notas[i])
            cor = "#2e7d32" if mid in ficam else "#555"
            cel.append(f'<div class="c" style="border-color:{cor}"><img loading="lazy" src="/api/midias/{mid}/miniatura">'
                       f'<span>{k + 1} · {nota:.3f} · z {(nota - media) / desvio:.1f}</span></div>')
        corpo = (f"<h3>{html.escape(q)} (IA: {html.escape(entendido)}) — ficam {len(ficam)} de {len(ids)}</h3>"
                 f"<p>média {media:.4f} · desvio {desvio:.4f} · melhor {float(notas.max()):.4f} · "
                 f"ajuste {html.escape(json.dumps(ajuste, ensure_ascii=False))}</p><div class='g'>{''.join(cel)}</div>")
        return HTMLResponse("<!doctype html><meta charset=utf-8><style>body{background:#111;color:#ddd;font:13px sans-serif}"
                            ".g{display:flex;flex-wrap:wrap;gap:6px}.c{border:3px solid;width:130px}"
                            ".c img{width:130px;height:130px;object-fit:cover;display:block}.c span{display:block;padding:2px}"
                            "</style>" + corpo)

    @app.get("/api/midias/{midia_id}/texto")
    def texto_da_midia(midia_id: int):
        """O texto que a IA leu na foto (Etapa 7.3), com a caixa de cada linha."""
        buscar_midia(midia_id)
        linhas = consultar("SELECT texto, linhas, erro FROM textos WHERE midia_id = ?", (midia_id,))
        if not linhas:
            return {"lido": False, "texto": "", "linhas": []}
        r = linhas[0]
        return {"lido": True, "texto": r["texto"], "linhas": json.loads(r["linhas"]) if r["linhas"] else [],
                "erro": r["erro"]}

    @app.get("/api/midias/{midia_id}/rostos")
    def rostos_da_midia(midia_id: int):
        buscar_midia(midia_id)
        # Quem você removeu de Pessoas (desconhecidos no fundo da foto) não aparece aqui.
        return consultar("""SELECT r.id, r.x, r.y, r.w, r.h, r.pessoa_id, r.manual, p.nome, p.oculta
                            FROM rostos r LEFT JOIN pessoas p ON p.id = r.pessoa_id
                            WHERE r.midia_id = ? AND r.w > 0 AND COALESCE(p.oculta, 0) = 0 ORDER BY r.x""", (midia_id,))

    @app.post("/api/rostos/{rosto_id}/pessoa")
    def mudar_rosto(rosto_id: int, pedido: PedidoRosto):
        if not 0 < rosto_id < 2 ** 63 or not consultar("SELECT 1 FROM rostos WHERE id = ?", (rosto_id,)):
            raise HTTPException(404, "Rosto não encontrado.")
        if pedido.pessoa_id is not None:
            pessoa_ou_erro(pedido.pessoa_id)

        def fazer(con):
            alvo = pedido.pessoa_id
            if pedido.nova:
                alvo = con.execute("INSERT INTO pessoas DEFAULT VALUES").lastrowid
            con.execute("UPDATE rostos SET pessoa_id = ?, manual = 1 WHERE id = ?", (alvo, rosto_id))
            rostos_mod.limpar_pessoas_vazias(con)
            return alvo
        return {"id": rosto_id, "pessoa_id": escrever(fazer)}

    @app.get("/api/rostos/{rosto_id}/imagem")
    def imagem_do_rosto(rosto_id: int):
        if not 0 < rosto_id < 2 ** 63:
            raise HTTPException(404, "Rosto não encontrado.")
        linhas = consultar(f"""SELECT r.*, m.hash, m.trancada FROM rostos r JOIN midias m ON m.id = r.midia_id
                               WHERE r.id = ?""", (rosto_id,))
        if not linhas:
            raise HTTPException(404, "Rosto não encontrado.")
        r = linhas[0]
        if r["trancada"] and not DESBLOQUEADO.get():
            raise HTTPException(404, "Rosto não encontrado.")      # como as fotos trancadas: sem a senha não existe
        pasta = estado().pastas.miniaturas / "rostos" / f"{rosto_id // 1000:04d}"
        arq = pasta / f"{rosto_id}.webp"
        if not arq.exists():
            try:
                img = rostos_mod.recorte(estado().pastas.miniaturas, r["hash"], r["x"], r["y"], r["w"], r["h"])
            except OSError:
                raise HTTPException(404, "Sem prévia para recortar o rosto.")
            pasta.mkdir(parents=True, exist_ok=True)
            img.save(arq, "WEBP", quality=82)
        return FileResponse(arq, media_type="image/webp", headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/parecidas/{midia_id}")
    def parecidas(midia_id: int):
        ids = resultados_ia(f"parecidas:{midia_id}")
        return {"total": len(ids) - 1 if midia_id in ids else len(ids)}

    @app.get("/api/backup/estado")
    def estado_do_backup():
        return backup_estado["progresso"].como_dict()

    @app.post("/api/backup/cancelar")
    def cancelar_backup():
        backup_estado["parar"].set()
        return backup_estado["progresso"].como_dict()

    @app.delete("/api/backup/destinos/{backup_id}")
    def esquecer_backup(backup_id: int):
        """O app esquece este backup (os arquivos continuam no disco, nada é apagado)."""
        if backup_estado["progresso"].rodando and backup_estado["progresso"].backup_id == backup_id:
            raise HTTPException(409, "Este backup está em andamento.")

        def esquecer(con):
            con.execute("DELETE FROM arquivos WHERE backup_id = ?", (backup_id,))
            return con.execute("DELETE FROM backups WHERE id = ?", (backup_id,)).rowcount
        if not escrever(esquecer):
            raise HTTPException(404, "Backup não encontrado.")
        return {"esquecido": backup_id}

    @app.get("/api/backup/mapa")
    def mapa_backup():
        e = estado()
        mapa = raizes()
        with e.trava:
            return ferramentas.mapa_backup(e.con, mapa)

    @app.get("/api/limpeza/resumo")
    def resumo_limpeza():
        e = estado()
        with e.trava:
            return ferramentas.resumo_limpeza(e.con, e.pastas.miniaturas)

    @app.post("/api/limpeza/{qual}")
    def limpar(qual: str, pedido: PedidoLimpeza):
        """Tira do app o que não está mais em pasta nenhuma ('orfas'), o que sumiu do HD ('sumidas')
        ou o cache que sobrou ('cache'). Nada no HD é apagado."""
        e = estado()
        if qual == "cache":
            with e.trava:
                return ferramentas.limpar_cache(e.con, e.pastas.miniaturas, pedido.confirmar)
        if qual not in ("orfas", "sumidas"):
            raise HTTPException(404, "Limpeza desconhecida.")
        r = escrever(ferramentas.limpar, qual, e.pastas.miniaturas, pedido.incluir_suas, pedido.confirmar)
        if pedido.confirmar:
            e.motor.enfileirar("agrupar", {})
            e.motor.enfileirar("series", {})
        return r

    # ------------------------------------------------------------------ cache do app

    @app.get("/api/cache")
    def ver_cache():
        e = estado()
        with e.trava:
            return ferramentas.resumo_cache(e.con, e.pastas.miniaturas)

    @app.post("/api/cache/limpar")
    def limpar_cache_todo(pedido: PedidoLimparCache):
        """Para quando o app estiver travando: limpa o que é cache e manda refazer. A resposta também pede ao
        navegador do app que esqueça o que guardou (a tela guarda a própria prévia e limpa sozinha)."""
        from fastapi.responses import JSONResponse
        e = estado()
        mapa = raizes()
        with e.trava:
            r = ferramentas.limpar_cache_todo(e.con, e.pastas.miniaturas, mapa, pedido.refazer_miniaturas,
                                              pedido.apagar_videos)
        if r["refazer_miniaturas"]:
            e.motor.enfileirar("gerar_miniaturas", {}, prioridade=1)
        if r["refazer_videos"]:
            e.motor.enfileirar("preparar_videos", {}, prioridade=-2)
        log.info("Cache limpo: %s", r)
        return JSONResponse(r, headers={"Clear-Site-Data": '"cache"'})

    # ------------------------------------------------------------------ explorar: fotos ao acaso

    @app.get("/api/explorar/surpresa")
    def fotos_ao_acaso(semente: int = 1, inicio: int = 0, n: int = 60):
        """Fotos e vídeos misturados (sempre na mesma ordem para a mesma semente, para dar para rolar e voltar)."""
        n = max(1, min(n, 200))
        inicio = max(0, min(inicio, 10_000_000))
        semente = (semente * 2_246_822_519 + 3_266_489_917) % 4_294_967_296   # espalha a semente
        filtro, params = fonte_ou_erro("fotos")
        linhas = consultar(
            f"""SELECT m.id, m.data_local, m.largura, m.altura, m.tipo, m.duracao_ms, m.cor_media, m.favorito
                FROM midias m WHERE {filtro} AND m.miniatura_status = 'ok' AND {organizacao.LIMPA}
                ORDER BY (((((m.id * 2654435761) % 4294967296) | ?) - (((m.id * 2654435761) % 4294967296) & ?))
                          * 2246822519) % 4294967296, m.id LIMIT ? OFFSET ?""",
            (*params, semente, semente, n + 1, inicio))
        itens = [[r["id"], r["data_local"], r["largura"], r["altura"], 1 if r["tipo"] == "video" else 0,
                  r["duracao_ms"], r["cor_media"], MARCA_FAVORITO if r["favorito"] else 0] for r in linhas[:n]]
        return {"itens": itens, "mais": len(linhas) > n}

    @app.get("/api/arquivos/problemas")
    def problemas(limite: int = 200):
        """Arquivos com erro ou sumidos + mídias que foram lidas mas não abrem (sem miniatura/vídeo quebrado)."""
        return consultar(
            """SELECT a.id, a.caminho_relativo, a.status, a.erro, u.apelido, u.rotulo, u.ultima_letra
               FROM arquivos a JOIN unidades u ON u.id = a.unidade_id
               WHERE a.status IN ('erro', 'ausente')
               UNION ALL
               SELECT a.id, a.caminho_relativo, 'nao_abre' AS status,
                      COALESCE(m.miniatura_erro, m.video_erro) AS erro, u.apelido, u.rotulo, u.ultima_letra
               FROM midias m JOIN arquivos a ON a.midia_id = m.id AND a.status = 'ok'
               JOIN unidades u ON u.id = a.unidade_id
               WHERE (m.miniatura_status = 'erro' OR m.video_status = 'erro') AND m.trancada = 0
               ORDER BY 3, 2 LIMIT ?""",
            (max(1, min(limite, 1000)),),
        )

    # ------------------------------------------------------------------ tela

    @app.get("/")
    def inicio():
        return FileResponse(PASTA_WEB / "index.html")

    # ------------------------------------------------------------------ mapa, vídeos inteiros, edição (v0.14.0)

    def arquivo_do_video(m: dict) -> str:
        """O arquivo que /video entrega: a cópia compatível, se houver, ou o original."""
        if m["tipo"] != "video":
            raise HTTPException(400, "Esta mídia não é um vídeo.")
        if m["video_status"] == "ok":
            copia = caminho_video(estado().pastas.miniaturas, m["hash"])
            if copia.exists():
                return str(copia)
        return original_ou_erro(m["id"])

    def garantir_biblioteca(caminho: str, nome: str) -> bool:
        """A pasta das criações entra no app sozinha (se já estiver dentro de uma biblioteca, só confere o que há de novo)."""
        try:
            adicionar_biblioteca(PedidoBiblioteca(caminho=caminho, nome=nome))
            return True
        except HTTPException as erro:
            if erro.status_code != 409:
                log.info("Criações fora do app: %s", erro.detail)
                return False
        e = estado()
        for u in e.detector():
            rel = caminhos.relativo(u.raiz, caminho)
            if rel is None:
                continue
            for b in consultar("SELECT b.id, b.caminho_relativo FROM bibliotecas b JOIN unidades n ON n.id = b.unidade_id "
                               "WHERE n.serial = ? AND b.ativa = 1", (u.serial,)):
                outra = b["caminho_relativo"]
                if not outra or rel == outra or rel.startswith(outra + "/"):
                    e.motor.enfileirar("varrer_biblioteca", {"biblioteca_id": b["id"]}, prioridade=2)
                    return True
        return False

    ferramentas_v14.__dict__.update(estado=estado, consultar=consultar, buscar_midia=buscar_midia, visiveis=visiveis, escrever=escrever,
                                    original_ou_erro=original_ou_erro, faixas_de=faixas_de, arquivo_do_video=arquivo_do_video,
                                    garantir_biblioteca=garantir_biblioteca, raizes=raizes, hash_conhecido=hash_conhecido,
                                    registrar_importados=registrar_importados, destino_importacao=destino_importacao,
                                    backup_estado=backup_estado, trava_inicio=trava_inicio, disco_conectado=disco_conectado,
                                    erro_de_senha=erro_de_senha, listar_pessoas_visiveis=listar_pessoas_visiveis, resumo_pessoa=resumo_pessoa,
                                    duvidas_da_pessoa=duvidas_da_pessoa, duvidas_do_item=duvidas_do_item, listar_itens=listar_itens,
                                    grupos_iguais=grupos_iguais,
                                    destrancada=DESBLOQUEADO.get, resultados_ia=resultados_ia,
                                    busca_refinando=lambda f: bool(ia_estado["resultados"].get(f) and ia_estado["resultados"][f][2]))
    rotas_v14.registrar(app, ferramentas_v14)
    rotas_v15.registrar(app, ferramentas_v14)
    rotas_v18.registrar(app, ferramentas_v14)
    rotas_v19.registrar(app, ferramentas_v14)
    rotas_v21.registrar(app, ferramentas_v14)
    rotas_v22.registrar(app, ferramentas_v14)
    rotas_v23.registrar(app, ferramentas_v14)

    @app.middleware("http")
    async def sessao_da_pasta_trancada(pedido: Request, seguinte):
        # Só o uso de verdade renova os 10 minutos. As consultas que a tela faz sozinha, não: senão ela nunca trancaria.
        caminho = pedido.url.path
        usando = caminho.startswith(("/api/midias", "/api/linha", "/api/rostos", "/api/trancada", "/api/privacidade", "/api/ids")) \
            and (caminho != "/api/trancada/estado" or "usando" in pedido.query_params)
        aberta = estado().porteiro.aberta(pedido.cookies.get(COOKIE_TRANCADA), renovar=usando)
        token = DESBLOQUEADO.set(aberta)
        try:
            return await seguinte(pedido)
        finally:
            DESBLOQUEADO.reset(token)

    @app.middleware("http")
    async def sem_cache_da_tela(pedido: Request, seguinte):
        # A tela (HTML/JS/CSS) muda a cada versão: o navegador sempre confere se há nova.
        resposta = await seguinte(pedido)
        if pedido.url.path == "/" or pedido.url.path.startswith("/web/"):
            resposta.headers["Cache-Control"] = "no-cache"
        return resposta

    app.mount("/web", StaticFiles(directory=PASTA_WEB), name="web")
    return app
