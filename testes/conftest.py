import shutil
import sys
from pathlib import Path

import pytest

from galeria.config import Pastas

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "ferramentas"))
BIBLIOTECA_TESTE = RAIZ / "biblioteca-teste" / "arquivos"


@pytest.fixture(scope="session", autouse=True)
def biblioteca_teste_pronta():
    from preparar_biblioteca_teste import preparar

    preparar()


@pytest.fixture
def pastas(tmp_path):
    p = Pastas(tmp_path / "dados")
    p.criar()
    return p


@pytest.fixture
def unidade_teste(tmp_path):
    """Uma 'unidade' de mentira com uma CÓPIA da biblioteca de teste dentro."""
    from galeria.unidades import UnidadeDetectada

    raiz = tmp_path / "HD de teste"
    shutil.copytree(BIBLIOTECA_TESTE, raiz)
    u = UnidadeDetectada(letra="T", serial="TEST-0001", guid_volume=None, rotulo="HD de teste",
                         sistema_arquivos="NTFS", tipo="removivel", tamanho_total=None, livre=None,
                         raiz=str(raiz))
    estado = {"conectada": True}

    def detector():
        return [u] if estado["conectada"] else []

    detector.unidade = u
    detector.estado = estado
    return detector


@pytest.fixture
def exiftool():
    from galeria.externos import localizar_exiftool, versao_exiftool
    from galeria.metadados import ExifTool

    caminho = localizar_exiftool()
    if not caminho or not versao_exiftool(caminho):
        pytest.skip("ExifTool não disponível")
    return ExifTool(caminho)


@pytest.fixture(autouse=True)
def pc_folgado(monkeypatch):
    """Os outros programas da máquina de teste não podem pausar o motor no meio de um teste."""
    from galeria import desempenho

    monkeypatch.setattr(desempenho.Medidor, "ler", lambda self: (0.0, 0.0))
    d = desempenho.DESEMPENHO
    d.outros, d._pausado, d.teste, d.resultado, d.continuar = 0.0, False, None, None, False


@pytest.fixture(autouse=True)
def sem_modo_jogo(monkeypatch):
    """Os testes não podem depender do que está na tela do PC: se houver um jogo ou vídeo em tela
    cheia (inclusive no outro monitor), o motor seguraria o trabalho pesado e o teste esperaria à toa."""
    from galeria import motor as motor_mod

    monkeypatch.setattr(motor_mod, "janela_em_tela_cheia", lambda: False)
