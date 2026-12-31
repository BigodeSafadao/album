"""Etapa 4.2: séries de vídeo, datas, marcadores, pastas, opções das bibliotecas, vídeos longos e previsão."""

import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from galeria import geracao, series
from galeria.banco import abrir_banco
from galeria.externos import localizar_ffmpeg
from galeria.motor import Ritmo
from galeria.servidor import criar_app
from galeria.unidades import cadastrar_unidade
from galeria.varredura import processar_pendentes, varrer_biblioteca
from testes.test_linha import cliente  # noqa: F401  (fixture)
from testes.test_organizacao import _ids_por_nome, _total


# ======================================================================== nomes de episódios

@pytest.mark.parametrize("nome, titulo, temporada, numero", [
    ("Black Lagoon - About - 01 (BD 1080p).mkv", "Black Lagoon - About", None, 1),
    ("[AnimeFire.plus] Full Metal Panic! - Episódio 2 - Eu Quero Proteger Você (SD).mp4", "Full Metal Panic!", None, 2),
    ("Breaking.Bad.S02E05.720p.WEB-DL.mkv", "Breaking Bad", 2, 5),
    ("The Office 3x07.avi", "The Office", 3, 7),
    ("Naruto Shippuden 045.mkv", "Naruto Shippuden", None, 45),
    ("Dragon Ball Z - 2ª Temporada - 05.mkv", "Dragon Ball Z", 2, 5),
    ("Shingeki no Kyojin - 01v2 [1080p].mkv", "Shingeki no Kyojin", None, 1),
    ("Aula 12 - Contratos.mp4", "Aula", None, 12),
])
def test_le_o_episodio_no_nome(nome, titulo, temporada, numero):
    ep = series.analisar_nome(nome)
    assert ep and (ep.titulo, ep.temporada, ep.numero) == (titulo, temporada, numero)


@pytest.mark.parametrize("nome", [
    "IMG_1234.MOV", "VID_20230514_153012.mp4", "VID-20200101-WA0001.mp4", "PXL_20230101_0001.mp4",
    "DSC_0042.MOV", "MVI_0042.MOV", "WhatsApp Video 2023-01-01 at 10.00.00.mp4", "Copa 2014.mp4",
    "Coldplay - Fix You.mp4", "Honorários Advocatícios.mp4", "GOPR0042.MP4",
])
def test_nomes_de_camera_e_clipes_nao_sao_series(nome):
    assert series.analisar_nome(nome) is None


def _video(destino: Path, ffmpeg: str, segundos: float, cor: str, legenda: bool = False) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
           "-i", f"color=c={cor}:size=320x180:rate=24", "-f", "lavfi", "-i", "sine=f=440",
           "-f", "lavfi", "-i", "sine=f=880", "-t", str(segundos), "-map", "0", "-map", "1", "-map", "2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-metadata:s:a:0", "language=jpn", "-metadata:s:a:1", "language=eng"]
    if legenda:
        srt = destino.with_suffix(".srt")
        srt.write_text("1\n00:00:00,500 --> 00:00:01,500\nOlá, mundo!\n", encoding="utf-8")
        cmd[cmd.index("-t"):cmd.index("-t")] = ["-i", str(srt)]
        cmd[cmd.index("-c:v"):cmd.index("-c:v")] = ["-map", "3", "-c:s", "ass", "-metadata:s:s:0", "language=por"]
    cmd.append(str(destino.with_suffix(".mkv")))
    subprocess.run(cmd, check=True, capture_output=True, timeout=120)
    if legenda:
        destino.with_suffix(".srt").unlink()


