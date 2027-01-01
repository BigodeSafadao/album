"""v0.13.0: modelo grande, a IA agindo sozinha, coleções, fotos quase iguais e segundo plano."""

import io
import json
import shutil
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from galeria import detalhes, ia, quase_iguais, rostos
from galeria.bandeja import Bandeja, situacao_do_motor
from galeria.config import carregar_config, salvar_config
from galeria.servidor import criar_app
from testes.test_duvidas import _pessoa, _rosto, _v, app  # noqa: F401
from testes.test_ia import com_ia, criar_modelo_falso  # noqa: F401


# ------------------------------------------------------------------ modelo grande

def _com_reforco(x, monkeypatch):
    monkeypatch.setattr(detalhes, "MINIMO", 3)
    config = carregar_config(x["pastas"])
    base = ia.pasta_do_modelo(config, ia.CLIP2)
    shutil.copytree(ia.pasta_do_modelo(config), base, dirs_exist_ok=True)
    (base / "textual" / "text.token_embedding.weight").write_bytes(b"x")
    salvar_config(x["pastas"], {**config, "ia_reforco": True,
                                "ia_busca": {"z": -99, "faixa": 9, "forte": 99, "frases": ["{}"], "frases_pt": ["{}"], "traduzir": False}})
    return carregar_config(x["pastas"])


def test_le_com_o_modelo_grande_e_refina_a_busca(app, monkeypatch):  # noqa: F811
    c, con, ids, x = app
    config = _com_reforco(x, monkeypatch)
    ia.BUSCADOR2.soltar()
    assert ia.reforco_pronto(config)
    ia.ler_fotos(con, config, x["pastas"].miniaturas)
    antes = [tuple(r) for r in con.execute("SELECT midia_id, vetor FROM ia_vetores ORDER BY 1")]
    assert ia.ler_fotos(con, config, x["pastas"].miniaturas, modelo=ia.CLIP2) == {"feitas": 6, "erros": 0}
    assert ia.ler_fotos(con, config, x["pastas"].miniaturas, modelo=ia.CLIP2)["feitas"] == 0
    assert [tuple(r) for r in con.execute("SELECT midia_id, vetor FROM ia_vetores ORDER BY 1")] == antes     # os antigos ficam
    s = c.get("/api/ia").json()
    assert s["reforco_ligado"] and s["reforco"]["feitas"] == 6 and s["modelo_reforco"]["pronto"]
    r = c.get("/api/busca?q=vermelho").json()
    assert r["total"] == 6                                       # já responde com o modelo rápido
    fim = time.time() + 10
    while r["refinando"] and time.time() < fim:
        time.sleep(.1)
        r = c.get("/api/busca?q=vermelho").json()
    assert r["refinando"] is False and ia.BUSCADOR2.textual is not None
    primeira = c.get("/api/linha/itens?fonte=busca:vermelho&ordem=relevancia&meses=").json()[""][0][0]
    assert primeira in (ids["vermelha1"], ids["vermelha2"])


def test_modelo_grande_com_defeito_nao_atrapalha(app, monkeypatch):  # noqa: F811
    c, con, _, x = app
    config = _com_reforco(x, monkeypatch)
    ia.ler_fotos(con, config, x["pastas"].miniaturas)
    ia.ler_fotos(con, config, x["pastas"].miniaturas, modelo=ia.CLIP2)
    ia.BUSCADOR2.soltar()
    (ia.pasta_do_modelo(config, ia.CLIP2) / "textual" / "model.onnx").write_bytes(b"estragado")
    for _ in range(30):
        r = c.get("/api/busca?q=verde").json()
        assert r["total"] == 6
        if not r["refinando"]:
            break
        time.sleep(.1)
    assert r["refinando"] is False


def test_lista_de_arquivos_do_modelo_grande(monkeypatch):
    nomes = ia.CLIP2["arquivos"] + ["textual/onnx__MatMul_1", "textual/rknpu/rk3588/model.rknn", "visual/rknpu/a.rknn", "README.md"]
    monkeypatch.setattr(ia, "_abrir", lambda *_a, **_k: io.BytesIO(json.dumps([{"type": "file", "path": n, "size": 1} for n in nomes]).encode()))
    lista = ia.lista_do_repositorio(ia.CLIP2)
    assert "textual/onnx__MatMul_1" in lista and not any("rknpu" in n for n in lista) and "README.md" not in lista
    assert set(ia.lista_do_repositorio(ia.CLIP)) == set(ia.CLIP["arquivos"])


