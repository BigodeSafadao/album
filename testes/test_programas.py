"""v0.8.1: pastas de jogo ou programa ficam fora do álbum (pela "assinatura" das pastas)."""

import os
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from galeria import programas, varredura
from galeria.banco import abrir_banco
from galeria.servidor import criar_app
from galeria.unidades import UnidadeDetectada, cadastrar_unidade
from galeria.varredura import atualizar_caminhos, processar_pendentes, varrer_biblioteca


def T(pastas="", arquivos=""):
    return programas.tipo_de_pasta(set(pastas.split()), set(arquivos.split()))


def test_assinaturas():
    assert T("game renpy lib", "mariko.exe mariko.py") == "jogo (Ren'Py)"
    assert T("images gui", "archive.rpa script.rpyc") == "jogo (Ren'Py)"           # a pasta game/ por dentro
    assert T("jogo_data monobleedingedge", "jogo.exe unityplayer.dll") == "jogo (Unity)"
    assert T("jogo_data", "jogo.exe") == "jogo (Unity)"
    assert T("", "game.exe game.rgss3a") == "jogo (RPG Maker)"
    assert T("", "jogo.exe jogo.pck") == "jogo (Godot)"
    assert T("locales resources", "tiktok.exe resources.pak icudtl.dat") == "programa"
    assert T("css js img data", "index.html") == "pacote de site/jogo"
    assert T("16.23.1 img dados_riot fontes", "") == "pacote de dados de jogo"
    assert T("cdiresource", "diskinfo64.exe diskinfo.ini") == "programa"
    assert T("", "app.exe qt5core.dll") == "programa"
    assert T("src assets", "requirements.txt main.py") == "projeto de programação"
    # NÃO são jogo/programa
    assert T("", "img_001.jpg setup_whatsapp.exe desktop.ini") is None     # instalador baixado junto das fotos
    assert T("css", "foto.jpg") is None
    assert T("ferias 2020", "a.jpg b.jpg thumbs.db") is None
    assert T("img", "a.jpg") is None
    assert programas.protegida("DCIM") and programas.protegida("Área de Trabalho") and not programas.protegida("game")
    assert programas.dentro("jogos/x/game/a", ["jogos/x"]) and not programas.dentro("jogos/xy", ["jogos/x"])


def _png(caminho, cor=(200, 30, 30)):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 48), cor).save(caminho)
    t = datetime(2024, 5, 1).timestamp()
    os.utime(caminho, (t, t))


@pytest.fixture
def hd(tmp_path, pastas, exiftool):
    raiz = tmp_path / "C"
    _png(raiz / "Pictures" / "viagem.png")
    _png(raiz / "Downloads" / "foto baixada.png", (10, 200, 10))
    (raiz / "Downloads" / "setup_whatsapp.exe").write_bytes(b"MZ")              # instalador solto: não conta
    (raiz / "Downloads" / "desktop.ini").write_text("x")
    jogo = raiz / "Downloads" / "Jogos" / "Historia-0.5 pc"
    for n in ("renpy", "lib/windows-i686"):
        (jogo / n).mkdir(parents=True, exist_ok=True)
    (jogo / "Historia.exe").write_bytes(b"MZ")
    (jogo / "game").mkdir(parents=True)
    (jogo / "game" / "archive.rpa").write_bytes(b"x")
    for i in range(5):
        _png(jogo / "game" / "images" / f"cena{i}.png", (i * 40, 90, 160))
    site = raiz / "Downloads" / "App LoL"
    for n in ("16.23.1/css", "16.23.1/js", "16.23.1/data", "dados_riot"):
        (site / n).mkdir(parents=True, exist_ok=True)
    _png(site / "16.23.1" / "img" / "champion" / "Ahri.png", (220, 100, 220))
    _png(site / "img" / "splash" / "Ahri_0.png", (220, 120, 200))
    dcim = raiz / "DCIM"                                                       # protegida mesmo com .exe/.dll
    _png(dcim / "IMG_1.png", (30, 30, 200))
    (dcim / "app.exe").write_bytes(b"MZ")
    (dcim / "x.dll").write_bytes(b"MZ")
    u = UnidadeDetectada("C", "PROG-1", None, "Disco", "NTFS", "interno", None, None, str(raiz))
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, u, "Disco")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'C')", (uid,)).lastrowid
    yield {"con": con, "uid": uid, "bid": bid, "raiz": raiz, "u": u, "exiftool": exiftool, "pastas": pastas}
    con.close()


