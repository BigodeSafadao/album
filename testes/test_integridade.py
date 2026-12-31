"""Os arquivos do app estão inteiros? (MANIFESTO.txt + bibliotecas da .venv)"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ferramentas"))

from verificar_projeto import conferir_projeto  # noqa: E402


def test_arquivos_do_app_batem_com_o_manifesto():
    assert conferir_projeto() == []
