"""v0.11.0: "?" (em dúvida), a mesma pessoa separada em duas, "quem é?" e buscas guardadas."""

import re
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from galeria import ia, rostos
from galeria.config import carregar_config
from galeria.servidor import criar_app
from testes.test_ia import com_ia  # noqa: F401  (fixture)


def _v(*pares):
    v = np.zeros(512, np.float32)
    for i, x in pares:
        v[i] = x
    return v / np.linalg.norm(v)


def _rosto(con, midia, vetor, pessoa=None, x=0.1):
    return con.execute("INSERT INTO rostos (midia_id, x, y, w, h, nota, vetor, modelo, pessoa_id) VALUES (?, ?, .1, .2, .2, .9, ?, 'm', ?)",
                       (midia, x, vetor.astype(np.float16).tobytes(), pessoa)).lastrowid


@pytest.fixture
def app(com_ia):  # noqa: F811
    with TestClient(criar_app(com_ia["pastas"], detector=lambda: [com_ia["u"]], iniciar_motor=False)) as c:
        yield c, com_ia["con"], com_ia["ids"], com_ia


def _pessoa(con, nome=None):
    return con.execute("INSERT INTO pessoas (nome) VALUES (?)", (nome,)).lastrowid


def test_mesma_pessoa_separada_em_duas(app):
    c, con, ids, _ = app
    ana, tapada, outra = _pessoa(con, "Ana"), _pessoa(con), _pessoa(con)
    _rosto(con, ids["verde1"], _v((0, 1)), ana)
    _rosto(con, ids["verde2"], _v((0, 1), (9, .1)), ana)
    rt = _rosto(con, ids["azul1"], _v((0, .42), (1, .9)), tapada)
    _rosto(con, ids["roxa"], _v((5, 1)), outra)
    ver = lambda t="": c.get("/api/pessoas/parecidas" + t).json()  # noqa: E731
    r = ver()
    assert r["total"] == 1 and (r["fila"][0]["a"]["id"], r["fila"][0]["b"]["id"]) == (ana, tapada)
    assert r["fila"][0]["b"]["rostos"] == [rt] and ver("?n=0")["fila"] == []
    resp = lambda x: c.post("/api/pessoas/parecidas/resposta", json={"a": tapada, "b": ana, "resposta": x}).status_code  # noqa: E731
    assert resp("nao") == 200 and ver()["total"] == 0
    assert resp("desfazer") == 200 and ver()["total"] == 1
    assert resp("talvez") == 200 and ver()["total"] == 0 and ver()["talvez"] == 1 and ver("?talvez=true")["total"] == 1
    assert resp("xx") == 400
    # juntar: a IA aprende o rosto tapado, e um novo igual a ele já entra na Ana
    j = c.post(f"/api/pessoas/{ana}/juntar", json={"outra": tapada}).json()
    assert j["fotos"] == 3 and j["vieram"] == [rt] and ver()["talvez"] == 0
    novo = _rosto(con, ids["vermelha1"], _v((0, .40), (1, .9), (2, .1)))
    rostos.agrupar(con)
    assert con.execute("SELECT pessoa_id FROM rostos WHERE id = ?", (novo,)).fetchone()[0] == ana
    # voltar atrás
    s = c.post(f"/api/pessoas/{ana}/separar", json={"rostos": [rt], "nome": None}).json()["id"]
    assert c.get(f"/api/pessoas/{s}").json()["fotos"] == 1
    assert c.post(f"/api/pessoas/{ana}/separar", json={"rostos": [rt]}).status_code == 404


def test_juntas_na_mesma_foto_ou_com_nomes_diferentes_nao_pergunta(app):
    c, con, ids, _ = app
    a, b = _pessoa(con, "Ana"), _pessoa(con)
    for m in ("verde1", "verde2"):
        _rosto(con, ids[m], _v((0, 1)), a)
        _rosto(con, ids[m], _v((0, .5), (1, .8)), b, x=.6)
    assert c.get("/api/pessoas/parecidas").json()["total"] == 0
    con.execute("DELETE FROM rostos WHERE pessoa_id = ?", (b,))
    _rosto(con, ids["roxa"], _v((0, .5), (1, .8)), b)
    assert c.get("/api/pessoas/parecidas").json()["total"] == 1
    con.execute("UPDATE pessoas SET nome = 'Bia' WHERE id = ?", (b,))
    assert c.get("/api/pessoas/parecidas").json()["total"] == 0


