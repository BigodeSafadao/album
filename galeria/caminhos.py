"""Caminhos relativos à unidade e armadilhas do Windows (Regras 3 e 8).

O banco nunca guarda "E:\\Fotos\\2023\\x.jpg". Guarda:
    unidade = (serial do HD)
    caminho_relativo = "Fotos/2023/x.jpg"
Assim, se o HD voltar como F:, nada quebra.

Também tratamos:
- caminhos com mais de 260 caracteres (prefixo \\\\?\\ no Windows);
- acentos escritos de formas diferentes (normalização Unicode NFC);
- barras: o banco usa sempre "/".
"""

from __future__ import annotations

import ntpath
import sys
import unicodedata

PREFIXO_LONGO = "\\\\?\\"


def normalizar_texto(texto: str) -> str:
    return unicodedata.normalize("NFC", texto)


def para_relativo(caminho_absoluto: str) -> tuple[str, str]:
    """'E:\\Fotos\\x.jpg' -> ('E', 'Fotos/x.jpg')."""
    caminho = caminho_absoluto
    if caminho.startswith(PREFIXO_LONGO):
        caminho = caminho[len(PREFIXO_LONGO):]
    unidade, resto = ntpath.splitdrive(caminho)
    if not unidade or not unidade.endswith(":"):
        raise ValueError(f"Caminho sem letra de unidade: {caminho_absoluto!r}")
    letra = unidade[0].upper()
    partes = [p for p in resto.replace("\\", "/").split("/") if p not in ("", ".")]
    if ".." in partes:
        raise ValueError(f"Caminho com '..' não é aceito: {caminho_absoluto!r}")
    return letra, normalizar_texto("/".join(partes))


def para_absoluto(letra: str, caminho_relativo: str, longo: bool | None = None) -> str:
    """('E', 'Fotos/x.jpg') -> 'E:\\Fotos\\x.jpg' (com \\\\?\\ quando preciso)."""
    if len(letra) != 1 or not letra.isalpha():
        raise ValueError(f"Letra de unidade inválida: {letra!r}")
    relativo = caminho_relativo.replace("/", "\\").strip("\\")
    caminho = f"{letra.upper()}:\\{relativo}" if relativo else f"{letra.upper()}:\\"
    if longo is None:
        longo = sys.platform == "win32" and len(caminho) >= 248
    return PREFIXO_LONGO + caminho if longo else caminho


def mesmo_caminho(a: str, b: str) -> bool:
    """O Windows não diferencia maiúsculas de minúsculas em nomes de arquivo."""
    return normalizar_texto(a).casefold() == normalizar_texto(b).casefold()


# ---------------------------------------------------------------- raiz da unidade

def juntar(raiz: str, caminho_relativo: str) -> str:
    """Raiz da unidade + caminho relativo -> caminho absoluto deste sistema."""
    partes = [p for p in caminho_relativo.split("/") if p]
    if sys.platform == "win32":
        base = raiz.rstrip("\\/") + "\\"
        caminho = base + "\\".join(partes)
        if len(caminho) >= 248 and not caminho.startswith(PREFIXO_LONGO):
            caminho = PREFIXO_LONGO + caminho
        return caminho
    import os

    return os.path.join(raiz, *partes)


def relativo(raiz: str, caminho_absoluto: str) -> str | None:
    """Caminho absoluto -> relativo à raiz ('Fotos/x.jpg'), ou None se estiver fora dela."""
    a = caminho_absoluto[len(PREFIXO_LONGO):] if caminho_absoluto.startswith(PREFIXO_LONGO) else caminho_absoluto
    r = raiz[len(PREFIXO_LONGO):] if raiz.startswith(PREFIXO_LONGO) else raiz
    a_n = a.replace("\\", "/")
    r_n = r.replace("\\", "/").rstrip("/")
    if sys.platform == "win32":
        dentro = a_n.casefold() == r_n.casefold() or a_n.casefold().startswith(r_n.casefold() + "/")
    else:
        dentro = a_n == r_n or a_n.startswith(r_n + "/")
    if not dentro:
        return None
    resto = a_n[len(r_n):].strip("/")
    partes = [p for p in resto.split("/") if p not in ("", ".")]
    if ".." in partes:
        return None
    return normalizar_texto("/".join(partes))
