"""v0.16.0 — Quanto do PC o app pode usar.

- **Modos**: automático (leve enquanto você usa o PC, força total com ele parado), leve, médio e força total.
- **Ajuste constante**: a cada 2 s o app vê quanto os OUTROS programas usam do processador. Jogo ou programa pesado: a IA para, e
  volta quando sobrar PC. (Tela cheia já parava tudo; isto vale também para jogo em janela.)
- **Teste de 2 minutos**: mede núcleos, tamanho de bloco, IAs juntas, placa de vídeo e memória, e guarda o que for mais rápido.

Uma IA de cada vez é o normal: no processador, IAs juntas dividem a mesma força. Só rodam juntas se o teste mostrar ganho.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import statistics
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

MODOS = ("auto", "leve", "medio", "forca")
PARADO_DEPOIS = 180            # segundos sem mouse nem teclado = PC parado
# % do processador usado por outros programas: acima de PESADO a IA para; abaixo de CABE volta no leve (um terço do PC, que cabe
# junto); só abaixo de FOLGADO pode ir à força total.
PESADO, CABE, FOLGADO = 50.0, 42.0, 25.0
VOLTAR_DEPOIS = 30             # segundos de folga antes de voltar
GANHO_MINIMO = 1.10            # IAs juntas só se renderem pelo menos 10% a mais
MEMORIA_JUNTAS = 6 * 1024 ** 3
NORMAL, ABAIXO = 0x20, 0x4000


# ============================================================================ o que o Windows conta

def segundos_sem_uso() -> float:
    """Há quanto tempo ninguém mexe no mouse nem no teclado."""
    if sys.platform != "win32":
        return 0.0
    try:
        import ctypes

        class Ultimo(ctypes.Structure):
            _fields_ = [("tam", ctypes.c_uint), ("quando", ctypes.c_uint)]
        u = Ultimo()
        u.tam = ctypes.sizeof(u)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(u)):
            return 0.0
        return ((ctypes.windll.kernel32.GetTickCount() - u.quando) & 0xFFFFFFFF) / 1000
    except Exception:  # noqa: BLE001
        return 0.0


def _tempos() -> tuple[float, float, float] | None:
    """(tempo ocioso, tempo total, tempo deste app) do processador, na mesma unidade."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32")
            k.GetCurrentProcess.restype = wintypes.HANDLE
            k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
            v = [wintypes.FILETIME() for _ in range(7)]
            r = [ctypes.byref(x) for x in v]
            if not k.GetSystemTimes(r[0], r[1], r[2]) or not k.GetProcessTimes(k.GetCurrentProcess(), r[3], r[4], r[5], r[6]):
                return None
            n = [(x.dwHighDateTime << 32) + x.dwLowDateTime for x in v]
            return n[0], n[1] + n[2], n[5] + n[6]          # o tempo "kernel" já inclui o ocioso
        campos = [int(x) for x in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:9]]
        t = os.times()
        return campos[3] + campos[4], sum(campos), (t.user + t.system) * os.sysconf("SC_CLK_TCK")
    except Exception:  # noqa: BLE001
        return None


class Medidor:
    """Uso do processador entre uma leitura e a outra: (outros programas, este app), em %."""

    def __init__(self) -> None:
        self.antes = _tempos()

    def ler(self) -> tuple[float, float]:
        agora, antes = _tempos(), self.antes
        self.antes = agora
        if not agora or not antes or agora[1] <= antes[1]:
            return 0.0, 0.0
        total = agora[1] - antes[1]
        meu = min(100.0, max(0.0, (agora[2] - antes[2]) / total * 100))
        usado = min(100.0, max(0.0, 100 - (agora[0] - antes[0]) / total * 100))
        return max(0.0, usado - meu), meu


def memoria() -> tuple[int, int]:
    """(total, livre) em bytes."""
    from galeria.carregar import memoria_livre
    livre = memoria_livre()
    try:
        if sys.platform == "win32":
            import ctypes
            kb = ctypes.c_ulonglong()
            if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kb)):
                return kb.value * 1024, livre
            return livre, livre
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"), livre
    except Exception:  # noqa: BLE001
        return livre, livre


