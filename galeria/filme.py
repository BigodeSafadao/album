"""Vídeo de um momento (pedido do Wesley): fotos e vídeos curtos viram um MP4 com música, para mandar no WhatsApp.

Como fica:
- abertura com o título sobre a primeira foto desfocada;
- cada foto alguns segundos, com zoom lento; foto em pé fica inteira sobre um fundo desfocado (nada é cortado);
- vídeos curtos (até 8 s) entram com o próprio som, e a música abaixa enquanto eles tocam;
- transição suave entre tudo; a música entra e sai devagar.

Nada é alterado: o vídeo é um arquivo novo, em "Vídeos\\Álbum" (ou na pasta escolhida na configuração).
Fotos: usa a prévia que o app já tem (até 1920 px, já na orientação certa); sem prévia, abre o original.
"""

from __future__ import annotations

import ctypes
import logging
import os
import random
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from galeria import videos as videos_mod
from galeria.externos import _sem_janela
from galeria.miniaturas import abrir_imagem, caminho_miniatura

log = logging.getLogger(__name__)

FPS = 25
T_TRANSICAO = 0.8
T_TITULO = 3.2
MAX_VIDEO = 6.0              # segundos de cada vídeo curto
MAX_ITENS = 50              # ~1,5 a 2 min: bom para mandar no WhatsApp
MAX_VIDEOS = 10
QUALIDADES = {
    "whatsapp": {"largura": 1280, "altura": 720, "crf": 26, "cq": 30, "audio": "128k",
                 "nome": "WhatsApp (720p, arquivo menor)"},
    "alta": {"largura": 1920, "altura": 1080, "crf": 21, "cq": 24, "audio": "192k", "nome": "Alta (1080p)"},
}
VOLUME_MUSICA = 0.8          # no vídeo a música é ouvida de verdade (diferente dos slides, onde é ambiente)
DESCIDA = 0.85               # quanto a música abaixa enquanto um vídeo fala
FONTES_TITULO = [r"C:\Windows\Fonts\segoeuisl.ttf", r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "/usr/share/fonts/truetype/google-fonts/ofl/opensans/OpenSans[wdth,wght].ttf"]


class Cancelado(Exception):
    pass


@dataclass
class Item:
    id: int
    tipo: str               # "foto" | "video"
    hash: str
    formato: str | None
    orientacao: int | None
    duracao: float          # segundos que fica na tela
    caminho: str | None     # original (vídeos; fotos sem prévia)
    tem_audio: bool = False


@dataclass
class Progresso:
    rodando: bool = False
    fase: str = "parado"        # parado | preparando | gerando | pronto | cancelado | erro
    quadros: int = 0
    total: int = 0
    inicio: float = 0.0
    fim: float = 0.0
    titulo: str = ""
    arquivo: str = ""
    bytes: int = 0
    duracao: float = 0.0
    mensagem: str = ""

    def como_dict(self) -> dict:
        d = dict(self.__dict__)
        decorrido = (self.fim or time.time()) - self.inicio if self.inicio else 0
        d["porcentagem"] = round(100 * self.quadros / self.total, 1) if self.total else 0
        d["restante"] = (round(decorrido / self.quadros * (self.total - self.quadros))
                         if self.rodando and self.quadros > 50 else None)
        return d


# ============================================================================ escolha e duração

def _espalhados(lista: list, n: int) -> list:
    if len(lista) <= n:
        return list(lista)
    passo = len(lista) / n
    return [lista[int(k * passo)] for k in range(n)]


