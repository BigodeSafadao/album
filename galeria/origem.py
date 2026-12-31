"""De onde veio cada mídia: câmera, WhatsApp, print, internet, editada."""

from __future__ import annotations

import re

from galeria.metadados import Metadados

_RE_WHATSAPP = re.compile(r"^(img|vid|aud|ptt|stk)-\d{8}-wa\d+", re.IGNORECASE)
_PREFIXOS_WHATSAPP = ("whatsapp image", "whatsapp video", "whatsapp imagem", "whatsapp vídeo")

_PREFIXOS_PRINT = (
    "screenshot", "screen shot", "screen_shot", "captura de tela", "captura de ecrã",
    "captura de pantalla", "capture d", "screenrecord", "screen_recording", "screen recording",
    "gravação de tela", "gravacao de tela", "snip", "recorte",
)
_PASTAS_PRINT = ("screenshots", "capturas de tela", "capturas de ecrã", "screen recordings")

_RE_CAMERA = re.compile(
    r"^(img|vid|pxl|mvimg|dsc|dscn|dscf|dsc_|gopr|gh\d|dji|mov|p\d{7}|_mg|pano|burst)[_\-]?\d",
    re.IGNORECASE,
)
_RE_DATA_NUMERICA = re.compile(r"^(19|20)\d{6}[_\-]\d{6}")  # 20190312_101010.jpg (Samsung antigo)

_EDITORES = (
    "photoshop", "lightroom", "snapseed", "picsart", "canva", "gimp", "vsco", "facetune",
    "afterlight", "polarr", "pixlr", "inshot", "capcut", "remini", "meitu", "photoroom",
)

_RE_INTERNET = re.compile(
    r"^(download|images?|imagem|unnamed|baixad[oa]s?|pinterest|fb_img|received_|tenor|giphy|meme|"
    r"wallpaper|papel de parede|maxresdefault|hqdefault|sddefault)",
    re.IGNORECASE,
)
_RE_NOME_ALEATORIO = re.compile(r"^([0-9a-f]{16,}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$", re.IGNORECASE)
_PASTAS_INTERNET = ("download", "downloads", "pinterest", "memes", "wallpapers", "papel de parede")
_FORMATOS_WEB = {"WEBP", "GIF", "AVIF", "SVG"}


def classificar_origem(meta: Metadados, nome: str, caminho_relativo: str) -> str:
    base = nome.rsplit(".", 1)[0]
    baixo = base.lower()
    pastas = [p.lower() for p in caminho_relativo.split("/")[:-1]]

    marca = meta.qualquer("Make")
    software = (meta.qualquer("Software") or "")
    software = software.lower() if isinstance(software, str) else ""

    if _RE_WHATSAPP.match(base) or baixo.startswith(_PREFIXOS_WHATSAPP):
        return "whatsapp"
    if not marca and any("whatsapp" in p for p in pastas):
        return "whatsapp"

    if baixo.startswith(_PREFIXOS_PRINT) or any(p in _PASTAS_PRINT for p in pastas):
        return "print"

    if marca and any(e in software for e in _EDITORES):
        return "editada"

    if marca or _RE_CAMERA.match(base) or _RE_DATA_NUMERICA.match(base) or "dcim" in pastas:
        return "camera"

    if (meta.tipo_arquivo or "").upper() in _FORMATOS_WEB:
        return "internet"
    if _RE_INTERNET.match(base) or _RE_NOME_ALEATORIO.match(base):
        return "internet"
    if any(p in _PASTAS_INTERNET for p in pastas):
        return "internet"

    return "desconhecida"
