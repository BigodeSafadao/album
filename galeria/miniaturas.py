"""Miniaturas: duas imagens pequenas por mídia, guardadas pela impressão digital.

  <pasta de miniaturas>/ab/cd/<hash>-m.webp   miniatura (até 512 px), para a grade
  <pasta de miniaturas>/ab/cd/<hash>-p.webp   prévia (até 1920 px), para ver em tela cheia
  <pasta de miniaturas>/videos/ab/<hash>.mp4  cópia de vídeo para assistir (quando precisa)

Tudo aqui pode ser apagado: o app refaz a partir dos originais (Regra 6).
"""

from __future__ import annotations

import io
import logging
import os
import subprocess
import threading
from pathlib import Path

from PIL import Image, ImageCms, ImageOps

from galeria.externos import _sem_janela

log = logging.getLogger(__name__)

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except ImportError:  # pragma: no cover
    pillow_heif = None

Image.MAX_IMAGE_PIXELS = 1_000_000_000  # panorâmicas enormes são legítimas

TAM_MINIATURA = 512
TAM_PREVIA = 1920
FORMATOS_RAW = {"CR2", "CR3", "CRW", "NEF", "NRW", "ARW", "SR2", "SRF", "ORF", "RW2", "RAF", "PEF", "SRW",
                "X3F", "ERF", "KDC", "DCR", "MRW", "3FR", "MEF", "IIQ", "RAW", "DNG"}
_SRGB = ImageCms.createProfile("sRGB")


def caminho_miniatura(pasta: Path, hash_: str, tamanho: str) -> Path:
    return pasta / hash_[:2] / hash_[2:4] / f"{hash_}-{tamanho}.webp"


def caminho_video(pasta: Path, hash_: str) -> Path:
    return pasta / "videos" / hash_[:2] / f"{hash_}.mp4"


def caminho_previa_video(pasta: Path, hash_: str) -> Path:
    """Os primeiros segundos do vídeo, pequenos e sem som: tocam ao passar o mouse na linha do tempo."""
    return pasta / "previas" / hash_[:2] / f"{hash_}.mp4"


def caminho_quadros(pasta: Path, hash_: str) -> Path:
    """A folha com os quadros do vídeo inteiro (quadros.py)."""
    return pasta / "quadros" / hash_[:2] / f"{hash_}.webp"


def _preview_raw(exiftool: str | None, caminho: str) -> Image.Image | None:
    """Fotos RAW trazem um JPEG pronto dentro; é bem mais rápido que revelar o RAW."""
    if not exiftool:
        return None
    limpo = caminho[4:] if caminho.startswith("\\\\?\\") else caminho
    for tag in ("-JpgFromRaw", "-PreviewImage", "-OtherImage", "-ThumbnailImage"):
        try:
            r = subprocess.run([exiftool, "-b", tag, "-charset", "filename=utf8", "-api", "WindowsLongPath=1", limpo],
                               capture_output=True, timeout=120, creationflags=_sem_janela())
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode == 0 and len(r.stdout) > 1000:
            try:
                img = Image.open(io.BytesIO(r.stdout))
                img.load()
                return img
            except Exception:  # noqa: BLE001
                continue
    return None


_ROTACAO = {3: Image.Transpose.ROTATE_180, 6: Image.Transpose.ROTATE_270, 8: Image.Transpose.ROTATE_90}


def abrir_imagem(caminho: str, formato: str | None, orientacao: int | None, exiftool: str | None) -> Image.Image:
    formato = (formato or "").upper()
    if formato == "SVG":
        raise ValueError("SVG ainda não tem miniatura")
    if formato in FORMATOS_RAW:
        img = _preview_raw(exiftool, caminho)
        if img is not None:
            if orientacao in _ROTACAO:  # a prévia embutida não vem girada
                img = img.transpose(_ROTACAO[orientacao])
            return img
    img = Image.open(caminho)
    if img.format == "JPEG":
        img.draft("RGB", (TAM_PREVIA * 2, TAM_PREVIA * 2))  # decodifica já reduzida: bem mais rápido
    img.load()
    return ImageOps.exif_transpose(img)


def _para_srgb(img: Image.Image) -> Image.Image:
    icc = img.info.get("icc_profile")
    if icc and img.mode == "CMYK":
        # Foto de gráfica/scanner (CMYK com perfil): converte pelo perfil, que acerta as cores.
        try:
            img = ImageCms.profileToProfile(img, ImageCms.ImageCmsProfile(io.BytesIO(icc)), _SRGB,
                                            outputMode="RGB")
            icc = None
        except Exception:  # noqa: BLE001
            pass
    if img.mode not in ("RGB", "RGBA"):
        if img.mode in ("I;16", "I;16B", "I;16L", "I"):
            img = img.point(lambda v: v * (1 / 256)).convert("L")
        if img.mode == "P" and "transparency" in img.info:
            img = img.convert("RGBA")
        elif img.mode in ("LA", "PA"):
            img = img.convert("RGBA")
        elif img.mode != "RGBA":
            img = img.convert("RGB")
    if icc:
        try:
            origem = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            img = ImageCms.profileToProfile(img, origem, _SRGB, outputMode=img.mode)
        except Exception:  # noqa: BLE001
            pass
    return img


def _salvar(img: Image.Image, destino: Path, qualidade: int) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    # Nome temporário único: a tela pode pedir a mesma miniatura enquanto o motor a gera.
    temporario = destino.with_name(f"{destino.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        img.save(temporario, format="WEBP", quality=qualidade, method=4)
        os.replace(temporario, destino)
    except OSError:
        try:
            temporario.unlink()
        except OSError:
            pass
        if not destino.exists():  # se outro já gravou a mesma miniatura, está tudo certo
            raise


def gerar_de_imagem(img: Image.Image, pasta: Path, hash_: str) -> dict:
    """Gera prévia + miniatura a partir de uma imagem aberta. Devolve dados para o banco."""
    img = _para_srgb(img)
    previa = img.copy()
    previa.thumbnail((TAM_PREVIA, TAM_PREVIA), Image.Resampling.LANCZOS)
    _salvar(previa, caminho_miniatura(pasta, hash_, "p"), 82)
    mini = previa.copy()
    mini.thumbnail((TAM_MINIATURA, TAM_MINIATURA), Image.Resampling.LANCZOS)
    _salvar(mini, caminho_miniatura(pasta, hash_, "m"), 78)
    r, g, b = mini.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    return {"cor_media": f"#{r:02x}{g:02x}{b:02x}", "largura_mini": mini.width, "altura_mini": mini.height}


def gerar_miniaturas(caminho: str, tipo: str, formato: str | None, orientacao: int | None, duracao_ms: int | None,
                     hash_: str, pasta: Path, exiftool: str | None, ffmpeg: str | None) -> dict:
    if tipo == "video":
        if not ffmpeg:
            raise RuntimeError("FFmpeg não encontrado")
        from galeria.videos import quadro

        img = Image.open(io.BytesIO(quadro(ffmpeg, caminho, (duracao_ms or 0) / 1000)))
        img.load()
    else:
        img = abrir_imagem(caminho, formato, orientacao, exiftool)
    try:
        return gerar_de_imagem(img, pasta, hash_)
    finally:
        img.close()


def tem_miniaturas(pasta: Path, hash_: str) -> bool:
    return caminho_miniatura(pasta, hash_, "m").exists() and caminho_miniatura(pasta, hash_, "p").exists()
