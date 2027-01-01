"""v0.14.0: mapa e lugares, vídeos que carregam até 100%, edição e colagem."""

import io
import json
import subprocess
import time
import urllib.error

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from galeria import carregar, edicao, lugares
from galeria.banco import abrir_banco
from galeria.config import carregar_config, salvar_config
from galeria.externos import localizar_ffmpeg
from galeria.motor import Motor
from galeria.servidor import criar_app
from galeria.unidades import UnidadeDetectada

AN = (-22.5727, -47.1727)          # Artur Nogueira
SP = (-23.5505, -46.6333)


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    def cai(*a, **k):
        raise lugares.SemInternet("teste")
    monkeypatch.setattr(lugares, "_baixar", cai)
    monkeypatch.setattr(lugares, "ESPERA_ENTRE", 0)


def _midia(con, n, data, gps=None, tipo="foto", **extra):
    c = {"hash": f"h{n}", "tipo": tipo, "formato": "JPEG", "data_local": data, "origem_data": "exif", "precisao_data": "segundo",
         "camera_modelo": "iPhone", "latitude": gps and gps[0], "longitude": gps and gps[1], "miniatura_status": "ok", "tamanho": 1, **extra}
    colunas = {r[1] for r in con.execute("PRAGMA table_info(midias)")}
    c = {k: v for k, v in c.items() if k in colunas}
    return con.execute(f"INSERT INTO midias ({','.join(c)}) VALUES ({','.join('?' * len(c))})", list(c.values())).lastrowid


def test_cidades_sem_internet():
    c = lugares.cidade_mais_perto(*AN)
    assert (c["cidade"], c["estado"], c["pais"]) == ("Artur Nogueira", "São Paulo", "Brasil") and c["km"] < 1
    assert lugares.procurar_cidade("artur nog")[0]["nome"].startswith("Artur Nogueira, São Paulo")
    assert lugares.procurar_cidade("Santa Maria, rio grande")[0]["nome"] == "Santa Maria, Rio Grande do Sul, Brasil"
    assert lugares.cidade_mais_perto(38.72, -9.14)["pais"] == "Portugal"


def test_lugar_deduzido_e_marcado(pastas):
    con = abrir_banco(pastas)
    a = _midia(con, 1, "2024-01-10T10:00:00", AN)
    b = _midia(con, 2, "2024-01-10T12:00:00")                 # 2 h depois: mesmo lugar
    c = _midia(con, 3, "2024-01-11T12:00:00")                 # outro dia: não sabe
    _midia(con, 4, "2024-02-01T10:00:00", AN)
    d = _midia(con, 5, "2024-02-01T11:00:00")                 # no meio de uma viagem: não chuta
    _midia(con, 6, "2024-02-01T12:00:00", SP)
    _midia(con, 7, "2024-03-01T12:00:00", (0.0, 0.0))         # GPS zerado não é lugar
    lugares.atualizar(con)
    onde = {r[0]: (r[1], r[2]) for r in con.execute("SELECT midia_id, origem, celula FROM midia_lugar")}
    assert onde[a][0] == "foto" and onde[b] == ("perto", onde[a][1]) and c not in onde and d not in onde and len(onde) == 4
    lugares.marcar(con, [c], *SP)
    lugares.marcar(con, [b], None, None)
    lugares.atualizar(con)                                     # o que você disse não é refeito
    onde = {r[0]: (r[1], r[2]) for r in con.execute("SELECT midia_id, origem, celula FROM midia_lugar")}
    assert onde[c][0] == "voce" and onde[b] == ("voce", None)
    lugares.desfazer_marca(con, [b, c])
    onde = {r[0]: r[1] for r in con.execute("SELECT midia_id, origem FROM midia_lugar")}
    assert onde[b] == "perto" and c not in onde


