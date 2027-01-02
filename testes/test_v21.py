"""v0.21.0 — A Pasta trancada por dentro: pastas, busca própria, apagar e a lixeira dela."""

import numpy as np
import pytest

from galeria import ia
from testes.test_etapa43 import lixeira_falsa  # noqa: F401
from testes.test_v14 import com_filmes, filmes  # noqa: F401
from testes.test_v18 import D, EIXO, galeria_ia  # noqa: F401


@pytest.fixture
def trancada(galeria_ia, monkeypatch):  # noqa: F811
    """Trancadas: as 6 "intimas" (duas mangá), 2 comuns e 1 vídeo. Ana em duas delas e numa de fora."""
    c, app, ids = galeria_ia
    con = app.state.estado.con
    dentro = [*ids["intima"], *ids["comum"][:2], ids["video"][0]]
    for n, i in enumerate(dentro):
        con.execute("INSERT OR REPLACE INTO privacidade (midia_id, nota, fora, motivo, estilo) VALUES (?, .9, 1, 'ia', ?)", (i, "manga" if n < 2 else "foto"))
    ana = con.execute("INSERT INTO pessoas (nome) VALUES ('Ana')").lastrowid
    for i in (ids["intima"][0], ids["intima"][3], ids["comum"][0], ids["comum"][5]):       # a 1ª é mangá: o rosto foi engano
        con.execute("INSERT INTO rostos (midia_id, x, y, w, h, nota, vetor, modelo, pessoa_id) VALUES (?, .1, .1, .2, .2, .9, x'00', 'm', ?)", (i, ana))
    c.post("/api/trancada/criar", json={"senha": "1234"})
    c.post("/api/trancada/mover", json={"ids": dentro})

    def texto(config, frase, frases, so_rapido=False):
        v = np.zeros(D, dtype=np.float32)
        v[EIXO["comum" if "day" in frase or "dia" in frase else "intima"]] = 1
        return v
    monkeypatch.setattr(ia.BUSCADOR, "vetor_busca", texto)
    for k, v in (("z_forte", 0.3), ("faixa_forte", 0.5)):                                   # a coleção do teste é pequena demais para o corte normal
        monkeypatch.setitem(ia.AJUSTE_BUSCA, k, v)
    return c, con, ids, dentro, ana


def _ids(c, fonte, ordem=""):
    r = c.get("/api/linha/meses", params={"fonte": fonte, "ordem": ordem})
    assert r.status_code == 200, r.text
    meses = ",".join(m for m, _ in r.json()["meses"])
    saida = [x[0] for m in c.get("/api/linha/itens", params={"fonte": fonte, "ordem": ordem, "meses": meses}).json().values() for x in m] if r.json()["total"] else []
    assert len(saida) == r.json()["total"]
    return saida


def test_ja_vem_separada(trancada):
    c, con, ids, dentro, ana = trancada
    r = c.get("/api/trancada/pastas").json()
    assert r["total"]["n"] == 9
    assert [(p["nome"], p["n"]) for p in r["pessoas"]] == [("Ana", 2)]                       # nem o engano, nem a de fora
    assert {e["id"]: e["n"] for e in r["estilos"]} == {"manga": 2, "foto": 6, "video": 1}
    assert {(p["nome"], p["n"]) for p in r["no_hd"]} == {("Privadas", 6), ("Camera", 3)}
    for x in [*r["pessoas"], *r["estilos"], *r["no_hd"]]:
        assert len(_ids(c, x["fonte"])) == x["n"]                                            # o número é o que abre
        assert c.get("/api/trancada/lista", params={"fonte": x["fonte"]}).json()["n"] == x["n"]
    assert set(_ids(c, f"trancada:pessoa:{ana}")) == {ids["intima"][3], ids["comum"][0]}
    v = c.get("/api/trancada/pastas?tipo=video").json()
    assert v["total"]["n"] == 1 and not v["pessoas"] and _ids(c, v["no_hd"][0]["fonte"]) == ids["video"]


def test_busca_so_dentro(trancada):
    c, con, ids, dentro, _ = trancada
    assert set(_ids(c, "trancada:busca:dia", "relevancia")) <= set(dentro)
    assert _ids(c, "trancada:busca:dia", "relevancia")[0] in {*ids["comum"][:2], *ids["video"]}
    c.post("/api/trancada/fechar")
    assert not set(_ids(c, "busca:dia", "relevancia")) & set(dentro)                          # fora, continua escondida


