"""Vídeos com o FFmpeg: analisar, tirar um quadro para a miniatura e converter.

Converter = gerar uma CÓPIA só para assistir no app (MP4 H.264, até 1280 px),
guardada junto das miniaturas. O vídeo original nunca é alterado (Regra 1).
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass

from galeria.externos import _sem_janela

log = logging.getLogger(__name__)

CONTEINERES_WEB = {"mov", "mp4", "m4a", "3gp", "3g2", "mj2", "webm"}
VIDEO_WEB = {"h264", "vp8", "vp9", "av1"}
AUDIO_WEB = {"aac", "mp3", "opus", "vorbis"}


class ConversaoInterrompida(Exception):
    pass


# Se a placa de vídeo (NVENC) falhar uma vez, não tenta de novo até o app reabrir.
_nvenc_falhou = False


@dataclass
class InfoVideo:
    conteiner: str = ""
    video: str | None = None
    audio: str | None = None
    largura: int | None = None
    altura: int | None = None
    duracao: float | None = None

    def decisao(self) -> str:
        """'compativel' | 'remux' (só trocar a "caixa") | 'converter'."""
        conteineres = set(self.conteiner.split(","))
        audio_ok = self.audio is None or self.audio in AUDIO_WEB
        if self.video in VIDEO_WEB and audio_ok and conteineres & CONTEINERES_WEB:
            if "webm" in conteineres and self.video == "h264":
                return "remux"
            return "compativel"
        if self.video == "h264" and (self.audio is None or self.audio in {"aac", "mp3"}):
            return "remux"
        return "converter"


_RE_ENTRADA = re.compile(r"Input #0, ([^,]+(?:,[^,\s]+)*), from")
_RE_DURACAO = re.compile(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)")
_RE_VIDEO = re.compile(r"Stream #0:\d+.*?: Video: (\w+).*?(\d{2,5})x(\d{2,5})")
# "0:V:0" = primeiro vídeo de verdade, pulando capas de álbum/miniaturas embutidas ("attached pic").
VIDEO_REAL = "0:V:0"
_RE_AUDIO = re.compile(r"Stream #0:\d+.*?: Audio: (\w+)")


def analisar_video(ffmpeg: str, caminho: str) -> InfoVideo:
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", caminho], capture_output=True, timeout=120,
                       creationflags=_sem_janela())
    return interpretar_saida(r.stderr.decode("utf-8", "replace"))


def interpretar_saida(texto: str) -> InfoVideo:
    """Lê o relatório que o 'ffmpeg -i' escreve (separado para poder testar)."""
    info = InfoVideo()
    if m := _RE_ENTRADA.search(texto):
        info.conteiner = m.group(1)
    if m := _RE_DURACAO.search(texto):
        info.duracao = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    for linha in texto.splitlines():
        if "(attached pic)" in linha:
            continue  # capa embutida (ex.: clipes baixados do YouTube): não é o vídeo
        if m := _RE_VIDEO.search(linha):
            info.video, info.largura, info.altura = m.group(1), int(m.group(2)), int(m.group(3))
            break
    if m := _RE_AUDIO.search(texto):
        info.audio = m.group(1)
    if info.video is None:
        detalhe = texto.strip().splitlines()[-1] if texto.strip() else "sem resposta"
        raise ValueError(f"O FFmpeg não encontrou imagem neste vídeo ({detalhe[:200]})")
    return info


def quadro(ffmpeg: str, caminho: str, duracao: float | None) -> bytes:
    """Um quadro do vídeo em PNG, para a miniatura."""
    momentos = []
    if duracao and duracao > 1:
        momentos.append(min(duracao * 0.1, 3.0))
    momentos.append(0.0)
    ultimo_erro = ""
    for t in momentos:
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", caminho,
               "-map", VIDEO_REAL, "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"]
        r = subprocess.run(cmd, capture_output=True, timeout=180, creationflags=_sem_janela())
        if r.returncode == 0 and r.stdout:
            return r.stdout
        ultimo_erro = r.stderr.decode("utf-8", "replace").strip()[-200:]
    raise ValueError(f"Não consegui tirar um quadro do vídeo ({ultimo_erro})")


ESCALA = "scale=w='min(1280,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"


def converter(ffmpeg: str, caminho: str, destino: str, info: InfoVideo, codificadores: set[str],
              parar: threading.Event | None = None) -> str:
    """Gera a cópia para assistir. Devolve o método usado ('remux', 'h264_nvenc', 'libx264')."""
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    temporario = f"{destino}.{os.getpid()}-{threading.get_ident()}.tmp.mp4"
    mapas = ["-map", VIDEO_REAL, "-map", "0:a:0?"]
    tentativas: list[tuple[str, list[str]]] = []
    if info.decisao() == "remux":
        tentativas.append(("remux", ["-c", "copy"]))
    audio = ["-c:a", "aac", "-b:a", "128k", "-ac", "2"]
    global _nvenc_falhou
    if "h264_nvenc" in codificadores and not _nvenc_falhou:
        tentativas.append(("h264_nvenc", ["-vf", ESCALA, "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "24",
                                          "-pix_fmt", "yuv420p", *audio]))
    tentativas.append(("libx264", ["-vf", ESCALA, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                                   "-pix_fmt", "yuv420p", *audio]))
    limite = 300 + 6 * (info.duracao or 60)
    ultimo_erro = ""
    for metodo, opcoes in tentativas:
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", caminho, *mapas, *opcoes,
               "-movflags", "+faststart", "-f", "mp4", temporario]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                creationflags=_sem_janela())
        inicio = time.time()
        while proc.poll() is None:
            if (parar is not None and parar.is_set()) or time.time() - inicio > limite:
                proc.kill()
                proc.wait()
                _apagar(temporario)
                if parar is not None and parar.is_set():
                    raise ConversaoInterrompida()
                raise ValueError("A conversão demorou demais")
            time.sleep(0.25)
        erro = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
        if proc.returncode == 0 and os.path.exists(temporario) and os.path.getsize(temporario) > 0:
            os.replace(temporario, destino)
            return metodo
        ultimo_erro = erro.strip()[-300:]
        if metodo == "h264_nvenc":
            _nvenc_falhou = True
        log.info("Conversão com %s falhou, tentando a próxima: %s", metodo, ultimo_erro)
        _apagar(temporario)
    raise ValueError(f"Não consegui converter o vídeo ({ultimo_erro})")


SEGUNDOS_PREVIA = 4


def gerar_previa(ffmpeg: str, caminho: str, destino: str, segundos: int = SEGUNDOS_PREVIA) -> None:
    """Prévia para passar o mouse: primeiros segundos, até 360 px de altura, sem som (~200 KB)."""
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    temporario = f"{destino}.{os.getpid()}-{threading.get_ident()}.tmp.mp4"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-t", str(segundos), "-i", caminho,
           "-map", VIDEO_REAL, "-an", "-vf", "scale=-2:'trunc(min(360,ih)/2)*2'",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", "-f", "mp4", temporario]
    r = subprocess.run(cmd, capture_output=True, timeout=180, creationflags=_sem_janela())
    if r.returncode != 0 or not os.path.exists(temporario) or os.path.getsize(temporario) == 0:
        _apagar(temporario)
        raise ValueError(f"Não consegui fazer a prévia ({r.stderr.decode('utf-8', 'replace').strip()[-200:]})")
    os.replace(temporario, destino)


def _apagar(caminho: str) -> None:
    try:
        os.remove(caminho)
    except OSError:
        pass


# ======================================================================== assistir sem cópia
# Vídeos que o navegador não toca (ex.: MKV com HEVC, AVI) e que são longos demais para guardar
# uma cópia: o FFmpeg prepara "ao vivo", só o trecho que você está vendo. Nada é gravado no disco.

LEGENDAS_TEXTO = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text", "text"}
_RE_STREAM = re.compile(
    r"^\s*Stream #0:(\d+)(?:\[0x[0-9a-fA-F]+\])?(?:\((\w+)\))?: (Video|Audio|Subtitle): (\w+)(.*)$")
_RE_TITULO = re.compile(r"^\s+title\s*:\s*(.*)$")
_RE_DESCARTE = re.compile(r"^\s+(?:BPS|DURATION|NUMBER_OF|_STATISTICS|handler_name|vendor_id)")
IDIOMAS = {
    "por": "Português", "pt": "Português", "pob": "Português (Brasil)", "jpn": "Japonês", "ja": "Japonês",
    "eng": "Inglês", "en": "Inglês", "spa": "Espanhol", "es": "Espanhol", "fre": "Francês", "fra": "Francês",
    "ger": "Alemão", "deu": "Alemão", "ita": "Italiano", "kor": "Coreano", "chi": "Chinês", "zho": "Chinês",
    "rus": "Russo", "ara": "Árabe",
}


def faixas(texto: str) -> dict:
    """Do relatório do 'ffmpeg -i': vídeo (codec/perfil), faixas de áudio e de legenda."""
    info = interpretar_saida(texto)
    video = {"codec": info.video, "perfil": "", "bits": 8, "largura": info.largura, "altura": info.altura}
    audios, legendas = [], []
    atual = None
    for linha in texto.splitlines():
        m = _RE_STREAM.match(linha)
        if m:
            _, idioma, tipo, codec, resto = m.groups()
            atual = None
            if "(attached pic)" in resto:
                continue
            idioma = (idioma or "").lower()
            if idioma in ("und", "unk"):
                idioma = ""
            item = {"codec": codec, "idioma": idioma, "titulo": "", "padrao": "(default)" in resto,
                    "forcada": "(forced)" in resto}
            if tipo == "Audio":
                item["indice"] = len(audios)
                item["canais"] = "5.1" if "5.1" in resto else ("estéreo" if "stereo" in resto else "")
                audios.append(item)
                atual = item
            elif tipo == "Subtitle":
                item["indice"] = len(legendas)
                item["texto"] = codec in LEGENDAS_TEXTO
                legendas.append(item)
                atual = item
            elif tipo == "Video" and video["perfil"] == "" and codec == info.video:
                p = re.match(r"\s*\(([^)]*)\)", resto)
                video["perfil"] = p.group(1) if p else ""
                if re.search(r"p1[02](?:le|be)", resto):
                    video["bits"] = 10
            continue
        if atual is not None and not atual["titulo"] and (t := _RE_TITULO.match(linha)):
            atual["titulo"] = t.group(1).strip()
    for item in audios + legendas:
        nome = IDIOMAS.get(item["idioma"], item["idioma"].upper() if item["idioma"] else "")
        partes = [x for x in (item["titulo"], nome) if x]
        if item["titulo"] and normalizar_nome(item["titulo"]) in _NOMES_DE_IDIOMA:
            partes = [nome or item["titulo"]]          # "Japanese" -> "Japonês"
        elif len(partes) == 2 and normalizar_nome(partes[1]) in normalizar_nome(partes[0]):
            partes = partes[:1]
        item["nome"] = " · ".join(partes) or f"Faixa {item['indice'] + 1}"
    return {"duracao": info.duracao, "conteiner": info.conteiner, "video": video, "audios": audios, "legendas": legendas,
            "audio_padrao": _escolher_audio(audios), "legenda_padrao": _escolher_legenda(legendas, audios)}


_NOMES_DE_IDIOMA = {"japanese", "english", "portuguese", "brazilianportuguese", "spanish", "french", "german",
                    "italian", "korean", "chinese", "russian", "arabic", "japones", "japonês", "ingles", "inglês",
                    "portugues", "português", "espanhol"}


def normalizar_nome(texto: str) -> str:
    return re.sub(r"\W+", "", texto.casefold())


def _escolher_audio(audios: list[dict]) -> int | None:
    if not audios:
        return None
    return next((a["indice"] for a in audios if a["padrao"]), 0)


def _escolher_legenda(legendas: list[dict], audios: list[dict]) -> int | None:
    """Legenda em português, se houver; senão, a marcada como padrão quando o áudio não é português."""
    texto = [x for x in legendas if x["texto"]]
    if not texto:
        return None
    audio = audios[_escolher_audio(audios)] if audios else None
    if audio and audio["idioma"] in ("por", "pt", "pob"):
        return next((x["indice"] for x in texto if x["forcada"]), None)
    pt = [x for x in texto if x["idioma"] in ("por", "pt", "pob") or "portug" in x["titulo"].casefold()]
    if pt:
        completas = [x for x in pt if not x["forcada"]]
        return (completas or pt)[0]["indice"]
    return next((x["indice"] for x in texto if x["padrao"]), texto[0]["indice"])


def pode_copiar(video: dict) -> str | None:
    """Se a imagem pode ir sem reconverter (só trocando a "caixa" para MP4): 'h264' ou 'hevc'.
    O HEVC só toca se o Windows/placa de vídeo souber; a tela testa e, se não der, pede 'converter'."""
    if video["codec"] == "h264" and video["bits"] == 8:
        return "h264"
    if video["codec"] == "hevc":
        return "hevc"
    return None


def comando_assistir(ffmpeg: str, caminho: str, inicio: float, audio: int | None, modo: str,
                     video: dict, codificadores: set[str]) -> list[str]:
    """FFmpeg -> MP4 em pedaços (fragmentado) pela saída padrão, a partir de 'inicio' segundos."""
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if inicio > 0:
        cmd += ["-ss", f"{inicio:.3f}"]
    cmd += ["-i", caminho, "-map", VIDEO_REAL]
    if audio is not None:
        cmd += ["-map", f"0:a:{int(audio)}?"]
    cmd += ["-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1"]
    if modo == "copiar" and pode_copiar(video):
        cmd += ["-c:v", "copy"]
        if video["codec"] == "hevc":
            cmd += ["-tag:v", "hvc1"]
    elif "h264_nvenc" in codificadores and not _nvenc_falhou:
        cmd += ["-vf", ESCALA + ",format=yuv420p", "-c:v", "h264_nvenc", "-preset", "p3", "-rc", "vbr",
                "-cq", "23", "-b:v", "0", "-g", "48"]
    else:
        cmd += ["-vf", ESCALA + ",format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-g", "48", "-threads", "0"]
    cmd += ["-c:a", "aac", "-b:a", "160k", "-ac", "2", "-avoid_negative_ts", "make_zero",
            "-movflags", "frag_keyframe+empty_moov+default_base_moof", "-f", "mp4", "pipe:1"]
    return cmd


def legenda_webvtt(ffmpeg: str, caminho: str, indice: int) -> str:
    """Uma faixa de legenda (de texto) convertida para WebVTT, o formato do navegador."""
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-i", caminho, "-map", f"0:s:{int(indice)}",
           "-f", "webvtt", "pipe:1"]
    r = subprocess.run(cmd, capture_output=True, timeout=300, creationflags=_sem_janela())
    if r.returncode != 0:
        raise ValueError(f"Não consegui ler a legenda ({r.stderr.decode('utf-8', 'replace').strip()[-200:]})")
    return r.stdout.decode("utf-8", "replace")
