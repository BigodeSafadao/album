"""v0.20.0 — Quadros dos vídeos, privacidade que guarda sozinha e grupos."""

import subprocess

import numpy as np
import pytest

from galeria import detalhes, ia, privacidade, quadros, trancada
from galeria.config import carregar_config, salvar_config
from galeria.externos import localizar_ffmpeg
from galeria.miniaturas import caminho_quadros
from testes.test_v14 import com_filmes, filmes  # noqa: F401
from testes.test_v18 import D, EIXO, _mostradas, galeria_ia  # noqa: F401

FFMPEG = localizar_ffmpeg()


def test_momentos():
    assert len(quadros.momentos(60)) == 12 and len(quadros.momentos(1801)) == 24
    m = quadros.momentos(120)
    assert m[0] == 5 and m[-1] == 115


def test_mais_diferentes():
    v = np.eye(8, dtype=np.float32)[[0, 0, 0, 0, 3, 5]]
    assert set(v[quadros.mais_diferentes(v, 3)].argmax(axis=1)) == {0, 3, 5}
    assert len(quadros.mais_diferentes(v[:2], 5)) == 5                     # vídeo com poucos quadros: repete


def _video_de(con, pastas, c, nome, filtro, duracao):
    """Um vídeo de verdade numa pasta do álbum."""
    un = con.execute("SELECT id, serial FROM unidades").fetchone()
    raiz = next(iter(c.app.state.estado.motor.unidades.values())).raiz
    from pathlib import Path
    arq = Path(raiz) / "novos" / nome
    arq.parent.mkdir(exist_ok=True)
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", filtro, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(arq)],
                   check=True, capture_output=True)
    i = con.execute("""INSERT INTO midias (hash, tipo, tamanho, largura, altura, duracao_ms, data_local, miniatura_status) VALUES
                       (?, 'video', 1, 640, 360, ?, '2024-01-01T10:00:00', 'ok')""", (nome.encode().hex().ljust(64, "0")[:64], duracao * 1000)).lastrowid
    con.execute("INSERT INTO arquivos (midia_id, unidade_id, caminho_relativo, tamanho, modificado_em, status) VALUES (?, ?, ?, 1, 0, 'ok')",
                (i, un["id"], f"novos/{nome}"))
    return i


@pytest.fixture
def com_video(galeria_ia, pastas, monkeypatch):  # noqa: F811
    c, app, ids = galeria_ia
    con = app.state.estado.con
    for (x,) in con.execute("SELECT id FROM midias WHERE tipo = 'video'").fetchall():
        con.execute("INSERT INTO video_quadros (midia_id, erro) VALUES (?, 'teste')", (x,))
    # Metade azul, metade vermelho: a "IA" acha o vermelho íntimo.
    v = _video_de(con, pastas, c, "meio.mp4", "color=blue:s=640x360:d=3:r=10,drawbox=color=red:t=fill:enable='gte(t,1.5)'", 3)
    ruim = _video_de(con, pastas, c, "ruim.mp4", "color=blue:s=64x64:d=1:r=5", 1)
    caminho = con.execute("SELECT caminho_relativo FROM arquivos WHERE midia_id = ?", (ruim,)).fetchone()[0]
    import os
    with open(os.path.join(next(iter(app.state.estado.motor.unidades.values())).raiz, caminho), "wb") as f:
        f.write(b"nada")
    vistos = []

    class Visual:
        sessao = None

        def __init__(self, *a, **k):
            pass

        def vetor(self, img):
            r, _, b = img.resize((1, 1)).getpixel((0, 0))
            vistos.append("vermelho" if r > b else "azul")
            x = np.full(D, 0.01, dtype=np.float32)
            x[EIXO["intima" if r > b else "comum"]] = 1
            return x / np.linalg.norm(x)
    monkeypatch.setattr(ia, "Visual", Visual)
    monkeypatch.setattr(ia, "nome_provedor", lambda s: "teste")
    return c, app, con, v, ruim, vistos