def test_pasta_sua(trancada):
    c, con, ids, dentro, _ = trancada
    fora = ids["comum"][7]
    p = c.post("/api/trancada/pastas", json={"nome": "De dia", "ids": [dentro[0], fora]}).json()
    assert _ids(c, p["fonte"], "relevancia") == [dentro[0]]                                   # só entra o que está trancado
    assert c.post("/api/trancada/pastas", json={"nome": "de DIA"}).status_code == 409
    assert c.post("/api/trancada/pastas", json={"nome": "  "}).status_code == 400
    c.patch(f"/api/trancada/pastas/{p['id']}", json={"frase": "dia"})
    assert c.get("/api/trancada/minhas").json()[0]["n"] == len(_ids(c, p["fonte"]))
    achadas = _ids(c, p["fonte"], "relevancia")
    assert achadas[0] == dentro[0] and len(achadas) > 1                                       # a sua primeiro, depois as da IA
    c.post(f"/api/trancada/pastas/{p['id']}/itens", json={"ids": [achadas[1]], "sim": False})
    assert achadas[1] not in _ids(c, p["fonte"], "relevancia")                                # "Não é daqui": não volta
    c.delete(f"/api/trancada/pastas/{p['id']}")
    assert len(_ids(c, "trancada")) == 9 and c.get("/api/trancada/lista", params={"fonte": p["fonte"]}).status_code == 404


def test_apagar_dentro_dela(trancada, lixeira_falsa):  # noqa: F811
    c, con, ids, dentro, _ = trancada
    a, b = dentro[2], dentro[3]
    assert c.post("/api/midias/acao", json={"ids": [a, b], "acao": "lixeira"}).json()["alteradas"] == 2
    assert not {a, b} & set(_ids(c, "trancada")) and set(_ids(c, "trancada:lixeira", "saida")) == {a, b}
    assert not {a, b} & set(_ids(c, "lixeira"))                                               # a comum abre sem senha: não mostra
    assert c.post("/api/lixeira/esvaziar", json={"confirmar": True}).json()["excluidas"] == 0  # nem apaga
    c.post("/api/midias/acao", json={"ids": [b], "acao": "restaurar"})
    assert b in _ids(c, "trancada") and _ids(c, "trancada:lixeira") == [a]
    c.post("/api/trancada/fechar")
    assert c.post("/api/lixeira/excluir", json={"ids": [a], "confirmar": True}).json()["excluidas"] == 0
    assert c.post("/api/lixeira/esvaziar", json={"trancada": True, "confirmar": True}).status_code == 403
    assert c.post("/api/midias/acao", json={"ids": [b], "acao": "lixeira"}).json()["alteradas"] == 0
    c.post("/api/trancada/abrir", json={"senha": "1234"})
    assert c.post("/api/lixeira/esvaziar", json={"trancada": True}).json()["midias"] == 1
    assert con.execute("SELECT COUNT(*) FROM midias WHERE id = ?", (a,)).fetchone()[0] == 1   # sem confirmar: nada muda


def test_tudo_pede_senha(trancada):
    c, con, ids, dentro, ana = trancada
    p = c.post("/api/trancada/pastas", json={"nome": "X"}).json()
    c.post("/api/trancada/fechar")
    for f in ("trancada", "trancada.video", "trancada:lixeira", "trancada:estilo:manga", f"trancada:pessoa:{ana}", "trancada:busca:dia", p["fonte"], "trancada:hd:1:Privadas"):
        for rota in ("/api/linha/meses", "/api/linha/itens", "/api/trancada/lista", "/api/ids"):
            assert c.get(rota, params={"fonte": f, "meses": "2023-03"}).status_code == 403, (rota, f)
    assert c.get("/api/trancada/pastas").status_code == c.get("/api/trancada/minhas").status_code == 403 and c.post("/api/trancada/pastas", json={"nome": "Y"}).status_code == 403
    assert c.patch(f"/api/trancada/pastas/{p['id']}", json={"nome": "Z"}).status_code == 403
    assert c.delete(f"/api/trancada/pastas/{p['id']}").status_code == 403
    c.post("/api/trancada/abrir", json={"senha": "1234"})
    for ruim in ("trancada:nada", "trancada:estilo:x", "trancada.foo", "trancada:pessoa:x", "trancada:hd:x", "trancadas"):
        assert c.get("/api/linha/meses", params={"fonte": ruim}).status_code == 400, ruim


def test_tranca_sozinha_de_verdade(trancada, monkeypatch):
    """As consultas automáticas da tela não contam como uso; mexer nas fotos conta."""
    from galeria import trancada as t
    c, *_ = trancada
    agora = t.time.time()
    monkeypatch.setattr(t.time, "time", lambda: agora + 400)
    for rota in ("/api/trancada/estado", "/api/motor/estado", "/api/saude"):
        c.get(rota)
    monkeypatch.setattr(t.time, "time", lambda: agora + 590)
    assert c.get("/api/trancada/estado?usando=1").json()["aberta"] is True                     # ainda nos 10 minutos: recomeça
    monkeypatch.setattr(t.time, "time", lambda: agora + 1100)
    assert c.get("/api/trancada/estado").json()["aberta"] is True
    monkeypatch.setattr(t.time, "time", lambda: agora + 1300)
    assert c.get("/api/trancada/estado").json()["aberta"] is False
