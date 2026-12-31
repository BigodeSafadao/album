"""Etapa 2: miniaturas, vídeos, Live Photos, pilhas e releitura de metadados."""

import hashlib
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from galeria import geracao
from galeria.banco import abrir_banco
from galeria.externos import codificadores_ffmpeg, localizar_ffmpeg, versao_ffmpeg
from galeria.miniaturas import caminho_miniatura, caminho_video
from galeria.servidor import criar_app
from galeria.sistema import janela_em_tela_cheia
from galeria.unidades import cadastrar_unidade
from galeria.varredura import VERSAO_LEITURA, processar_pendentes, varrer_biblioteca
from galeria.videos import analisar_video

RAIZ = Path(__file__).resolve().parent.parent
GABARITO = json.loads((RAIZ / "biblioteca-teste" / "esperado.json").read_text(encoding="utf-8"))


@pytest.fixture
def ffmpeg():
    caminho = localizar_ffmpeg()
    if not caminho or not versao_ffmpeg(caminho):
        pytest.skip("FFmpeg não disponível")
    return caminho


@pytest.fixture
def biblioteca_pronta(pastas, unidade_teste, exiftool):
    """Biblioteca de teste varrida e lida (Etapa 1), pronta para a Etapa 2."""
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, unidade_teste.unidade, "HD de teste")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'Teste')",
                      (uid,)).lastrowid
    raizes = {uid: unidade_teste.unidade.raiz}
    varrer_biblioteca(con, bid, unidade_teste.unidade.raiz)
    processar_pendentes(con, exiftool, raizes)
    return con, raizes


def midia(con, rel):
    return con.execute("SELECT m.* FROM midias m JOIN arquivos a ON a.midia_id = m.id WHERE a.caminho_relativo = ?",
                       (rel,)).fetchone()


def test_toda_midia_ganha_miniatura_e_previa(pastas, biblioteca_pronta, exiftool, ffmpeg):
    con, raizes = biblioteca_pronta
    resumo = geracao.gerar_miniaturas_pendentes(con, pastas.miniaturas, raizes, exiftool.executavel, ffmpeg,
                                                trabalhadores=2)
    erros = con.execute("SELECT hash, miniatura_erro FROM midias WHERE miniatura_status != 'ok'").fetchall()
    assert not erros, [dict(e) for e in erros]
    assert resumo["erros"] == 0
    for m in con.execute("SELECT hash, cor_media FROM midias").fetchall():
        mini = caminho_miniatura(pastas.miniaturas, m["hash"], "m")
        previa = caminho_miniatura(pastas.miniaturas, m["hash"], "p")
        with Image.open(mini) as a, Image.open(previa) as b:
            assert a.format == "WEBP" and max(a.size) <= 512
            assert b.format == "WEBP" and max(b.size) <= 1920
        assert m["cor_media"].startswith("#")

    # Foto gravada deitada com "girar 90°": a miniatura tem que sair em pé.
    girada = midia(con, "camera/IMG_20240610_090000.jpg")
    with Image.open(caminho_miniatura(pastas.miniaturas, girada["hash"], "m")) as img:
        assert img.height > img.width


def test_regra1_gerar_miniaturas_nao_altera_originais(pastas, biblioteca_pronta, unidade_teste, exiftool, ffmpeg):
    con, raizes = biblioteca_pronta
    raiz = Path(unidade_teste.unidade.raiz)

    def fotografia():
        return {str(p): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
                for p in raiz.rglob("*") if p.is_file()}

    antes = fotografia()
    geracao.gerar_miniaturas_pendentes(con, pastas.miniaturas, raizes, exiftool.executavel, ffmpeg)
    geracao.preparar_videos_pendentes(con, pastas.miniaturas, raizes, ffmpeg, codificadores_ffmpeg(ffmpeg))
    assert fotografia() == antes


def test_videos_preparados_conforme_o_gabarito(pastas, biblioteca_pronta, ffmpeg):
    con, raizes = biblioteca_pronta
    resumo = geracao.preparar_videos_pendentes(con, pastas.miniaturas, raizes, ffmpeg, codificadores_ffmpeg(ffmpeg))
    assert resumo["erros"] == 0, resumo
    for item in GABARITO["arquivos"]:
        if "video" not in item:
            continue
        m = midia(con, item["arquivo"])
        if item["video"] == "compativel":
            assert m["video_status"] == "compativel", item["arquivo"]
        else:
            assert m["video_status"] == "ok", (item["arquivo"], m["video_status"], m["video_erro"])
            copia = caminho_video(pastas.miniaturas, m["hash"])
            info = analisar_video(ffmpeg, str(copia))
            assert info.video == "h264" and info.decisao() == "compativel", item["arquivo"]


def test_live_photo_e_pilha_raw_jpg(biblioteca_pronta):
    con, _ = biblioteca_pronta
    resumo = geracao.agrupar(con)
    assert resumo == {"live_photos": 1, "pilhas": 1}
    for item in GABARITO["arquivos"]:
        if "live_de" in item:
            assert midia(con, item["arquivo"])["live_de"] == midia(con, item["live_de"])["id"]
        if "pilha_de" in item:
            raw, jpg = midia(con, item["arquivo"]), midia(con, item["pilha_de"])
            assert raw["pilha_id"] == jpg["id"] and raw["pilha_principal"] == 0
            assert jpg["pilha_id"] == jpg["id"] and jpg["pilha_principal"] == 1
    # De novo não muda nada (pode rodar quantas vezes quiser).
    assert geracao.agrupar(con) == resumo