def test_quadros_do_video(com_video, pastas):
    c, app, con, v, ruim, vistos = com_video
    motor = app.state.estado.motor
    motor._executar("quadros", {})
    assert vistos == ["azul"] * 6 + ["vermelho"] * 6
    q = c.get(f"/api/midias/{v}/quadros").json()
    assert q == {"quantos": 12, "colunas": 4}
    r = c.get(f"/api/midias/{v}/quadros?folha=true")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    folha = quadros.abrir_folha(caminho_quadros(pastas.miniaturas, con.execute("SELECT hash FROM midias WHERE id = ?", (v,)).fetchone()[0]), 12)
    assert len(folha) == 12 and folha[0].size == (384, 216)
    assert con.execute("SELECT COUNT(*) FROM ia_vetores WHERE midia_id = ?", (v,)).fetchone()[0] == 1
    assert len(con.execute("SELECT vetores FROM ia_partes WHERE midia_id = ?", (v,)).fetchone()[0]) == detalhes.PARTES * D
    # Vídeo estragado: fica anotado, não trava a fila nem é tentado para sempre.
    assert con.execute("SELECT erro IS NOT NULL FROM video_quadros WHERE midia_id = ?", (ruim,)).fetchone()[0] == 1
    assert c.get(f"/api/midias/{ruim}/quadros").json()["quantos"] == 0 and c.get(f"/api/midias/{ruim}/quadros?folha=true").status_code == 404
    vistos.clear()
    motor._executar("quadros", {})
    assert vistos == []                                                    # nada é refeito
    # Metade das cenas é íntima: o vídeo é íntimo, mesmo com a abertura comum.
    motor._executar("privacidade", {})
    assert tuple(con.execute("SELECT fora, motivo FROM privacidade WHERE midia_id = ?", (v,)).fetchone()) == (1, "ia")


def test_modelo_grande_olha_quatro(com_video, monkeypatch):
    c, app, con, v, _, vistos = com_video
    motor = app.state.estado.motor
    motor._executar("quadros", {})
    vistos.clear()
    monkeypatch.setattr(ia, "reforco_pronto", lambda *a, **k: True)
    monkeypatch.setattr(ia, "pasta_do_modelo", lambda *a, **k: None)
    motor._executar("quadros_reforco", {})
    assert vistos == ["azul", "azul", "vermelho", "vermelho"]
    assert con.execute("SELECT COUNT(*) FROM ia_vetores2 WHERE midia_id = ?", (v,)).fetchone()[0] == 1
    f = lambda m: m[:, EIXO["intima"]]  # noqa: E731
    assert quadros.notas_dos_videos(con, f, f)[v] > 0.9


def test_video_limpo_pode_aparecer(com_video):
    """Antes, todo vídeo ficava de fora por precaução. Depois de olhado por inteiro, só os íntimos."""
    c, app, con, v, *_ = com_video
    con.execute("INSERT INTO video_quadros (midia_id, quantos, v1) VALUES (?, 12, ?)",
                (v, detalhes.compactar(np.tile(np.eye(D, dtype=np.float32)[EIXO["comum"]], (12, 1)))))
    con.execute("INSERT INTO ia_vetores (midia_id, modelo, vetor) VALUES (?, ?, ?)", (v, ia.CLIP["nome"], np.eye(D)[EIXO["comum"]].astype(np.float16).tobytes()))
    app.state.estado.motor._executar("privacidade", {})
    assert con.execute("SELECT fora FROM privacidade WHERE midia_id = ?", (v,)).fetchone()[0] == 0


# ============================================================================ guardar sozinha

def _trancadas(con):
    return {r[0] for r in con.execute("SELECT id FROM midias WHERE trancada = 1")}


def test_guarda_sozinha_so_com_senha(galeria_ia):  # noqa: F811
    c, app, ids = galeria_ia
    con, motor = app.state.estado.con, app.state.estado.motor
    motor._executar("privacidade", {})
    assert not _trancadas(con) and c.get("/api/privacidade").json()["tem_senha"] is False     # sem senha, você não teria como abrir
    c.post("/api/trancada/criar", json={"senha": "1234"})
    c.post("/api/trancada/fechar")
    motor._executar("privacidade", {})
    assert _trancadas(con) == set(ids["intima"])
    s = c.get("/api/privacidade").json()
    assert s["guardadas"] == 6 and s["conferir"] == 0 and s["aberta"] is False                  # sem a senha, a lista vem vazia
    assert c.get(f"/api/midias/{ids['intima'][0]}/miniatura").status_code == 404
    c.post("/api/trancada/abrir", json={"senha": "1234"})
    assert c.get("/api/privacidade").json()["conferir"] == 6
    # "Não é": volta para Fotos, e a conta seguinte não guarda de novo.
    errada = ids["intima"][0]
    c.post("/api/privacidade/responder", json={"ids": [errada], "sim": False})
    assert errada not in _trancadas(con)
    motor._executar("privacidade", {})
    assert errada not in _trancadas(con)
    # Confirmou uma que a IA não tinha visto: também é guardada.
    c.post("/api/privacidade/responder", json={"ids": [ids["comum"][0]], "sim": True})
    motor._executar("privacidade", {})
    assert ids["comum"][0] in _trancadas(con)
    # Tirou da Pasta trancada com a mão: a IA respeita.
    tirada = ids["intima"][3]
    c.post("/api/trancada/tirar", json={"ids": [tirada]})
    motor._executar("privacidade", {})
    assert tirada not in _trancadas(con)
    assert not _mostradas(c)[1] & set(ids["intima"][1:])


