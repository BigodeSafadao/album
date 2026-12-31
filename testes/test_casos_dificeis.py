"""Revisão da Etapa 2: arquivos "difíceis" que aparecem na vida real.

Os arquivos são criados na hora (Pillow + FFmpeg), numa pasta temporária.
"""

import subprocess
import threading
import warnings

import pytest
from PIL import Image, ImageDraw

from galeria import geracao
from galeria.banco import abrir_banco
from galeria.externos import codificadores_ffmpeg, localizar_ffmpeg, versao_ffmpeg
from galeria.miniaturas import _salvar, caminho_miniatura, caminho_video
from galeria.unidades import UnidadeDetectada, cadastrar_unidade
from galeria.varredura import processar_pendentes, varrer_biblioteca
from galeria.videos import analisar_video


@pytest.fixture
def ffmpeg():
    caminho = localizar_ffmpeg()
    if not caminho or not versao_ffmpeg(caminho):
        pytest.skip("FFmpeg não disponível")
    return caminho


def _ff(ffmpeg, *args):
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *args], check=True, capture_output=True)


def _foto(tamanho, cor):
    img = Image.new("RGB", tamanho, cor)
    ImageDraw.Draw(img).rectangle([0, 0, tamanho[0] // 4, tamanho[1] // 4], fill=(255, 255, 255))
    return img


@pytest.fixture
def pasta_dificil(tmp_path, ffmpeg):
    raiz = tmp_path / "HD dificil"
    raiz.mkdir()
    # Vídeo de celular gravado em pé: imagem 1280x720 + marca de rotação de 90°.
    _ff(ffmpeg, "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=24:duration=2", "-c:v", "libx264",
        "-pix_fmt", "yuv420p", str(tmp_path / "deitado.mp4"))
    _ff(ffmpeg, "-display_rotation", "90", "-i", str(tmp_path / "deitado.mp4"), "-c", "copy",
        str(raiz / "celular_em_pe.mp4"))
    # Clipe com capa embutida ANTES do vídeo (comum em vídeos baixados): a capa é maior que o vídeo.
    _foto((1600, 1600), (0, 0, 200)).save(tmp_path / "capa.jpg")
    _ff(ffmpeg, "-f", "lavfi", "-i", "testsrc=size=640x360:rate=24:duration=3", "-f", "lavfi", "-i",
        "sine=duration=3", "-i", str(tmp_path / "capa.jpg"), "-map", "2:v", "-map", "0:v", "-map", "1:a",
        "-c:v:0", "mjpeg", "-disposition:v:0", "attached_pic", "-c:v:1", "mpeg4", "-c:a", "aac", "-t", "3",
        str(raiz / "clipe_com_capa.mp4"))
    # Fotos "chatas": CMYK, PNG de 16 bits, transparente, e uma de 108 MP (acima do limite padrão do Pillow).
    Image.new("CMYK", (800, 600), (255, 0, 0, 0)).save(raiz / "cmyk.jpg")
    Image.frombytes("I;16", (640, 480), bytes(range(256)) * 2400).save(raiz / "cinza16.png")
    Image.new("RGBA", (500, 400), (0, 128, 255, 100)).save(raiz / "transparente.png")
    _foto((12000, 9000), (0, 90, 0)).save(raiz / "enorme.jpg", quality=70)
    return raiz


@pytest.fixture
def pronta(pastas, pasta_dificil, exiftool):
    con = abrir_banco(pastas)
    u = UnidadeDetectada(letra="T", serial="DIFICIL-1", guid_volume=None, rotulo="HD dificil",
                         sistema_arquivos="NTFS", tipo="removivel", tamanho_total=None, livre=None,
                         raiz=str(pasta_dificil))
    uid = cadastrar_unidade(con, u, "HD dificil")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'D')",
                      (uid,)).lastrowid
    raizes = {uid: str(pasta_dificil)}
    varrer_biblioteca(con, bid, str(pasta_dificil))
    processar_pendentes(con, exiftool, raizes)
    return con, raizes


def _midia(con, nome):
    return con.execute("SELECT m.*, a.status, a.erro FROM arquivos a LEFT JOIN midias m ON m.id = a.midia_id "
                       "WHERE a.caminho_relativo = ?", (nome,)).fetchone()


def test_todos_os_arquivos_dificeis_viram_midia(pronta):
    con, _ = pronta
    problemas = [dict(r) for r in con.execute("SELECT caminho_relativo, status, erro FROM arquivos "
                                               "WHERE status != 'ok'")]
    assert not problemas


