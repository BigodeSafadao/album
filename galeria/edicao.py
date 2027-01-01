"""v0.14.0 — Edição básica, "Melhorar" e colagem. Sempre numa CÓPIA: a foto original nunca muda (Regra 1)."""

from __future__ import annotations

import io
import math
import os
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

TONS = ("brilho", "contraste", "sombras", "luzes", "saturacao", "calor", "nitidez")
PRESETS = ("", "pb", "sepia", "vivo", "suave")


def pasta_padrao() -> Path:
    """Imagens do Windows (mesmo no OneDrive) + \\Álbum."""
    if sys.platform == "win32":
        try:
            import ctypes
            # FOLDERID_Pictures {33E28130-4E1E-4676-835A-98395C3BC3BB}
            guid = (ctypes.c_byte * 16).from_buffer_copy(bytes.fromhex("3081e2331e4e7646835a98395c3bc3bb"))
            caminho = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(caminho)) == 0:
                p = Path(caminho.value)
                ctypes.windll.ole32.CoTaskMemFree(caminho)
                return p / "Álbum"
        except Exception:  # noqa: BLE001
            pass
    return Path.home() / "Pictures" / "Álbum"


def _num(v, a: float, b: float, padrao: float = 0.0) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return padrao
    return min(b, max(a, v)) if math.isfinite(v) else padrao


def _endireitar(img: Image.Image, graus: float) -> Image.Image:
    """Gira alguns graus e aproxima só o necessário para não sobrar canto preto."""
    w, h = img.size
    a = math.radians(abs(graus))
    escala = max((w * math.cos(a) + h * math.sin(a)) / w, (w * math.sin(a) + h * math.cos(a)) / h)
    r = img.rotate(-graus, Image.Resampling.BICUBIC, expand=False)
    cw, ch = w / escala, h / escala
    return r.crop((round((w - cw) / 2), round((h - ch) / 2), round((w + cw) / 2), round((h + ch) / 2)))


def geometria(img: Image.Image, p: dict, cortar: bool = True) -> Image.Image:
    giro = int(_num(p.get("girar"), 0, 270)) // 90 * 90
    if giro:
        img = img.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[giro])
    if p.get("espelhar"):
        img = ImageOps.mirror(img)
    graus = _num(p.get("endireitar"), -45, 45)
    if abs(graus) > 0.05:
        img = _endireitar(img, graus)
    c = p.get("corte")
    if cortar and c and len(c) == 4:
        x, y = _num(c[0], 0, 0.99), _num(c[1], 0, 0.99)
        w, h = _num(c[2], 0.01, 1 - x, 1), _num(c[3], 0.01, 1 - y, 1)
        W, H = img.size
        img = img.crop((round(x * W), round(y * H), max(round(x * W) + 1, round((x + w) * W)), max(round(y * H) + 1, round((y + h) * H))))
    return img


def medir(img: Image.Image) -> dict:
    """O que o "Melhorar" vai corrigir nesta foto (medido uma vez, numa versão pequena: a prévia e a foto final ficam iguais)."""
    peq = img.convert("RGB")
    peq.thumbnail((400, 400))
    a = np.asarray(peq, dtype=np.float32) / 255
    y = a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    baixo, alto = (float(x) for x in np.percentile(y, (0.5, 99.5)))
    baixo, alto = min(baixo, 0.12), max(alto, 0.78)          # não força: foto de noite continua de noite
    meio = float(np.clip((np.median(y) - baixo) / max(alto - baixo, 0.01), 0.02, 0.98))
    alvo = min(0.5, max(0.36, meio))
    gama = float(np.clip(math.log(alvo) / math.log(meio), 0.6, 1.25))
    medias = np.array([np.median(a[..., c]) for c in range(3)])
    ganho = np.clip(medias.mean() / np.maximum(medias, 0.02), 0.94, 1.06)
    sat = float((a.max(-1) - a.min(-1)).mean())
    return {"baixo": baixo, "alto": alto, "gama": gama, "ganho": ganho.tolist(), "sat": 1.12 if 0.03 < sat < 0.25 else 1.0,
            "escura": bool(np.median(y) < 0.25)}


