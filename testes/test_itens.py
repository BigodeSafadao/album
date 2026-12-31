"""v0.10.0: ensinar item ("é" / "não é") e a mesma revisão em Pessoas."""

import numpy as np
from fastapi.testclient import TestClient

from galeria import ia, itens, rostos
from galeria.servidor import criar_app
from testes.test_ia import com_ia  # noqa: F401  (fixture)


def _biblioteca(seed=0):
    """3000 fotos; 200 "outras motos" e 60 da "minha moto", que são parecidas entre si."""
    r = np.random.default_rng(seed)
    d = 256
    g = lambda *s: r.normal(size=s) / np.sqrt(d)      # noqa: E731
    comum, cats, c = g(d) * 2, g(30, d), r.integers(1, 30, 3000)
    x = comum + cats[c] + g(3000, d)
    x[:200] = comum + cats[0] + g(200, d)
    x[200:260] = comum + cats[0] + g(d) * .8 + g(60, d) * .9
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    y = np.zeros(3000, bool)
    y[200:260] = True
    return np.arange(3000), x.astype(np.float32), y


def test_aprende_com_as_respostas():
    ids, x, y = _biblioteca()
    resp = {i: 1 for i in range(200, 206)}
    for _ in range(20):
        q = itens.avaliar(ids, x, resp)["duvidas"][0]
        assert q not in resp                                  # não pergunta de novo
        resp[q] = int(y[q])
    r = itens.avaliar(ids, x, resp)
    certas = sum(bool(y[i]) for i in r["auto"])
    assert certas / len(r["auto"]) >= 0.95
    assert certas + sum(resp.values()) >= 40                  # achou a maior parte das 60
    assert not set(r["auto"]) & set(resp)


def test_poucos_exemplos_so_perguntam():
    ids, x, _ = _biblioteca()
    r = itens.avaliar(ids, x, {200: 1})
    assert r["auto"] == [] and r["duvidas"] and r["lidos"] == 1
    assert itens.avaliar(ids, x, {})["duvidas"] == []
    assert itens.avaliar(ids, x, {5: 0})["auto"] == []
    assert itens.avaliar(ids[:0], x[:0], {1: 1})["lidos"] == 0
    assert itens.avaliar(ids[:2], x[:2], {0: 1, 1: 1})["auto"] == []


def test_api_dos_itens(com_ia):  # noqa: F811
    ids, con = com_ia["ids"], com_ia["con"]
    with TestClient(criar_app(com_ia["pastas"], detector=lambda: [com_ia["u"]], iniciar_motor=False)) as c:
        assert c.post("/api/itens", json={"nome": "  ", "ids": []}).status_code == 400
        i = c.post("/api/itens", json={"nome": "Minha  Moto", "ids": [ids["verde1"], 99999]}).json()
        assert i["nome"] == "Minha Moto" and i["confirmadas"] == 1 and i["exemplos_lidos"] == 0   # a IA ainda não leu
        ia.ler_fotos(con, __import__("galeria.config", fromlist=["x"]).carregar_config(com_ia["pastas"]), com_ia["pastas"].miniaturas)
        assert c.get(f"/api/itens/{i['id']}").json()["exemplos_lidos"] == 1
        # mesmo nome (sem ligar para maiúscula): é o mesmo item
        assert c.post("/api/itens", json={"nome": "minha moto", "ids": [ids["verde2"]]}).json()["id"] == i["id"]
        base = f"/api/itens/{i['id']}"
        assert c.post(base + "/responder", json={"ids": [ids["roxa"]], "sim": False}).json()["mudou"] == 1
        linha = lambda: {it[0] for it in c.get(  # noqa: E731
            f"/api/linha/itens?fonte=item:{i['id']}&ordem=relevancia&meses=").json().get("", [])}
        assert linha() == {ids["verde1"], ids["verde2"]}
        assert ids["roxa"] not in [f["id"] for f in c.get(base + "/duvidas").json()["fila"]]
        c.post(base + "/responder", json={"ids": [ids["roxa"]], "sim": None})
        # a busca pelo nome abre o item
        b = c.get("/api/busca?q=MINHA MOTO").json()
        assert b["item"]["id"] == i["id"] and b["total"] == 2
        # trancada não aparece no item, nem na capa, nem na fila
        con.execute("UPDATE midias SET trancada = 1 WHERE id = ?", (ids["verde1"],))
        r = c.get(base).json()
        assert r["fotos"] == 1 and r["capa"] == ids["verde2"] and linha() == {ids["verde2"]}
        outro = c.post("/api/itens", json={"nome": "Gol", "ids": []}).json()
        assert c.patch(f"/api/itens/{outro['id']}", json={"nome": "minha moto"}).status_code == 409
        assert c.patch(f"/api/itens/{outro['id']}", json={"nome": "Meu Gol"}).json()["nome"] == "Meu Gol"
        assert c.delete(base).json() == {"ok": True}
        assert c.get(base).status_code == 404 and c.get("/api/linha/meses?fonte=item:abc").status_code == 404
        assert c.get(f"/api/itens/{2**70}").status_code == 404
        assert c.post(f"/api/itens/{outro['id']}/responder", json={"ids": [2 ** 70], "sim": True}).status_code == 400
        assert con.execute("SELECT COUNT(*) FROM midias").fetchone()[0] == 6        # nenhuma foto apagada


