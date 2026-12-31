"""Programas externos com versão fixa (Regra: nada muda sem a gente saber).

ExifTool 13.64: no Windows vem em ferramentas/bin/exiftool-13.64-win.zip e é
extraído na primeira vez. Fora do Windows usa o exiftool do sistema.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

log = logging.getLogger(__name__)

RAIZ_PROJETO = Path(__file__).resolve().parent.parent
PASTA_BIN = RAIZ_PROJETO / "ferramentas" / "bin"
VERSAO_EXIFTOOL = "13.64"

_trava = threading.Lock()


def _sem_janela() -> int:
    return 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW


def localizar_exiftool() -> str | None:
    personalizado = os.environ.get("APPFOTOS_EXIFTOOL")
    if personalizado:
        return personalizado if Path(personalizado).exists() else None

    if sys.platform == "win32":
        destino = PASTA_BIN / f"exiftool-{VERSAO_EXIFTOOL}"
        exe = destino / "exiftool.exe"
        if exe.exists():
            return str(exe)
        pacote = PASTA_BIN / f"exiftool-{VERSAO_EXIFTOOL}-win.zip"
        if pacote.exists():
            with _trava:
                if not exe.exists():
                    log.info("Extraindo ExifTool %s...", VERSAO_EXIFTOOL)
                    temporario = destino.with_name(destino.name + ".tmp")
                    shutil.rmtree(temporario, ignore_errors=True)
                    with zipfile.ZipFile(pacote) as z:
                        z.extractall(temporario)
                    shutil.rmtree(destino, ignore_errors=True)
                    os.replace(temporario, destino)
            return str(exe)

    return shutil.which("exiftool")


def versao_exiftool(caminho: str) -> str | None:
    try:
        r = subprocess.run(
            [caminho, "-ver"], capture_output=True, timeout=60, creationflags=_sem_janela()
        )
        return r.stdout.decode("utf-8", "replace").strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


# ---------------------------------------------------------------- FFmpeg 9.0.2 (pacote imageio-ffmpeg 0.8.1)

def localizar_ffmpeg() -> str | None:
    personalizado = os.environ.get("APPFOTOS_FFMPEG")
    if personalizado:
        return personalizado if Path(personalizado).exists() else None
    try:
        import imageio_ffmpeg

        pasta = Path(imageio_ffmpeg.__file__).parent / "binaries"
        candidatos = sorted(p for p in pasta.glob("ffmpeg-*") if p.is_file() and p.suffix not in (".md", ".py", ".pyc"))
        if candidatos:
            return str(candidatos[-1])
    except ImportError:
        pass
    return shutil.which("ffmpeg")


def versao_ffmpeg(caminho: str) -> str | None:
    try:
        r = subprocess.run([caminho, "-hide_banner", "-version"], capture_output=True, timeout=60,
                           creationflags=_sem_janela())
        primeira = r.stdout.decode("utf-8", "replace").splitlines()[0]
        return primeira.split()[2] if primeira.startswith("ffmpeg version") else primeira
    except (OSError, subprocess.SubprocessError, IndexError):
        return None


def codificadores_ffmpeg(caminho: str) -> set[str]:
    try:
        r = subprocess.run([caminho, "-hide_banner", "-encoders"], capture_output=True, timeout=60,
                           creationflags=_sem_janela())
    except (OSError, subprocess.SubprocessError):
        return set()
    nomes = set()
    for linha in r.stdout.decode("utf-8", "replace").splitlines():
        partes = linha.split()
        if len(partes) >= 2 and len(partes[0]) == 6:
            nomes.add(partes[1])
    return nomes
