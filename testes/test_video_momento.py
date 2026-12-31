"""Opcionais da Etapa 5: vídeo do momento (MP4 com música), música escolhida por momento e aviso ao abrir."""

import subprocess
import time
from datetime import date, datetime

import pytest

from galeria.banco import abrir_banco
from galeria.config import carregar_config, salvar_config
from galeria.externos import localizar_ffmpeg
from testes.test_etapa5 import _foto
from testes.test_linha import cliente  # noqa: F401  (fixture)
from testes.test_organizacao import _ids_por_nome

FFMPEG = localizar_ffmpeg()
pytestmark = pytest.mark.skipif(not FFMPEG, reason="precisa do FFmpeg")


@pytest.fixture
def com_musicas(cliente, pastas, tmp_path):
    """Duas músicas curtas na pasta do app e os vídeos indo para uma pasta de teste."""
    for nome, freq in (("Faixa 01.mp3", 330), ("Faixa 02.mp3", 550)):
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration=20",
                        "-c:a", "libmp3lame", str(pastas.musicas / nome)], check=True)
    salvar_config(pastas, {**carregar_config(pastas), "pasta_videos": str(tmp_path / "Videos")})
    return cliente


def _esperar(c, segundos=120):
    fim = time.time() + segundos
    while time.time() < fim:
        e = c.get("/api/filme/estado").json()
        if not e["rodando"]:
            return e
        time.sleep(0.2)
    raise AssertionError("o vídeo não terminou")


def _streams(arquivo):
    saida = subprocess.run([FFMPEG, "-hide_banner", "-i", arquivo], capture_output=True, text=True).stderr
    dur = [l for l in saida.splitlines() if "Duration:" in l][0].split("Duration:")[1].split(",")[0].strip()
    h, m, s = dur.split(":")
    return {"video": "Video: h264" in saida, "audio": "Audio: aac" in saida,
            "duracao": int(h) * 3600 + int(m) * 60 + float(s), "720p": "1280x720" in saida}


def test_video_de_um_album_com_a_musica_escolhida(com_musicas, tmp_path):
    c = com_musicas
    ids = list(_ids_por_nome(c, "fotos").values())
    album = c.post("/api/albuns", json={"nome": "Férias: praia/2024?", "ids": ids}).json()["id"]
    chave = f"album:{album}"
    assert c.put("/api/musicas/escolha", json={"chave": chave, "musica": "Faixa 02.mp3"}).json()["escolhida"] == "Faixa 02.mp3"
    plano = c.post("/api/filme/plano", json={"fonte": chave, "segundos": 2}).json()
    assert plano["itens"] == len(set(ids)) and plano["musica"] == "Faixa 02.mp3" and plano["duracao"] > 5
    assert plano["tamanho"] > 0 and plano["videos"] >= 1

    r = c.post("/api/filme", json={"fonte": chave, "titulo": "Férias: praia/2024?", "subtitulo": "teste",
                                   "segundos": 2})
    assert r.status_code == 200
    e = _esperar(c)
    assert e["fase"] == "pronto", e
    assert e["arquivo"].endswith("Férias praia 2024.mp4") and (tmp_path / "Videos").exists()
    info = _streams(e["arquivo"])
    assert info["video"] and info["audio"] and info["720p"]
    assert abs(info["duracao"] - plano["duracao"]) < 1.0
    assert not list((tmp_path / "Videos").glob("*.parcial"))
    baixado = c.get("/api/filme/arquivo")
    assert baixado.status_code == 200 and baixado.headers["content-type"] == "video/mp4"
    assert len(baixado.content) == e["bytes"]

    # De novo, com o mesmo título: não sobrescreve.
    c.post("/api/filme", json={"fonte": chave, "titulo": "Férias: praia/2024?", "segundos": 2, "musica": ""})
    e2 = _esperar(c)
    assert e2["fase"] == "pronto" and e2["arquivo"].endswith("Férias praia 2024 (2).mp4")