def nome_do_processador() -> str:
    try:
        if sys.platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return " ".join(str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).split())
        for linha in Path("/proc/cpuinfo").read_text().splitlines():
            if linha.startswith("model name"):
                return " ".join(linha.partition(":")[2].split())
    except Exception:  # noqa: BLE001
        pass
    return platform.processor() or "Processador"


def nomes_das_placas() -> list[str]:
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        from ctypes import wintypes

        class Tela(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("nome", wintypes.WCHAR * 32), ("texto", wintypes.WCHAR * 128),
                        ("estado", wintypes.DWORD), ("id", wintypes.WCHAR * 128), ("chave", wintypes.WCHAR * 128)]
        achadas, i = [], 0
        while i < 32:
            d = Tela()
            d.cb = ctypes.sizeof(d)
            if not ctypes.windll.user32.EnumDisplayDevicesW(None, i, ctypes.byref(d), 0):
                break
            if d.texto and not d.estado & 8 and not re.search("virtual|parsec|remote|basic|básic", d.texto, re.I):               # 8 = tela de mentira (acesso remoto)
                achadas.append(d.texto)
            i += 1
        return list(dict.fromkeys(achadas))
    except Exception:  # noqa: BLE001
        return []


def prioridade(classe: int) -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32")
            k.GetCurrentProcess.restype = wintypes.HANDLE
            k.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            k.SetPriorityClass(k.GetCurrentProcess(), classe)
        except Exception:  # noqa: BLE001
            pass


# ============================================================================ quanto usar agora

