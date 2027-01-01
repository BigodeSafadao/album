"""v0.18.0 — Fotos íntimas fora do que o app mostra sozinho; tela Início e histórias."""

import numpy as np
import pytest

from galeria import ia, privacidade
from galeria.config import carregar_config, salvar_config
from testes.test_v14 import _midia, com_filmes, filmes  # noqa: F401

D = 64
rng = np.random.default_rng(3)
EIXO = {"intima": 0, "comum": 1}


def _vetor(tipo, ruido=0.25, cena=None):
    v = rng.normal(0, ruido / 8, D)
    v[EIXO[tipo]] += 1
    if cena is not None:
        v[10 + cena] += 1.2
    return (v / np.linalg.norm(v)).astype(np.float32)


@pytest.fixture
def galeria_ia(com_filmes, pastas, monkeypatch):  # noqa: F811
    """12 comuns em anos anteriores (mesmo dia), 6 íntimas no mesmo dia, 1 vídeo, 1 ainda não lida, 1 página de mangá numa pasta íntima."""
    c, _, app = com_filmes
    con = app.state.estado.con
    un = con.execute("SELECT id FROM unidades").fetchone()[0]
    config = carregar_config(pastas)
    config["ia_ligada"] = True
    salvar_config(pastas, config)
    monkeypatch.setattr(ia, "modelo_pronto", lambda *a, **k: True)
    monkeypatch.setattr(ia, "reforco_pronto", lambda *a, **k: False)

    def texto(config, frase, frases, so_rapido=False):
        v = np.zeros(D, dtype=np.float32)
        v[EIXO["intima" if frase in privacidade.INTIMAS else "comum"]] = 1
        return v
    monkeypatch.setattr(ia.BUSCADOR, "vetor_busca", texto)
    monkeypatch.setattr(ia.INDICE, "sujo", True)
    ids = {"comum": [], "intima": [], "video": [], "nova": [], "pasta": []}

    def por(grupo, n, parece, pasta, data, **extra):
        i = _midia(con, f"{grupo}{n}h", data, origem="camera", origem_data="exif", confianca_data=90, miniatura_status="ok", **extra)
        con.execute("INSERT INTO arquivos (midia_id, unidade_id, caminho_relativo, tamanho, modificado_em, status) VALUES (?, ?, ?, 1, 0, 'ok')",
                    (i, un, f"{pasta}/{grupo}{n}.jpg"))
        if parece:
            con.execute("INSERT INTO ia_vetores (midia_id, modelo, vetor) VALUES (?, ?, ?)", (i, ia.CLIP["nome"], _vetor(parece).astype(np.float16).tobytes()))
        ids[grupo].append(i)
    for n in range(12):
        por("comum", n, "comum", "Camera", f"2023-03-05T10:{n:02d}:00")
    for n in range(6):
        por("intima", n, "intima", "Privadas", f"2023-03-05T11:{n:02d}:00")
    por("pasta", 0, "comum", "Privadas", "2023-03-05T11:30:00")
    por("video", 0, "comum", "Camera", "2023-03-05T12:00:00", tipo="video")
    por("nova", 0, None, "Camera", "2023-03-05T12:10:00")
    return c, app, ids


def _mostradas(c):
    r = c.get("/api/inicio?hoje=2026-03-05").json()
    vistas = {i for h in r["historias"] for i in h["ids"]} | set(r["recentes"]) | {h["capa_id"] for h in r["historias"]}
    if r["lembranca"]:
        vistas.add(r["lembranca"]["id"])
    for a in c.get("/api/momentos/neste-dia?hoje=2026-03-05").json()["anos"]:
        vistas |= set(a["ids"])
    vistas |= {i[0] for i in c.get("/api/explorar/surpresa?n=200").json()["itens"]}
    return r, vistas