# ------------------------------------------------------------------ a IA age sozinha

def test_junta_sozinha_so_com_certeza_e_da_para_desfazer(app):  # noqa: F811
    c, con, ids, _ = app
    ana, igual, parecida = _pessoa(con, "Ana"), _pessoa(con), _pessoa(con)
    _rosto(con, ids["verde1"], _v((0, 1)), ana)
    r = _rosto(con, ids["verde2"], _v((0, .6), (1, .8)), igual)
    _rosto(con, ids["azul1"], _v((0, .4), (5, .9)), parecida)
    assert [f["saiu"] for f in rostos.juntar_sozinha(con)] == [igual]
    assert c.get(f"/api/pessoas/{ana}").json()["fotos"] == 2
    assert con.execute("SELECT manual FROM rostos WHERE id = ?", (r,)).fetchone()[0] == 0        # palpite da IA não vira certeza
    a = c.get("/api/ia/acoes").json()["acoes"]
    assert len(a) == 1 and a[0]["nome"] == "Ana" and a[0]["rostos"] == [r]
    nova = c.post(f"/api/ia/acoes/{a[0]['id']}/desfazer").json()["id"]
    assert c.get(f"/api/pessoas/{nova}").json()["fotos"] == 1 and c.get("/api/ia/acoes").json()["acoes"] == []
    assert rostos.juntar_sozinha(con) == []                                                     # não insiste
    assert c.post(f"/api/ia/acoes/{a[0]['id']}/desfazer").status_code == 404


def test_nunca_junta_sozinha_quem_aparece_junto(app):  # noqa: F811
    _, con, ids, _ = app
    gemea1, gemea2 = _pessoa(con), _pessoa(con)
    _rosto(con, ids["verde1"], _v((0, 1)), gemea1)
    _rosto(con, ids["verde1"], _v((0, .7), (1, .7)), gemea2, x=.6)
    for m in ("verde2", "azul1", "roxa", "vermelha1"):
        _rosto(con, ids[m], _v((0, 1)), gemea1)
    for m in ("vermelha2",):
        _rosto(con, ids[m], _v((0, .7), (1, .7)), gemea2)
    assert rostos.juntar_sozinha(con) == []


def test_aprende_o_limite_com_as_respostas(app):  # noqa: F811
    _, con, ids, _ = app
    r = np.random.default_rng(0)
    ana = _pessoa(con, "Ana")
    _rosto(con, ids["verde1"], _v((0, 1)), ana)
    assert rostos.limiar_aprendido(con) == rostos.LIMIAR
    def rosto(s):  # noqa: E306
        v = r.normal(size=512)
        v[0] = 0
        v = v / np.linalg.norm(v) * np.sqrt(1 - s * s)
        v[0] = s
        return _rosto(con, ids["roxa"], v.astype(np.float32))
    for s in np.linspace(.42, .58, 30):                # acima de 0,42 era sempre ela
        rostos.responder(con, ana, rosto(s), True)
    for s in np.linspace(.35, .405, 10):
        rostos.responder(con, ana, rosto(s), False)
    assert .39 <= rostos.limiar_aprendido(con) <= .43
    for s in np.linspace(.45, .59, 20):                # agora ela se enganou bastante: fica mais cuidadosa
        rostos.responder(con, ana, rosto(s), False)
    assert rostos.limiar_aprendido(con) > rostos.LIMIAR