def test_revisar_pessoa(com_ia):  # noqa: F811
    ids, con = com_ia["ids"], com_ia["con"]
    v = np.zeros((4, 512), np.float32)
    v[0, 0] = 1
    v[1, :2] = .42, np.sqrt(1 - .42 ** 2)      # parecido, sem certeza
    v[2, 0], v[2, 2] = .40, np.sqrt(1 - .16)
    v[3, 3] = 1                                  # ninguém
    ana = con.execute("INSERT INTO pessoas (nome) VALUES ('Ana')").lastrowid
    r = [con.execute("INSERT INTO rostos (midia_id, x, y, w, h, nota, vetor, modelo, pessoa_id) VALUES (?, 0, 0, .1, .1, .9, ?, 'm', ?)",
                     (m, v[k].astype(np.float16).tobytes(), ana if k == 0 else None)).lastrowid
         for k, m in enumerate([ids["verde1"], ids["verde2"], ids["roxa"], ids["azul1"]])]
    with TestClient(criar_app(com_ia["pastas"], detector=lambda: [com_ia["u"]], iniciar_motor=False)) as c:
        fila = lambda: [f["id"] for f in c.get(f"/api/pessoas/{ana}/duvidas").json()["fila"]]  # noqa: E731
        assert fila() == [r[1], r[2]]
        assert c.post(f"/api/pessoas/{ana}/responder", json={"ids": [r[1]], "sim": True}).json()["mudou"] == 1
        c.post(f"/api/pessoas/{ana}/responder", json={"ids": [r[2]], "sim": False})
        assert fila() == [] and c.get(f"/api/pessoas/{ana}").json()["fotos"] == 2
        rostos.agrupar(con, limiar=0.3)            # nem o agrupamento automático põe de volta o que "não é"
        assert con.execute("SELECT pessoa_id FROM rostos WHERE id = ?", (r[2],)).fetchone()[0] is None
        c.post(f"/api/pessoas/{ana}/responder", json={"ids": [r[2]], "sim": None})     # voltar uma
        assert r[2] in fila()


def test_fila_fotos_antes_e_videos_do_leve_ao_pesado(com_ia, monkeypatch):  # noqa: F811
    from galeria import varredura
    con = com_ia["con"]
    uid, bid = con.execute("SELECT unidade_id, biblioteca_id FROM arquivos LIMIT 1").fetchone()
    for nome, tam in [("grande.mp4", 900), ("b.jpg", 500), ("leve.mkv", 10), ("a.jpg", 20), ("medio.mov", 300)]:
        con.execute("INSERT INTO arquivos (unidade_id, biblioteca_id, caminho_relativo, tamanho, modificado_em, status) "
                    "VALUES (?, ?, ?, ?, 0, 'pendente')", (uid, bid, nome, tam))
    vistos = []

    def falso(caminho):
        vistos.append(caminho.replace("\\", "/").rsplit("/", 1)[-1])
        raise FileNotFoundError(caminho)
    monkeypatch.setattr(varredura, "_ler_com_paciencia", falso)
    raizes = {uid: com_ia["u"].raiz}
    varredura.processar_pendentes(con, None, raizes, quais="fotos")
    assert vistos == ["a.jpg", "b.jpg"]
    varredura.processar_pendentes(con, None, raizes, quais="videos")
    assert vistos[2:] == ["leve.mkv", "medio.mov", "grande.mp4"]