def test_intimas_nunca_aparecem_sozinhas(galeria_ia):
    c, app, ids = galeria_ia
    r = c.get("/api/inicio?hoje=2026-03-05").json()
    assert r["privacidade"] == "preparando" and not r["historias"] and r["lembranca"] is None     # sem nota ainda: não arrisca
    app.state.estado.motor._executar("privacidade", {})
    r, vistas = _mostradas(c)
    assert r["privacidade"] == "pronta"
    assert set(ids["comum"]) & vistas
    for g in ("intima", "pasta", "video", "nova"):
        assert not set(ids[g]) & vistas, g
    assert r["historias"][0]["titulo"] == "Há 3 anos" and r["lembranca"]["mesmo_dia"]
    total = c.get("/api/linha/meses?fonte=fotos").json()["total"]
    assert total >= 21                                                 # em Fotos tudo continua
    s = c.get("/api/privacidade").json()
    assert s["conferir"] == 6 and s["pasta"] == 1 and s["nao_lidos"].get("foto", 0) >= 1


def test_respostas_valem_na_hora_e_desfazem(galeria_ia):
    c, app, ids = galeria_ia
    m = app.state.estado.motor
    m._executar("privacidade", {})
    c.post("/api/privacidade/responder", json={"ids": [ids["intima"][0]], "sim": False})
    c.post("/api/privacidade/responder", json={"ids": [ids["comum"][0], ids["nova"][0]], "sim": True})
    _, vistas = _mostradas(c)
    assert ids["intima"][0] in vistas and ids["comum"][0] not in vistas and ids["nova"][0] not in vistas
    m._executar("privacidade", {})                                     # a conta de novo não passa por cima da sua resposta
    _, vistas = _mostradas(c)
    assert ids["intima"][0] in vistas and ids["comum"][0] not in vistas
    assert sorted(c.get("/api/privacidade/ids").json()) == sorted([ids["comum"][0], ids["nova"][0]])
    c.post("/api/privacidade/responder", json={"ids": [ids["intima"][0]], "sim": None})
    assert ids["intima"][0] not in _mostradas(c)[1]
    f = c.get("/api/privacidade/fotos?vista=conferir").json()["fotos"]
    assert f == sorted(f, key=lambda x: -x["nota"]) and c.get("/api/privacidade/fotos?vista=x").status_code == 400


def test_desligar_a_privacidade(galeria_ia, pastas):
    c, app, ids = galeria_ia
    app.state.estado.motor._executar("privacidade", {})
    assert c.patch("/api/privacidade", json={"ligada": False}).json()["situacao"] == "desligada"
    app.state.estado.motor._executar("privacidade", {})
    assert set(ids["intima"]) & _mostradas(c)[1]


def test_as_respostas_ensinam_as_parecidas():
    m = np.stack([_vetor("comum", cena=1) for _ in range(20)] + [_vetor("comum", cena=2) for _ in range(20)])
    nota = np.full(40, 0.2)
    nova = privacidade.com_respostas(nota, m, np.array([0, 1, 2]), np.array([20, 21, 22]))
    assert nova[3:20].min() > 0.5 and nova[23:].max() < 0.1
    assert (privacidade.com_respostas(nota, m, np.array([], int), np.array([], int)) == nota).all()


def test_regua():
    d = {x[0]: x[1:] for x in privacidade.decidir([1, 2, 3, 4, 5], [0.95, 0.7, 0.55, 0.33, 0.33], {4: 1}, {}, {5})}
    assert d[1][1:] == d[2][1:] == (1, "ia") and d[3][1:] == (1, "cuidado") and d[4][1:] == (1, "voce") and d[5][1:] == (1, "video")
    # Pasta com notas mornas não condena ninguém; com quase certas, sim.
    for nota, esperado in ((0.6, (0, None)), (0.9, (1, "pasta"))):
        d = {x[0]: x[1:] for x in privacidade.decidir(range(6), [nota] * 5 + [0.1], {}, {i: "p" for i in range(6)}, set())}
        assert d[5][1:] == esperado


def test_nome_no_inicio(com_filmes):  # noqa: F811
    c = com_filmes[0]
    assert c.get("/api/inicio").json()["nome"] == ""
    assert c.patch("/api/inicio", json={"nome": "  Wesley "}).json()["nome"] == "Wesley"
    r = c.get("/api/inicio").json()
    assert r["nome"] == "Wesley" and r["privacidade"] == "sem_ia"
    assert c.get("/api/inicio?hoje=ontem").status_code == 400
