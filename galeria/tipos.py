"""Quais arquivos são fotos/vídeos, e quais pastas/arquivos ignorar.

A extensão só serve de primeiro filtro. O tipo verdadeiro vem do conteúdo
(o ExifTool lê os bytes): um PNG com extensão .jpg é tratado como PNG.
"""

from __future__ import annotations

EXT_FOTOS = {
    # comuns
    "jpg", "jpeg", "jpe", "jfif", "png", "gif", "webp", "bmp", "tif", "tiff",
    "heic", "heif", "avif", "jxl", "jp2", "mpo", "psd", "svg", "insp",
    # RAW de câmeras
    "dng", "cr2", "cr3", "crw", "nef", "nrw", "arw", "srf", "sr2", "orf", "rw2",
    "raf", "pef", "srw", "x3f", "erf", "kdc", "dcr", "mrw", "3fr", "mef", "iiq", "raw",
}

EXT_VIDEOS = {
    "mp4", "m4v", "mov", "qt", "avi", "mkv", "webm", "wmv", "asf", "flv", "3gp", "3gpp",
    "3g2", "mts", "m2ts", "m2t", "ts", "mpg", "mpeg", "mpe", "vob", "mxf", "ogv", "insv", "divx",
}

EXT_MIDIA = EXT_FOTOS | EXT_VIDEOS

EXT_RAW = {
    "dng", "cr2", "cr3", "crw", "nef", "nrw", "arw", "srf", "sr2", "orf", "rw2",
    "raf", "pef", "srw", "x3f", "erf", "kdc", "dcr", "mrw", "3fr", "mef", "iiq", "raw",
}

# Pasta com um destes arquivos dentro é pulada inteira (".nomedia" é o padrão do Android;
# ".appfotos-ignorar" vem na pasta do próprio app, para as imagens de teste não virarem "fotos").
MARCAS_IGNORAR = {".nomedia", ".appfotos-ignorar"}

ARQUIVOS_IGNORADOS = {"thumbs.db", "desktop.ini", ".ds_store", "ehthumbs.db", "picasa.ini", ".picasa.ini"}

PASTAS_IGNORADAS = {
    "$recycle.bin", "system volume information", "recycler", "$windows.~bt", "$windows.~ws",
    "windows", "program files", "program files (x86)", "programdata", "appdata",
    ".thumbnails", ".trashed", ".trash", "@eadir", "#recycle", ".git", ".venv", "node_modules",
    "__pycache__", "steamapps", "steamlibrary",
    # restos do Windows na raiz do HD (chkdsk, recuperação, downloads de atualização)
    "recovery", "msdownld.tmp", "windowsapps", "$getcurrent", "$sysreset",
    # pastas de sistema do disco C: que o Windows não deixa ler (v0.9.3: sem aviso de "sem permissão")
    "perflogs", "config.msi", "inetpub", "onedrivetemp",
    # jogos: milhares de texturas .png/.jpg que não são fotos
    "xboxgames", "epic games", "riot games", "genshin impact game", "hoyoplay", "ea games",
    "ubisoft game launcher", "battle.net", "gog games", ".gamingroot",
}


def extensao(nome: str) -> str:
    ponto = nome.rfind(".")
    return nome[ponto + 1:].lower() if ponto > 0 else ""


def eh_candidato(nome: str) -> bool:
    baixo = nome.lower()
    if baixo in ARQUIVOS_IGNORADOS or baixo.startswith("._") or baixo.startswith("~$"):
        return False
    return extensao(nome) in EXT_MIDIA


def pasta_ignorada(nome: str) -> bool:
    baixo = nome.lower()
    if baixo in PASTAS_IGNORADAS or (baixo.startswith("$") and baixo != "$"):
        return True
    # found.000, found.001...: pedaços que o chkdsk recuperou, sem nome nem data de verdade
    return baixo.startswith("found.") and baixo[6:].isdigit() and len(baixo) == 9