def test_video_em_pe_fica_em_pe(pastas, pronta, exiftool, ffmpeg):
    con, raizes = pronta
    m = _midia(con, "celular_em_pe.mp4")
    assert (m["largura"], m["altura"]) == (720, 1280)  # a grade da Etapa 3 usa essa proporção
    geracao.gerar_miniaturas_pendentes(con, pastas.miniaturas, raizes, exiftool.executavel, ffmpeg)
    with Image.open(caminho_miniatura(pastas.miniaturas, m["hash"], "m")) as mini:
        assert mini.height > mini.width


def test_capa_embutida_nao_vira_o_video(pastas, pronta, exiftool, ffmpeg):
    con, raizes = pronta
    m = _midia(con, "clipe_com_capa.mp4")
    info = analisar_video(ffmpeg, str(raizes[next(iter(raizes))]) + "/clipe_com_capa.mp4")
    assert (info.video, info.largura, info.altura) == ("mpeg4", 640, 360)
    geracao.gerar_miniaturas_pendentes(con, pastas.miniaturas, raizes, exiftool.executavel, ffmpeg)
    with Image.open(caminho_miniatura(pastas.miniaturas, m["hash"], "p")) as previa:
        assert previa.size == (640, 360)  # quadro do vídeo, não a capa quadrada de 1600x1600
        r, g, b = previa.convert("RGB").getpixel((320, 180))
        assert not (b > 150 and r < 50 and g < 50)  # não é a capa azul
    geracao.preparar_videos_pendentes(con, pastas.miniaturas, raizes, ffmpeg, codificadores_ffmpeg(ffmpeg))
    m = _midia(con, "clipe_com_capa.mp4")
    assert m["video_status"] == "ok", m["video_erro"]
    copia = analisar_video(ffmpeg, str(caminho_video(pastas.miniaturas, m["hash"])))
    assert (copia.video, copia.largura, copia.altura) == ("h264", 640, 360)


def test_fotos_dificeis_ganham_miniatura(pastas, pronta, exiftool, ffmpeg):
    con, raizes = pronta
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        resumo = geracao.gerar_miniaturas_pendentes(con, pastas.miniaturas, raizes, exiftool.executavel, ffmpeg)
    assert resumo["erros"] == 0
    for nome in ("cmyk.jpg", "cinza16.png", "transparente.png", "enorme.jpg"):
        m = _midia(con, nome)
        assert m["miniatura_status"] == "ok", (nome, m["miniatura_erro"])
        with Image.open(caminho_miniatura(pastas.miniaturas, m["hash"], "m")) as mini:
            assert max(mini.size) <= 512
    r, g, b = Image.open(caminho_miniatura(pastas.miniaturas, _midia(con, "cmyk.jpg")["hash"], "m")) \
        .convert("RGB").getpixel((400, 300))
    assert r < 80 and g > 150 and b > 150  # ciano continua ciano (não invertido)


def test_mesma_miniatura_gravada_ao_mesmo_tempo(tmp_path):
    """A tela pode pedir uma miniatura enquanto o motor gera a mesma: nenhum dos dois pode falhar."""
    destino = tmp_path / "ab" / "cd" / "x-m.webp"
    img = _foto((512, 384), (10, 20, 30))
    erros = []

    def gravar():
        try:
            for _ in range(20):
                _salvar(img, destino, 78)
        except Exception as e:  # noqa: BLE001
            erros.append(e)

    threads = [threading.Thread(target=gravar) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not erros
    with Image.open(destino) as final:
        assert final.size == (512, 384)
    assert not list(destino.parent.glob("*.tmp"))


def test_capa_listada_antes_do_video_e_pulada():
    """Alguns programas de tags gravam a capa como primeira faixa; ela não pode ser tratada como o vídeo."""
    from galeria.videos import interpretar_saida

    texto = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'clipe.mp4':
  Duration: 00:03:30.05, start: 0.000000, bitrate: 1200 kb/s
  Stream #0:0[0x0]: Video: mjpeg (Baseline), yuvj420p(pc), 1600x1600 [SAR 1:1 DAR 1:1], 90k tbn (attached pic)
  Stream #0:1[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p, 1280x720, 1000 kb/s, 30 fps (default)
  Stream #0:2[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 44100 Hz, stereo, fltp, 128 kb/s (default)
"""
    info = interpretar_saida(texto)
    assert (info.video, info.largura, info.altura, info.audio) == ("h264", 1280, 720, "aac")
    assert info.decisao() == "compativel"
    assert round(info.duracao) == 210
