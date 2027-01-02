"""O "motor" que trabalha em segundo plano (Regra 7).

- Fila de tarefas guardada no banco: se o PC desligar, continua de onde parou.
- Monitor de HDs: a cada poucos segundos vê quem conectou/desconectou.
  HD cadastrado que volta -> varre as bibliotecas dele.
- Vigia de pastas: o Windows avisa quando um arquivo aparece/some, e o app
  atualiza só aquele arquivo, sem varrer tudo.
- Pode ser pausado a qualquer momento.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from pathlib import Path
from datetime import datetime
from typing import Callable

from galeria import caminhos
from galeria.desempenho import DESEMPENHO, FOLGADO, Medidor
from galeria.banco import backup_diario, conectar
from galeria.config import Pastas, carregar_config, salvar_config
from galeria import geracao, momentos, organizacao, series
from galeria.externos import (
    RAIZ_PROJETO,
    codificadores_ffmpeg,
    localizar_exiftool,
    localizar_ffmpeg,
    versao_exiftool,
    versao_ffmpeg,
)
from galeria.metadados import ExifTool
from galeria.sistema import janela_em_tela_cheia, mandar_para_lixeira, nucleos
from galeria.unidades import UnidadeDetectada, detectar_unidades
from galeria.varredura import (
    Interrompido,
    Progresso,
    UnidadeIndisponivel,
    atualizar_caminhos,
    processar_pendentes,
    varrer_biblioteca,
)

log = logging.getLogger(__name__)

INTERVALO_MONITOR = 5.0
ESPERA_VIGIA = 4.0
REVARRER_A_CADA_HORAS = 6
TAREFAS_PESADAS = {"gerar_miniaturas", "preparar_videos", "ia", "rostos", "texto", "ia_partes", "rostos_de_perto", "ia_reforco", "quase_iguais", "aprimorar", "medir_placa", "quadros", "quadros_reforco"}
ESPERA_TELA_CHEIA = 15.0
# Trabalhos de IA que podem andar lado a lado (só se o teste de desempenho mostrar que compensa neste PC).
LADO_A_LADO = ("ia_reforco", "ia_partes", "rostos_de_perto", "texto", "aprimorar", "quadros", "quadros_reforco")
TAREFAS_IA = {"ia", "rostos", *LADO_A_LADO}


class Motor:
    def __init__(self, pastas: Pastas, detector: Callable[[], list[UnidadeDetectada]] | None = None,
                 vigiar_pastas: bool = True, pasta_backup_extra: Path | None = None):
        self.pastas = pastas
        self.pasta_backup_extra = pasta_backup_extra
        # Trabalhos de horas (texto, detalhes) dão a vez quando chega algo mais urgente: foto nova, "é a mesma pessoa"...
        self._ceder, self._prioridade_atual = False, 99
        self.detector = detector or detectar_unidades
        self.vigiar_pastas = vigiar_pastas
        # Duas conexões: uma só do trabalho pesado (sem trava, só a thread de
        # trabalho usa) e outra para operações rápidas (fila, HDs, vigia, estado).
        self.con: sqlite3.Connection = conectar(pastas.arquivo_banco)
        self.con_trabalho: sqlite3.Connection = conectar(pastas.arquivo_banco)
        self.trava = threading.RLock()
        self.parar = threading.Event()
        self.pausado = threading.Event()
        self.acordar = threading.Event()
        self.progresso = Progresso()
        self.ritmo = Ritmo(pastas.raiz / "ritmo.json")
        self._deste_fio = threading.local()
        self.ajudantes: dict[int, dict] = {}        # IAs rodando ao lado da principal: {número: {tipo, progresso}}
        config = carregar_config(pastas)
        DESEMPENHO.carregar(pastas.raiz / "desempenho.json", config.get("desempenho"), config.get("com_jogo") == "continuar")
        DESEMPENHO.ignorar_outros = lambda: (self.tarefa_atual or {}).get("tipo") in ("gerar_miniaturas", "preparar_videos")
        from galeria.placa import PLACA
        PLACA.carregar(pastas.raiz / "placa.json")
        self.tarefa_atual: dict | None = None
        self.ultimo_erro: str | None = None
        self.unidades: dict[str, UnidadeDetectada] = {}
        self._threads: list[threading.Thread] = []
        self.ao_chegar: list = []           # funções chamadas quando um HD é conectado (ex.: backup automático)
        self._observador = None
        self._vigiados: dict[int, object] = {}
        self._eventos: dict[str, float] = {}
        self._trava_eventos = threading.Lock()

        self.exiftool_caminho = localizar_exiftool()
        self.exiftool_versao = versao_exiftool(self.exiftool_caminho) if self.exiftool_caminho else None
        self.exiftool = ExifTool(self.exiftool_caminho) if self.exiftool_versao else None
        if not self.exiftool:
            log.error("ExifTool não encontrado: a leitura de fotos fica parada até ele existir.")
        self.ffmpeg = localizar_ffmpeg()
        self.ffmpeg_versao = versao_ffmpeg(self.ffmpeg) if self.ffmpeg else None
        if not self.ffmpeg_versao:
            self.ffmpeg = None
            log.error("FFmpeg não encontrado: miniaturas de vídeo ficam paradas.")
        self._codificadores: set[str] | None = None
        self._tela_cheia = (0.0, False)
        self.esperando_tela_cheia = False
        self._assistindo_ate = 0.0           # v0.14.0: vídeo aberto no app = o trabalho pesado espera
        self._foco_ate = 0.0                 # v0.15.0: você pediu para aprimorar uma foto = o resto espera
        self.janela_aberta = lambda: True    # o servidor diz se há janela aberta
        self._sem_janela_desde: float | None = None
        self.acordar_lugares = threading.Event()
        self.lugares_internet: bool | None = None

        with self.trava:
            # Regra 7: tarefas que estavam rodando quando o app fechou voltam para a fila.
            self.con.execute("UPDATE tarefas SET status = 'pendente' WHERE status = 'rodando'")
            self.con.execute("UPDATE varreduras SET status = 'interrompida' WHERE status = 'rodando'")

    # ------------------------------------------------------------------ ciclo de vida

    def iniciar(self) -> None:
        self.atualizar_unidades()
        with self.trava:
            for b in self.con.execute("SELECT id FROM bibliotecas WHERE ativa = 1").fetchall():
                self.enfileirar("varrer_biblioteca", {"biblioteca_id": b["id"]}, prioridade=1)
        with self.trava:             # fila guardada por uma versão anterior à 0.10.1: entra na ordem nova
            self.con.execute("DELETE FROM tarefas WHERE status = 'pendente' AND tipo IN "
                             "('gerar_miniaturas', 'preparar_videos', 'texto', 'ia_partes', 'ia_reforco', 'rostos_de_perto', 'quase_iguais', 'quadros', 'quadros_reforco')")
        self.enfileirar("processar_pendentes", {})
        self._enfileirar_etapa2()
        self.enfileirar("lixeira_automatica", {}, prioridade=-3)
        for alvo, nome in ((self._laco_trabalho, "motor-trabalho"), (self._laco_monitor, "motor-monitor"),
                           (self._laco_lugares, "motor-lugares"), (self._laco_desempenho, "motor-desempenho"),
                           (lambda: self._laco_ajudante(1), "motor-ajudante-1"), (lambda: self._laco_ajudante(2), "motor-ajudante-2")):
            t = threading.Thread(target=alvo, name=nome, daemon=True)
            t.start()
            self._threads.append(t)
        if self.vigiar_pastas:
            self._iniciar_vigia()

    def encerrar(self) -> None:
        self.parar.set()
        self.acordar.set()
        self.acordar_lugares.set()
        if self._observador is not None:
            try:
                self._observador.stop()
                self._observador.join(timeout=5)
            except Exception:  # noqa: BLE001
                pass
        for t in self._threads:
            t.join(timeout=10)
        self.con.close()
        self.con_trabalho.close()

    def depois_de_trazer(self) -> None:
        """O banco foi trocado pelo do backup: reconhece os discos ligados e relê as pastas (v0.22.0)."""
        self.atualizar_unidades()
        with self.trava:
            for b in self.con.execute("SELECT id FROM bibliotecas WHERE ativa = 1").fetchall():
                self.enfileirar("varrer_biblioteca", {"biblioteca_id": b["id"]}, prioridade=1)
        self.enfileirar("processar_pendentes", {})
        self._enfileirar_etapa2()

    def pausar(self) -> None:
        self.pausado.set()

    def retomar(self) -> None:
        self.pausado.clear()
        self.acordar.set()

    # ------------------------------------------------------------------ fila

    def _enfileirar_etapa2(self) -> None:
        self.enfileirar("reler_metadados", {}, prioridade=0)
        self.enfileirar("agrupar", {}, prioridade=0)
        self.enfileirar("series", {}, prioridade=0)
        self.enfileirar("momentos", {}, prioridade=0)
        self.enfileirar("lugares", {}, prioridade=0)
        # v0.10.1: primeiro tudo das fotos (miniaturas, IA, rostos, texto); os vídeos ficam por último.
        self.enfileirar("gerar_miniaturas", {"quais": "fotos"}, prioridade=-1)
        self.enfileirar("quase_iguais", {}, prioridade=-2)
        if carregar_config(self.pastas).get("ia_ligada"):
            self.enfileirar("privacidade", {}, prioridade=0)   # leve (só contas): não espera o jogo fechar
            self.enfileirar("legendas", {}, prioridade=-1)
            self.enfileirar("medir_placa", {}, prioridade=-1)
            self.enfileirar("ia", {}, prioridade=-2)       # antes de converter vídeos (que pode levar horas)
        self.enfileirar("gerar_miniaturas", {"quais": "videos"}, prioridade=-5)
        self.enfileirar("quadros", {}, prioridade=-5.5)
        self.enfileirar("preparar_videos", {}, prioridade=-7)

    @property
    def codificadores(self) -> set[str]:
        if self._codificadores is None:
            self._codificadores = codificadores_ffmpeg(self.ffmpeg) if self.ffmpeg else set()
        return self._codificadores

    def assistindo(self, sim: bool = True) -> None:
        """A tela avisa enquanto um vídeo está tocando no app; 20 s sem aviso = parou."""
        self._assistindo_ate = time.time() + 20 if sim else 0.0

    def focar(self, sim: bool) -> None:
        """Aprimorando a foto em que você clicou: tudo o mais para. Terminou: espera um minuto e volta."""
        from galeria.aprimorar import ESPERA_DEPOIS
        self._foco_ate = time.time() + (3600 if sim else ESPERA_DEPOIS)

    def em_segundo_plano(self) -> bool:
        """A janela do app está fechada há pelo menos 20 s."""
        if self.janela_aberta():
            self._sem_janela_desde = None
            return False
        if self._sem_janela_desde is None:
            self._sem_janela_desde = time.time()
        return time.time() - self._sem_janela_desde >= 20

    def tela_cheia(self) -> bool:
        """Consulta a cada 3 s se há um jogo/vídeo em tela cheia na frente (ou um vídeo tocando no app)."""
        if time.time() < max(self._assistindo_ate, self._foco_ate) or DESEMPENHO.nivel == "pausa" or DESEMPENHO.testando():
            return True
        if DESEMPENHO.continuar:
            return False
        momento, valor = self._tela_cheia
        if time.time() - momento > 3:
            if carregar_config(self.pastas).get("pausar_em_tela_cheia", True):
                valor = janela_em_tela_cheia()
            else:
                valor = False
            self._tela_cheia = (time.time(), valor)
        return valor

    def por_que_espera(self) -> str | None:
        """O que fez o trabalho pesado parar: video (tocando no app), varinha, teste ou jogo (outro programa)."""
        if not self.esperando_tela_cheia:
            return None
        agora = time.time()
        return "video" if agora < self._assistindo_ate else "varinha" if agora < self._foco_ate else "teste" if DESEMPENHO.testando() else "jogo"

    def mudar_com_jogo(self, continuar: bool) -> None:
        """A escolha vale na hora e fica guardada (tela de Desempenho, pílula do topo e ícone perto do relógio)."""
        config = carregar_config(self.pastas)
        config["com_jogo"] = "continuar" if continuar else "parar"
        salvar_config(self.pastas, config)
        self._tela_cheia = (0.0, False)
        DESEMPENHO.mudar_com_jogo(continuar)
        self.acordar.set()

    def enfileirar(self, tipo: str, dados: dict, prioridade: int = 0) -> int | None:
        texto = json.dumps(dados, sort_keys=True)
        with self.trava:
            existe = self.con.execute(
                "SELECT id FROM tarefas WHERE tipo = ? AND dados = ? AND status = 'pendente'", (tipo, texto)
            ).fetchone()
            if existe:
                return existe["id"]
            cur = self.con.execute(
                "INSERT INTO tarefas (tipo, dados, prioridade) VALUES (?, ?, ?)", (tipo, texto, prioridade)
            )
        if prioridade > self._prioridade_atual:
            self._ceder = True
        self.acordar.set()
        return cur.lastrowid

    def _proxima_tarefa(self):
        with self.trava:
            t = self.con.execute(
                "SELECT * FROM tarefas WHERE status = 'pendente' ORDER BY prioridade DESC, id LIMIT 1"
            ).fetchone()
            if t:
                self.con.execute(
                    "UPDATE tarefas SET status = 'rodando', iniciada_em = ?, tentativas = tentativas + 1 WHERE id = ?",
                    (datetime.now().isoformat(timespec="seconds"), t["id"]),
                )
            return t

    def _finalizar_tarefa(self, tarefa_id: int, status: str, erro: str | None = None) -> None:
        with self.trava:
            self.con.execute(
                "UPDATE tarefas SET status = ?, erro = ?, concluida_em = ? WHERE id = ?",
                (status, erro, datetime.now().isoformat(timespec="seconds"), tarefa_id),
            )
            # Não deixa a tabela crescer para sempre.
            self.con.execute(
                "DELETE FROM tarefas WHERE status = 'concluida' AND id < (SELECT MAX(id) - 500 FROM tarefas)"
            )

    def _laco_trabalho(self) -> None:
        while not self.parar.is_set():
            if self.pausado.is_set():
                self.progresso.fase = "pausado"
                self.tarefa_atual = None
                self.acordar.wait(1.0)
                self.acordar.clear()
                continue
            tarefa = self._proxima_tarefa()
            if tarefa is None:
                self.progresso.fase = "parado"
                self.progresso.atual = None
                self.tarefa_atual = None
                self.acordar.wait(5.0)
                self.acordar.clear()
                continue
            self._ceder, self._prioridade_atual = False, tarefa["prioridade"]
            self.tarefa_atual = {"id": tarefa["id"], "tipo": tarefa["tipo"], "dados": json.loads(tarefa["dados"])}
            pesada = tarefa["tipo"] in TAREFAS_PESADAS
            self._deste_fio.tipo = tarefa["tipo"]
            if pesada and self.tela_cheia():
                self._devolver_por_tela_cheia(tarefa["id"])
                continue
            try:
                self._executar(tarefa["tipo"], json.loads(tarefa["dados"]))
                self._finalizar_tarefa(tarefa["id"], "concluida")
            except Interrompido:
                # Pausa, fechamento ou jogo em tela cheia: volta para a fila.
                with self.trava:
                    self.con.execute("UPDATE tarefas SET status = 'pendente', tentativas = tentativas - 1 "
                                     "WHERE id = ?", (tarefa["id"],))
                if self.parar.is_set():
                    return
                if pesada and self.tela_cheia():
                    self._devolver_por_tela_cheia(None)
            except UnidadeIndisponivel as erro:
                log.info("Tarefa %s adiada: %s", tarefa["tipo"], erro)
                self._finalizar_tarefa(tarefa["id"], "concluida", str(erro))
            except Exception as erro:  # noqa: BLE001
                log.exception("Tarefa %s falhou", tarefa["tipo"])
                self.ultimo_erro = f"{tarefa['tipo']}: {erro}"
                status = "pendente" if tarefa["tentativas"] + 1 < 3 else "falhou"
                self._finalizar_tarefa(tarefa["id"], status, str(erro)[:500])
                time.sleep(2)

    # ------------------------------------------------------------------ desempenho (v0.16.0)

    def _laco_desempenho(self) -> None:
        """A cada 2 s: quanto os outros programas estão usando do processador? (jogo em janela, programa pesado...)"""
        medidor = Medidor()
        while not self.parar.wait(2.0):
            try:
                DESEMPENHO.amostra(*medidor.ler())
            except Exception:  # noqa: BLE001
                log.exception("Falha ao medir o uso do PC")

    def _pode_ajudar(self, n: int) -> bool:
        atual = (self.tarefa_atual or {}).get("tipo")
        return DESEMPENHO.juntas() > n and atual in LADO_A_LADO and not self.pausado.is_set()

    def _laco_ajudante(self, n: int) -> None:
        """Segunda (e terceira) IA ao mesmo tempo. Dorme quase sempre: só trabalha com força total e se o teste mostrou ganho."""
        self._deste_fio.ajudante = n
        while not self.parar.wait(5.0):
            if not self._pode_ajudar(n) or self.tela_cheia():
                continue
            with self.trava:
                t = self.con.execute(f"""SELECT * FROM tarefas WHERE status = 'pendente' AND tipo IN ({",".join("?" * len(LADO_A_LADO))})
                                         ORDER BY prioridade DESC, id LIMIT 1""", LADO_A_LADO).fetchone()
                if t is None or t["tipo"] in {(self.tarefa_atual or {}).get("tipo"), *(a["tipo"] for a in self.ajudantes.values())}:
                    continue
                self.con.execute("UPDATE tarefas SET status = 'rodando', iniciada_em = ? WHERE id = ?",
                                 (datetime.now().isoformat(timespec="seconds"), t["id"]))
            self._deste_fio.tipo = t["tipo"]
            self.ajudantes[n] = {"tipo": t["tipo"], "progresso": Progresso()}
            con = conectar(self.pastas.arquivo_banco)
            try:
                self._executar(t["tipo"], json.loads(t["dados"]), con, self.ajudantes[n]["progresso"])
                self._finalizar_tarefa(t["id"], "concluida")
            except Interrompido:
                with self.trava:
                    self.con.execute("UPDATE tarefas SET status = 'pendente' WHERE id = ?", (t["id"],))
            except Exception as erro:  # noqa: BLE001 (o trabalho volta para a fila e a principal cuida dele)
                log.exception("Ajudante: tarefa %s falhou", t["tipo"])
                with self.trava:
                    self.con.execute("UPDATE tarefas SET status = 'pendente', tentativas = tentativas + 1, erro = ? WHERE id = ?",
                                     (str(erro)[:500], t["id"]))
                self.parar.wait(60)
            finally:
                self.ajudantes.pop(n, None)
                con.close()

    def parar_para_teste(self) -> None:
        """O teste só começa com o app quieto (espera até 20 s a foto de agora terminar)."""
        fim = time.time() + 20
        while time.time() < fim and ((self.tarefa_atual or {}).get("tipo") in TAREFAS_PESADAS or self.ajudantes):
            time.sleep(0.2)

    def _devolver_por_tela_cheia(self, tarefa_id: int | None) -> None:
        if tarefa_id is not None:
            with self.trava:
                self.con.execute("UPDATE tarefas SET status = 'pendente', tentativas = tentativas - 1 WHERE id = ?",
                                 (tarefa_id,))
        self.esperando_tela_cheia = True
        self.progresso.fase = "aguardando"
        self.progresso.atual = ("Vídeo tocando no app: o trabalho pesado espera para ele não travar." if time.time() < self._assistindo_ate
                                else "Aprimorando a foto que você pediu: o resto espera." if time.time() < self._foco_ate
                                else "Teste de desempenho em andamento: o resto espera." if DESEMPENHO.testando()
                                else "Outro programa precisa do PC: a IA espera para não deixar ele lento." if DESEMPENHO.nivel == "pausa"
                                else "Jogo ou vídeo em tela cheia: o trabalho pesado espera para não pesar o PC.")
        self.tarefa_atual = None
        fim = time.time() + ESPERA_TELA_CHEIA
        while time.time() < fim and not self.parar.wait(1.0) and (not DESEMPENHO.continuar or self.tela_cheia()):
            pass                                    # escolheu "continuar": volta em 1 s
        self.esperando_tela_cheia = False

    def _parada(self, pesada: bool = False, cede: bool = False) -> threading.Event:
        """Evento que fica 'ligado' quando é preciso parar (fechar o app, pausar ou jogo em tela cheia)."""
        motor, ajudante = self, getattr(self._deste_fio, "ajudante", 0)
        tipo = getattr(self._deste_fio, "tipo", "")
        forca = (DESEMPENHO.fios(), DESEMPENHO.juntas()) if tipo in TAREFAS_IA else None

        class _Combinado(threading.Event):
            def is_set(self_inner) -> bool:  # noqa: N805
                if motor.parar.is_set() or motor.pausado.is_set():
                    return True
                if cede and motor._ceder:
                    return True
                if ajudante and not motor._pode_ajudar(ajudante):
                    return True
                if forca and forca != (DESEMPENHO.fios(), DESEMPENHO.juntas()):
                    return True                     # mudou quanto do PC dá para usar: recomeça do ponto em que estava, na força nova
                return pesada and motor.tela_cheia()

        return _Combinado()

    def _executar(self, tipo: str, dados: dict, con=None, progresso: Progresso | None = None) -> None:
        con, progresso = con or self.con_trabalho, progresso or self.progresso
        config = carregar_config(self.pastas)
        fuso = config.get("fuso_padrao", "America/Sao_Paulo")
        if tipo == "varrer_biblioteca":
            bib_id = dados["biblioteca_id"]
            linha = con.execute(
                """SELECT b.*, u.serial FROM bibliotecas b JOIN unidades u ON u.id = b.unidade_id
                   WHERE b.id = ? AND b.ativa = 1""", (bib_id,)
            ).fetchone()
            if linha is None:
                return
            unidade = self.unidades.get(linha["serial"])
            if unidade is None:
                raise UnidadeIndisponivel("a unidade desta biblioteca está desconectada")
            resumo = varrer_biblioteca(
                con, bib_id, unidade.raiz,
                pastas_excluidas=[str(self.pastas.raiz), str(RAIZ_PROJETO)],
                progresso=progresso, parar=self._parada(),
            )
            log.info("Varredura de '%s': %s", linha["nome"], resumo)
            self.enfileirar("processar_pendentes", {})
        elif tipo == "processar_pendentes":
            if not self.exiftool:
                raise UnidadeIndisponivel("ExifTool não encontrado")
            videos = dados.get("quais") == "videos"
            resumo = processar_pendentes(
                con, self.exiftool, self._raizes_conectadas(con), fuso,
                progresso=progresso, parar=self._parada(), quais="videos" if videos else "fotos",
                limite=20 if videos else None,       # de pouco em pouco: foto nova passa na frente
            )
            if self._parada().is_set():
                raise Interrompido()
            log.info("Processamento (%s): %s", "vídeos" if videos else "fotos", resumo)
            if not videos or resumo["processados"] or resumo["erros"]:
                self._enfileirar_etapa2()
                self.enfileirar("processar_pendentes", {"quais": "videos"}, prioridade=-6)
        elif tipo == "reler_metadados":
            if not self.exiftool:
                return
            n = geracao.reler_metadados(con, self.exiftool, self._raizes_conectadas(con), fuso,
                                        progresso=progresso, parar=self._parada())
            if n:
                log.info("Metadados relidos: %d mídia(s)", n)
        elif tipo == "agrupar":
            log.info("Agrupamento: %s", geracao.agrupar(con))
        elif tipo == "series":
            series.atualizar_albuns(con)
        elif tipo == "momentos":
            momentos.atualizar(con)
        elif tipo == "lugares":
            from galeria import lugares
            resumo = lugares.atualizar(con)
            if resumo["novas"]:
                log.info("Lugares: %s", resumo)
            self.acordar_lugares.set()
        elif tipo == "ia":
            from galeria import ia
            if not config.get("ia_ligada"):
                return
            if not ia.modelo_pronto(config):
                if config.get("ia_rostos", True) is not False and ia.modelo_pronto(config, ia.ROSTOS):
                    self.enfileirar("rostos", {}, prioridade=-2)
                if ia.texto_ligado(config) and ia.texto_pronto(config):
                    self.enfileirar("texto", {}, prioridade=-4)
                return
            resumo = ia.ler_fotos(con, config, self.pastas.miniaturas, progresso=progresso,
                                  parar=self._parada(pesada=True))
            if resumo["feitas"] or resumo["erros"]:
                log.info("IA: %s", resumo)
            if config.get("ia_rostos", True) is not False and ia.modelo_pronto(config, ia.ROSTOS):
                self.enfileirar("rostos", {}, prioridade=-2)
            if ia.texto_ligado(config) and ia.texto_pronto(config):
                self.enfileirar("texto", {}, prioridade=-4)
            self.enfileirar("privacidade", {}, prioridade=-2)
            self.enfileirar("ia_sugestoes", {}, prioridade=-2)
            self.enfileirar("ia_reforco", {}, prioridade=-3)      # primeiro o que mais melhora a busca e os itens
            self.enfileirar("ia_partes", {}, prioridade=-3)
        elif tipo == "legendas":
            # As cenas que a legenda conhece, prontas na memória: abrir as informações de uma foto não espera nada.
            from galeria import ia, legenda
            if config.get("ia_ligada") and ia.modelo_pronto(config):
                legenda.preparar(con, config)
        elif tipo == "medir_placa":
            from galeria import ia, placa
            if config.get("ia_placa", True) is False or not placa.PLACA.existe():
                return
            for nome, arquivo, formas in ia.modelos_da_placa(config):
                if self._parada(pesada=True).is_set() or not placa.PLACA.livre():
                    raise Interrompido()
                if placa.PLACA.medida(arquivo) is None:
                    progresso.fase, progresso.atual = "medindo_placa", nome
                    placa.PLACA.medir(arquivo, formas)
        elif tipo == "quadros":
            from galeria import ia, quadros
            if not self.ffmpeg:
                return
            resumo = {"feitos": 0, "erros": 0}
            try:
                resumo = quadros.ler(con, config, self.pastas.miniaturas, self._raizes_conectadas(con), self.ffmpeg, progresso=progresso,
                                     parar=self._parada(pesada=True, cede=True))
            finally:
                if config.get("ia_ligada") and progresso.fase == "quadros":
                    self.enfileirar("privacidade", {}, prioridade=-2)
            if any(resumo.values()):
                log.info("Quadros dos vídeos: %s", resumo)
            if config.get("ia_ligada") and ia.reforco_pronto(config):
                self.enfileirar("quadros_reforco", {}, prioridade=-5.6)
        elif tipo == "quadros_reforco":
            from galeria import ia, quadros
            if not config.get("ia_ligada") or not ia.reforco_pronto(config):
                return
            resumo = quadros.ler_grande(con, config, self.pastas.miniaturas, progresso=progresso, parar=self._parada(pesada=True, cede=True))
            if any(resumo.values()):
                log.info("Quadros dos vídeos (modelo grande): %s", resumo)
                self.enfileirar("privacidade", {}, prioridade=-2)
        elif tipo == "privacidade":
            from galeria import ia, privacidade
            if privacidade.ligada(config) and (not config.get("ia_ligada") or not ia.modelo_pronto(config)):
                return
            resumo = privacidade.atualizar(con, config)
            if resumo["mudou"]:
                log.info("Privacidade: %d lidas, %d fora do Início, %d guardadas agora", resumo["lidas"], resumo["fora"], resumo.get("guardou", 0))
                self.enfileirar("momentos", {}, prioridade=0)          # capas
        elif tipo == "ia_reforco":
            from galeria import ia
            if not config.get("ia_ligada") or not ia.reforco_pronto(config):
                return
            resumo = ia.ler_fotos(con, config, self.pastas.miniaturas, progresso=progresso,
                                  parar=self._parada(pesada=True, cede=True), modelo=ia.CLIP2)
            if resumo["feitas"] or resumo["erros"]:
                log.info("IA (modelo grande): %s", resumo)
                self.enfileirar("privacidade", {}, prioridade=-2)
            self.enfileirar("ia_sugestoes", {}, prioridade=-3)
        elif tipo == "quase_iguais":
            from galeria import quase_iguais
            resumo = quase_iguais.atualizar(con, self.pastas.miniaturas, progresso=progresso,
                                            parar=self._parada(pesada=True, cede=True))
            if resumo["novas"] or resumo["pares"]:
                log.info("Fotos quase iguais: %s", resumo)
        elif tipo == "ia_partes":
            from galeria import detalhes, ia
            if not config.get("ia_ligada") or not ia.modelo_pronto(config):
                return
            resumo = detalhes.ler_partes(con, config, self.pastas.miniaturas, progresso=progresso,
                                         parar=self._parada(pesada=True, cede=True))
            if resumo["feitas"] or resumo["erros"]:
                log.info("IA (detalhes): %s", resumo)
        elif tipo == "rostos_de_perto":
            from galeria import ia, rostos
            if not config.get("ia_ligada") or config.get("ia_rostos", True) is False \
                    or not ia.modelo_pronto(config, ia.ROSTOS):
                return
            resumo = rostos.ler_de_perto(con, config, self.pastas.miniaturas, progresso=progresso,
                                         parar=self._parada(pesada=True, cede=True))
            if resumo["fotos"] or resumo["erros"]:
                log.info("IA (rostos de perto): %s", resumo)
                self.enfileirar("agrupar_rostos", {}, prioridade=-2)
        elif tipo == "ia_sugestoes":
            # Deixa prontas as buscas sugeridas em Explorar (só na primeira vez; depois ficam guardadas).
            from galeria import ia
            if not config.get("ia_ligada") or not ia.modelo_pronto(config):
                return
            ajuste = ia.ajuste_busca(config)
            buscadores = [ia.BUSCADOR] + ([ia.BUSCADOR2] if ia.reforco_pronto(config) else [])
            frases = list(dict.fromkeys(ia.SUGESTOES + [f for _, f in ia.COLECOES]))
            for buscador, texto_sugestao in [(b, f) for b in buscadores for f in frases]:
                if self._parada(pesada=True).is_set():
                    raise Interrompido()
                try:
                    ia.vetor_da_busca(config, texto_sugestao, ajuste, buscador)
                except Exception as erro:  # noqa: BLE001 (a busca normal ainda tenta e mostra o erro)
                    log.warning("IA: não consegui preparar as buscas sugeridas: %s", erro)
                    return
        elif tipo == "texto":
            from galeria import ia, texto
            if not config.get("ia_ligada") or not ia.texto_ligado(config) or not ia.texto_pronto(config):
                return
            resumo = texto.ler_textos(con, config, self.pastas.miniaturas, progresso=progresso,
                                      parar=self._parada(pesada=True, cede=True))
            if resumo["fotos"] or resumo["erros"]:
                log.info("IA (texto): %s", resumo)
        elif tipo == "rostos":
            from galeria import ia, rostos
            if not config.get("ia_ligada") or config.get("ia_rostos", True) is False \
                    or not ia.modelo_pronto(config, ia.ROSTOS):
                return
            resumo = rostos.ler_rostos(con, config, self.pastas.miniaturas, progresso=progresso,
                                       parar=self._parada(pesada=True))
            if resumo["fotos"] or resumo["erros"]:
                log.info("IA (rostos): %s", resumo)
            self.enfileirar("agrupar_rostos", {}, prioridade=-2)
            self.enfileirar("rostos_de_perto", {}, prioridade=-3)
        elif tipo == "agrupar_rostos":
            from galeria import rostos
            r = rostos.agrupar(con)
            if r["atribuidos"]:
                log.info("Pessoas: %s", r)
            if config.get("ia_sozinha", True) is not False:
                feitas = rostos.juntar_sozinha(con)
                if feitas:
                    log.info("Pessoas: a IA juntou sozinha %d repetida(s)", len(feitas))
        elif tipo == "lixeira_automatica":
            self._lixeira_automatica(con, config)
        elif tipo == "aprimorar":
            from galeria import aprimorar
            if not config.get("aprimorar_auto") or not self.em_segundo_plano():
                return
            parada, motor = self._parada(pesada=True, cede=True), self

            class _SoSemJanela(threading.Event):
                def is_set(self_inner) -> bool:  # noqa: N805
                    return parada.is_set() or not motor.em_segundo_plano()
            raizes = self._raizes_conectadas(con)
            aprimorar.MOTOR.guardar_em = self.pastas.raiz / "aprimorar.json"
            resumo = aprimorar.em_segundo_plano(
                con, config, self.pastas.raiz, lambda c, i: geracao.caminho_disponivel(c, i, raizes), list(raizes),
                self.exiftool_caminho, progresso, _SoSemJanela())
            self._aprimorar_cheio = resumo["cheio"]
            if resumo["feitas"] or resumo["erros"]:
                log.info("Aprimorar em segundo plano: %s", resumo)
            if parada.is_set():
                raise Interrompido()
            self._aprimorar_de_novo = time.time() + (600 if self.em_segundo_plano() else 0)
        elif tipo == "gerar_miniaturas":
            padrao = max(1, min(4, nucleos() // 2))
            resumo = geracao.gerar_miniaturas_pendentes(
                con, self.pastas.miniaturas, self._raizes_conectadas(con), self.exiftool_caminho, self.ffmpeg,
                progresso=progresso, parar=self._parada(pesada=True),
                trabalhadores=int(config.get("trabalhadores_miniaturas") or padrao), quais=dados.get("quais", "tudo"),
            )
            if resumo["feitas"] or resumo["erros"]:
                log.info("Miniaturas: %s", resumo)
        elif tipo == "preparar_videos":
            if not self.ffmpeg:
                return
            resumo = geracao.preparar_videos_pendentes(
                con, self.pastas.miniaturas, self._raizes_conectadas(con), self.ffmpeg, self.codificadores,
                progresso=progresso, parar=self._parada(pesada=True),
                limite_minutos=float(config.get("converter_videos_ate_minutos") or 10),
            )
            if any(resumo.values()):
                log.info("Vídeos: %s", resumo)
        else:
            log.warning("Tipo de tarefa desconhecido: %s", tipo)

    def _laco_lugares(self) -> None:
        """Sempre que houver internet, completa o nome dos lugares (bairro, rua). Devagar: 1 consulta por vez."""
        from galeria import lugares
        espera = 5.0
        while not self.parar.is_set():
            self.acordar_lugares.wait(espera)
            self.acordar_lugares.clear()
            if self.parar.is_set():
                return
            espera = 900.0
            if carregar_config(self.pastas).get("mapa_online", True) is False:
                continue
            try:
                con = conectar(self.pastas.arquivo_banco)
                try:
                    r = lugares.buscar_detalhes(con, self.parar)
                finally:
                    con.close()
                if r["feitos"]:
                    log.info("Lugares: %d nome(s) conferido(s) na internet", r["feitos"])
                if r["feitos"] or r["offline"]:
                    self.lugares_internet = not r["offline"]
                if r.get("esperar"):
                    espera = 6 * 3600.0
            except Exception:  # noqa: BLE001 (lugar é detalhe: nunca derruba o app)
                log.warning("Lugares: não consegui conferir agora", exc_info=True)

    def _lixeira_automatica(self, con: sqlite3.Connection, config: dict) -> None:
        """O que está na lixeira do app há mais de N dias (padrão 30) vai para a Lixeira do Windows,
        do mesmo jeito que "Excluir para sempre" (pedido do Wesley). Cópia em HD desconectado: a
        foto continua na lixeira do app e sai quando o HD voltar."""
        dias = int(config.get("lixeira_dias") or 0)
        if dias <= 0:
            return
        ids = [r[0] for r in con.execute(
            "SELECT id FROM midias WHERE na_lixeira_em IS NOT NULL "
            "AND na_lixeira_em <= datetime('now', 'localtime', ?)", (f"-{dias} days",))]
        if not ids:
            return
        con.execute("BEGIN IMMEDIATE")
        try:
            r = organizacao.excluir_para_sempre(con, ids, self._raizes_conectadas(con), self.pastas.miniaturas,
                                                mandar_para_lixeira, True)
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        log.info("Lixeira automática (%d dias): %d item(ns), %d arquivo(s) para a Lixeira do Windows%s",
                 dias, r.get("midias", 0), r.get("arquivos", 0),
                 f"; {len(r['falhas'])} falha(s)" if r.get("falhas") else "")

    def _raizes_conectadas(self, con: sqlite3.Connection) -> dict[int, str]:
        raizes = {}
        for u in con.execute("SELECT id, serial FROM unidades").fetchall():
            d = self.unidades.get(u["serial"])
            if d:
                raizes[u["id"]] = d.raiz
        return raizes

    # ------------------------------------------------------------------ HDs

    def atualizar_unidades(self) -> tuple[set[str], set[str]]:
        try:
            detectadas = {u.serial: u for u in self.detector()}
        except Exception:  # noqa: BLE001
            log.exception("Falha ao detectar unidades")
            return set(), set()
        anteriores = set(self.unidades)
        self.unidades = detectadas
        chegaram = set(detectadas) - anteriores
        sairam = anteriores - set(detectadas)
        if not chegaram and not sairam and getattr(self, "_unidades_gravadas", False):
            return chegaram, sairam
        self._unidades_gravadas = True
        with self.trava:
            self.con.execute("UPDATE unidades SET conectada = 0")
            for serial, u in detectadas.items():
                self.con.execute(
                    "UPDATE unidades SET conectada = 1, ultima_letra = ?, vista_em = ? WHERE serial = ?",
                    (u.letra, datetime.now().isoformat(timespec="seconds"), serial),
                )
        return chegaram, sairam

    def atualizar_tudo(self) -> dict:
        """Botão "Atualizar": procura HDs novos, varre de novo todas as pastas e HDs do álbum que estão
        conectados e tenta outra vez os arquivos que deram erro passageiro (permissão, falha de leitura)."""
        from galeria.varredura import FALHA_LEITURA, SEM_PERMISSAO
        chegaram, _ = self.atualizar_unidades()
        with self.trava:
            conectadas = [u["id"] for u in self.con.execute("SELECT id, serial FROM unidades").fetchall()
                          if u["serial"] in self.unidades]
            bibs = self.con.execute(
                f"""SELECT id FROM bibliotecas WHERE ativa = 1 AND unidade_id IN ({','.join('?' * len(conectadas))})""",
                conectadas).fetchall() if conectadas else []
            tentar = 0
            if conectadas:
                # um UPDATE só: o próprio SQLite faz dele uma transação (nada fica preso pela metade)
                tentar = self.con.execute(
                    f"""UPDATE arquivos SET status = 'pendente'
                        WHERE status = 'erro' AND (erro LIKE ? || '%' OR erro LIKE ? || '%')
                          AND unidade_id IN ({','.join('?' * len(conectadas))})""",
                    (SEM_PERMISSAO, FALHA_LEITURA, *conectadas)).rowcount
        for b in bibs:
            self.enfileirar("varrer_biblioteca", {"biblioteca_id": b["id"]}, prioridade=2)
        self.enfileirar("processar_pendentes", {})
        log.info("Atualizar: %d HD(s) novo(s), %d pasta(s)/HD(s) para varrer, %d arquivo(s) com erro de novo.",
                 len(chegaram), len(bibs), tentar)
        return {"hds_novos": len(chegaram), "varrendo": len(bibs), "tentar_de_novo": tentar,
                "hds_conectados": len(conectadas)}

    def _backup_diario(self) -> None:
        try:
            with self.trava:
                backup_diario(self.con, self.pastas, self.pasta_backup_extra)
        except Exception as erro:  # noqa: BLE001
            log.warning("Backup diário do banco falhou: %s", erro)

    def _laco_monitor(self) -> None:
        ultima_revarredura = time.time()
        self._backup_diario()
        ultimo_backup = time.time()
        while not self.parar.wait(INTERVALO_MONITOR):
            if time.time() - ultimo_backup > 3600:   # app aberto por dias: confere de hora em hora
                ultimo_backup = time.time()
                self._backup_diario()
                self.enfileirar("lixeira_automatica", {}, prioridade=-3)
            if self.em_segundo_plano() and time.time() > getattr(self, "_aprimorar_de_novo", 0):
                self.enfileirar("aprimorar", {}, prioridade=-6.5)   # depois da leitura, antes de converter vídeos
            chegaram, sairam = self.atualizar_unidades()
            if chegaram and self._threads:
                with self.trava:
                    bibs = self.con.execute(
                        f"""SELECT b.id FROM bibliotecas b JOIN unidades u ON u.id = b.unidade_id
                            WHERE b.ativa = 1 AND u.serial IN ({','.join('?' * len(chegaram))})""",
                        list(chegaram),
                    ).fetchall()
                for b in bibs:
                    log.info("HD conectado: varrendo biblioteca %s", b["id"])
                    self.enfileirar("varrer_biblioteca", {"biblioteca_id": b["id"]}, prioridade=1)
                self.enfileirar("processar_pendentes", {})
                self.enfileirar("lixeira_automatica", {}, prioridade=-3)
            if chegaram:
                for funcao in list(self.ao_chegar):
                    try:
                        funcao(chegaram)
                    except Exception:  # noqa: BLE001
                        log.exception("Falha ao avisar que um HD chegou")
            if sairam:
                log.info("HD(s) desconectado(s): %s (nada é apagado)", ", ".join(sairam))
            if chegaram or sairam:
                self._reconfigurar_vigia()
            self._despachar_eventos()
            if time.time() - ultima_revarredura > REVARRER_A_CADA_HORAS * 3600:
                ultima_revarredura = time.time()
                with self.trava:
                    for b in self.con.execute("SELECT id FROM bibliotecas WHERE ativa = 1").fetchall():
                        self.enfileirar("varrer_biblioteca", {"biblioteca_id": b["id"]})

    # ------------------------------------------------------------------ vigia de pastas

    def _iniciar_vigia(self) -> None:
        try:
            from watchdog.observers import Observer
        except ImportError:
            log.warning("watchdog não instalado: vigia de pastas desligado")
            return
        self._observador = Observer()
        self._observador.daemon = True
        self._observador.start()
        self._reconfigurar_vigia()

    def _reconfigurar_vigia(self) -> None:
        if self._observador is None:
            return
        from watchdog.events import FileSystemEventHandler

        motor = self

        class Manipulador(FileSystemEventHandler):
            def on_any_event(self, evento):  # noqa: N802
                # Só criar/apagar/mover/alterar. Abrir/ler arquivo (o próprio app
                # lendo as fotos) não conta, senão viraria um ciclo.
                if evento.is_directory or evento.event_type not in ("created", "deleted", "moved", "modified"):
                    return
                for c in (getattr(evento, "src_path", None), getattr(evento, "dest_path", None)):
                    if c:
                        with motor._trava_eventos:
                            motor._eventos[str(c)] = time.time()

        with self.trava:
            bibs = self.con.execute(
                """SELECT b.id, b.caminho_relativo, b.vigiar, u.serial FROM bibliotecas b
                   JOIN unidades u ON u.id = b.unidade_id WHERE b.ativa = 1"""
            ).fetchall()
        desejadas = {}
        for b in bibs:
            u = self.unidades.get(b["serial"])
            if u and b["vigiar"]:
                desejadas[b["id"]] = caminhos.juntar(u.raiz, b["caminho_relativo"])
        for bib_id in list(self._vigiados):
            if bib_id not in desejadas:
                try:
                    self._observador.unschedule(self._vigiados.pop(bib_id))
                except Exception:  # noqa: BLE001
                    pass
        for bib_id, pasta in desejadas.items():
            if bib_id in self._vigiados:
                continue
            try:
                self._vigiados[bib_id] = self._observador.schedule(Manipulador(), pasta, recursive=True)
                log.info("Vigiando %s", pasta)
            except Exception as erro:  # noqa: BLE001
                log.warning("Não consegui vigiar %s: %s", pasta, erro)

    def _despachar_eventos(self) -> None:
        agora = time.time()
        with self._trava_eventos:
            prontos = [c for c, t in self._eventos.items() if agora - t >= ESPERA_VIGIA]
            for c in prontos:
                del self._eventos[c]
        if not prontos:
            return
        total = 0
        with self.trava:
            for serial, u in self.unidades.items():
                linha = self.con.execute("SELECT id FROM unidades WHERE serial = ?", (serial,)).fetchone()
                if not linha:
                    continue
                daqui = [c for c in prontos if caminhos.relativo(u.raiz, c) is not None]
                if daqui:
                    self.con.execute("BEGIN IMMEDIATE")
                    try:
                        total += atualizar_caminhos(self.con, linha["id"], u.raiz, daqui)
                        self.con.execute("COMMIT")
                    except BaseException:
                        self.con.execute("ROLLBACK")
                        raise
        if total:
            log.info("Vigia: %d arquivo(s) mudaram", total)
            self.enfileirar("processar_pendentes", {})

    # ------------------------------------------------------------------ estado

    def estado(self) -> dict:
        with self.trava:
            fila = self.con.execute("SELECT COUNT(*) FROM tarefas WHERE status = 'pendente'").fetchone()[0]
            pendentes = self.con.execute("SELECT COUNT(*) FROM arquivos WHERE status = 'pendente'").fetchone()[0]
            fases = self.con.execute(
                """SELECT (SELECT COUNT(*) FROM midias WHERE miniatura_status = 'pendente') AS miniaturas,
                          (SELECT COUNT(*) FROM midias WHERE video_status = 'pendente') AS videos""").fetchone()
            esperado = None
            if self.progresso.fase == "varrendo" and self.tarefa_atual:
                bib = (self.tarefa_atual.get("dados") or {}).get("biblioteca_id")
                ultima = self.con.execute(
                    "SELECT encontrados FROM varreduras WHERE biblioteca_id = ? AND status = 'concluida' "
                    "ORDER BY id DESC LIMIT 1", (bib,)).fetchone() if bib else None
                esperado = ultima["encontrados"] if ultima else None
        p = self.progresso
        self.ritmo.anotar(p.fase, p.feitos)
        previsao = self.ritmo.prever(
            fase=p.fase, feitos=p.feitos, total=p.total, esperado_varredura=esperado,
            arquivos=pendentes, miniaturas=fases["miniaturas"], videos=fases["videos"],
            parado=self.pausado.is_set() or self.esperando_tela_cheia)
        return {
            "previsao": previsao,
            "pausado": self.pausado.is_set(),
            "progresso": self.progresso.como_dict(),
            "tarefa": self.tarefa_atual,
            "tarefas_na_fila": fila,
            "arquivos_pendentes": pendentes,
            "exiftool": self.exiftool_versao,
            "exiftool_ok": self.exiftool is not None,
            "ffmpeg": self.ffmpeg_versao,
            "placa_de_video": "h264_nvenc" in self.codificadores if self.ffmpeg else False,
            "tela_cheia": self.esperando_tela_cheia,
            "espera": self.por_que_espera(),
            "com_jogo": {"continuar": DESEMPENHO.continuar, "ocupado": DESEMPENHO.outros > FOLGADO},
            "ao_lado": [{"tipo": a["tipo"], "fase": a["progresso"].fase, "feitos": a["progresso"].feitos, "total": a["progresso"].total}
                        for a in list(self.ajudantes.values())],
            "ultimo_erro": self.ultimo_erro,
        }


# Quanto o app costuma fazer por segundo em cada fase (aprende enquanto trabalha).
RITMO_INICIAL = {"varrendo": 400.0, "processando": 15.0, "miniaturas": 8.0, "videos": 0.05, "relendo": 30.0,
                 "ia": 10.0, "rostos": 5.0, "texto": 0.6, "detalhes": 1.5, "de_perto": 1.5, "reforco": 0.7, "iguais": 60.0,
                 "quadros": 0.3, "quadros_reforco": 0.1}


class Ritmo:
    """Mede o ritmo de cada fase e estima quanto falta para tudo ficar em dia.
    Na fase atual usa a média desde que ela começou; nas próximas, o ritmo da última vez
    (guardado em ritmo.json, para a previsão já começar boa da próxima vez que o app abrir)."""

    def __init__(self, arquivo: Path | None = None):
        self.arquivo = arquivo
        self.por_segundo = dict(RITMO_INICIAL)
        if arquivo is not None:
            try:
                salvo = json.loads(arquivo.read_text(encoding="utf-8"))
                self.por_segundo.update({k: float(v) for k, v in salvo.items() if k in RITMO_INICIAL and float(v) > 0})
            except (OSError, ValueError, TypeError):
                pass
        self._inicio: tuple[str, int, float] | None = None   # (fase, feitos, quando) no começo da medição

    def anotar(self, fase: str, feitos: int, agora: float | None = None) -> None:
        agora = time.monotonic() if agora is None else agora
        if self._inicio is None or self._inicio[0] != fase or feitos < self._inicio[1]:
            self._inicio = (fase, feitos, agora)
            return
        _, antes, quando = self._inicio
        passou = agora - quando
        if fase in self.por_segundo and passou >= 2 and feitos > antes:
            self.por_segundo[fase] = (feitos - antes) / passou
            if self.arquivo is not None and int(passou) % 30 < 3:
                self._salvar()

    def _salvar(self) -> None:
        try:
            self.arquivo.write_text(json.dumps({k: round(v, 3) for k, v in self.por_segundo.items()}), encoding="utf-8")
        except OSError:
            pass

    def prever(self, fase: str, feitos: int, total: int | None, esperado_varredura: int | None,
               arquivos: int, miniaturas: int, videos: int, parado: bool) -> dict:
        """{"segundos": total estimado (None = ainda contando), "etapas": [...]} na ordem do trabalho."""
        r = self.por_segundo
        etapas = []
        contando = False
        if fase == "varrendo":
            if esperado_varredura and esperado_varredura > feitos:
                etapas.append(("varrendo", feitos, esperado_varredura, (esperado_varredura - feitos) / r["varrendo"]))
            else:
                contando = not esperado_varredura
                etapas.append(("varrendo", feitos, None, 0.0))
        # arquivos encontrados e ainda não lidos (+ as miniaturas que eles vão precisar)
        if fase == "processando" and total:
            restante = max(0, total - feitos)
            etapas.append(("processando", feitos, total, restante / r["processando"]))
            novos = restante
        else:
            etapas.append(("processando", 0, arquivos, arquivos / r["processando"]))
            novos = arquivos
        if fase == "miniaturas" and total:
            restante = max(0, total - feitos)
            etapas.append(("miniaturas", feitos, total, (restante + novos) / r["miniaturas"]))
        else:
            etapas.append(("miniaturas", 0, miniaturas + novos, (miniaturas + novos) / r["miniaturas"]))
        if fase == "videos" and total:
            etapas.append(("videos", feitos, total, max(0, total - feitos) / r["videos"]))
        else:
            etapas.append(("videos", 0, videos, videos / r["videos"]))
        segundos = sum(e[3] for e in etapas)
        return {
            "segundos": None if contando else round(segundos),
            "contando": contando,
            "parado": parado,
            "ritmo": {k: round(v, 2) for k, v in r.items()},
            "etapas": [{"fase": f, "feitos": a, "total": t, "segundos": round(s)} for f, a, t, s in etapas
                       if t or f == fase],
        }