def _ler(x):
    r = varrer_biblioteca(x["con"], x["bid"], str(x["raiz"]))
    processar_pendentes(x["con"], x["exiftool"], {x["uid"]: str(x["raiz"])})
    return r


def _no_album(con):
    return sorted(r[0] for r in con.execute(
        "SELECT caminho_relativo FROM arquivos WHERE status = 'ok' AND midia_id IS NOT NULL"))


def test_jogos_e_programas_ficam_fora(hd):
    r = _ler(hd)
    assert r["pastas_de_programa"] == 2
    assert _no_album(hd["con"]) == ["DCIM/IMG_1.png", "Downloads/foto baixada.png", "Pictures/viagem.png"]
    achadas = {row["caminho_relativo"]: row["tipo"] for row in hd["con"].execute("SELECT * FROM pastas_programa")}
    assert achadas == {"Downloads/Jogos/Historia-0.5 pc": "jogo (Ren'Py)", "Downloads/App LoL": "pacote de dados de jogo"}


def test_o_que_ja_tinha_entrado_sai_e_favorito_fica(hd):
    # Primeiro sem a marca (o jogo ainda não estava completo): as imagens entram no álbum
    jogo = hd["raiz"] / "Downloads" / "Jogos" / "Historia-0.5 pc"
    os.rename(jogo / "game" / "archive.rpa", hd["raiz"] / "archive.rpa.bak")
    os.rename(jogo / "renpy", hd["raiz"] / "renpy.bak")
    os.rename(jogo / "Historia.exe", hd["raiz"] / "Historia.exe.bak")      # sem .exe + lib/ também não é "programa"
    _ler(hd)
    con = hd["con"]
    assert len([c for c in _no_album(con) if "Historia" in c]) == 5
    fav = con.execute("SELECT midia_id FROM arquivos WHERE caminho_relativo LIKE '%cena0.png'").fetchone()[0]
    con.execute("UPDATE midias SET favorito = 1 WHERE id = ?", (fav,))
    # Agora o jogo completo: as imagens saem, menos a que você favoritou
    os.rename(hd["raiz"] / "archive.rpa.bak", jogo / "game" / "archive.rpa")
    os.rename(hd["raiz"] / "renpy.bak", jogo / "renpy")
    os.rename(hd["raiz"] / "Historia.exe.bak", jogo / "Historia.exe")
    _ler(hd)
    assert [c for c in _no_album(con) if "Historia" in c] == ["Downloads/Jogos/Historia-0.5 pc/game/images/cena0.png"]
    fora = con.execute("SELECT status, erro, midia_id FROM arquivos WHERE caminho_relativo LIKE '%cena3.png'").fetchone()
    assert fora["status"] == "ignorado" and fora["erro"].startswith(varredura.PASTA_DE_PROGRAMA) and fora["midia_id"] is None
    assert con.execute("SELECT COUNT(*) FROM midias").fetchone()[0] >= 8           # nada apagado do banco
    assert con.execute("SELECT COUNT(*) FROM arquivos WHERE status = 'ausente'").fetchone()[0] == 0


