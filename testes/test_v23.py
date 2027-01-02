"""v0.23.0 — Arrumação de 5 minutos e corrigir a IA dentro da Pasta trancada."""

from testes.test_v14 import com_filmes, filmes  # noqa: F401
from testes.test_v18 import galeria_ia  # noqa: F401
from testes.test_v21 import _ids


def _rosto(con, midia, pessoa):
    return con.execute("""INSERT INTO rostos (midia_id, x, y, w, h, nota, vetor, modelo, pessoa_id) VALUES (?, .1, .1, .2, .2, .9, x'0000803f', 'm', ?)""",
                       (midia, pessoa)).lastrowid


def test_arrumar(galeria_ia):  # noqa: F811
    c, app, ids = galeria_ia
    con = app.state.estado.con
    app.state.estado.motor._executar("privacidade", {})
    alguem = con.execute("INSERT INTO pessoas (nome) VALUES (NULL)").lastrowid
    pouco = con.execute("INSERT INTO pessoas (nome) VALUES (NULL)").lastrowid
    for i in ids["comum"][:6]:
        _rosto(con, i, alguem)
    _rosto(con, ids["comum"][7], pouco)
    a, b = ids["comum"][8], ids["comum"][9]
    con.execute("INSERT INTO quase_iguais (a, b) VALUES (?, ?)", (a, b))
    r = c.get("/api/arrumar?n=20").json()
    assert r["por_tipo"]["quem"] == 1 and r["por_tipo"]["intima"] == 1, r["por_tipo"]                # a de 1 foto só não é perguntada
    assert r["total"] == len(r["lista"]) and len({x["chave"] for x in r["lista"]}) == r["total"]
    quem = next(x for x in r["lista"] if x["tipo"] == "quem")
    assert quem["id"] == alguem and quem["fotos"] == 6 and quem["rostos"] and r["lista"][0] == quem
    # Pular: some por um tempo; desfazer volta.
    c.post("/api/arrumar/pular", json={"chave": quem["chave"]})
    assert c.get("/api/arrumar?n=20").json()["por_tipo"]["quem"] == 0
    c.post("/api/arrumar/pular", json={"chave": quem["chave"], "desfazer": True})
    assert c.get("/api/arrumar?n=20").json()["por_tipo"]["quem"] == 1
    con.execute("INSERT INTO arrumar_puladas VALUES (?, datetime('now', 'localtime', '-30 days'))", (quem["chave"],))
    assert c.get("/api/arrumar?n=20").json()["por_tipo"]["quem"] == 1
    # Responder tira da lista; o nome em branco desfaz.
    c.patch(f"/api/pessoas/{alguem}", json={"nome": "Ana"})
    assert c.get("/api/arrumar?n=20").json()["por_tipo"]["quem"] == 0
    c.patch(f"/api/pessoas/{alguem}", json={"nome": ""})
    assert c.get("/api/arrumar?n=1").json()["lista"][0]["tipo"] == "quem"
    # O que está na Pasta trancada nunca é perguntado aqui.
    c.post("/api/trancada/criar", json={"senha": "1234"})
    c.post("/api/trancada/mover", json={"ids": [*ids["pasta"], *ids["comum"]]})
    c.post("/api/trancada/fechar")
    assert c.get("/api/arrumar?n=20").json()["total"] == 0


def test_corrigir_na_trancada(galeria_ia):  # noqa: F811
    c, app, ids = galeria_ia
    con, motor = app.state.estado.con, app.state.estado.motor
    c.post("/api/trancada/criar", json={"senha": "1234"})
    motor._executar("privacidade", {})
    na_mao = ids["comum"][11]
    c.post("/api/trancada/mover", json={"ids": [na_mao]})
    fila = _ids(c, "trancada:conferir", "relevancia")
    notas = {r[0]: r[1] for r in con.execute("SELECT midia_id, nota FROM privacidade")}
    assert set(ids["intima"]) <= set(fila) and na_mao not in fila                         # o que você trancou não precisa conferir
    assert [notas[i] for i in fila] == sorted(notas[i] for i in fila)                     # a IA menos certa primeiro
    assert c.get("/api/trancada/pastas").json()["conferir"] == len(fila)
    x, y = fila[0], fila[1]
    r = c.post("/api/trancada/corrigir", json={"ids": [x], "sim": False}).json()
    assert r == {"feitas": 1, "da_ia": [x]} and x not in _ids(c, "trancada")
    motor._executar("privacidade", {})
    assert x not in _ids(c, "trancada")                                                   # a IA não guarda de novo
    c.post("/api/trancada/corrigir", json={"ids": [x], "sim": None, "da_ia": [x]})
    assert x in _ids(c, "trancada:conferir")                                              # desfez: volta como estava
    c.post("/api/trancada/corrigir", json={"ids": [y], "sim": True})
    assert y in _ids(c, "trancada") and y not in _ids(c, "trancada:conferir")
    c.post("/api/trancada/corrigir", json={"ids": [na_mao], "sim": False})                # também vale para o que você trancou
    assert na_mao not in _ids(c, "trancada")
    c.post("/api/trancada/fechar")
    assert c.post("/api/trancada/corrigir", json={"ids": [y], "sim": False}).status_code == 403
    assert c.get("/api/linha/meses?fonte=trancada:conferir").status_code == 403
