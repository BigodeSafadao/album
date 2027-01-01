"""v0.14.0 — Vídeos que carregam inteiros (até 100%) enquanto você assiste.

Dois casos:
- **O navegador toca o arquivo direto** (`Leitura`): o app lê o arquivo inteiro do HD, na velocidade máxima. O Windows
  guarda o que foi lido na memória, e o vídeo para de depender do HD externo. Nada é copiado para o disco.
- **O vídeo precisa de preparo** (`Preparo`: MKV, HEVC que o PC não toca...): o FFmpeg prepara em pedaços de ~4 s, sem
  esperar você assistir. Pulou para longe? Começa dali, e depois volta para preencher o que faltou. Os pedaços ficam numa
  pasta temporária: os últimos vídeos ficam guardados (reabrir é na hora) e tudo é apagado quando o app abre.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path

from galeria.videos import ESCALA, VIDEO_REAL, pode_copiar
from galeria import videos as videos_mod

log = logging.getLogger(__name__)

LIMITE_CACHE = 12 * 1024 ** 3
FOLGA_DISCO = 3 * 1024 ** 3
SEGUNDOS_PEDACO = 4
ARQUIVOS = re.compile(r"^(lista\.m3u8|init\.mp4|p\d{5}\.m4s)$")
# Abaixo do normal no Windows: quem toca o vídeo na tela tem a preferência do processador.
BANDEIRAS = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


class SemEspaco(Exception):
    pass


def memoria_livre() -> int:
    """Bytes de memória que o Windows pode usar para guardar o vídeo lido."""
    try:
        import ctypes

        class M(ctypes.Structure):
            _fields_ = [("tam", ctypes.c_ulong), ("uso", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("total", "livre", "a", "b", "c", "d", "e")]
        m = M()
        m.tam = ctypes.sizeof(m)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return int(m.livre)
    except Exception:  # noqa: BLE001
        pass
    try:
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (ValueError, OSError, AttributeError):
        return 2 * 1024 ** 3


class Leitura:
    """Lê o arquivo inteiro para a memória do sistema."""

    def __init__(self, midia_id: int, caminho: str) -> None:
        self.chave, self.midia_id, self.caminho = secrets.token_hex(8), midia_id, caminho
        self.total = os.path.getsize(caminho)
        self.limite = min(self.total, int(memoria_livre() * 0.6))
        self.lido, self.erro = 0, None
        self.parar = threading.Event()
        threading.Thread(target=self._ler, name="video-leitura", daemon=True).start()

    def _ler(self) -> None:
        try:
            with open(self.caminho, "rb", buffering=0) as f:
                while not self.parar.is_set() and self.lido < self.limite:
                    bloco = f.read(4 << 20)
                    if not bloco:
                        break
                    self.lido += len(bloco)
        except OSError as erro:
            self.erro = str(erro)

    def estado(self) -> dict:
        f = self.lido / self.total if self.total else 1.0
        return {"chave": self.chave, "fracao": f, "partes": [[0, f]], "completo": self.lido >= self.total,
                "cabe": self.limite >= self.total, "erro": self.erro}


class Trecho:
    def __init__(self, n: int, pasta: Path, inicio: float, fim: float | None) -> None:
        self.n, self.pasta, self.inicio, self.fim = n, pasta, inicio, fim
        self.proc: subprocess.Popen | None = None
        self.fechado = False
        self.erro = ""
        self.nvenc = False
        self._visto, self._fim = (0.0, inicio), None

    def prontos(self) -> float:
        """Até que segundo do vídeo este trecho já está pronto. (Lê a lista no máximo 5x por segundo: no Windows, ler na
        hora em que o FFmpeg troca o arquivo atrapalha a troca.)"""
        if self._fim is not None or time.time() - self._visto[0] < 0.2:
            return self._fim if self._fim is not None else self._visto[1]
        try:
            texto = (self.pasta / "lista.m3u8").read_text("utf-8", "replace")
        except OSError:
            return self.inicio
        ate = self.inicio + sum(float(x) for x in re.findall(r"#EXTINF:([\d.]+)", texto))
        self._visto = (time.time(), ate)
        if self.fechado and "#EXT-X-ENDLIST" in texto:
            self._fim = ate
        return ate


class Preparo:
    def __init__(self, raiz: Path, midia_id: int, caminho: str, modo: str, audio: int | None, video: dict,
                 duracao: float, ffmpeg: str, codificadores) -> None:
        self.chave = secrets.token_hex(8)
        self.midia_id, self.caminho, self.modo, self.audio = midia_id, caminho, modo, audio
        self.video, self.duracao, self.ffmpeg, self.codificadores = video, duracao, ffmpeg, codificadores
        self.pasta = raiz / self.chave
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.trechos: list[Trecho] = []
        self.trava = threading.RLock()
        self.usado = time.time()
        self.ativo = True
        self.erro = ""
        self.pedido_n = 0

    def serve(self, midia_id: int, modo: str, audio: int | None, caminho: str) -> bool:
        return (self.midia_id, self.modo, self.audio, self.caminho) == (midia_id, modo, audio, caminho)

    # ------------------------------------------------------------------ comando

    def _inicio_de_verdade(self, t: float) -> float:
        """Sem reconverter, só dá para começar numa imagem inteira (keyframe): descobre qual é, para o tempo e as
        legendas ficarem certos."""
        r = subprocess.run([self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-copyts", "-ss", f"{t:.3f}",
                            "-i", self.caminho, "-map", VIDEO_REAL, "-c", "copy", "-frames:v", "1", "-f", "framecrc", "-"],
                           capture_output=True, timeout=60, creationflags=BANDEIRAS)
        texto = r.stdout.decode("utf-8", "replace")
        base = re.search(r"#tb 0: (\d+)/(\d+)", texto)
        q = re.search(r"^0,\s*(-?\d+),\s*(-?\d+),", texto, re.M)
        if base and q:
            achado = int(q.group(2)) * int(base.group(1)) / int(base.group(2))
            if t - 60 < achado <= t + 0.5:
                return max(0.0, achado)
        return t

    def _comando(self, trecho: Trecho) -> list[str]:
        copiar = self.modo == "copiar" and pode_copiar(self.video)
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin"]
        if trecho.inicio > 0:
            cmd += ["-ss", f"{trecho.inicio + (0.01 if copiar else 0):.3f}"]
        cmd += ["-i", self.caminho]
        if trecho.fim is not None:
            cmd += ["-t", f"{max(1.0, trecho.fim - trecho.inicio):.3f}"]
        cmd += ["-map", VIDEO_REAL]
        if self.audio is not None:
            cmd += ["-map", f"0:a:{int(self.audio)}?"]
        cmd += ["-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1"]
        if copiar:
            cmd += ["-c:v", "copy"]
            if self.video["codec"] == "hevc":
                cmd += ["-tag:v", "hvc1"]
        else:
            cmd += ["-vf", ESCALA + ",format=yuv420p"]
            if "h264_nvenc" in self.codificadores and not videos_mod._nvenc_falhou:
                trecho.nvenc = True
                cmd += ["-c:v", "h264_nvenc", "-preset", "p3", "-rc", "vbr", "-cq", "23", "-b:v", "0"]
            else:
                cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-threads", "0"]
            cmd += ["-force_key_frames", "expr:gte(t,n_forced*2)"]
        return cmd + ["-c:a", "aac", "-b:a", "160k", "-ac", "2", "-avoid_negative_ts", "make_zero", "-f", "hls",
                      "-hls_time", str(SEGUNDOS_PEDACO), "-hls_playlist_type", "event", "-hls_segment_type", "fmp4",
                      "-hls_fmp4_init_filename", "init.mp4", "-hls_segment_filename", "p%05d.m4s",
                      "-hls_flags", "temp_file", "lista.m3u8"]

    # ------------------------------------------------------------------ trechos

    def _abrir(self, inicio: float, fim: float | None) -> Trecho:
        if self.modo == "copiar" and inicio > 0:
            inicio = self._inicio_de_verdade(inicio)
        with self.trava:
            if not self.ativo:
                raise RuntimeError("o vídeo foi fechado")
            tr = Trecho(len(self.trechos), self.pasta / str(len(self.trechos)), inicio, fim)
            tr.pasta.mkdir(exist_ok=True)
            self.trechos.append(tr)
            tr.proc = subprocess.Popen(self._comando(tr), cwd=tr.pasta, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.PIPE, creationflags=BANDEIRAS)
        threading.Thread(target=self._acompanhar, args=(tr,), name="video-preparo", daemon=True).start()
        return tr

    def _acompanhar(self, tr: Trecho) -> None:
        erro = tr.proc.stderr.read().decode("utf-8", "replace").strip()
        tr.proc.wait()
        codigo = tr.proc.returncode
        with self.trava:
            interrompido = tr.fechado
            self._fechar_lista(tr)
            if codigo != 0 and not interrompido:
                tr.erro = erro[-300:] or f"código {codigo}"
                if tr.nvenc and tr.prontos() <= tr.inicio:
                    videos_mod._nvenc_falhou = True
            tr.fechado = True
            if interrompido or not self.ativo:
                return
        if codigo != 0:
            if tr.nvenc and tr.prontos() <= tr.inicio:      # a placa não aceitou: usa o processador daqui em diante
                log.info("Vídeo %s: sem a placa de vídeo, usando o processador", self.midia_id)
                return                                     # `em` tenta de novo
            log.warning("Vídeo %s: o preparo parou (%s)", self.midia_id, tr.erro)
            if tr.prontos() <= tr.inicio + 0.1:
                self.erro = tr.erro
                return
        falta = self.faltando()
        if falta and len(self.trechos) < 60:
            try:
                self._abrir(*falta[0])
            except (OSError, RuntimeError, subprocess.SubprocessError) as e:
                log.info("Vídeo %s: não preenchi o resto (%s)", self.midia_id, e)

    @staticmethod
    def _fechar_lista(tr: Trecho) -> None:
        """Trecho interrompido: marca o fim, para o player saber que ali acaba."""
        lista, nova = tr.pasta / "lista.m3u8", tr.pasta / "lista.m3u8.tmp"
        tr._visto = (0.0, tr.inicio)
        try:
            if nova.exists() and tr.proc.returncode == 0:      # a última troca de arquivo não deu certo: faz agora
                os.replace(nova, lista)
            texto = lista.read_text("utf-8")
            if "#EXT-X-ENDLIST" not in texto:
                lista.write_text(texto.rstrip("\n") + "\n#EXT-X-ENDLIST\n", "utf-8", newline="\n")
        except OSError:
            pass

    def _parar_atual(self) -> None:
        with self.trava:
            for tr in self.trechos:
                if not tr.fechado and tr.proc is not None:
                    tr.fechado = True
                    if tr.proc.poll() is None:
                        tr.proc.kill()

    def cobertura(self) -> list[list[float]]:
        juntos: list[list[float]] = []
        for a, b in sorted((tr.inicio, tr.prontos()) for tr in list(self.trechos)):
            if b <= a:
                continue
            if juntos and a <= juntos[-1][1] + 0.5:
                juntos[-1][1] = max(juntos[-1][1], b)
            else:
                juntos.append([a, b])
        return juntos

    def faltando(self) -> list[tuple[float, float | None]]:
        buracos, pos = [], 0.0
        for a, b in self.cobertura():
            if a - pos > 1.0:
                buracos.append((pos, a + 0.2))
            pos = max(pos, b)
        if self.duracao - pos > 1.5 and not any(tr.fechado and not tr.erro and tr.fim is None and tr.prontos() >= pos - 0.1 and
                                                tr.proc and tr.proc.returncode == 0 for tr in self.trechos):
            buracos.append((pos, None))
        return buracos

    def em(self, t: float, espera: float = 90.0) -> dict:
        """O trecho que cobre o segundo `t` (já pronto, ou começa a preparar dali)."""
        self.usado = time.time()
        with self.trava:
            self.pedido_n += 1
            meu = self.pedido_n
        melhor = None
        for tr in self.trechos:
            ate = tr.prontos()
            vivo = not tr.fechado
            # O que está sendo preparado e chega em `t` daqui a pouco também serve.
            if tr.inicio <= t + 0.05 and (t < ate - 0.3 or (vivo and t < ate + 6)) and (melhor is None or ate > melhor[1]):
                melhor = (tr, ate)
        if melhor:
            tr = melhor[0]
            if all(x.fechado for x in self.trechos) and (falta := self.faltando()):
                self._abrir(*falta[0])               # reabriu o vídeo: continua carregando o que faltava
        else:
            self._parar_atual()
            tr = self._abrir(t, None)
        limite = time.time() + espera
        while time.time() < limite:
            ate = tr.prontos()
            if ate > max(t, tr.inicio) + 0.05 or (tr.fechado and ate > tr.inicio):
                return {"chave": self.chave, "trecho": tr.n, "inicio": tr.inicio, "ate": ate,
                        "lista": f"/api/assistir/{self.chave}/{tr.n}/lista.m3u8"}
            if tr.fechado or not self.ativo or meu != self.pedido_n:
                break
            time.sleep(0.1)
        if tr.nvenc and tr.erro and self.ativo and meu == self.pedido_n:
            return self.em(t, espera)
        raise RuntimeError(tr.erro or self.erro or "o preparo foi interrompido")

    def estado(self) -> dict:
        self.usado = time.time()
        d = max(self.duracao, 0.1)
        partes = self.cobertura()
        trabalhando = any(not tr.fechado for tr in self.trechos)
        # O fim exato do arquivo costuma ter um pouquinho menos que a duração anunciada.
        completo = not trabalhando and not self.erro and bool(partes) and not self.faltando()
        f = 1.0 if completo else min(0.99, sum(b - a for a, b in partes) / d)
        return {"chave": self.chave, "fracao": f, "partes": [[a / d, min(1.0, b / d)] for a, b in partes],
                "completo": completo, "cabe": True, "erro": self.erro, "trechos": [[tr.n, tr.inicio, tr.prontos()] for tr in self.trechos]}

    def tamanho(self) -> int:
        return sum(f.stat().st_size for f in self.pasta.rglob("*") if f.is_file())

    def pausar(self) -> None:
        self._parar_atual()

    def apagar(self) -> None:
        with self.trava:
            self.ativo = False
        self._parar_atual()
        for tr in self.trechos:
            if tr.proc is not None:
                try:
                    tr.proc.wait(5)
                except subprocess.TimeoutExpired:
                    pass
        shutil.rmtree(self.pasta, ignore_errors=True)


class Carregador:
    """Um vídeo de cada vez; os últimos ficam guardados até o limite."""

    def __init__(self, raiz: Path) -> None:
        self.raiz = raiz
        shutil.rmtree(raiz, ignore_errors=True)
        self.leitura: Leitura | None = None
        self.preparos: list[Preparo] = []
        self.trava = threading.Lock()

    def ler(self, midia_id: int, caminho: str) -> dict:
        self.parar()
        self.leitura = Leitura(midia_id, caminho)
        return self.leitura.estado()

    def preparar(self, midia_id: int, caminho: str, modo: str, audio: int | None, video: dict, duracao: float, t: float,
                 ffmpeg: str, codificadores) -> dict:
        with self.trava:
            p = next((x for x in self.preparos if x.serve(midia_id, modo, audio, caminho) and not x.erro), None)
            for outro in self.preparos:
                if outro is not p:
                    outro.pausar()
            if self.leitura:
                self.leitura.parar.set()
                self.leitura = None
            if p is None:
                precisa = os.path.getsize(caminho) if modo == "copiar" else int(duracao * 600_000)
                self._abrir_espaco(precisa)
                p = Preparo(self.raiz, midia_id, caminho, modo, audio, video, duracao, ffmpeg, codificadores)
                self.preparos.append(p)
        return p.em(max(0.0, t))

    def _abrir_espaco(self, precisa: int) -> None:
        self.raiz.mkdir(parents=True, exist_ok=True)
        antigos = sorted(self.preparos, key=lambda x: x.usado)
        usado = {id(x): x.tamanho() for x in antigos}
        while antigos and (sum(usado[id(x)] for x in antigos) + precisa > LIMITE_CACHE
                           or shutil.disk_usage(self.raiz).free < precisa + FOLGA_DISCO):
            x = antigos.pop(0)
            x.apagar()
            self.preparos.remove(x)
        if shutil.disk_usage(self.raiz).free < precisa + FOLGA_DISCO:
            raise SemEspaco("pouco espaço livre no disco do Windows para carregar o vídeo inteiro")

    def achar(self, chave: str):
        if self.leitura and self.leitura.chave == chave:
            return self.leitura
        return next((p for p in self.preparos if p.chave == chave), None)

    def arquivo(self, chave: str, trecho: int, nome: str) -> Path | None:
        p = self.achar(chave)
        if not isinstance(p, Preparo) or not ARQUIVOS.match(nome) or not 0 <= trecho < len(p.trechos):
            return None
        arq = p.trechos[trecho].pasta / nome
        return arq if arq.exists() else None

    def parar(self, esquecer: int | None = None) -> None:
        """Fechou o vídeo: para de trabalhar. O que já carregou fica (menos o da pasta trancada: `esquecer`)."""
        with self.trava:
            if self.leitura:
                self.leitura.parar.set()
                self.leitura = None
            for p in list(self.preparos):
                if p.erro or p.midia_id == esquecer:
                    p.apagar()
                    self.preparos.remove(p)
                else:
                    p.pausar()

    def encerrar(self) -> None:
        self.parar()
        for p in self.preparos:
            p.apagar()
        self.preparos.clear()