def test_isso_e_foto_e_ignorar_de_novo(hd):
    _ler(hd)
    con = hd["con"]
    with TestClient(criar_app(hd["pastas"], detector=lambda: [hd["u"]], iniciar_motor=False)) as c:
        lista = c.get("/api/pastas-programa").json()
        assert len(lista["pastas"]) == 2 and lista["total_imagens"] == 0         # nenhuma chegou a entrar: a
        # varredura nem desceu nelas
        r = c.post("/api/pastas-programa/liberar",
                   json={"unidade_id": hd["uid"], "caminho": "Downloads/Jogos/Historia-0.5 pc"})
        assert r.status_code == 200
        assert c.post("/api/pastas-programa/liberar", json={"unidade_id": hd["uid"], "caminho": "nada"}).status_code == 404
    _ler(hd)                                                                       # a varredura agora desce nela
    assert len([x for x in _no_album(con) if "Historia" in x]) == 5
    _ler(hd)                                                                       # e continua (o app lembra)
    assert len([x for x in _no_album(con) if "Historia" in x]) == 5
    with TestClient(criar_app(hd["pastas"], detector=lambda: [hd["u"]], iniciar_motor=False)) as c:
        c.post("/api/pastas-programa/ignorar", json={"unidade_id": hd["uid"], "caminho": "Downloads/Jogos/Historia-0.5 pc"})
    _ler(hd)
    assert not [x for x in _no_album(con) if "Historia" in x]


def test_vigia_nao_pega_imagem_nova_de_jogo(hd):
    _ler(hd)
    con = hd["con"]
    novo = hd["raiz"] / "Downloads" / "Jogos" / "Historia-0.5 pc" / "game" / "images" / "nova.png"
    _png(novo)
    foto = hd["raiz"] / "Pictures" / "nova foto.png"
    _png(foto, (1, 2, 3))
    atualizar_caminhos(con, hd["uid"], str(hd["raiz"]), [str(novo), str(foto)])
    nomes = [r[0] for r in con.execute("SELECT caminho_relativo FROM arquivos")]
    assert "Pictures/nova foto.png" in nomes and not any(n.endswith("nova.png") for n in nomes)
    # jogo baixado agora (ainda sem varredura): também fica de fora
    outro = hd["raiz"] / "Downloads" / "JogoNovo-1.0"
    (outro / "renpy").mkdir(parents=True)
    (outro / "game").mkdir()
    _png(outro / "game" / "bg.png")
    atualizar_caminhos(con, hd["uid"], str(hd["raiz"]), [str(outro / "game" / "bg.png")])
    assert not any("JogoNovo" in r[0] for r in con.execute("SELECT caminho_relativo FROM arquivos"))


def test_biblioteca_escolhida_dentro_de_um_jogo_vale(hd):
    """Se você escolheu como biblioteca uma pasta que é de jogo, ela vale (foi escolha sua)."""
    con = hd["con"]
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, ?, 'J')",
                      (hd["uid"], "Downloads/Jogos/Historia-0.5 pc")).lastrowid
    con.execute("UPDATE bibliotecas SET ativa = 0 WHERE id = ?", (hd["bid"],))
    varrer_biblioteca(con, bid, str(hd["raiz"]))
    # a raiz da biblioteca vale; a pasta game/ dentro dela (com .rpa) continua sendo do jogo
    assert con.execute("SELECT COUNT(*) FROM pastas_programa WHERE caminho_relativo LIKE '%/game'").fetchone()[0] == 1


def test_pedido_absurdo_nao_prende_o_banco(hd):
    """Número gigante (o fuzz achou): erro 404/422 e o banco continua livre para gravar."""
    _ler(hd)
    with TestClient(criar_app(hd["pastas"], detector=lambda: [hd["u"]], iniciar_motor=False)) as c:
        for rota in ("liberar", "ignorar"):
            for uid in (99999999999999999999, -1, 0):
                r = c.post(f"/api/pastas-programa/{rota}", json={"unidade_id": uid, "caminho": "x"})
                assert r.status_code in (404, 422)
        assert c.post("/api/atualizar").status_code == 200
        hd["con"].execute("BEGIN IMMEDIATE")                 # outra conexão consegue gravar na hora
        hd["con"].execute("COMMIT")
