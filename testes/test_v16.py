"""v0.16.0 — Modos de desempenho, ajuste constante, teste do PC, balão de foto borrada."""

import time

import pytest
from PIL import Image, ImageDraw, ImageFilter

from galeria import aprimorar, desempenho
from galeria.config import carregar_config
from galeria.desempenho import Desempenho
from testes.test_v14 import _midia, com_filmes, filmes  # noqa: F401


@pytest.fixture
def d():
    x = Desempenho()
    x.nucleos = 12
    x.sem_uso = lambda: 0
    x.decidir()
    return x


def test_automatico_segue_o_uso_do_pc(d):
    assert d.nivel == "leve" and d.fios() == 4
    d.sem_uso = lambda: 500
    d.amostra(0, agora=100)
    assert d.nivel == "forca" and d.fios() == 12
    d.sem_uso = lambda: 1
    d.amostra(0, agora=102)
    assert d.nivel == "leve"


@pytest.mark.parametrize("modo", ["auto", "leve", "medio"])
def test_jogo_em_janela_para_a_ia_e_ela_volta(d, modo):
    d.mudar_modo(modo)
    antes = d.nivel
    d.amostra(90, agora=0)                                 # um pico só não para nada
    assert d.nivel != "pausa"
    for t in range(2, 16, 2):
        d.amostra(70, agora=t)
    assert d.nivel == "pausa"
    for t in range(16, 30, 2):
        d.amostra(5, agora=t)
    assert d.nivel == "pausa"                              # tela de carregamento do jogo: ainda não volta
    for t in range(30, 80, 2):
        d.amostra(5, agora=t)
    assert d.nivel == antes


def test_uso_medio_de_outros_programas_nao_deixa_parada_para_sempre(d):
    d.sem_uso = lambda: 500
    for t in range(0, 20, 2):
        d.amostra(80, agora=t)
    assert d.nivel == "pausa"
    for t in range(20, 80, 2):
        d.amostra(32, agora=t)
    assert d.nivel == "leve"                               # volta, mas sem ir à força total


@pytest.mark.parametrize("modo,nivel", [("auto", "leve"), ("leve", "leve"), ("medio", "medio"), ("forca", "forca")])
def test_escolheu_continuar_com_jogo_aberto(d, modo, nivel):
    d.mudar_modo(modo)
    for t in range(0, 20, 2):
        d.amostra(90, agora=t)
    assert d.nivel == "pausa"                              # de fábrica: para em todos os modos
    d.mudar_com_jogo(True)
    assert d.nivel == nivel                                # vale na hora
    d.amostra(90, agora=22)
    assert d.nivel == nivel
    d.mudar_com_jogo(False)
    assert d.nivel == "pausa"                              # "dar a vez" também vale na hora


def test_modos_usam_menos(d):
    d.mudar_modo("forca")
    d.continuar = True
    for t in range(0, 20, 2):
        d.amostra(90, agora=t)
    assert d.nivel == "forca"
    assert d.fios("leve") == 4 and d.fios("medio") == 6 and d.fios("forca") == 12


def test_ffmpeg_do_proprio_app_nao_conta(d):
    d.ignorar_outros = lambda: True
    for t in range(0, 20, 2):
        d.amostra(95, agora=t)
    assert d.nivel == "leve"


def test_antivirus_ao_abrir_modelo_nao_conta(d):
    d.carencia_ate = 30
    for t in range(0, 30, 2):
        d.amostra(90, agora=t)
    assert d.nivel == "leve"
    for t in range(30, 50, 2):
        d.amostra(90, agora=t)
    assert d.nivel == "pausa"                              # continuou alto: era mesmo outro programa


def test_juntas_so_na_forca_total(d):
    d.resultado = {"fios": 12, "juntas": 2, "bloco": 64}
    assert d.juntas() == 1
    d.mudar_modo("forca")
    assert d.juntas() == 2 and d.fios() == 6


def esperar(condicao, limite=90):
    fim = time.time() + limite
    while not condicao():
        assert time.time() < fim, "demorou demais"
        time.sleep(0.05)


def test_teste_do_pc_de_ponta_a_ponta(tmp_path, monkeypatch):
    monkeypatch.setattr(desempenho, "LADO", 64)
    monkeypatch.setattr(aprimorar, "BLOCOS", (64, 96))
    monkeypatch.setattr(aprimorar.MOTOR, "fios", None)
    monkeypatch.setattr(aprimorar.MOTOR, "bloco", 256)
    d = Desempenho()
    d.carregar(tmp_path / "desempenho.json", "auto")
    d.teste = desempenho.Teste(d, ritmo=0.01)
    vistos = []
    esperar(lambda: vistos.append(d.teste.publico()["fracao"]) or not d.teste.rodando)
    assert not d.teste.erro and vistos == sorted(vistos) and d.teste.publico()["fracao"] == 1
    r = d.resultado
    assert set(r["por_juntas"]) == {"1", "2", "3"} and r["juntas"] in (1, 2, 3) and r["bloco"] in (64, 96)
    assert aprimorar.MOTOR.fios == r["fios"]
    outro = Desempenho()
    outro.carregar(tmp_path / "desempenho.json", "forca")
    assert outro.resultado == r and not outro.publico()["mudou"]