def escolher(itens: list[dict], maximo: int = MAX_ITENS, max_videos: int = MAX_VIDEOS) -> list[dict]:
    """Muitos itens: fica com as favoritas e o resto espalhado pelo tempo (mesma ordem de data).
    No máximo `max_videos` vídeos (também espalhados), para o filme não virar só vídeo."""
    videos = [i for i in itens if i.get("tipo") == "video"]
    if len(videos) > max_videos:
        ficam = {id(v) for v in _espalhados(videos, max_videos)}
        itens = [i for i in itens if i.get("tipo") != "video" or id(i) in ficam]
    if len(itens) <= maximo:
        return itens
    fav = [i for i in itens if i.get("favorito")][: maximo // 2]
    resto = [i for i in itens if not i.get("favorito")]
    vagas = maximo - len(fav)
    passo = len(resto) / vagas
    escolhidos = {id(x) for x in fav} | {id(resto[int(k * passo)]) for k in range(vagas)}
    return [i for i in itens if id(i) in escolhidos]


def duracao_total(itens: list[Item]) -> float:
    return T_TITULO + sum(i.duracao for i in itens) - len(itens) * T_TRANSICAO


def inicios(itens: list[Item]) -> list[float]:
    """Em que segundo do filme cada item começa (contando a transição que entra nele)."""
    t, saida = T_TITULO - T_TRANSICAO, []
    for it in itens:
        saida.append(t)
        t += it.duracao - T_TRANSICAO
    return saida


def tamanho_estimado(segundos: float, qualidade: str) -> int:
    """Bytes aproximados (para mostrar antes de gerar)."""
    taxa = {"whatsapp": 1_400_000, "alta": 3_600_000}[qualidade]      # bits/s médios de vídeo + áudio
    return int(segundos * taxa / 8)


# ============================================================================ quadros

def _fonte(tamanho: int) -> ImageFont.ImageFont:
    for f in FONTES_TITULO:
        if os.path.exists(f):
            try:
                return ImageFont.truetype(f, tamanho)
            except OSError:
                continue
    return ImageFont.load_default()


def _composicao(img: Image.Image, w: int, h: int, folga: float = 1.08, escurecer: float = 0.55) -> Image.Image:
    """Tela um pouco maior que o vídeo (para o zoom lento). Foto com outro formato: inteira sobre fundo desfocado."""
    cw, ch = int(w * folga), int(h * folga)
    img = img.convert("RGB")
    proporcao = (img.width / img.height) / (cw / ch)
    if 0.85 <= proporcao <= 1.18:                    # quase o mesmo formato: preenche a tela
        return ImageOps.fit(img, (cw, ch), Image.Resampling.LANCZOS)
    fundo = ImageOps.fit(img, (max(8, cw // 10), max(8, ch // 10)), Image.Resampling.BILINEAR)
    fundo = fundo.filter(ImageFilter.GaussianBlur(3)).resize((cw, ch), Image.Resampling.BILINEAR)
    fundo = ImageEnhance.Brightness(fundo).enhance(escurecer)
    frente = ImageOps.contain(img, (cw, ch), Image.Resampling.LANCZOS)
    fundo.paste(frente, ((cw - frente.width) // 2, (ch - frente.height) // 2))
    return fundo


class Foto:
    """Quadros de uma foto com zoom lento (Ken Burns) — cada uma com um movimento diferente."""

    def __init__(self, img: Image.Image, w: int, h: int, n: int, rnd: random.Random):
        self.base, self.w, self.h, self.n = _composicao(img, w, h), w, h, n
        cw, ch = self.base.size
        entra = rnd.random() < 0.6
        self.z0, self.z1 = (1.0, 1.08) if entra else (1.08, 1.0)       # 1.08 = sem sobra; 1.0 = tela toda
        self.c0 = (cw / 2 + rnd.uniform(-1, 1) * w * 0.03, ch / 2 + rnd.uniform(-1, 1) * h * 0.03)
        self.c1 = (cw / 2 + rnd.uniform(-1, 1) * w * 0.03, ch / 2 + rnd.uniform(-1, 1) * h * 0.03)

    def quadro(self, k: int) -> Image.Image:
        p = min(1.0, k / max(1, self.n - 1))
        p = p * p * (3 - 2 * p)                                         # suave no começo e no fim
        z = self.z0 + (self.z1 - self.z0) * p
        cw, ch = self.base.size
        lw = min(cw, self.w * (1.08 / z))                         # janela recortada da tela 1.08x
        lh = min(ch, self.h * (1.08 / z))
        cx = self.c0[0] + (self.c1[0] - self.c0[0]) * p
        cy = self.c0[1] + (self.c1[1] - self.c0[1]) * p
        x0 = min(max(0.0, cx - lw / 2), cw - lw)
        y0 = min(max(0.0, cy - lh / 2), ch - lh)
        return self.base.resize((self.w, self.h), Image.Resampling.BILINEAR, box=(x0, y0, x0 + lw, y0 + lh))


class Titulo(Foto):
    def __init__(self, img: Image.Image | None, w: int, h: int, n: int, titulo: str, subtitulo: str,
                 rnd: random.Random):
        super().__init__(img or Image.new("RGB", (w, h), (24, 26, 30)), w, h, n, rnd)
        self.base = ImageEnhance.Brightness(self.base.filter(ImageFilter.GaussianBlur(max(6, w // 120)))).enhance(0.5)
        self.z0, self.z1 = 1.0, 1.05
        d = ImageDraw.Draw(self.base)
        cw, ch = self.base.size
        f1, f2 = _fonte(int(h * 0.085)), _fonte(int(h * 0.036))
        titulo = (titulo or "").strip()[:60] or "Momentos"
        while d.textlength(titulo, font=f1) > cw * 0.84 and f1.size > 20:
            f1 = _fonte(int(f1.size * 0.9))
        y = ch / 2 - h * 0.06
        d.text((cw / 2, y), titulo, font=f1, fill=(255, 255, 255), anchor="mm")
        if subtitulo:
            d.text((cw / 2, y + h * 0.1), subtitulo.strip()[:90], font=f2, fill=(225, 228, 232), anchor="mm")


class Video:
    """Quadros de um vídeo curto, lidos pelo FFmpeg já no tamanho do filme (fundo desfocado se for em pé)."""

    def __init__(self, ffmpeg: str, caminho: str, w: int, h: int, n: int, duracao: float):
        self.w, self.h, self.n, self.ultimo, self.lidos = w, h, n, None, 0
        filtro = (f"fps={FPS},split[a][b];[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
                  f"boxblur=20:2,eq=brightness=-0.15[bg];[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];"
                  f"[bg][fg]overlay=(W-w)/2:(H-h)/2,format=rgb24")
        self.proc = subprocess.Popen(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-t", f"{duracao:.3f}", "-i", caminho,
             "-an", "-sn", "-filter_complex", filtro, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_sem_janela())

    def quadro(self, k: int) -> Image.Image:
        tam = self.w * self.h * 3
        while self.lidos <= k and self.proc.stdout:
            dados = self.proc.stdout.read(tam)
            if len(dados) < tam:
                break
            self.ultimo = Image.frombytes("RGB", (self.w, self.h), dados)
            self.lidos += 1
        return self.ultimo or Image.new("RGB", (self.w, self.h))

    def fechar(self) -> None:
        try:
            self.proc.kill()
            self.proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass


# ============================================================================ áudio

def _expr_descida(trechos: list[tuple[float, float]]) -> str:
    """Volume da música: 1, e desce para (1 - DESCIDA) durante cada vídeo com som (rampa de 1 s)."""
    if not trechos:
        return "1"
    partes = [f"clip(min(t-{a - 1:.3f}\\,{b + 1:.3f}-t)\\,0\\,1)" for a, b in trechos]
    m = partes[0]
    for p in partes[1:]:
        m = f"max({m}\\,{p})"
    return f"1-{DESCIDA}*{m}"


def montar_audio(musicas: list[tuple[str, float]], clipes: list[tuple[str, float, float]], total: float,
                 primeira_entrada: int) -> tuple[list[str], str | None]:
    """Entradas e filtro do FFmpeg para o som. musicas: [(arquivo, começar_em_segundos)];
    clipes: [(vídeo, início_no_filme, duração)]. Devolve (argumentos de entrada, filtro) — filtro termina em [aout]."""
    if not musicas and not clipes:
        return [], None
    entradas, partes, k = [], [], primeira_entrada
    rotulos_musica = []
    for arq, inicio in musicas:
        entradas += ["-ss", f"{inicio:.3f}", "-i", arq]
        partes.append(f"[{k}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[m{k}]")
        rotulos_musica.append(f"m{k}")
        k += 1
    if rotulos_musica:
        atual = rotulos_musica[0]
        for i, r in enumerate(rotulos_musica[1:], 1):
            partes.append(f"[{atual}][{r}]acrossfade=d=3:c1=tri:c2=tri[x{i}]")
            atual = f"x{i}"
        com_som = [(ini, ini + d) for _, ini, d in clipes]
        partes.append(f"[{atual}]atrim=0:{total:.3f},asetpts=PTS-STARTPTS,volume={VOLUME_MUSICA},"
                      f"volume='{_expr_descida(com_som)}':eval=frame,afade=t=in:d=1.5,"
                      f"afade=t=out:st={max(0.0, total - 3):.3f}:d=3[mus]")
    else:
        partes.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{total:.3f}[mus]")
    rotulos = ["mus"]
    for arq, ini, d in clipes:
        entradas += ["-t", f"{d:.3f}", "-i", arq]
        ms = int(ini * 1000)
        partes.append(f"[{k}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                      f"afade=t=in:d=0.7,afade=t=out:st={max(0.0, d - 0.8):.3f}:d=0.8,adelay={ms}|{ms}[c{k}]")
        rotulos.append(f"c{k}")
        k += 1
    partes.append("".join(f"[{r}]" for r in rotulos)
                  + f"amix=inputs={len(rotulos)}:normalize=0:duration=first,alimiter=limit=0.95[aout]")
    return entradas, ";".join(partes)


# ============================================================================ gerar

def pasta_padrao() -> Path:
    """A pasta Vídeos do Windows (mesmo se estiver no OneDrive) + \\Álbum."""
    if sys.platform == "win32":
        try:
            # FOLDERID_Videos {18989B1D-99B5-455B-841C-AB7C74E4DDFC}, na ordem de bytes do GUID
            guid = (ctypes.c_byte * 16).from_buffer_copy(bytes.fromhex("1d9b9818b5995b45841cab7c74e4ddfc"))
            caminho = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(caminho)) == 0:
                p = Path(caminho.value)
                ctypes.windll.ole32.CoTaskMemFree(caminho)
                return p / "Álbum"
        except Exception:  # noqa: BLE001
            pass
    return Path.home() / "Videos" / "Álbum"


def nome_livre(pasta: Path, nome: str) -> Path:
    base, ext = os.path.splitext(nome)
    destino, n = pasta / nome, 1
    while destino.exists():
        n += 1
        destino = pasta / f"{base} ({n}){ext}"
    return destino


def gerar(itens: list[Item], titulo: str, subtitulo: str, qualidade: str, musicas: list[tuple[str, float]],
          ffmpeg: str, pasta_miniaturas: Path, exiftool: str | None, destino: Path, progresso: Progresso,
          parar: threading.Event, codificadores: set[str] = frozenset()) -> Path:
    """Gera o MP4. Usa a placa de vídeo (NVENC) se houver; se falhar, tenta de novo pelo processador."""
    if not itens:
        raise ValueError("Nada para pôr no vídeo.")
    q = QUALIDADES[qualidade]
    usar_nvenc = "h264_nvenc" in codificadores and not videos_mod._nvenc_falhou
    try:
        return _gerar(itens, titulo, subtitulo, q, musicas, ffmpeg, pasta_miniaturas, exiftool, destino, progresso,
                      parar, usar_nvenc)
    except Cancelado:
        raise
    except Exception as erro:
        if not usar_nvenc:
            raise
        log.warning("Vídeo: a placa de vídeo (NVENC) falhou (%s); gerando pelo processador.", erro)
        videos_mod._nvenc_falhou = True
        progresso.quadros = 0
        return _gerar(itens, titulo, subtitulo, q, musicas, ffmpeg, pasta_miniaturas, exiftool, destino, progresso,
                      parar, False)


def _imagem(it: Item, pasta_miniaturas: Path, exiftool: str | None) -> Image.Image | None:
    previa = caminho_miniatura(pasta_miniaturas, it.hash, "p")
    try:
        if previa.exists():
            with Image.open(previa) as im:
                return im.convert("RGB")
        if it.caminho:
            return abrir_imagem(it.caminho, it.formato, it.orientacao, exiftool).convert("RGB")
    except Exception as erro:  # noqa: BLE001
        log.warning("Vídeo: não abri a foto %s: %s", it.id, erro)
    return None


def _gerar(itens, titulo, subtitulo, q, musicas, ffmpeg, pasta_miniaturas, exiftool, destino: Path,
           progresso: Progresso, parar, usar_nvenc: bool) -> Path:
    w, h = q["largura"], q["altura"]
    rnd = random.Random(hash((titulo, len(itens))))
    total = duracao_total(itens)
    tf = int(round(T_TRANSICAO * FPS))
    comecos = inicios(itens)
    clipes = [(it.caminho, comecos[i], it.duracao) for i, it in enumerate(itens)
              if it.tipo == "video" and it.tem_audio and it.caminho]
    entradas_audio, filtro = montar_audio(musicas, clipes, total, 1)
    progresso.fase, progresso.duracao = "gerando", round(total, 1)
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".parcial")
    if usar_nvenc:
        codec = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", str(q["cq"]), "-b:v", "0"]
    else:
        codec = ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(q["crf"])]
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", *entradas_audio]
    if filtro:
        cmd += ["-filter_complex", filtro, "-map", "0:v", "-map", "[aout]", "-c:a", "aac", "-b:a", q["audio"]]
    cmd += [*codec, "-pix_fmt", "yuv420p", "-r", str(FPS), "-movflags", "+faststart", "-f", "mp4", str(parcial)]
    with tempfile.TemporaryFile() as erros:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=erros,
                                creationflags=_sem_janela())
        abertos: list[Video] = []
        try:
            segmentos = []                                  # (produtor, nº de quadros)
            capa = next((_imagem(it, pasta_miniaturas, exiftool) for it in itens if it.tipo == "foto"), None)
            segmentos.append((Titulo(capa, w, h, int(T_TITULO * FPS), titulo, subtitulo, rnd), int(T_TITULO * FPS)))
            for it in itens:
                n = int(round(it.duracao * FPS))
                if it.tipo == "video" and it.caminho:
                    v = Video(ffmpeg, it.caminho, w, h, n, it.duracao)
                    abertos.append(v)
                    segmentos.append((v, n))
                else:
                    img = _imagem(it, pasta_miniaturas, exiftool) or Image.new("RGB", (w, h), (20, 20, 20))
                    segmentos.append((Foto(img, w, h, n, rnd), n))
            progresso.total = sum(n for _, n in segmentos) - tf * (len(segmentos) - 1)
            fim_escuro = int(1.0 * FPS)
            preto = Image.new("RGB", (w, h))

            def escrever(img: Image.Image) -> None:
                if parar.is_set():
                    raise Cancelado()
                k = progresso.quadros
                if k < int(0.6 * FPS):                                   # abre do preto
                    img = Image.blend(preto, img, (k + 1) / (0.6 * FPS))
                elif k >= progresso.total - fim_escuro:                  # fecha no preto
                    img = Image.blend(img, preto, (k - (progresso.total - fim_escuro) + 1) / fim_escuro)
                proc.stdin.write(img.tobytes())
                progresso.quadros += 1

            for i, (seg, n) in enumerate(segmentos):
                ultimo = i == len(segmentos) - 1
                ini = tf if i > 0 else 0
                fim = n - (0 if ultimo else tf)
                for k in range(ini, fim):
                    escrever(seg.quadro(k))
                if not ultimo:
                    prox = segmentos[i + 1][0]
                    for j in range(tf):
                        escrever(Image.blend(seg.quadro(fim + j), prox.quadro(j), (j + 1) / (tf + 1)))
                if isinstance(seg, Video):
                    seg.fechar()
            proc.stdin.close()
            codigo = proc.wait()
            if codigo != 0:
                erros.seek(0)
                raise RuntimeError("o FFmpeg não conseguiu gerar o vídeo: "
                                   + erros.read().decode("utf-8", "replace")[-600:])
        except BaseException:
            try:
                proc.kill()
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                pass
            try:
                parcial.unlink()
            except OSError:
                pass
            raise
        finally:
            for v in abertos:
                v.fechar()
    os.replace(parcial, destino)
    return destino
