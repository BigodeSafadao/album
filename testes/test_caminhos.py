import unicodedata

import pytest

from galeria.caminhos import mesmo_caminho, para_absoluto, para_relativo


def test_relativo_ignora_a_letra():
    assert para_relativo(r"E:\Fotos\2023\x.jpg") == ("E", "Fotos/2023/x.jpg")
    assert para_relativo(r"f:/Fotos//2023/./x.jpg") == ("F", "Fotos/2023/x.jpg")


def test_mesmo_arquivo_em_outra_letra_tem_o_mesmo_relativo():
    assert para_relativo(r"E:\Fotos\x.jpg")[1] == para_relativo(r"F:\Fotos\x.jpg")[1]


def test_prefixo_de_caminho_longo():
    assert para_relativo("\\\\?\\D:\\a\\b.jpg") == ("D", "a/b.jpg")
    longo = "pasta/" * 60 + "foto.jpg"
    assert para_absoluto("D", longo, longo=True).startswith("\\\\?\\D:\\")
    assert para_absoluto("D", "a/b.jpg", longo=False) == "D:\\a\\b.jpg"


def test_acentos_de_formas_diferentes_viram_o_mesmo_texto():
    decomposto = unicodedata.normalize("NFD", "Férias São João")
    assert para_relativo("D:\\" + decomposto)[1] == "Férias São João"
    assert mesmo_caminho("FÉRIAS/A.JPG", unicodedata.normalize("NFD", "férias/a.jpg"))


def test_caminhos_perigosos_sao_recusados():
    with pytest.raises(ValueError):
        para_relativo(r"D:\Fotos\..\Windows")
    with pytest.raises(ValueError):
        para_relativo("Fotos/sem_letra.jpg")