def test_detalhes_com_internet(pastas, monkeypatch):
    con = abrir_banco(pastas)
    _midia(con, 1, "2024-01-10T10:00:00", AN)
    _midia(con, 2, "2024-05-10T10:00:00", SP, trancada=1)      # a trancada nunca é consultada na internet
    lugares.atualizar(con)
    assert lugares.buscar_detalhes(con) == {"feitos": 0, "offline": True}
    pedidos = []

    def responde(url, espera=0):
        pedidos.append(url)
        return json.dumps({"category": "highway", "name": "Rua X", "address": {
            "road": "Rua X", "suburb": "Centro", "town": "Artur nogueira", "state": "São Paulo", "country": "Brasil"}}).encode(), {}
    monkeypatch.setattr(lugares, "_baixar", responde)
    assert lugares.buscar_detalhes(con)["feitos"] == 1 and len(pedidos) == 1
    l = dict(con.execute("SELECT * FROM lugares WHERE online = 1").fetchone())
    assert l["cidade"] == "Artur Nogueira" and lugares.nome_curto(l) == "Rua X, Centro, Artur Nogueira"
    assert lugares.buscar_detalhes(con)["feitos"] == 0 and len(pedidos) == 1       # fica guardado

    def espera(url, t=0):
        raise urllib.error.HTTPError(url, 429, "devagar", {}, None)
    con.execute("UPDATE lugares SET online = 0, tentado_em = NULL")
    monkeypatch.setattr(lugares, "_baixar", espera)
    assert lugares.buscar_detalhes(con)["esperar"]


def test_rotas_dos_lugares(pastas, monkeypatch):
    con = abrir_banco(pastas)
    a = _midia(con, 1, "2024-01-10T10:00:00", AN)
    b = _midia(con, 2, "2024-06-10T10:00:00")
    t = _midia(con, 3, "2024-01-10T10:30:00", AN, trancada=1)
    con.execute("INSERT INTO unidades (id, serial, tipo) VALUES (1, 'X', 'interno')")
    for i in (a, b, t):
        con.execute("INSERT INTO arquivos (midia_id, unidade_id, caminho_relativo, tamanho, modificado_em, status) "
                    "VALUES (?, 1, ?, 1, 0, 'ok')", (i, str(i)))
    lugares.atualizar(con)
    with TestClient(criar_app(pastas, detector=lambda: [], iniciar_motor=False)) as c:
        r = c.get("/api/lugares").json()
        assert [x["nome"] for x in r["cidades"]] == ["Artur Nogueira"] and [p[0] for p in r["pontos"]] == [a]
        fonte = r["cidades"][0]["fonte"]
        meses = c.get("/api/linha/meses", params={"fonte": fonte}).json()["meses"]
        assert [m[1] for m in meses] == [1]
        assert c.get("/api/linha/meses", params={"fonte": "area:-23,-48,-22,-47"}).status_code == 200
        assert c.get("/api/linha/meses", params={"fonte": "area:x"}).status_code == 400
        assert c.post("/api/midias/lugar", json={"ids": [b, t], "lat": SP[0], "lon": SP[1]}).json()["alteradas"] == 1
        assert c.get(f"/api/midias/{b}/detalhes").json()["lugar"]["cidade"] == "São Paulo"
        assert c.get(f"/api/midias/{a}/detalhes").json()["lugar"]["origem"] == "foto"
        assert c.post("/api/midias/lugar", json={"ids": [b]}).status_code == 400
        # quadro do mapa: sem internet e nunca visto -> 404; visto uma vez -> continua valendo sem internet
        assert c.get("/api/mapa/3/1/1.png").status_code == 404
        baixa = lugares._baixar
        monkeypatch.setattr(lugares, "_baixar", lambda *x, **k: (b"PNG", {}))
        assert c.get("/api/mapa/3/1/1.png").content == b"PNG"
        monkeypatch.setattr(lugares, "_baixar", baixa)
        assert c.get("/api/mapa/3/1/1.png").content == b"PNG"
        assert c.get("/api/mapa/3/9/1.png").status_code == 404


# ============================================================================ vídeos

@pytest.fixture(scope="module")
def filmes(tmp_path_factory):
    ff = localizar_ffmpeg()
    d = tmp_path_factory.mktemp("filmes")
    base = [ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=60", "-f", "lavfi", "-i", "sine=d=60"]
    subprocess.run(base + ["-c:v", "libx264", "-preset", "ultrafast", "-g", "75", "-c:a", "ac3", str(d / "h264.mkv")], check=True)
    subprocess.run(base + ["-c:v", "mpeg4", "-q:v", "5", "-c:a", "mp2", str(d / "antigo.avi")], check=True)
    subprocess.run(base + ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(d / "web.mp4")], check=True)
    return d