@pytest.fixture
def com_videos(pastas, unidade_teste, exiftool):
    """Biblioteca de teste + uma série de 3 episódios (fora de ordem no disco) e um clipe solto."""
    ffmpeg = localizar_ffmpeg()
    if not ffmpeg:
        pytest.skip("FFmpeg não disponível")
    raiz = Path(unidade_teste.unidade.raiz)
    pasta = raiz / "Animes" / "Minha Serie"
    for n, cor in ((3, "red"), (1, "green"), (2, "blue")):
        _video(pasta / f"Minha Serie - Sub - {n:02d} (BD 1080p)", ffmpeg, 2, cor, legenda=(n == 1))
    _video(raiz / "Animes" / "Banda - Musica Boa", ffmpeg, 1, "white")
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, unidade_teste.unidade, "HD de teste")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'Teste')",
                      (uid,)).lastrowid
    varrer_biblioteca(con, bid, str(raiz))
    processar_pendentes(con, exiftool, {uid: str(raiz)})
    geracao.agrupar(con)
    con.close()
    with TestClient(criar_app(pastas, detector=unidade_teste, iniciar_motor=False)) as c:
        c.bib_id, c.raiz, c.pastas, c.uid = bid, raiz, pastas, uid
        yield c


def test_serie_vira_album_em_ordem_crescente(com_videos):
    c = com_videos
    r = c.post("/api/albuns/series/atualizar").json()
    assert r["criados"] == 1
    album = next(a for a in c.get("/api/albuns").json() if a["serie"])
    assert album["nome"] == "Minha Serie" and album["quantidade"] == 3
    itens = c.get(f"/api/albuns/{album['id']}/itens").json()
    assert [i[8] for i in itens] == ["Episódio 1", "Episódio 2", "Episódio 3"]
    assert album["capa_id"] == itens[0][0]                           # capa = 1º episódio
    # Rodar de novo não duplica; apagar o álbum automático não o recria.
    assert c.post("/api/albuns/series/atualizar").json()["criados"] == 0
    assert c.delete(f"/api/albuns/{album['id']}").status_code == 200
    c.post("/api/albuns/series/atualizar")
    assert not [a for a in c.get("/api/albuns").json() if a["serie"]]


def test_video_longo_toca_preparado_na_hora_com_audio_e_legenda(com_videos):
    c = com_videos
    ids = _ids_por_nome(c)
    ep1 = ids["Minha Serie - Sub - 01 (BD 1080p).mkv"]
    f = c.get(f"/api/midias/{ep1}/faixas").json()
    assert f["copiar"] == "h264" and 1.5 < f["duracao"] < 3
    assert [a["nome"] for a in f["audios"]] == ["Japonês", "Inglês"]
    assert f["legenda_padrao"] == 0 and f["legendas"][0]["nome"] == "Português"
    for modo in ("copiar", "converter"):
        r = c.get(f"/api/midias/{ep1}/assistir?t=0.5&audio=1&modo={modo}")
        assert r.status_code == 200 and r.content[4:8] == b"ftyp" and b"moof" in r.content
    vtt = c.get(f"/api/midias/{ep1}/legenda/0")
    assert vtt.status_code == 200 and vtt.text.startswith("WEBVTT") and "Olá, mundo!" in vtt.text
    assert c.get(f"/api/midias/{ep1}/legenda/5").status_code == 404
    assert c.post("/api/assistir/parar").json()["ok"]


# ======================================================================== datas