def test_video_so_de_fotos_sem_musica_e_cancelar(com_musicas, pastas):
    c = com_musicas
    fotos = [i for i in c.get("/api/ids?fonte=fotos").json() if not i[1]]
    ids = [i[0] for i in fotos][:3]
    c.post("/api/filme", json={"ids": ids, "titulo": "Só fotos", "segundos": 2, "musica": ""})
    e = _esperar(c)
    info = _streams(e["arquivo"])
    assert e["fase"] == "pronto" and info["video"] and not info["audio"]

    # Cancelar no meio: nada pela metade fica para trás.
    todos = [i[0] for i in c.get("/api/ids?fonte=fotos").json()]
    c.post("/api/filme", json={"ids": todos, "titulo": "Longo", "segundos": 10, "qualidade": "alta"})
    time.sleep(0.3)
    c.post("/api/filme/cancelar")
    e = _esperar(c)
    assert e["fase"] == "cancelado"
    pasta = carregar_config(pastas)["pasta_videos"]
    assert not list(__import__("pathlib").Path(pasta).glob("Longo*"))


def test_video_respeita_lixeira_e_pasta_trancada(com_musicas):
    c = com_musicas
    ids = list(_ids_por_nome(c, "fotos").values())
    c.post("/api/midias/acao", json={"ids": ids[:2], "acao": "lixeira"})
    plano = c.post("/api/filme/plano", json={"ids": ids, "segundos": 3}).json()
    assert plano["itens"] == len(set(ids)) - len(set(ids[:2]))
    assert c.post("/api/filme/plano", json={"ids": [], "segundos": 3}).status_code == 400
    assert c.post("/api/filme/plano", json={"ids": ids, "segundos": 30}).status_code == 400
    assert c.post("/api/filme/plano", json={"ids": ids, "qualidade": "8k"}).status_code == 400
    assert c.post("/api/filme/plano", json={"fonte": "trancada"}).status_code == 403
    assert c.get("/api/filme/arquivo").status_code == 404


def test_escolha_de_musica(com_musicas):
    c = com_musicas
    assert c.get("/api/musicas?chave=momento:1").json()["escolhida"] is None          # aleatória
    assert c.put("/api/musicas/escolha", json={"chave": "momento:1", "musica": "nao existe.mp3"}).status_code == 404
    assert c.put("/api/musicas/escolha", json={"chave": "../x", "musica": None}).status_code == 400
    c.put("/api/musicas/escolha", json={"chave": "momento:1", "musica": ""})
    assert c.get("/api/musicas?chave=momento:1").json()["escolhida"] == ""             # sem música
    c.put("/api/musicas/escolha", json={"chave": "momento:1", "musica": "Faixa 01.mp3"})
    assert c.get("/api/musicas?chave=momento:1").json()["escolhida"] == "Faixa 01.mp3"
    c.put("/api/musicas/escolha", json={"chave": "momento:1", "musica": None})
    assert c.get("/api/musicas?chave=momento:1").json()["escolhida"] is None


def test_aviso_ao_abrir(cliente, pastas):
    con = abrir_banco(pastas)
    uid = con.execute("SELECT id FROM unidades").fetchone()[0]
    for ano in (2021, 2023):
        for h in range(4):
            _foto(con, uid, datetime(ano, 3, 10, 14, h * 10))
    con.execute("INSERT INTO datas_especiais (nome, tipo, dia, mes, ano) VALUES ('Ana', 'aniversario', 13, 3, 1998)")
    con.execute("INSERT INTO datas_especiais (nome, tipo, dia, mes, ano) VALUES ('Longe', 'aniversario', 1, 6, NULL)")
    con.close()
    r = cliente.get("/api/avisos?hoje=2025-03-10").json()
    anos = r["neste_dia"]["anos"]
    assert [a["ano"] for a in anos] == [2023, 2021] and anos[0]["quantidade"] == 4 and anos[0]["capa"]
    assert [(d["nome"], d["faltam"]) for d in r["datas"]] == [("Ana", 3)]
    assert "27 anos" in r["datas"][0]["titulo"]
    vazio = cliente.get("/api/avisos?hoje=2025-08-20").json()
    assert vazio["neste_dia"]["anos"] == [] and vazio["datas"] == []
    assert date.fromisoformat(cliente.get("/api/avisos").json()["data"]) == date.today()