def test_colecoes(app, monkeypatch):  # noqa: F811
    c, con, ids, x = app
    config = carregar_config(x["pastas"])
    salvar_config(x["pastas"], {**config, "ia_reforco": False,
                                "ia_busca": {"z": -99, "faixa": 9, "forte": 99, "frases": ["{}"], "frases_pt": ["{}"], "traduzir": False}})
    ia.ler_fotos(con, config, x["pastas"].miniaturas)
    monkeypatch.setattr(ia, "NOTA_COLECAO", -9)
    monkeypatch.setattr(ia, "COLECOES", [("Vermelhas", "vermelho"), ("Não pronta", "azul")])
    assert c.get("/api/colecoes").json()["colecoes"] == []
    c.get("/api/busca?q=vermelho")
    salvos = con.execute("SELECT COUNT(*) FROM ia_buscas").fetchone()[0]
    assert salvos
    # com 6 fotos não passa do mínimo de 8; a fonte funciona
    assert c.get("/api/linha/meses?fonte=colecao:vermelho&ordem=relevancia").json()["meses"] == [["", 6]]


# ------------------------------------------------------------------ fotos quase iguais

def _cena(seed, w=1600, h=1200):
    r = np.random.default_rng(seed)
    img = Image.fromarray(r.integers(0, 255, (6, 8, 3), np.uint8)).resize((w, h), Image.Resampling.BICUBIC)
    d = ImageDraw.Draw(img)
    for _ in range(25):
        x, y = int(r.integers(0, w)), int(r.integers(0, h))
        d.ellipse((x, y, x + int(r.integers(40, 300)), y + int(r.integers(40, 300))), fill=tuple(int(v) for v in r.integers(0, 255, 3)))
    return img


def _jpeg(img, lado, q):
    b = io.BytesIO()
    img = img.copy()
    img.thumbnail((lado, lado), Image.Resampling.LANCZOS)
    img.save(b, "JPEG", quality=q)
    b.seek(0)
    return Image.open(b).convert("RGB")


def _compara(a, b, pequena=False):
    f = quase_iguais
    return f.mesma_imagem(f._para_conferir(_jpeg(a, 512, 85)), f._para_conferir(_jpeg(b, 512, 85)), pequena)


def test_reconhece_a_copia_menor_e_nao_confunde():
    for s in range(6):
        a = _cena(s)
        assert _compara(a, _jpeg(a, 1000, 60))                                  # do WhatsApp
        b = a.copy()
        ImageDraw.Draw(b).rectangle((700, 500, 850, 640), fill=(255, 0, 255) if s % 2 else (0, 255, 0))
        assert not _compara(a, b)                                               # mudou um pedaço
        assert not _compara(a, a.transform(a.size, Image.Transform.AFFINE, (1, 0, 20, 0, 1, 10)))      # foto seguida
        assert not _compara(a, _cena(s + 50))


@pytest.fixture
def com_iguais(com_ia):  # noqa: F811
    """verde1 (grande) e verde2 (menor) viram a mesma imagem; as outras, imagens diferentes."""
    from galeria.miniaturas import caminho_miniatura
    con, ids, pastas = com_ia["con"], com_ia["ids"], com_ia["pastas"]
    for k, (nome, mid) in enumerate(ids.items()):
        img = _cena(1 if nome.startswith("verde") else 10 + k)
        h = con.execute("SELECT hash FROM midias WHERE id = ?", (mid,)).fetchone()[0]
        _jpeg(img, 512, 60 if nome == "verde2" else 90).save(caminho_miniatura(pastas.miniaturas, h, "m"), "WEBP")
        con.execute("UPDATE midias SET largura = ?, altura = ? WHERE id = ?", (800 if nome == "verde2" else 1600, 600 if nome == "verde2" else 1200, mid))
    return com_ia