def test_talvez_sai_da_fila_e_espera_a_decisao(app):
    c, con, ids, x = app
    ana = _pessoa(con, "Ana")
    _rosto(con, ids["verde1"], _v((0, 1)), ana)
    r = _rosto(con, ids["verde2"], _v((0, .45), (1, .9)))
    base = f"/api/pessoas/{ana}"
    d = lambda t="": c.get(f"{base}/duvidas{t}").json()  # noqa: E731
    assert d()["total"] == 1
    c.post(base + "/responder", json={"ids": [r], "talvez": True})
    assert d()["total"] == 0 and d()["talvez"] == 1 and [f["id"] for f in d("?talvez=true")["fila"]] == [r]
    assert con.execute("SELECT pessoa_id, manual FROM rostos WHERE id = ?", (r,)).fetchone()[:] == (None, 0)   # não ensinou nada
    c.post(base + "/responder", json={"ids": [r], "sim": True})
    assert d()["talvez"] == 0 and c.get(base).json()["fotos"] == 2
    # itens
    ia.ler_fotos(con, carregar_config(x["pastas"]), x["pastas"].miniaturas)
    i = c.post("/api/itens", json={"nome": "Moto", "ids": [ids["verde1"]]}).json()["id"]
    base = f"/api/itens/{i}"
    assert c.post(base + "/responder", json={"ids": [ids["roxa"]], "talvez": True}).json()["mudou"] == 1
    assert c.get(base).json()["talvez"] == 1 and c.get(base).json()["confirmadas"] == 1
    assert d("?talvez=true")["fila"] == [{"id": ids["roxa"], "midia_id": ids["roxa"]}]
    c.post(base + "/responder", json={"ids": [ids["roxa"]], "sim": False})
    assert c.get(base).json()["talvez"] == 0
    assert c.get(f"/api/midias/{ids['verde1']}/em-volta").status_code == 200


def test_quem_e(app):
    c, con, ids, _ = app
    ana, bia = _pessoa(con, "Ana"), _pessoa(con, "Bia")
    r1 = _rosto(con, ids["verde1"], _v((0, 1)), ana)
    rb = _rosto(con, ids["azul1"], _v((3, 1)), bia)
    trocado = _rosto(con, ids["verde2"], _v((0, .6), (3, .5)), ana)        # a IA pôs na Ana, mas é a Bia
    r = c.post(f"/api/pessoas/{bia}/fotos", json={"ids": [ids["verde2"]], "tirar_de": ana}).json()
    assert r["id"] == bia and con.execute("SELECT pessoa_id, manual FROM rostos WHERE id = ?", (trocado,)).fetchone()[:] == (bia, 1)
    assert con.execute("SELECT COUNT(*) FROM rostos_negados WHERE rosto_id = ? AND pessoa_id = ?", (trocado, ana)).fetchone()[0] == 1
    # foto em que a IA não achou rosto: entra nas fotos dela, sem ensinar e sem quebrar nada
    r = c.post(f"/api/pessoas/{ana}/fotos", json={"ids": [ids["roxa"]]}).json()
    assert r["so_foto"] == 1 and c.get(f"/api/pessoas/{ana}").json()["fotos"] == 2
    assert c.get(f"/api/pessoas/{ana}").json()["capa"] == r1 and c.get(f"/api/midias/{ids['roxa']}/rostos").json() == []
    assert rostos.agrupar(con)["atribuidos"] == 0 and c.get(f"/api/pessoas/{ana}/rostos").json()["rostos"] == [r1]
    c.post(f"/api/pessoas/{ana}/fotos", json={"ids": [ids["roxa"]], "sim": False})
    assert c.get(f"/api/pessoas/{ana}").json()["fotos"] == 1
    # o rosto de quem já tem nome não muda de dono sem você dizer de quem tirar
    c.post(f"/api/pessoas/{ana}/fotos", json={"ids": [ids["azul1"]]})
    assert con.execute("SELECT pessoa_id FROM rostos WHERE id = ?", (rb,)).fetchone()[0] == bia
    # nome novo cria; nome que já existe usa o mesmo
    n = c.post("/api/pessoas/marcar", json={"ids": [ids["vermelha1"]], "nome": " Caio "}).json()["id"]
    assert c.get(f"/api/pessoas/{n}").json()["nome"] == "Caio"
    assert c.post("/api/pessoas/marcar", json={"ids": [ids["vermelha2"]], "nome": "caio"}).json()["id"] == n
    assert c.get(f"/api/pessoas/{n}/rostos").json()["rostos"] == []
    assert c.get(f"/api/rostos/{c.get(f'/api/pessoas/{n}').json()['capa']}/imagem").status_code == 200
    assert c.post("/api/pessoas/marcar", json={"ids": [ids["verde1"]]}).status_code == 400


def test_busca_guardada_nao_abre_o_modelo_de_novo(app, monkeypatch):
    c, con, _, x = app
    ia.ler_fotos(con, carregar_config(x["pastas"]), x["pastas"].miniaturas)
    a = c.get("/api/busca?q=vermelho").json()["total"]
    assert con.execute("SELECT COUNT(*) FROM ia_buscas").fetchone()[0] >= 1
    ia.BUSCADOR.soltar()                                     # como se o app tivesse fechado e aberto

    def nao(*_a, **_k):
        raise AssertionError("abriu o modelo de texto de novo")
    monkeypatch.setattr(ia, "Textual", nao)
    assert c.get("/api/busca?q=vermelho").json()["total"] == a


def test_sugestoes_iguais_as_da_tela():
    fonte = (Path(__file__).parent.parent / "tela/src/telas/Explorar.svelte").read_text(encoding="utf-8")
    bloco = fonte[fonte.index("const SUGESTOES"):]
    bloco = bloco[:bloco.index("];")]
    assert [b for _, b in re.findall(r'\["([^"]+)", "([^"]+)"\]', bloco)] == ia.SUGESTOES


def test_a_leitura_da_passagem_para_a_busca():
    import threading
    import time
    with ia.na_frente():
        t = threading.Thread(target=ia.dar_passagem)
        t.start()
        time.sleep(0.15)
        assert t.is_alive()
    t.join(1)
    assert not t.is_alive()
