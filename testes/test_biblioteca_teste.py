"""Garante que a biblioteca de teste está inteira (nenhum arquivo alterado ou faltando)."""

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent / "biblioteca-teste"
sys.path.insert(0, str(RAIZ.parent / "ferramentas"))

from preparar_biblioteca_teste import divergentes  # noqa: E402


def test_biblioteca_de_teste_intacta():
    gabarito = json.loads((RAIZ / "esperado.json").read_text(encoding="utf-8"))
    assert len(gabarito["arquivos"]) >= 20
    assert divergentes() == []


def test_duplicata_tem_os_mesmos_bytes_do_original():
    gabarito = json.loads((RAIZ / "esperado.json").read_text(encoding="utf-8"))
    por_nome = {i["arquivo"]: i for i in gabarito["arquivos"]}
    for item in gabarito["arquivos"]:
        if "duplicata_de" in item:
            assert item["sha256"] == por_nome[item["duplicata_de"]]["sha256"]