def test_quase_iguais_pela_api(com_iguais):
    con, ids, pastas = com_iguais["con"], com_iguais["ids"], com_iguais["pastas"]
    assert quase_iguais.atualizar(con, pastas.miniaturas) == {"novas": 6, "pares": 1}
    assert quase_iguais.atualizar(con, pastas.miniaturas) == {"novas": 0, "pares": 0}
    con.execute("UPDATE midias SET favorito = 1 WHERE id = ?", (ids["verde2"],))
    with TestClient(criar_app(pastas, detector=lambda: [com_iguais["u"]], iniciar_motor=False)) as c:
        g = c.get("/api/iguais").json()
        assert g["total"] == 1 and [f["id"] for f in g["grupos"][0]["fotos"]] == [ids["verde1"], ids["verde2"]]
        assert g["grupos"][0]["fotos"][0]["melhor"] and g["grupos"][0]["fotos"][0]["caminho"]
        r = c.post("/api/iguais/limpar", json={"todas": True}).json()
        assert r["ids"] == [ids["verde2"]] and c.get("/api/iguais/resumo").json()["grupos"] == 1       # só contou
        r = c.post("/api/iguais/limpar", json={"melhor": ids["verde1"], "ids": [ids["verde2"], ids["roxa"], ids["verde1"]], "confirmar": True}).json()
        assert r["ids"] == [ids["verde2"]]                                       # foto de fora do grupo nunca vai
        assert con.execute("SELECT favorito FROM midias WHERE id = ?", (ids["verde1"],)).fetchone()[0] == 1
        assert con.execute("SELECT COUNT(*) FROM midias WHERE na_lixeira_em IS NOT NULL").fetchone()[0] == 1
        assert c.get("/api/iguais/resumo").json()["grupos"] == 0
        c.post("/api/midias/acao", json={"ids": [ids["verde2"]], "acao": "restaurar"})
        assert c.get("/api/iguais/resumo").json()["grupos"] == 1
        c.post("/api/iguais/nao", json={"ids": [ids["verde1"], ids["verde2"]]})
        assert c.get("/api/iguais").json()["total"] == 0
        assert c.post("/api/iguais/limpar", json={"melhor": ids["verde1"], "ids": [ids["verde2"]], "confirmar": True}).status_code == 404


def test_fotos_seguidas_da_mesma_camera_ficam_de_fora():
    a = {"largura": 4000, "altura": 3000, "origem_data": "exif", "data_local": "2024-01-01T10:00:00", "camera_modelo": "X"}
    assert not quase_iguais._pode_ser(a, {**a, "data_local": "2024-01-01T10:00:02"})
    assert quase_iguais._pode_ser(a, {**a, "largura": 1200, "altura": 1600, "origem_data": "arquivo", "data_local": "2024-02-02T00:00:00"})
    assert not quase_iguais._pode_ser(a, {**a, "largura": 1000, "altura": 1000, "origem_data": "arquivo"})


# ------------------------------------------------------------------ segundo plano

def test_segundo_plano(app, tmp_path):  # noqa: F811
    c, _, _, x = app
    assert c.get("/api/segundo-plano").json()["ligado"] is True
    assert c.patch("/api/segundo-plano", json={"ligado": False}).json()["ligado"] is False
    assert carregar_config(x["pastas"])["segundo_plano"] is False
    pedidos = []
    c.app.state.abrir_com_windows = lambda sim: pedidos.append(sim) or True
    assert c.patch("/api/segundo-plano", json={"com_windows": True}).json()["com_windows"] is True and pedidos == [True]
    assert situacao_do_motor(c.app.state.estado.motor) == ""
    # sem o ícone, o app não quebra (volta ao jeito antigo)
    assert Bandeja("Álbum", tmp_path / "nao-existe.ico", lambda: None, lambda: None).ligar() is False


def test_fechar_a_janela_com_e_sem_icone(app, monkeypatch):  # noqa: F811
    from types import SimpleNamespace

    import galeria.__main__ as m
    _, _, _, x = app
    avisos = []

    def rodar(viva, passos):
        estado = SimpleNamespace(vida={"conexoes": 0, "vista": True, "ocupado": None},
                                 bandeja=SimpleNamespace(viva=viva, avisar=avisos.append))
        servidor = SimpleNamespace(should_exit=False)
        n = {"v": 0}

        def dormir(_s):
            n["v"] += 1
            if n["v"] > passos:
                raise SystemExit
        monkeypatch.setattr(m.time, "sleep", dormir)
        alvo = {}
        monkeypatch.setattr(m.threading, "Thread", lambda target, **_k: SimpleNamespace(start=lambda: alvo.update(f=target)))
        m.vigiar_janela(SimpleNamespace(state=estado), servidor, m.logging.getLogger("t"), x["pastas"])
        try:
            alvo["f"]()
        except SystemExit:
            pass
        return servidor.should_exit
    assert rodar(False, 200) is True                 # sem ícone: desliga, como antes
    assert rodar(True, 400) is False                 # com ícone: continua
    assert len(avisos) == 1                          # e avisa uma vez só