@pytest.fixture
def com_filmes(pastas, filmes):
    u = UnidadeDetectada(letra="T", serial="TEST-0001", guid_volume=None, rotulo="HD", sistema_arquivos="NTFS", tipo="interno",
                         tamanho_total=None, livre=None, raiz=str(filmes))
    app = criar_app(pastas, detector=lambda: [u], iniciar_motor=False)
    with TestClient(app) as c:
        con = app.state.estado.con
        un = con.execute("SELECT id FROM unidades").fetchone()
        if un is None:
            c.post("/api/bibliotecas", json={"caminho": str(filmes)})
            un = con.execute("SELECT id FROM unidades").fetchone()
            con.execute("DELETE FROM tarefas")
        ids = {}
        for n, f in enumerate(sorted(filmes.iterdir())):
            i = ids[f.name] = _midia(con, f"v{n}", "2024-01-01T10:00:00", tipo="video", formato=f.suffix[1:].upper(), duracao_ms=60000)
            con.execute("INSERT INTO arquivos (midia_id, unidade_id, caminho_relativo, tamanho, modificado_em, status) "
                        "VALUES (?, ?, ?, ?, 0, 'ok')", (i, un["id"], f.name, f.stat().st_size))
        app.state.estado.motor.atualizar_unidades()
        yield c, ids, app


def _ate_acabar(c, chave, segundos=60):
    fim = time.time() + segundos
    while time.time() < fim:
        e = c.get(f"/api/assistir/{chave}/estado").json()
        if e["completo"] or e["erro"]:
            return e
        time.sleep(0.1)
    raise AssertionError(e)


@pytest.mark.parametrize("nome,modo", [("h264.mkv", "copiar"), ("antigo.avi", "converter")])
def test_video_carrega_ate_100(com_filmes, nome, modo, tmp_path):
    c, ids, app = com_filmes
    f = c.get(f"/api/midias/{ids[nome]}/faixas").json()
    assert f["direto"] is None
    r = c.post(f"/api/midias/{ids[nome]}/carregar", json={"modo": modo, "t": 40}).json()      # começa do meio
    assert abs(r["inicio"] - 40) <= (3.1 if modo == "copiar" else 0.1) and r["ate"] > r["inicio"]
    e = _ate_acabar(c, r["chave"])
    assert e["completo"] and e["fracao"] == 1 and not e["erro"], e
    # pular para qualquer ponto já carregado não prepara nada de novo
    antes = len(e["trechos"])
    for t in (2, 25, 39, 55):
        x = c.post(f"/api/midias/{ids[nome]}/carregar", json={"modo": modo, "t": t}).json()
        assert x["chave"] == r["chave"] and x["inicio"] <= t + 0.05 <= x["ate"] + 0.5
    assert len(c.get(f"/api/assistir/{r['chave']}/estado").json()["trechos"]) == antes
    lista = c.get(r["lista"]).text
    assert "#EXT-X-ENDLIST" in lista and c.get(r["lista"].replace("lista.m3u8", "init.mp4")).status_code == 200
    assert c.get(r["lista"].replace("lista.m3u8", "p00000.m4s")).status_code == 200
    assert c.get(r["lista"].replace("lista.m3u8", "galeria.db")).status_code == 404
    # o tempo do pedaço bate com o do vídeo original
    pasta = app.state.estado.pastas.raiz / "video-temporario" / r["chave"]
    assert pasta.exists()
    c.post("/api/assistir/parar")
    assert c.get(r["lista"]).status_code == 200                       # reabrir é na hora
    app.state.estado.con.execute("UPDATE midias SET trancada = 1 WHERE id = ?", (ids[nome],))
    assert c.get(r["lista"]).status_code == 404                       # trancou: ninguém vê sem a senha
    c.post("/api/assistir/parar")
    assert not pasta.exists()


def test_video_direto_le_o_arquivo_inteiro(com_filmes):
    c, ids, app = com_filmes
    i = ids["web.mp4"]
    assert c.get(f"/api/midias/{i}/faixas").json()["direto"] == f"/api/midias/{i}/original"
    r = c.post(f"/api/midias/{i}/carregar", json={"modo": "direto"}).json()
    assert _ate_acabar(c, r["chave"])["fracao"] == 1
    motor = app.state.estado.motor
    assert motor.tela_cheia()                                         # a IA espera enquanto o vídeo toca
    c.post("/api/assistir/parar")
    assert not motor.tela_cheia()


def test_sem_espaco_no_disco(com_filmes, monkeypatch):
    c, ids, _ = com_filmes
    monkeypatch.setattr(carregar, "FOLGA_DISCO", 10 ** 18)
    assert c.post(f"/api/midias/{ids['h264.mkv']}/carregar", json={"modo": "copiar"}).status_code == 507


# ============================================================================ edição e colagem

