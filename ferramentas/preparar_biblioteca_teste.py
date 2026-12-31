"""Garante que biblioteca-teste/arquivos/ está idêntica ao gabarito.

A biblioteca de teste é guardada como arquivos.zip (o zip preserva os bytes
exatos). Este script extrai o zip se faltar algum arquivo ou se algum estiver
diferente do gabarito (esperado.json).

Uso:  python ferramentas/preparar_biblioteca_teste.py
"""

from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent / "biblioteca-teste"
PASTA = RAIZ / "arquivos"
ZIP = RAIZ / "arquivos.zip"
GABARITO = RAIZ / "esperado.json"


def divergentes() -> list[str]:
    gabarito = json.loads(GABARITO.read_text(encoding="utf-8"))
    ruins = []
    for item in gabarito["arquivos"]:
        p = PASTA / item["arquivo"]
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != item["sha256"]:
            ruins.append(item["arquivo"])
    return ruins


def preparar() -> int:
    ruins = divergentes()
    if not ruins:
        return 0
    with zipfile.ZipFile(ZIP) as z:
        z.extractall(PASTA)
    return len(ruins)


if __name__ == "__main__":
    n = preparar()
    sobrando = divergentes()
    if sobrando:
        print("Ainda diferentes do gabarito:", *sobrando, sep="\n  ")
        sys.exit(1)
    print(f"Biblioteca de teste OK ({n} arquivo(s) restaurado(s) do zip).")