def test_devolver_tudo_e_parar(galeria_ia, pastas):  # noqa: F811
    c, app, ids = galeria_ia
    con, motor = app.state.estado.con, app.state.estado.motor
    c.post("/api/trancada/criar", json={"senha": "1234"})
    c.post("/api/trancada/mover", json={"ids": [ids["comum"][5]]})                 # esta foi você que trancou
    motor._executar("privacidade", {})
    assert len(_trancadas(con)) == 7
    r = c.patch("/api/privacidade", json={"devolver": True}).json()
    assert r["sozinha"] is False and r["ligada"] is True and _trancadas(con) == {ids["comum"][5]}
    motor._executar("privacidade", {})
    assert _trancadas(con) == {ids["comum"][5]}
    c.patch("/api/privacidade", json={"sozinha": True})
    motor._executar("privacidade", {})
    assert len(_trancadas(con)) == 7


def test_devolve_quando_aprende(galeria_ia, pastas):  # noqa: F811
    """A nota caiu muito com as suas respostas: o que a IA tinha guardado volta. O que você confirmou fica."""
    c, app, ids = galeria_ia
    con = app.state.estado.con
    c.post("/api/trancada/criar", json={"senha": "1234"})
    app.state.estado.motor._executar("privacidade", {})
    a, b = ids["intima"][:2]
    con.execute("UPDATE privacidade SET nota = 0.1, fora = 0, motivo = NULL WHERE midia_id = ?", (a,))
    con.execute("UPDATE privacidade SET nota = 0.1, motivo = 'voce' WHERE midia_id = ?", (b,))
    assert privacidade._guardar_sozinha(con, carregar_config(pastas)) == {"guardou": 0, "devolveu": 1}
    assert a not in _trancadas(con) and b in _trancadas(con)


# ============================================================================ grupos

def test_grupos(galeria_ia):  # noqa: F811
    c, app, ids = galeria_ia
    con = app.state.estado.con
    app.state.estado.motor._executar("privacidade", {})
    i = ids["intima"]
    for m, estilo in zip(i, ["manga", "manga", "desenho", "foto", "foto", "foto"]):
        con.execute("UPDATE privacidade SET estilo = ? WHERE midia_id = ?", (estilo, m))
    ana, sem = con.execute("INSERT INTO pessoas (nome) VALUES ('Ana')").lastrowid, con.execute("INSERT INTO pessoas DEFAULT VALUES").lastrowid
    for m, p in ((i[0], ana), (i[3], ana), (i[4], ana), (i[5], sem)):           # i[0]: "rosto" achado num mangá não conta
        con.execute("INSERT INTO rostos (midia_id, x, y, w, h, nota, vetor, modelo, pessoa_id) VALUES (?, .1, .1, .2, .2, .9, x'00', 'm', ?)", (m, p))
    g = c.get("/api/privacidade/grupos?vista=conferir").json()
    assert [(x["nome"], x["n"]) for x in g] == [("Ana", 2), ("Mangá e quadrinhos", 2), ("Desenhos", 1), ("Fotos sem nome", 1)]
    assert sum(x["n"] for x in g) == 6 and g[0]["rosto"]
    assert {f["id"] for f in c.get(f"/api/privacidade/fotos?vista=conferir&grupo=pessoa:{ana}").json()["fotos"]} == {i[3], i[4]}
    assert c.get("/api/privacidade/fotos?grupo=x").status_code == 400
    # O grupo inteiro de uma vez.
    r = c.post("/api/privacidade/responder", json={"vista": "conferir", "grupo": "manga", "sim": False}).json()
    assert set(r["ids"]) == {i[0], i[1]} and c.get("/api/privacidade").json()["nao"] == 2
    c.post("/api/privacidade/responder", json={"ids": r["ids"], "sim": None})
    assert c.get("/api/privacidade").json()["conferir"] == 6


def test_refazer_o_cache_refaz_os_quadros(com_video, pastas):
    c, app, con, v, *_ = com_video
    from galeria import ferramentas
    app.state.estado.motor._executar("quadros", {})
    un = con.execute("SELECT id FROM unidades").fetchone()[0]
    raiz = next(iter(app.state.estado.motor.unidades.values())).raiz
    ferramentas.limpar_cache_todo(con, pastas.miniaturas, {un: raiz}, True, False)
    assert c.get(f"/api/midias/{v}/quadros").json()["quantos"] == 0
    app.state.estado.motor._executar("quadros", {})
    assert c.get(f"/api/midias/{v}/quadros").json()["quantos"] == 12