def tons(img: Image.Image, p: dict, medida: dict | None = None) -> Image.Image:
    forca = _num(p.get("melhorar"), 0, 1)
    v = {k: _num(p.get(k), -100, 100) / 100 for k in TONS}
    preset = p.get("filtro") if p.get("filtro") in PRESETS else ""
    img = img.convert("RGB")
    if not (forca or any(v.values()) or preset):
        return img
    lado = max(img.size)
    if forca:
        m = medida or medir(img)
        if m["escura"]:                     # foto escura tem granulado: tira um pouco antes de clarear
            img = Image.blend(img, img.filter(ImageFilter.MedianFilter(3)), 0.6 * forca)
    saida = np.empty((img.height, img.width, 3), dtype=np.uint8)
    fonte = np.asarray(img)
    peso = np.array([0.299, 0.587, 0.114], dtype=np.float32)
    # Em faixas: uma foto de 48 MP inteira em números ocuparia mais de 1 GB.
    for topo in range(0, img.height, 512):
        a = fonte[topo:topo + 512].astype(np.float32) / 255
        if forca:
            b = np.clip((a * np.array(m["ganho"], dtype=np.float32) - m["baixo"]) / (m["alto"] - m["baixo"]), 0, 1) ** m["gama"]
            y = (b @ peso)[..., None]
            b = y + (b - y) * m["sat"]
            a = a + (b - a) * forca
        if v["brilho"]:
            a = np.clip(a, 0, 1) ** (2 ** (-v["brilho"] * 1.2))
        if v["sombras"] or v["luzes"]:
            y = np.clip(a @ peso, 0, 1)[..., None]
            a = a + v["sombras"] * 0.45 * (1 - y) ** 3 * np.clip(y * 6, 0, 1) + v["luzes"] * 0.45 * y ** 3 * np.clip((1 - y) * 6, 0, 1)
        if v["contraste"]:
            a = (a - 0.5) * (1 + v["contraste"] * (0.9 if v["contraste"] > 0 else 0.7)) + 0.5
        if v["calor"]:
            a = a * np.array([1 + 0.16 * v["calor"], 1 + 0.02 * v["calor"], 1 - 0.16 * v["calor"]], dtype=np.float32)
        s = 1 + v["saturacao"]
        if preset == "vivo":
            s *= 1.3
        if preset == "suave":
            a, s = a * 0.86 + 0.09, s * 0.85
        if preset in ("pb", "sepia"):
            s = 0
        if s != 1:
            y = (a @ peso)[..., None]
            a = y + (a - y) * s
        if preset == "sepia":
            a = a * np.array([1.07, 0.95, 0.78], dtype=np.float32)
        saida[topo:topo + 512] = np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8)
    img = Image.fromarray(saida)
    nit = v["nitidez"] + 0.35 * forca
    raio = max(0.6, lado / 2000)
    if nit > 0:
        img = img.filter(ImageFilter.UnsharpMask(raio * 1.4, int(nit * 130), 2))
    elif nit < 0:
        img = Image.blend(img, img.filter(ImageFilter.GaussianBlur(raio * 2)), min(1, -nit))
    return img


def aplicar(img: Image.Image, p: dict, cortar: bool = True, medida: dict | None = None) -> Image.Image:
    return tons(geometria(img, p, cortar), p, medida)


def em_jpeg(img: Image.Image, qualidade: int = 88) -> bytes:
    b = io.BytesIO()
    img.convert("RGB").save(b, "JPEG", quality=qualidade)
    return b.getvalue()


def salvar(img: Image.Image, destino: Path, exif: Image.Exif | None, data_local: str | None) -> None:
    """JPEG de alta qualidade, com a data (e o lugar) da original, para a cópia cair no mesmo dia da linha do tempo."""
    exif = exif if exif is not None else Image.Exif()
    exif[0x0112] = 1                                       # já está em pé
    exif[0x0131] = "Álbum".encode("ascii", "ignore").decode() or "Album"
    for lixo in (0x0100, 0x0101, 0x0201, 0x0202):
        if lixo in exif:
            del exif[lixo]
    sub = exif.get_ifd(0x8769)
    for lixo in (0x927C, 0xA002, 0xA003, 0x9286):           # bloco do fabricante e medidas da foto antiga
        sub.pop(lixo, None)
    if data_local:
        d = data_local[:19].replace("-", ":").replace("T", " ")
        sub[0x9003] = sub[0x9004] = exif[0x0132] = d
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(f".{os.getpid()}-{random.randrange(10**9)}.tmp")
    try:
        try:
            img.convert("RGB").save(tmp, "JPEG", quality=95, subsampling=0, exif=exif.tobytes())
        except Exception:  # noqa: BLE001 (EXIF estranho de alguma câmera: leva só a data)
            limpo = Image.Exif()
            if data_local:
                limpo.get_ifd(0x8769)[0x9003] = d
                limpo[0x0132] = d
            img.convert("RGB").save(tmp, "JPEG", quality=95, subsampling=0, exif=limpo.tobytes())
        os.replace(tmp, destino)
    finally:
        if tmp.exists():
            tmp.unlink()


# ============================================================================ colagem

FORMATOS = {"quadrado": (1, 1), "paisagem": (4, 3), "retrato": (4, 5), "story": (9, 16), "tela": (16, 9)}
MODELOS = ("mosaico", "grade", "destaque")
MAX_COLAGEM = 20