def test_corrigir_datas_mantendo_a_ordem_e_desfazer(cliente):  # noqa: F811
    c = cliente
    revisar_antes = _total(c, "revisar")
    ids = list(_ids_por_nome(c).values())[:3]
    antes = {i: c.get(f"/api/midias/{i}/detalhes").json()["data_local"] for i in ids}
    r = c.post("/api/midias/data", json={"ids": ids, "modo": "definir", "data": "2020-01-10T08:00"}).json()
    assert r["alteradas"] == 3
    depois = {i: c.get(f"/api/midias/{i}/detalhes").json() for i in ids}
    assert min(d["data_local"] for d in depois.values()) == "2020-01-10T08:00:00"
    ordem = lambda dados: sorted(ids, key=lambda i: (dados[i], i))  # noqa: E731
    assert ordem(antes) == ordem({i: d["data_local"] for i, d in depois.items()})   # mesma ordem entre elas
    assert all(d["origem_data"] == "manual" and d["confianca_data"] == 100 for d in depois.values())
    # Somar 2 horas e depois desfazer tudo.
    c.post("/api/midias/data", json={"ids": ids[:1], "modo": "deslocar", "segundos": 7200})
    from datetime import datetime, timedelta
    esperado = datetime.fromisoformat(depois[ids[0]]["data_local"]) + timedelta(hours=2)
    assert c.get(f"/api/midias/{ids[0]}/detalhes").json()["data_local"] == esperado.isoformat()
    c.post("/api/midias/data/desfazer", json={"anteriores": r["anteriores"]})
    assert {i: c.get(f"/api/midias/{i}/detalhes").json()["data_local"] for i in ids} == antes
    assert _total(c, "revisar") == revisar_antes
    assert c.post("/api/midias/data", json={"ids": ids, "modo": "definir", "data": "2999-01-01"}).status_code == 400


def test_datas_para_revisar_some_quando_confirma(cliente):  # noqa: F811
    c = cliente
    total = _total(c, "revisar")
    if not total:
        pytest.skip("A biblioteca de teste não tem datas de baixa confiança")
    meses = c.get("/api/linha/meses?fonte=revisar").json()["meses"]
    itens = c.get("/api/linha/itens?fonte=revisar&meses=" + ",".join(m for m, _ in meses)).json()
    ids = [i[0] for lista in itens.values() for i in lista]
    c.post("/api/midias/data", json={"ids": ids, "modo": "confirmar"})
    assert _total(c, "revisar") == 0


# ======================================================================== marcadores

def test_marcadores(cliente):  # noqa: F811
    c = cliente
    ids = list(_ids_por_nome(c).values())[:2]
    r = c.post("/api/marcadores", json={"ids": ids, "nome": "  Praia  "}).json()
    assert r["marcadas"] == 2
    assert c.post("/api/marcadores", json={"ids": ids, "nome": "praia"}).json()["id"] == r["id"]   # mesmo marcador
    assert _total(c, f"marcador:{r['id']}") == 2
    assert [m["nome"] for m in c.get(f"/api/midias/{ids[0]}/detalhes").json()["marcadores"]] == ["Praia"]
    c.post("/api/marcadores", json={"ids": ids[:1], "nome": "Família"})
    outro = next(m for m in c.get("/api/marcadores").json() if m["nome"] == "Família")
    assert c.patch(f"/api/marcadores/{outro['id']}", json={"nome": "PRAIA"}).status_code == 409
    c.post(f"/api/marcadores/{r['id']}/remover", json={"ids": ids[:1]})
    assert _total(c, f"marcador:{r['id']}") == 1
    c.delete(f"/api/marcadores/{r['id']}")
    assert [m["nome"] for m in c.get("/api/marcadores").json()] == ["Família"]
    assert _total(c, "fotos") > 0   # as fotos continuam


# ======================================================================== pastas e opções das bibliotecas