def test_edicao_geometria_e_tons():
    img = Image.new("RGB", (400, 200), (40, 60, 80))
    img.paste((250, 10, 10), (0, 0, 100, 100))
    g = edicao.geometria(img, {"girar": 90})
    assert g.size == (200, 400) and g.getpixel((190, 10)) == (250, 10, 10)            # foi para o canto direito de cima
    assert edicao.geometria(img, {"corte": [0, 0, .25, .5]}).size == (100, 100)
    torta = edicao.geometria(Image.new("RGB", (400, 200), "white"), {"endireitar": 10})
    assert min(torta.convert("L").getextrema()) > 200                                 # sem cantos pretos
    assert edicao.tons(img, {}).tobytes() == img.tobytes()
    claro = edicao.tons(img, {"brilho": 50})
    assert claro.getpixel((300, 150))[0] > 40
    pb = edicao.tons(img, {"filtro": "pb"}).getpixel((10, 10))
    assert max(pb) - min(pb) <= 1
    assert edicao.tons(img, {"melhorar": 1, "brilho": "x", "corte": None}).size == img.size


def test_salva_copia_sem_tocar_na_original(com_filmes, tmp_path, filmes, pastas):
    c, _, app = com_filmes
    con = app.state.estado.con
    arq = filmes / "foto.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x0110] = "iPhone 11"
    Image.effect_noise((640, 480), 60).convert("RGB").save(arq, exif=exif)
    antes = arq.read_bytes(), arq.stat().st_mtime_ns
    i = _midia(con, "foto", "2023-05-06T07:08:09", nome_original="foto.jpg")
    un = con.execute("SELECT id FROM unidades").fetchone()[0]
    con.execute("INSERT INTO arquivos (midia_id, unidade_id, caminho_relativo, tamanho, modificado_em, status) VALUES (?, ?, ?, 1, 0, 'ok')",
                (i, un, "foto.jpg"))
    config = carregar_config(pastas)
    config["pasta_criacoes"] = str(tmp_path / "criações")
    salvar_config(pastas, config)
    p = c.post(f"/api/midias/{i}/editar", json={"ajustes": {"melhorar": 1}})
    assert p.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(p.content)).size == (480, 640)
    r = c.post(f"/api/midias/{i}/editar", json={"previa": False, "ajustes": {"corte": [0, 0, .5, .5], "contraste": 20}}).json()
    nova = Image.open(r["arquivo"])
    assert nova.size == (240, 320) and r["nome"] == "foto (editada).jpg"
    e = nova.getexif()
    assert e[0x0112] == 1 and e[0x0110] == "iPhone 11" and e.get_ifd(0x8769)[0x9003] == "2023:05:06 07:08:09"
    assert c.post(f"/api/midias/{i}/editar", json={"previa": False}).json()["nome"] == "foto (editada) (2).jpg"
    assert (arq.read_bytes(), arq.stat().st_mtime_ns) == antes
    con.execute("UPDATE midias SET trancada = 1 WHERE id = ?", (i,))
    assert c.post(f"/api/midias/{i}/editar", json={}).status_code == 404
    arq.unlink()


@pytest.mark.parametrize("modelo", edicao.MODELOS)
@pytest.mark.parametrize("n", [2, 3, 5, 9, 20])
def test_colagem_preenche_tudo(modelo, n):
    prop = [(1.33, .75, 1, 1.78)[k % 4] for k in range(n)]
    for W, H in ((1000, 1000), (900, 1600), (1600, 900)):
        caixas = edicao.disposicao(prop, modelo, W, H)
        assert len(caixas) == n and abs(sum(w * h for _, _, w, h in caixas) - W * H) < 1
        assert all(x > -1e-6 and y > -1e-6 and x + w < W + 1e-3 and y + h < H + 1e-3 and min(w, h) > 40 for x, y, w, h in caixas)
    fotos = [(Image.new("RGB", (int(300 * p), 300), (200, k * 10, 30)), (.5, .5)) for k, p in enumerate(prop)]
    assert edicao.colagem(fotos, modelo, "story", 1, 10, "#102030", 800).size == (450, 800)


def test_motor_atualiza_lugares(pastas):
    con = abrir_banco(pastas)
    _midia(con, 1, "2024-01-10T10:00:00", AN)
    m = Motor(pastas, detector=lambda: [], vigiar_pastas=False)
    m._executar("lugares", {})
    assert con.execute("SELECT cidade FROM lugares").fetchone()[0] == "Artur Nogueira"
