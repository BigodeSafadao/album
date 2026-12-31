"""Pastas de jogo ou programa (v0.8.1): as imagens delas não são fotos.

Jogos de história (Ren'Py), jogos em Unity/RPG Maker/Godot, programas (Electron, .exe com .dll), pacotes de
dados de site (css + js + img) e projetos de programação têm MUITAS imagens (personagens, fundos, botões, ícones)
que não são fotos. O app reconhece essas pastas pela "assinatura" delas — os nomes dos arquivos e subpastas que
todo jogo ou programa daquele tipo tem — e ignora a pasta inteira. Só olha os nomes (rápido) e nada é mexido no HD.

Proteções:
- pastas típicas de foto (DCIM, Câmera, WhatsApp Images, Imagens, Downloads, Área de Trabalho...) e a pasta que
  você escolheu como biblioteca nunca são ignoradas inteiras (as subpastas delas podem ser);
- um .exe sozinho não basta (instalador baixado junto das fotos): precisa da combinação de marcas;
- "Isso é foto, mostrar de novo" (tela Bibliotecas) libera a pasta e o app lembra a escolha.
"""

from __future__ import annotations

import re

# Pastas que NUNCA são tratadas como jogo/programa (nem quando têm um instalador dentro).
PROTEGIDAS = {
    "dcim", "camera", "câmera", "100andro", "100apple", "whatsapp images", "whatsapp video", "whatsapp",
    "screenshots", "capturas de tela", "captura de tela", "pictures", "imagens", "minhas imagens", "fotos",
    "photos", "videos", "vídeos", "meus vídeos", "downloads", "download", "desktop", "área de trabalho",
    "area de trabalho", "documents", "documentos", "meus documentos", "onedrive", "users", "usuários", "public",
    "celular", "iphone", "android", "backup", "backups", "google fotos", "google photos", "takeout", "icloud photos",
    "fotos do icloud", "telegram", "telegram images", "instagram",
}

_ELECTRON = {"resources.pak", "chrome_100_percent.pak", "chrome_200_percent.pak", "icudtl.dat",
             "v8_context_snapshot.bin", "snapshot_blob.bin", "libegl.dll", "nw.dll"}
_PROJETO = {"requirements.txt", "package.json", "pyproject.toml", "setup.py", "cargo.toml", "go.mod", "pom.xml",
            "build.gradle", "cmakelists.txt", "composer.json", "gemfile"}
_PASTAS_DE_PROGRAMA = {"bin", "lib", "libs", "plugins", "locales", "resources", "data", "engine", "binaries",
                       "managed", "mono", "monobleedingedge"}
_ARQ_DE_PROGRAMA = (".dll", ".pak", ".so", ".dylib")
_VERSAO = re.compile(r"^\d+\.\d+(\.\d+)+$")


def tipo_de_pasta(pastas: set[str], arquivos: set[str]) -> str | None:
    """Pela lista de subpastas e arquivos (em minúsculas) de UMA pasta: que tipo de jogo/programa ela é.
    None = não parece jogo/programa (fica no álbum)."""
    exts = {a.rsplit(".", 1)[-1] for a in arquivos if "." in a}
    exes = [a for a in arquivos if a.endswith(".exe")]
    # Jogos de história feitos no Ren'Py : pastas game/ e renpy/, arquivos .rpa/.rpyc
    if {"game", "renpy"} <= pastas or exts & {"rpa", "rpyc", "rpy", "rpymc"}:
        return "jogo (Ren'Py)"
    # Unity: UnityPlayer.dll ou a pasta <jogo>_Data ao lado do <jogo>.exe
    if "unityplayer.dll" in arquivos or any(a.startswith("unitycrashhandler") for a in arquivos):
        return "jogo (Unity)"
    if any(p.endswith("_data") and p[:-5] + ".exe" in arquivos for p in pastas):
        return "jogo (Unity)"
    # RPG Maker (XP/VX/Ace) e Godot
    if exts & {"rgssad", "rgss2a", "rgss3a"}:
        return "jogo (RPG Maker)"
    if "pck" in exts and exes:
        return "jogo (Godot)"
    # Programas feitos com Electron/Chromium (TikTok LIVE Studio, Discord...)
    if arquivos & _ELECTRON:
        return "programa"
    # Site ou jogo de navegador/RPG Maker MV: pastas css + js (+ imagens ou dados)
    if {"css", "js"} <= pastas and pastas & {"img", "images", "data", "fonts", "audio"}:
        return "pacote de site/jogo"
    # Pacote de dados de jogo com pasta de versão (ex.: dados da Riot: 16.23.1/ + img/)
    if "img" in pastas and any(_VERSAO.match(p) for p in pastas):
        return "pacote de dados de jogo"
    # Programa comum: .exe junto de bibliotecas (.dll) ou pastas típicas de programa
    if exes:
        configs = [a for a in arquivos if a.endswith((".ini", ".cfg")) and a != "desktop.ini"]
        if (any(a.endswith(_ARQ_DE_PROGRAMA) for a in arquivos) or pastas & _PASTAS_DE_PROGRAMA
                or any("resource" in p for p in pastas) or configs):
            return "programa"
    # Projeto de programação (seus apps, códigos baixados)
    if arquivos & _PROJETO or exts & {"sln", "csproj", "vcxproj"}:
        return "projeto de programação"
    return None


def protegida(nome: str) -> bool:
    return nome.casefold() in PROTEGIDAS


def dentro(rel: str, pastas: set[str] | list[str]) -> bool:
    """rel (caminho relativo, minúsculas) está dentro de alguma dessas pastas (ou é uma delas)?"""
    r = rel.casefold()
    return any(r == p or r.startswith(p + "/") for p in pastas)