def test_pastas_e_excluir_subpasta(com_videos, exiftool):
    c = com_videos
    raiz = c.get("/api/pastas").json()
    assert raiz["pastas"][0]["nome"] == "Teste" and raiz["pastas"][0]["quantidade"] == _total(c, "fotos")
    topo = c.get(f"/api/pastas?biblioteca={c.bib_id}").json()
    animes = next(p for p in topo["pastas"] if p["nome"] == "Animes")
    assert animes["quantidade"] == 4
    dentro = c.get(f"/api/pastas?biblioteca={c.bib_id}&caminho=Animes").json()
    assert dentro["aqui"] == 1 and [p["nome"] for p in dentro["pastas"]] == ["Minha Serie"]
    assert [t["nome"] for t in dentro["trilha"]] == ["Teste", "Animes"]
    assert _total(c, f"pasta:{c.bib_id}:Animes/Minha Serie") == 3

    antes = _total(c, "fotos")
    b = c.patch(f"/api/bibliotecas/{c.bib_id}", json={"pastas_excluidas": ["Animes/Minha Serie"]}).json()
    assert b["pastas_excluidas"] == ["Animes/Minha Serie"]
    assert _total(c, "fotos") == antes - 3                           # somem do app
    assert (c.raiz / "Animes" / "Minha Serie").is_dir()             # e continuam no HD
    con = abrir_banco(c.pastas)
    varrer_biblioteca(con, c.bib_id, str(c.raiz))
    assert not con.execute("SELECT 1 FROM arquivos WHERE caminho_relativo LIKE 'Animes/Minha Serie/%'").fetchone()
    c.patch(f"/api/bibliotecas/{c.bib_id}", json={"pastas_excluidas": []})
    varrer_biblioteca(con, c.bib_id, str(c.raiz))
    processar_pendentes(con, exiftool, {c.uid: str(c.raiz)})
    con.close()
    assert _total(c, "fotos") == antes                               # voltaram (a mídia estava guardada)


def test_ignorar_videos_longos(com_videos, exiftool):
    c = com_videos
    antes = _total(c, "fotos")
    c.patch(f"/api/bibliotecas/{c.bib_id}", json={"ignorar_videos_min": 0.025})   # 1,5 s
    nomes = _ids_por_nome(c)
    assert not [n for n in nomes if n.startswith("Minha Serie")]   # os episódios de 2 s saem
    assert "Banda - Musica Boa.mkv" in nomes                       # o clipe de 1 s fica
    assert _total(c, "fotos") < antes
    c.patch(f"/api/bibliotecas/{c.bib_id}", json={"ignorar_videos_min": 0})
    con = abrir_banco(c.pastas)
    processar_pendentes(con, exiftool, {c.uid: str(c.raiz)})
    con.close()
    assert _total(c, "fotos") == antes


# ======================================================================== previsão de término

def test_previsao_aprende_o_ritmo():
    r = Ritmo()
    r.anotar("processando", 0, agora=0)
    r.anotar("processando", 100, agora=2)      # 50 por segundo
    assert r.por_segundo["processando"] == 50
    p = r.prever(fase="processando", feitos=100, total=1100, esperado_varredura=None,
                 arquivos=1000, miniaturas=0, videos=0, parado=False)
    assert p["segundos"] and p["etapas"][0]["fase"] == "processando" and p["etapas"][0]["total"] == 1100
    contando = Ritmo().prever(fase="varrendo", feitos=10, total=None, esperado_varredura=None,
                              arquivos=10, miniaturas=0, videos=0, parado=False)
    assert contando["contando"] and contando["segundos"] is None
    segunda = Ritmo().prever(fase="varrendo", feitos=100, total=None, esperado_varredura=5000,
                             arquivos=0, miniaturas=0, videos=0, parado=False)
    assert segunda["segundos"] > 0 and not segunda["contando"]


def test_ritmo_fica_guardado_para_a_proxima_vez(tmp_path):
    r = Ritmo(tmp_path / "ritmo.json")
    r.anotar("miniaturas", 0, agora=0)
    r.anotar("miniaturas", 90, agora=3)
    r._salvar()
    assert Ritmo(tmp_path / "ritmo.json").por_segundo["miniaturas"] == 30


def test_estado_do_motor_tem_previsao(cliente):  # noqa: F811
    e = cliente.get("/api/motor/estado").json()
    assert "previsao" in e and "etapas" in e["previsao"]


def test_ffmpeg_teste_nao_deixa_lixo(com_videos):
    assert not list(Path(com_videos.raiz).rglob("*.srt"))
    shutil.rmtree(com_videos.raiz / "Animes")
