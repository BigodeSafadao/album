"""v0.19.0 — A placa de vídeo (DirectML, também a integrada ao processador) nas IAs que leem as fotos.

Nenhuma IA vai para a placa no escuro. Na primeira vez, cada modelo roda nos dois lugares com as mesmas entradas:
- se a placa não der a mesma resposta do processador, não serve (algumas devolvem lixo sem dar erro);
- se não for mais rápida, também não.
O resultado fica guardado e só é medido de novo se você trocar de placa, de driver de IA ou de modelo.
Com um jogo em tela cheia, o modelo volta para o processador, porque a placa é a mesma que desenha o jogo.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

import numpy as np

from galeria.desempenho import DESEMPENHO, nomes_das_placas

log = logging.getLogger(__name__)

DML = "DmlExecutionProvider"
ERRO_MAXIMO = 0.02             # diferença aceita entre as respostas (relativa)
GANHO = 1.05                   # empate fica no processador
REGRA = 1                      # mudou a regra de medir? aumenta, e tudo é medido de novo


def _abrir(arquivo: Path, na_placa: bool, fios: int | None = None, fixas: dict | None = None):
    import onnxruntime as ort
    o = ort.SessionOptions()
    o.log_severity_level = 3
    if na_placa:
        o.enable_mem_pattern = False                # exigido pelo DirectML
        o.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        for nome, valor in (fixas or {}).items():   # tamanho que nunca muda: a placa prepara tudo de uma vez
            o.add_free_dimension_override_by_name(nome, valor)
        return ort.InferenceSession(str(arquivo), sess_options=o, providers=[DML, "CPUExecutionProvider"])
    o.intra_op_num_threads = fios or DESEMPENHO.fios()
    return ort.InferenceSession(str(arquivo), sess_options=o, providers=["CPUExecutionProvider"])


def _amostra(forma: tuple, semente: int) -> np.ndarray:
    """Parecida com uma foto: manchas grandes de cor com um pouco de detalhe (ruído puro enganaria a comparação)."""
    r = np.random.default_rng(semente)
    n, c, h, w = forma
    grosso = r.uniform(-1, 1, (n, c, 7, 7))
    y, x = np.linspace(0, 5.999, h), np.linspace(0, 5.999, w)
    y0, x0 = y.astype(int), x.astype(int)
    fy, fx = (y - y0)[:, None], (x - x0)[None]
    a = grosso[:, :, y0][:, :, :, x0] * (1 - fy) * (1 - fx) + grosso[:, :, y0 + 1][:, :, :, x0] * fy * (1 - fx) \
        + grosso[:, :, y0][:, :, :, x0 + 1] * (1 - fy) * fx + grosso[:, :, y0 + 1][:, :, :, x0 + 1] * fy * fx
    return np.clip(a + r.normal(0, 0.06, forma), -1, 1).astype(np.float32)


def _dimensoes_fixas(entrada, formas: list[tuple]) -> dict[str, int]:
    """Medidas que o modelo deixa em aberto, mas que o app usa sempre iguais (ex.: uma foto por vez)."""
    saida: dict[str, int] = {}
    for eixo, nome in enumerate(entrada.shape):
        valores = {f[eixo] for f in formas}
        if isinstance(nome, str) and nome and len(valores) == 1:
            v = valores.pop()
            if saida.get(nome, v) != v:
                return {}
            saida[nome] = v
    return saida


def _rodar_todas(sessao, entradas: list[np.ndarray]) -> tuple[float, list]:
    nome = sessao.get_inputs()[0].name
    for e in entradas:
        sessao.run(None, {nome: e})                 # a primeira de cada tamanho é sempre mais lenta
    melhor, saidas = float("inf"), []
    for _ in range(2):
        t = time.perf_counter()
        saidas = [sessao.run(None, {nome: e}) for e in entradas]
        melhor = min(melhor, time.perf_counter() - t)
    return melhor / len(entradas), saidas


def diferenca(a: list, b: list) -> float:
    """A maior diferença relativa entre as respostas dos dois (0 = iguais)."""
    pior = 0.0
    for x, y in zip(a, b):
        for p, c in zip(x, y):
            p, c = np.asarray(p, dtype=np.float64), np.asarray(c, dtype=np.float64)
            if p.shape != c.shape or not np.isfinite(p).all():
                return float("inf")
            pior = max(pior, float(np.linalg.norm(p - c) / max(np.linalg.norm(c), 1e-3 * np.sqrt(c.size))))
    return pior


class Placa:
    def __init__(self) -> None:
        self.arquivo: Path | None = None
        self.medidas: dict[str, dict] = {}
        self.trava = threading.RLock()
        self.abrir = _abrir
        self._visto = (0.0, False)

    def carregar(self, arquivo: Path) -> None:
        self.arquivo = arquivo
        try:
            g = json.loads(arquivo.read_text("utf-8"))
            self.medidas = g["medidas"] if g["assinatura"] == self.assinatura() else {}
        except (OSError, ValueError, KeyError, TypeError):
            self.medidas = {}

    @staticmethod
    def assinatura() -> str:
        try:
            import onnxruntime as ort
            return " | ".join([str(REGRA), ort.__version__, *nomes_das_placas()])
        except Exception:  # noqa: BLE001
            return "sem IA"

    @staticmethod
    def existe() -> bool:
        try:
            import onnxruntime as ort
            return DML in ort.get_available_providers() and bool(nomes_das_placas())
        except Exception:  # noqa: BLE001
            return False

    def livre(self) -> bool:
        """Pode usar a placa agora? Com programa pesado aberto, só se você escolheu "Continuar" e ele não está em tela cheia
        (o jogo em tela cheia desenha com a mesma placa)."""
        if not DESEMPENHO.pesado():
            return True
        if not DESEMPENHO.continuar:
            return False
        if time.time() - self._visto[0] > 3:
            from galeria.sistema import janela_em_tela_cheia
            self._visto = (time.time(), janela_em_tela_cheia())
        return not self._visto[1]

    @staticmethod
    def chave(arquivo: Path) -> str:
        return "/".join(arquivo.parts[-3:])

    def medida(self, arquivo: Path) -> dict | None:
        m = self.medidas.get(self.chave(arquivo))
        try:
            return m if m and m["tamanho"] == arquivo.stat().st_size else None
        except OSError:
            return None

    def medir(self, arquivo: Path, formas: list[tuple]) -> dict:
        with self.trava:
            m: dict = {"tamanho": arquivo.stat().st_size, "processador": None, "placa": None, "fixas": {}, "vale": False, "motivo": ""}
            entradas = [_amostra(f, k) for k, f in enumerate(formas)]
            DESEMPENHO.abrindo_modelo(90)
            # Um de cada vez na memória: o modelo grande ocupa quase 2 GB.
            sessao = self.abrir(arquivo, False, DESEMPENHO.fios("medio"))
            m["fixas"] = _dimensoes_fixas(sessao.get_inputs()[0], formas)
            m["processador"], certas = _rodar_todas(sessao, entradas)
            del sessao
            try:
                sessao = self.abrir(arquivo, True, None, m["fixas"])
                if DML not in sessao.get_providers():
                    raise RuntimeError("a placa não abriu este modelo")
                m["placa"], dela = _rodar_todas(sessao, entradas)
                del sessao
                erro = diferenca(dela, certas)
                m["erro"] = round(erro, 5) if np.isfinite(erro) else None
                if erro > ERRO_MAXIMO:
                    m["motivo"] = "a resposta saiu diferente"
                elif m["placa"] * GANHO > m["processador"]:
                    m["motivo"] = "o processador é mais rápido"
                else:
                    m["vale"] = True
            except Exception as e:  # noqa: BLE001 (placa que não roda este modelo)
                log.info("Placa de vídeo: %s não rodou (%s)", self.chave(arquivo), str(e)[:200])
                m["motivo"] = "a placa não roda esta IA"
            for k in ("processador", "placa"):
                m[k] = round(m[k], 5) if m[k] else None
            log.info("Placa de vídeo: %s → %s", self.chave(arquivo), m)
            self.medidas[self.chave(arquivo)] = m
            self._salvar()
            return m

    def reprovar(self, arquivo: Path, motivo: str) -> None:
        with self.trava:
            m = self.medidas.get(self.chave(arquivo))
            if m:
                m["vale"], m["motivo"] = False, motivo
                self._salvar()

    def esquecer(self) -> None:
        with self.trava:
            self.medidas = {}
            self._salvar()

    def _salvar(self) -> None:
        if self.arquivo is None:
            return
        try:
            tmp = self.arquivo.with_suffix(".tmp")
            tmp.write_text(json.dumps({"assinatura": self.assinatura(), "medidas": self.medidas}, ensure_ascii=False, indent=1), "utf-8")
            os.replace(tmp, self.arquivo)
        except OSError:
            log.warning("Não consegui guardar a medida da placa de vídeo.")


PLACA = Placa()


class Sessao:
    """Um modelo que anda entre a placa e o processador. Por fora, igual à sessão do onnxruntime."""

    def __init__(self, arquivo: Path, formas: list[tuple], fios: int | None = None):
        self.arquivo, self.fios = arquivo, fios
        # Com jogo aberto a medida sairia errada: trabalha no processador e mede na próxima vez.
        self.medida = PLACA.medida(arquivo) or (PLACA.medir(arquivo, formas) if PLACA.livre() else {"vale": False})
        self.trava = threading.RLock()
        self.sessao, self.na_placa = None, False
        self._escolher()

    def _escolher(self):
        quer = bool(self.medida["vale"]) and PLACA.livre()
        if self.sessao is None or quer != self.na_placa:
            mudou = self.sessao is not None
            self.sessao = None                      # solta um antes de abrir o outro
            DESEMPENHO.abrindo_modelo(30)
            try:
                self.sessao = PLACA.abrir(self.arquivo, quer, self.fios, self.medida.get("fixas"))
            except Exception:  # noqa: BLE001
                if not quer:
                    raise
                self._desistir("a placa não abriu esta IA")
                return self.sessao
            self.na_placa = quer
            if mudou:
                log.info("Placa de vídeo: %s passou para %s.", PLACA.chave(self.arquivo), "a placa" if quer else "o processador")
        return self.sessao

    def _desistir(self, motivo: str) -> None:
        log.warning("Placa de vídeo: %s (%s). Seguindo no processador.", motivo, PLACA.chave(self.arquivo), exc_info=True)
        PLACA.reprovar(self.arquivo, motivo)
        self.medida = {**self.medida, "vale": False}
        self.sessao, self.na_placa = None, False
        self.sessao = PLACA.abrir(self.arquivo, False, self.fios, None)

    def run(self, saidas, entrada):
        with self.trava:
            sessao = self._escolher()
            try:
                return sessao.run(saidas, entrada)
            except Exception:  # noqa: BLE001
                if not self.na_placa:
                    raise
                sessao = None
                self._desistir("a placa falhou no meio do trabalho")
                return self.sessao.run(saidas, entrada)

    def get_inputs(self):
        return self.sessao.get_inputs()

    def get_providers(self):
        return self.sessao.get_providers()