def _linhas_mosaico(prop: list[float], W: float, H: float) -> list[tuple[float, float, float, float]]:
    """Divide as fotos em linhas de um jeito que corte o mínimo de cada uma."""
    n, melhor = len(prop), None
    for linhas in range(1, min(n, 7) + 1):
        # reparte as proporções em `linhas` grupos de soma parecida, na ordem
        alvo, grupos, atual, soma, resta = sum(prop) / linhas, [], [], 0.0, linhas
        for i, r in enumerate(prop):
            if atual and len(grupos) < linhas - 1 and (soma + r / 2 > alvo or n - i <= linhas - 1 - len(grupos)):
                grupos.append(atual)
                atual, soma = [], 0.0
            atual.append(r)
            soma += r
        grupos.append(atual)
        alturas = [W / sum(g) for g in grupos]
        custo = abs(math.log(sum(alturas) / H)) + 0.25 * (max(alturas) / min(alturas) - 1)
        if melhor is None or custo < melhor[0]:
            melhor = (custo, grupos, alturas)
    _, grupos, alturas = melhor
    k, y, caixas = H / sum(alturas), 0.0, []
    for g, h in zip(grupos, alturas):
        x, s = 0.0, sum(g)
        for r in g:
            caixas.append((x, y, W * r / s, h * k))
            x += W * r / s
        y += h * k
    return caixas


def _grade(n: int, W: float, H: float) -> list[tuple[float, float, float, float]]:
    col = min(range(1, n + 1), key=lambda c: (abs(math.log((W / c) / (H / math.ceil(n / c)))) + 0.15 * (math.ceil(n / c) * c - n)))
    lin = math.ceil(n / col)
    caixas = []
    for i in range(n):
        l, c = divmod(i, col)
        nesta = col if l < lin - 1 else n - col * (lin - 1)      # a última linha se estica: sem buraco
        caixas.append((W / nesta * c, H / lin * l, W / nesta, H / lin))
    return caixas


def disposicao(prop: list[float], modelo: str, W: float, H: float) -> list[tuple[float, float, float, float]]:
    n = len(prop)
    if n == 1:
        return [(0, 0, W, H)]
    if modelo == "grade":
        return _grade(n, W, H)
    if modelo == "destaque" and n > 2:
        if W >= H:
            g = W * (0.66 if n > 3 else 0.6)
            return [(0, 0, g, H)] + [(g + x, y, w, h) for x, y, w, h in _linhas_mosaico(prop[1:], W - g, H)]
        g = H * (0.6 if n > 3 else 0.55)
        return [(0, 0, W, g)] + [(x, g + y, w, h) for x, y, w, h in _linhas_mosaico(prop[1:], W, H - g)]
    return _linhas_mosaico(prop, W, H)


def _encaixar(img: Image.Image, w: int, h: int, foco: tuple[float, float]) -> Image.Image:
    return ImageOps.fit(img, (w, h), Image.Resampling.LANCZOS, centering=foco)


def colagem(fotos: list[tuple[Image.Image, tuple[float, float]]], modelo: str, formato: str, borda: float, cantos: float,
            fundo: str, lado: int) -> Image.Image:
    """`fotos`: (imagem, ponto que não pode ser cortado — o rosto — em fração 0..1)."""
    a, b = FORMATOS.get(formato, (1, 1))
    W, H = (lado, round(lado * b / a)) if a >= b else (round(lado * a / b), lado)
    vao = lado * _num(borda, 0, 6) / 100
    cor = fundo if isinstance(fundo, str) and len(fundo) == 7 and fundo[0] == "#" else "#ffffff"
    tela = Image.new("RGB", (W, H), cor)
    caixas = disposicao([max(0.4, min(2.5, im.width / im.height)) for im, _ in fotos], modelo, W - vao, H - vao)
    for (im, foco), (x, y, w, h) in zip(fotos, caixas):
        x0, y0, x1, y1 = round(x + vao), round(y + vao), round(x + w), round(y + h)
        cw, ch = max(1, x1 - x0), max(1, y1 - y0)
        peca = _encaixar(im.convert("RGB"), cw, ch, foco)
        raio = min(cw, ch) * _num(cantos, 0, 50) / 100
        if raio >= 1:
            mascara = Image.new("L", (cw * 2, ch * 2), 0)
            ImageDraw.Draw(mascara).rounded_rectangle((0, 0, cw * 2 - 1, ch * 2 - 1), raio * 2, fill=255)
            tela.paste(peca, (x0, y0), mascara.resize((cw, ch), Image.Resampling.LANCZOS))
        else:
            tela.paste(peca, (x0, y0))
    return tela


def foco_dos_rostos(rostos: list[tuple[float, float, float, float]], w: int, h: int, cw: float, ch: float) -> tuple[float, float]:
    """Centro dos rostos -> 'centering' do recorte (fração da sobra que sai de cada lado)."""
    if not rostos:
        return 0.5, 0.42
    cx = (min(r[0] for r in rostos) + max(r[0] + r[2] for r in rostos)) / 2
    cy = (min(r[1] for r in rostos) + max(r[1] + r[3] for r in rostos)) / 2
    return min(1.0, max(0.0, (cx - 0.5) * 2 + 0.5)), min(1.0, max(0.0, (cy - 0.5) * 2 + 0.5))