def test_releitura_de_metadados_antigos(biblioteca_pronta, exiftool):
    con, raizes = biblioteca_pronta
    con.execute("UPDATE midias SET versao_leitura = 1, largura = NULL")
    n = geracao.reler_metadados(con, exiftool, raizes, "America/Sao_Paulo")
    assert n == con.execute("SELECT COUNT(*) FROM midias").fetchone()[0]
    assert con.execute("SELECT COUNT(*) FROM midias WHERE versao_leitura < ?", (VERSAO_LEITURA,)).fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM midias WHERE largura IS NULL").fetchone()[0] == 0


def test_tela_cheia_nao_quebra_fora_do_windows():
    assert janela_em_tela_cheia() in (True, False)


def test_api_de_imagens_e_videos(pastas, unidade_teste, exiftool, ffmpeg, monkeypatch):
    from galeria import motor as motor_mod

    monkeypatch.setattr(motor_mod, "INTERVALO_MONITOR", 0.3)
    from testes.test_motor import esperar

    with TestClient(criar_app(pastas, detector=unidade_teste, iniciar_motor=True)) as c:
        assert c.post("/api/bibliotecas", json={"caminho": unidade_teste.unidade.raiz}).status_code == 200

        def pronto():
            r = c.get("/api/midias/resumo").json()
            return (r["miniaturas"].get("ok") == sum(r["por_tipo"].values())
                    and not r["videos"].get("pendente") and r["live_photos"] == 1)

        assert esperar(pronto, limite=120), c.get("/api/midias/resumo").json()
        midias = c.get("/api/midias?limite=500").json()
        nomes = {m["nome_original"] for m in midias}
        assert "IMG_0050.MOV" not in nomes and "DSC_0001.DNG" not in nomes  # escondidos
        foto_live = next(m for m in midias if m["nome_original"] == "IMG_0050.HEIC")
        assert foto_live["live_video_id"]

        uma = midias[0]["id"]
        r = c.get(f"/api/midias/{uma}/miniatura")
        assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
        assert "immutable" in r.headers["cache-control"]
        assert c.get(f"/api/midias/{uma}/miniatura?tamanho=p").status_code == 200

        # Original com pedido parcial (o player de vídeo usa isso para pular partes).
        r = c.get(f"/api/midias/{uma}/original", headers={"Range": "bytes=0-99"})
        assert r.status_code == 206 and len(r.content) == 100

        avi = next(m for m in midias if m["nome_original"] == "filmagem antiga.avi")
        r = c.get(f"/api/midias/{avi['id']}/video")
        assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"

        # Regra 4: HD desconectado -> miniaturas continuam aparecendo; o original avisa.
        unidade_teste.estado["conectada"] = False
        assert esperar(lambda: c.get(f"/api/midias/{uma}/original").status_code == 409)
        assert "desconectado" in c.get(f"/api/midias/{uma}/original").json()["detail"]
        assert c.get(f"/api/midias/{uma}/miniatura").status_code == 200
        assert c.get(f"/api/midias/{avi['id']}/video").status_code == 200  # cópia convertida fica no app


def test_video_longo_nao_ganha_copia_automatica(pastas, biblioteca_pronta, ffmpeg):
    """Filmes/episódios num formato que o navegador não toca: nada de encher o disco com cópias."""
    con, raizes = biblioteca_pronta
    resumo = geracao.preparar_videos_pendentes(con, pastas.miniaturas, raizes, ffmpeg, codificadores_ffmpeg(ffmpeg),
                                               limite_minutos=0.01)
    assert resumo["convertidos"] == 0 and resumo["longos"] == 3
    assert not (pastas.miniaturas / "videos").exists()


def test_video_que_nao_abre_aparece_nos_problemas(pastas, unidade_teste, exiftool, ffmpeg, monkeypatch):
    """Vídeo lido pelo ExifTool mas que o FFmpeg não consegue abrir (danificado) vai para 'Arquivos com problema'."""
    from galeria import motor as motor_mod
    from testes.test_motor import esperar

    monkeypatch.setattr(motor_mod, "INTERVALO_MONITOR", 0.3)
    raiz = Path(unidade_teste.unidade.raiz)
    original = (raiz / "videos" / "VID_20210610_181500.mp4").read_bytes()
    danificado = original[:64] + os.urandom(len(original) - 64)  # cabeçalho ok, resto lixo
    (raiz / "videos" / "VID_20210610_181500.mp4").write_bytes(danificado)
    with TestClient(criar_app(pastas, detector=unidade_teste, iniciar_motor=True)) as c:
        c.post("/api/bibliotecas", json={"caminho": str(raiz / "videos")})
        assert esperar(lambda: any(p["status"] == "nao_abre" for p in c.get("/api/arquivos/problemas").json()),
                       limite=90), c.get("/api/arquivos/problemas").json()