class Desempenho:
    """Decide o nível de agora: "pausa", "leve", "medio" ou "forca"."""

    def __init__(self) -> None:
        self.nucleos = os.cpu_count() or 2
        self.modo = "auto"
        self.continuar = False                    # você escolheu: trabalhar mesmo com jogo aberto
        self.nivel, self.motivo = "leve", ""
        self.outros = self.meu = 0.0
        self.ignorar_outros = lambda: False       # o FFmpeg do próprio app não conta como "outro programa"
        self.sem_uso = segundos_sem_uso
        self.carencia_ate = 0.0                   # abrir um modelo faz o antivírus trabalhar: não é "outro programa"
        self.arquivo: Path | None = None
        self.resultado: dict | None = None
        self.teste: Teste | None = None
        self._pesado_desde: float | None = None
        self._folga_desde: float | None = None
        self._pausado = False
        self._classe = NORMAL

    def carregar(self, arquivo: Path, modo: str | None, continuar: bool = False) -> None:
        self.arquivo = arquivo
        self.continuar = continuar
        self.modo = modo if modo in MODOS else "auto"
        try:
            self.resultado = json.loads(arquivo.read_text("utf-8"))
            self._usar_resultado()
        except (OSError, ValueError, KeyError, TypeError):
            self.resultado = None
        self.decidir()

    def mudar_modo(self, modo: str) -> None:
        self.modo = modo
        self._pausado, self._pesado_desde, self._folga_desde = False, None, None
        self.decidir()

    def mudar_com_jogo(self, continuar: bool) -> None:
        self.continuar = continuar
        # Passou a parar com o PC já ocupado: para agora, sem esperar os segundos de costume.
        self._pausado = not continuar and self.outros >= CABE
        self._pesado_desde = self._folga_desde = None
        self.decidir()

    def juntas(self) -> int:
        """Quantas IAs rodam ao mesmo tempo agora."""
        return int((self.resultado or {}).get("juntas") or 1) if self.nivel == "forca" else 1

    def fios(self, nivel: str | None = None) -> int:
        """Núcleos para cada IA."""
        n, nivel = self.nucleos, nivel or self.nivel
        # Medida feita com o PC ocupado pode sair baixa demais: nunca menos que a metade (os núcleos de verdade).
        melhor = min(n, max(int((self.resultado or {}).get("fios") or n), n // 2))
        if nivel == "forca":
            return max(1, melhor // self.juntas())
        return max(1, min(melhor, n // 3 if nivel in ("leve", "pausa") else n // 2))

    def amostra(self, outros: float, meu: float = 0.0, agora: float | None = None) -> None:
        """Uma leitura nova (a cada 2 s). Média que segue rápido, para um pico de 1 s não parar tudo."""
        agora = time.time() if agora is None else agora
        if self.ignorar_outros() or agora < self.carencia_ate:
            outros = min(outros, self.outros)
        self.outros += (outros - self.outros) * 0.4
        self.meu += (meu - self.meu) * 0.4
        if self.outros >= PESADO:
            self._folga_desde = None
            self._pesado_desde = self._pesado_desde or agora
            if agora - self._pesado_desde >= 6:
                self._pausado = True
        else:
            self._pesado_desde = None
            if self.outros > CABE:
                self._folga_desde = None
            else:
                self._folga_desde = self._folga_desde or agora
                if agora - self._folga_desde >= VOLTAR_DEPOIS:
                    self._pausado = False
        self.decidir()

    def pesado(self) -> bool:
        """Jogo ou programa pesado aberto agora (mesmo que você tenha escolhido continuar)."""
        return self._pausado

    def abrindo_modelo(self, segundos: float) -> None:
        self.carencia_ate = max(self.carencia_ate, time.time() + segundos)

    def decidir(self) -> None:
        if self._pausado and not self.continuar:
            nivel, motivo = "pausa", "outro programa precisa do PC"
        elif self.modo == "forca":
            nivel, motivo = "forca", "usando tudo"
        elif self.modo in ("leve", "medio"):
            nivel, motivo = self.modo, "modo escolhido por você"
        elif self.outros > FOLGADO:
            nivel, motivo = "leve", "outros programas trabalhando"
        elif self.sem_uso() >= PARADO_DEPOIS and self._folga_desde is not None:
            nivel, motivo = "forca", "ninguém está usando o PC"
        else:
            nivel, motivo = "leve", "você está usando o PC"
        if nivel != self.nivel:
            log.info("Desempenho: %s → %s (%s; outros programas: %.0f%%)", self.nivel, nivel, motivo, self.outros)
        self.nivel, self.motivo = nivel, motivo
        # Com outro programa trabalhando, o Windows atende ele primeiro e o app usa o que sobrar, mesmo em força total.
        classe = NORMAL if (nivel == "forca" and self.outros <= FOLGADO) or self.testando() else ABAIXO
        if classe != self._classe:
            self._classe = classe
            prioridade(classe)

    # ------------------------------------------------------------------ teste

    def assinatura(self) -> str:
        return " | ".join([nome_do_processador(), str(self.nucleos), str(round(memoria()[0] / 1024 ** 3)), *nomes_das_placas()])

    def _usar_resultado(self) -> None:
        from galeria import aprimorar
        aprimorar.MOTOR.usar_ajuste(int(self.resultado["fios"]), int(self.resultado["bloco"]), self.resultado.get("placa_bloco"))

    def guardar(self, resultado: dict) -> None:
        self.resultado = resultado
        self._usar_resultado()
        if self.arquivo is not None:
            tmp = self.arquivo.with_suffix(".tmp")
            tmp.write_text(json.dumps(resultado, ensure_ascii=False, indent=1), "utf-8")
            os.replace(tmp, self.arquivo)
        self.decidir()

    def testando(self) -> bool:
        return self.teste is not None and self.teste.rodando

    def publico(self) -> dict:
        r = self.resultado
        return {"modo": self.modo, "continuar": self.continuar, "nivel": self.nivel, "motivo": self.motivo, "nucleos": self.nucleos, "fios": self.fios(),
                "fios_por_modo": {m: self.fios(m) for m in ("leve", "medio", "forca")}, "juntas": self.juntas(),
                "outros": round(self.outros), "meu": round(self.meu), "resultado": r,
                "mudou": bool(r) and r.get("assinatura") != self.assinatura(), "teste": self.teste.publico() if self.teste else None}


DESEMPENHO = Desempenho()


# ============================================================================ o teste de 2 minutos

LADO = 160                     # o pedaço de foto que cada medida processa
ETAPAS = [("pc", "Conhecendo o seu PC", 6), ("nucleos", "Testando os núcleos", 32), ("blocos", "Achando o melhor tamanho de bloco", 24),
          ("juntas", "Uma, duas e três IAs ao mesmo tempo", 36), ("placa", "Testando a placa de vídeo", 14), ("memoria", "Medindo a memória", 8)]


class Cancelado(Exception):
    pass


class Teste:
    def __init__(self, dono: Desempenho, antes=None, depois=None, ritmo: float = 1.0) -> None:
        self.dono, self.antes, self.depois, self.ritmo = dono, antes, depois, ritmo
        self.parar = threading.Event()
        self.rodando, self.erro, self.cancelado = True, "", False
        self.etapa, self.feitas = 0, 0.0
        self.inicio_etapa = float("inf")             # o relógio só anda quando o app ficar quieto
        self.velocidade: list[float] = []          # megapixels por segundo, para o gráfico ao vivo
        self.total = sum(e[2] for e in ETAPAS) * ritmo
        self.trava = threading.Lock()
        self.fio = threading.Thread(target=self._rodar, name="teste-desempenho", daemon=True)
        self.fio.start()

    def publico(self) -> dict:
        gasto = max(0.0, min(ETAPAS[self.etapa][2] * self.ritmo, time.monotonic() - self.inicio_etapa)) if self.rodando else 0
        f = 1.0 if not self.rodando and not self.erro and not self.cancelado else min(0.995, (self.feitas + gasto) / self.total)
        with self.trava:
            v = self.velocidade[-60:]
        return {"rodando": self.rodando, "fracao": f, "restam": max(0, round(self.total * (1 - f))), "total": round(self.total), "etapa": self.etapa,
                "etapas": [e[1] for e in ETAPAS], "velocidade": [round(x, 4) for x in v], "erro": self.erro, "cancelado": self.cancelado}

    # ------------------------------------------------------------------ medir

    def _sessao(self, fios: int, placa: bool = False):
        import onnxruntime as ort
        from galeria.aprimorar import MODELO
        o = ort.SessionOptions()
        o.log_severity_level = 3
        if placa:
            o.enable_mem_pattern = False
            o.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            return ort.InferenceSession(str(MODELO), sess_options=o, providers=["DmlExecutionProvider", "CPUExecutionProvider"])
        o.intra_op_num_threads = fios
        return ort.InferenceSession(str(MODELO), sess_options=o, providers=["CPUExecutionProvider"])

    def _medir(self, sessoes: list, segundos: float, lado: int = LADO, util: int | None = None) -> float:
        """Megapixels por segundo, somando todas as IAs. Usa a mediana: um engasgo do Windows não estraga a conta."""
        import numpy as np
        util = util or lado
        x = np.random.default_rng(1).random((1, 3, lado, lado), dtype=np.float32)
        for s in sessoes:
            self._conferir()
            s.run(None, {"x": x})                  # aquecer
        fim = time.monotonic() + segundos * self.ritmo
        tempos: list[list[float]] = [[] for _ in sessoes]
        erros: list[Exception] = []

        def uma(k: int) -> None:
            try:
                while not self.parar.is_set() and (time.monotonic() < fim or len(tempos[k]) < 2):
                    t = time.perf_counter()
                    sessoes[k].run(None, {"x": x})
                    d = time.perf_counter() - t
                    tempos[k].append(d)
                    with self.trava:
                        self.velocidade.append(util * util / 1e6 / d * len(sessoes))
            except Exception as e:  # noqa: BLE001
                erros.append(e)
        fios = [threading.Thread(target=uma, args=(k,), daemon=True) for k in range(1, len(sessoes))]
        for f in fios:
            f.start()
        uma(0)
        for f in fios:
            f.join()
        self._conferir()
        if erros:
            raise erros[0]
        return sum(util * util / 1e6 / statistics.median(t) for t in tempos)

    def _confere(self, placa, processador, lado: int) -> bool:
        """A placa devolve a mesma imagem que o processador? (algumas devolvem lixo)"""
        import numpy as np
        y, x = np.mgrid[0:lado, 0:lado] / lado
        img = np.stack([x, y, (np.sin(x * 40) * np.cos(y * 30) + 1) / 2]).astype(np.float32)[None]
        a, b = placa.run(None, {"x": img})[0], processador.run(None, {"x": img})[0]
        erro = float(np.abs(a - b).mean()) if np.isfinite(a).all() else float("inf")
        log.info("Teste: diferença entre a placa de vídeo e o processador: %.5f", erro)
        return erro < 0.01

    def _conferir(self) -> None:
        if self.parar.is_set():
            raise Cancelado()

    def _ir(self, k: int) -> float:
        self._conferir()
        self.feitas = sum(e[2] for e in ETAPAS[:k]) * self.ritmo
        self.etapa, self.inicio_etapa = k, time.monotonic()
        return ETAPAS[k][2]

    # ------------------------------------------------------------------ roteiro

    def _rodar(self) -> None:
        try:
            if self.antes:
                self.antes()
            self.dono.guardar(self._roteiro())
        except Cancelado:
            self.cancelado = True
        except Exception as e:  # noqa: BLE001
            log.exception("Teste de desempenho")
            self.erro = f"O teste não terminou: {e}"
        finally:
            self.rodando = False
            self.dono.decidir()
            if self.depois:
                self.depois()

    def _roteiro(self) -> dict:
        import numpy as np
        from galeria import aprimorar
        n = self.dono.nucleos
        s = self._ir(0)
        medidor = Medidor()
        self.parar.wait(s * self.ritmo)
        outros = medidor.ler()[0]
        total, livre = memoria()

        s = self._ir(1)
        opcoes = sorted({n, max(1, n * 2 // 3), max(1, n // 2), max(1, n // 3)}, reverse=True)
        nucleos = {f: self._medir([self._sessao(f)], s / len(opcoes)) for f in opcoes}
        fios = max(opcoes, key=lambda f: nucleos[f])

        s = self._ir(2)
        sessao, margem = self._sessao(fios), 2 * aprimorar.MARGEM
        blocos = {b: self._medir([sessao], s / len(aprimorar.BLOCOS), b + margem, b) for b in aprimorar.BLOCOS}
        bloco = max(blocos, key=blocos.get)

        s = self._ir(3)
        juntas = {1: self._medir([sessao], s / 3)}
        for k in (2, 3):
            juntas[k] = self._medir([self._sessao(max(1, fios // k)) for _ in range(k)], s / 3)
        quantas = max(juntas, key=juntas.get)
        if juntas[quantas] < juntas[1] * GANHO_MINIMO or livre < MEMORIA_JUNTAS or fios < quantas * 2:
            quantas = 1

        s = self._ir(4)
        placa = placa_bloco = None
        try:
            import onnxruntime as ort
            if "DmlExecutionProvider" in ort.get_available_providers() and nomes_das_placas():
                p = self._sessao(1, True)
                if self._confere(p, sessao, 128 + margem):
                    por = {b: self._medir([p], (s - 2) / 3, b + margem, b) for b in (128, 192, 256)}
                    # Quase empate: bloco menor, para a tela não engasgar enquanto a placa trabalha.
                    placa_bloco = min(b for b in por if por[b] >= max(por.values()) * 0.9)
                    placa = por[placa_bloco]
        except Cancelado:
            raise
        except Exception as e:  # noqa: BLE001 (placa que não roda IA)
            log.info("Teste: a placa de vídeo não rodou o modelo (%s)", e)
        melhor = max(blocos.values())

        s = self._ir(5)
        a = np.ones(32 * 1024 * 1024, dtype=np.float32)        # 128 MB: não cabe no cache
        b = np.empty_like(a)
        taxas, fim = [], time.monotonic() + s * self.ritmo
        while time.monotonic() < fim:
            self._conferir()
            t = time.perf_counter()
            np.copyto(b, a)
            taxas.append(2 * a.nbytes / (time.perf_counter() - t) / 1e9)
            time.sleep(0.02)
        placa_vale = placa is not None and placa > melhor * 1.3
        forca = max(melhor, placa or 0)
        return {"quando": time.strftime("%Y-%m-%dT%H:%M:%S"), "assinatura": self.dono.assinatura(), "processador": nome_do_processador(),
                "placas": nomes_das_placas(), "nucleos_do_pc": n, "memoria": total, "memoria_livre": livre,
                "memoria_gbs": round(statistics.median(taxas), 1) if taxas else None, "fios": fios, "bloco": bloco, "juntas": quantas,
                "por_nucleos": {str(k): round(v, 4) for k, v in nucleos.items()}, "por_bloco": {str(k): round(v, 4) for k, v in blocos.items()},
                "por_juntas": {str(k): round(v, 4) for k, v in juntas.items()}, "placa": round(placa, 4) if placa else None,
                "placa_vale": placa_vale, "placa_bloco": placa_bloco if placa_vale else None, "outros": round(outros), "velocidade": round(melhor, 4),
                "classe": "forte" if forca >= 0.1 else "medio" if forca >= 0.022 else "leve"}