def test_placa_testada_entra_sozinha(monkeypatch):
    m = aprimorar._Motor()
    abertas = []
    monkeypatch.setattr(m, "_abrir", lambda placa, devagar, fios=None: abertas.append(placa) or object())
    m.usar_ajuste(6, 64, None)
    assert m.sessao(False)[1] == "processador"
    m.usar_ajuste(6, 64, 192)
    assert m.sessao(False)[1] == "placa de vídeo" and m.bloco_placa == 192
    m.sem_placa()                                          # falhou no meio: volta ao processador
    assert m.sessao(False)[1] == "processador" and abertas == [False, True, False]


def test_cancelar_o_teste_nao_guarda_nada(tmp_path):
    d = Desempenho()
    d.carregar(tmp_path / "x.json", "auto")
    d.teste = desempenho.Teste(d)
    d.teste.parar.set()
    esperar(lambda: not d.teste.rodando)
    assert d.teste.cancelado and d.resultado is None and not (tmp_path / "x.json").exists()


def test_desligado_de_fabrica_mesmo_para_quem_tinha_ligado(pastas):
    import json
    pastas.arquivo_config.write_text(json.dumps({"aprimorar_sozinho": True}), "utf-8")
    c = carregar_config(pastas)
    assert c["aprimorar_auto"] is False and c["desempenho"] == "auto"


def _cena():
    img = Image.new("RGB", (1200, 900), "#789")
    p = ImageDraw.Draw(img)
    for i in range(0, 1200, 24):
        p.line([(i, 0), (1200 - i, 900)], fill=(i % 255, 90, 200 - i % 190), width=3)
    return img


def test_balao_so_na_foto_borrada_ou_pequena():
    nitida = _cena()
    borrada = nitida.filter(ImageFilter.GaussianBlur(7))
    fundo = borrada.copy()
    fundo.paste(nitida.crop((300, 200, 900, 800)), (300, 200))
    assert aprimorar.aviso(nitida, 1200, 900) is None
    assert aprimorar.aviso(borrada, 1200, 900) == "Foto borrada"
    assert aprimorar.aviso(fundo, 1200, 900) is None       # só o fundo desfocado: é de propósito
    assert aprimorar.aviso(nitida, 320, 240) == "Qualidade muito baixa"
    assert aprimorar.aviso(Image.new("RGB", (900, 900), "white"), 900, 900) is None


def test_api(com_filmes, pastas):  # noqa: F811
    c = com_filmes[0]
    s = c.get("/api/desempenho").json()
    assert s["modo"] == "auto" and s["resultado"] is None
    assert c.patch("/api/desempenho", json={"modo": "medio"}).json()["nivel"] == "medio"
    assert c.patch("/api/desempenho", json={"modo": "turbo"}).status_code == 400
    assert carregar_config(pastas)["desempenho"] == "medio"
    from galeria.desempenho import DESEMPENHO
    m = c.app.state.estado.motor
    DESEMPENHO.outros, DESEMPENHO._pausado = 90, True
    DESEMPENHO.decidir()
    assert m.tela_cheia()
    assert c.patch("/api/desempenho", json={"continuar": True}).json()["continuar"] and not m.tela_cheia()
    assert carregar_config(pastas)["com_jogo"] == "continuar" and carregar_config(pastas)["desempenho"] == "medio"
    m.assistindo()                                         # vídeo tocando no próprio app: esse sempre tem a vez
    assert m.tela_cheia()
    m.assistindo(False)
    c.patch("/api/desempenho", json={"continuar": False})
    assert m.tela_cheia() and "com_jogo" in c.get("/api/motor/estado").json()
    DESEMPENHO.outros, DESEMPENHO._pausado = 0, False
    DESEMPENHO.decidir()
    assert c.post("/api/desempenho/teste").json()["teste"]["rodando"]
    c.delete("/api/desempenho/teste")
    esperar(lambda: not c.get("/api/desempenho").json()["teste"]["rodando"])
    assert c.get("/api/desempenho").json()["teste"]["cancelado"]
    assert c.get("/api/aprimorar").json()["segundo_plano"] is False
    assert c.patch("/api/aprimorar", json={"segundo_plano": True}).json()["segundo_plano"] is True
    c.patch("/api/desempenho", json={"modo": "auto"})
    assert c.get("/api/motor/estado").json()["ao_lado"] == []