# ------------------------------------------------------------------ v0.13.1: achados na conferência com fotos de verdade

def _dados(con, mid, **campos):
    con.execute(f"UPDATE midias SET {', '.join(c + ' = ?' for c in campos)} WHERE id = ?", (*campos.values(), mid))


def test_copia_pequena_nao_liga_duas_fotos_seguidas(com_iguais):
    con, ids = com_iguais["con"], com_iguais["ids"]
    a, b, pa, pb = (ids[n] for n in ("verde1", "azul1", "verde2", "roxa"))
    for m, seg, w, h in ((a, "24", 3024, 4032), (b, "27", 3024, 4032), (pa, "24", 1536, 2048), (pb, "27", 1536, 2048)):
        _dados(con, m, origem_data="exif", data_local=f"2024-09-23T21:12:{seg}", camera_modelo="X", largura=w, altura=h)
    info = {r["id"]: r for r in con.execute("SELECT * FROM midias")}
    assert not quase_iguais._pode_ser(info[a], info[pb]) and quase_iguais._pode_ser(info[a], info[pa])
    con.executemany("INSERT INTO quase_iguais (a, b) VALUES (?, ?)", [tuple(sorted(p)) for p in ((a, pa), (b, pb), (a, pb))])
    g = [sorted(f["id"] for f in x["fotos"]) for x in quase_iguais.grupos(con)]
    assert sorted(g) == sorted([sorted((a, pa)), sorted((b, pb))])


def test_do_mesmo_tamanho_so_com_voce_olhando(com_iguais):
    con, ids, pastas = com_iguais["con"], com_iguais["ids"], com_iguais["pastas"]
    _dados(con, ids["verde2"], largura=1600, altura=1200)
    quase_iguais.atualizar(con, pastas.miniaturas)
    with TestClient(criar_app(pastas, detector=lambda: [com_iguais["u"]], iniciar_motor=False)) as c:
        r = c.post("/api/iguais/limpar", json={"todas": True, "confirmar": True}).json()
        assert r["fotos"] == 0 and r["para_olhar"] == 1 and c.get("/api/iguais/resumo").json()["grupos"] == 1
        _dados(con, ids["verde1"], nome_original="IMG_1.HEIC")
        _dados(con, ids["verde2"], nome_original="img_1.jpg")
        assert c.post("/api/iguais/limpar", json={"todas": True}).json()["fotos"] == 1


def test_paginas_diferentes_nao_sao_copia():
    def pagina(seed):
        r = np.random.default_rng(seed)
        img = Image.new("RGB", (1240, 1754), "white")
        d = ImageDraw.Draw(img)
        for linha in range(50):
            x = 120
            while x < 1100:
                w = int(r.integers(4, 9))
                d.rectangle((x, 150 + linha * 28, x + w, 150 + linha * 28 + int(r.integers(9, 15))), fill=(30, 30, 30))
                x += w + int(r.choice([3, 3, 3, 12]))
        return img
    a, b = pagina(1), pagina(2)
    assert quase_iguais.mesmos_tracos(_jpeg(a, 512, 85), _jpeg(_jpeg(a, 800, 60), 512, 85))
    assert not quase_iguais.mesmos_tracos(_jpeg(a, 512, 85), _jpeg(b, 512, 85))


def test_comparacao_nova_refaz_os_pares(com_iguais):
    con, ids, pastas = com_iguais["con"], com_iguais["ids"], com_iguais["pastas"]
    quase_iguais.atualizar(con, pastas.miniaturas)
    con.execute("UPDATE impressoes SET versao = 1")
    con.execute("INSERT INTO quase_iguais (a, b) VALUES (?, ?)", tuple(sorted((ids["roxa"], ids["azul1"]))))        # erro da versão antiga
    assert quase_iguais.atualizar(con, pastas.miniaturas) == {"novas": 6, "pares": 1}
    assert con.execute("SELECT COUNT(*) FROM quase_iguais").fetchone()[0] == 1
