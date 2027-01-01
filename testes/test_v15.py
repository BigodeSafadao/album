"""v0.15.0: aprimorar com IA e recepção de fotos do celular."""

import base64
import hashlib
import socket
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
import uvicorn
from fastapi.testclient import TestClient
from PIL import Image

from galeria import aprimorar
from galeria.banco import abrir_banco, conectar
from galeria.motor import Motor
from galeria.recepcao import conectores, servico
from galeria.recepcao.caixa import Caixa, Recusado, limpar_caminho
from galeria.recepcao.entrada import criar_entrada, rede_privada
from galeria.servidor import criar_app
from testes.test_v14 import _midia, com_filmes, filmes  # noqa: F401


def _foto(pasta, nome="a.jpg", tam=(300, 200), semente=0):
    r = np.random.default_rng(semente)
    a = np.linspace(30, 220, tam[0])[None, :, None] * np.ones((tam[1], 1, 3)) + r.normal(0, 8, (tam[1], tam[0], 3))
    Image.fromarray(a.clip(0, 255).astype("uint8")).save(pasta / nome, quality=80)
    return pasta / nome


# ============================================================================ aprimorar

def test_tamanho_final():
    assert aprimorar.tamanho_final(800, 600) == (3200, 2400)
    assert aprimorar.tamanho_final(2048, 1536) == (4096, 3072)
    assert aprimorar.tamanho_final(6000, 4000) == (6000, 4000)           # nunca diminui


def test_amplia_sem_emendas_e_sem_mudar_as_cores():
    sessao, onde = aprimorar.MOTOR.sessao(False)
    assert onde == "processador"
    x = np.linspace(40, 210, 420)[None, :, None] * np.ones((300, 1, 3))
    img = Image.fromarray(x.astype("uint8"))
    passos = []
    r = np.asarray(aprimorar.ampliar(img, sessao, passos.append)).astype(int)
    assert r.shape == (1200, 1680, 3) and passos[-1] == 1.0
    for bloco in aprimorar.BLOCOS:
        aprimorar.MOTOR.bloco, antes = bloco, aprimorar.MOTOR.bloco
        outra = np.asarray(aprimorar.ampliar(img, sessao)).astype(int)
        aprimorar.MOTOR.bloco = antes
        assert np.abs(outra - r).max() <= 6                              # o tamanho do bloco não muda o resultado
    col = r.mean(axis=(0, 2))
    assert abs(np.diff(col)).max() < 3                                   # a divisa dos blocos (1536) não aparece
    assert np.abs(r[2::4, 2::4] - np.asarray(img)).mean() < 4
    final = aprimorar.aprimorar(img, [(.3, .3, .2, .3)], sessao)
    assert final.size == (1680, 1200)
    parar = threading.Event()
    parar.set()
    with pytest.raises(aprimorar.Cancelado):
        aprimorar.ampliar(img, sessao, parar=parar)


@pytest.fixture
def com_fotos(com_filmes, filmes):  # noqa: F811
    c, _, app = com_filmes
    con = app.state.estado.con
    un = con.execute("SELECT id FROM unidades").fetchone()[0]
    ids = []
    for n in range(3):
        arq = _foto(filmes, f"apr{n}.jpg", semente=n)
        i = _midia(con, f"apr{n}hash", f"2024-01-0{n + 1}T10:00:00", largura=300, altura=200, nome_original=arq.name)
        con.execute("INSERT INTO arquivos (midia_id, unidade_id, caminho_relativo, tamanho, modificado_em, status) VALUES (?, ?, ?, 1, 0, 'ok')",
                    (i, un, arq.name))
        ids.append(i)
    yield c, ids, app, filmes
    for n in range(3):
        (filmes / f"apr{n}.jpg").unlink(missing_ok=True)


def _esperar(f, segundos=40):
    fim = time.time() + segundos
    while time.time() < fim:
        r = f()
        if r:
            return r
        time.sleep(0.05)
    raise AssertionError("demorou demais")


def test_botao_aprimorar(com_fotos, tmp_path, pastas):
    from galeria.config import carregar_config, salvar_config
    c, ids, app, pasta = com_fotos
    antes = (pasta / "apr0.jpg").read_bytes()
    assert c.get(f"/api/midias/{ids[0]}/aprimorada").status_code == 404
    assert c.post(f"/api/midias/{ids[0]}/aprimorar").json()["fase"] in ("fila", "trabalhando")
    assert app.state.estado.motor.tela_cheia()                            # tudo o mais espera
    r = _esperar(lambda: (e := c.get(f"/api/midias/{ids[0]}/aprimorar").json()) and e["fase"] == "pronta" and e)
    assert (r["largura"], r["altura"]) == (1200, 800)
    _esperar(lambda: app.state.estado.motor._foco_ate < time.time() + 61)
    assert app.state.estado.motor.tela_cheia()                            # e ainda espera um pouco depois
    assert c.get(f"/api/midias/{ids[0]}/aprimorada").headers["content-type"] == "image/jpeg"
    assert c.get(f"/api/midias/{ids[0]}/detalhes").json()["aprimorada"]["largura"] == 1200
    assert c.post(f"/api/midias/{ids[0]}/aprimorar").json()["fase"] == "pronta"      # a segunda vez é na hora
    config = carregar_config(pastas)
    config["pasta_criacoes"] = str(tmp_path / "cri")
    salvar_config(pastas, config)
    s = c.post(f"/api/midias/{ids[0]}/aprimorada/salvar").json()
    assert s["nome"] == "apr0 (aprimorada).jpg" and Image.open(s["arquivo"]).size == (1200, 800)
    assert (pasta / "apr0.jpg").read_bytes() == antes
    app.state.estado.con.execute("UPDATE midias SET trancada = 1 WHERE id = ?", (ids[0],))
    assert c.get(f"/api/midias/{ids[0]}/aprimorada").status_code == 404
    assert c.delete("/api/aprimorar").json()["feitas"] == 0


def test_segundo_plano_em_ordem_e_cede_a_vez(com_fotos, monkeypatch):
    c, ids, app, pasta = com_fotos
    c.patch("/api/aprimorar", json={"segundo_plano": True})                          # vem desligado de fábrica
    e = app.state.estado
    con, motor = e.con, e.motor
    for i in ids:
        con.execute("INSERT INTO ia_vetores (midia_id, modelo, vetor) VALUES (?, 'm', x'00')", (i,))
    con.execute("INSERT INTO textos (midia_id, modelo, texto) VALUES (?, 'm', ?)", (ids[1], "contrato de prestação de serviços entre"))
    un = [r[0] for r in con.execute("SELECT id FROM unidades")]
    assert [r["id"] for r in aprimorar.pendentes(con, un)] == [ids[0], ids[2]]       # a que tem texto fica de fora
    con.execute("UPDATE midias SET largura = 4032, altura = 3024 WHERE id = ?", (ids[0],))
    assert [r["id"] for r in aprimorar.pendentes(con, un)] == [ids[2], ids[0]]       # as que ganham mais, antes
    con.execute("UPDATE midias SET largura = 300, altura = 200 WHERE id = ?", (ids[0],))
    motor.janela_aberta = lambda: True
    motor._executar("aprimorar", {})
    assert con.execute("SELECT COUNT(*) FROM aprimoradas").fetchone()[0] == 0        # janela aberta: não mexe
    motor.janela_aberta = lambda: False
    assert not motor.em_segundo_plano()
    motor._sem_janela_desde = time.time() - 30
    motor._executar("aprimorar", {})
    assert [r[0] for r in con.execute("SELECT midia_id FROM aprimoradas WHERE erro IS NULL ORDER BY feita_em, midia_id")] == [ids[0], ids[2]]
    # sem espaço combinado: para sem erro
    con.execute("DELETE FROM aprimoradas")
    monkeypatch.setattr(aprimorar, "FOLGA_DISCO", 10 ** 18)
    motor._executar("aprimorar", {})
    assert con.execute("SELECT COUNT(*) FROM aprimoradas").fetchone()[0] == 0 and motor._aprimorar_cheio


def test_placa_escolhida_so_se_for_mais_rapida(monkeypatch):
    import onnxruntime as ort
    m = aprimorar._Motor()
    monkeypatch.setattr(ort, "get_available_providers", lambda: ["DmlExecutionProvider", "CPUExecutionProvider"])
    monkeypatch.setattr(m, "_abrir", lambda placa, devagar, fios=None: "P" if placa else "C")
    for tp, tc, certo in ((.1, 1, "placa de vídeo"), (2, 1, "processador"), (float("inf"), 1, "processador")):
        m.placa, m.sessoes = None, {}
        monkeypatch.setattr(m, "_tempo", lambda s, tp=tp, tc=tc: tp if s == "P" else tc)
        assert m.sessao(True)[1] == certo
    m.placa, m.sessoes = None, {}
    m.fios = 2
    assert m.sessao(False)[1] == "processador"


# ============================================================================ recepção: a caixa e a porta

@pytest.fixture
def porta(tmp_path):
    cx = Caixa(tmp_path / "caixa")
    a, d = cx.criar_aparelho("iPhone do Zé"), cx.criar_aparelho("PC", "dono")
    with TestClient(criar_entrada(cx)) as c:
        yield SimpleNamespace(c=c, cx=cx, a={"Authorization": "Bearer " + a["chave"]}, d={"Authorization": "Bearer " + d["chave"]}, chave=a["chave"])
    cx.fechar()


def test_caminhos_perigosos():
    assert limpar_caminho("../../etc/x.jpg") == "etc/x.jpg"
    assert limpar_caminho("C:\\Windows\\..\\a.jpg") == "C/Windows/a.jpg"
    assert limpar_caminho("/DCIM/./IMG_1.HEIC") == "DCIM/IMG_1.HEIC"


def test_precisa_da_chave_e_o_celular_so_envia(porta):
    c = porta.c
    assert c.get("/").status_code == 200 and porta.chave not in c.get("/").text
    for m, u in (("GET", "/v1/ola"), ("POST", "/v1/foto?nome=a.jpg"), ("PROPFIND", "/dav/"), ("PUT", "/dav/a.jpg"), ("GET", "/v1/caixa")):
        assert c.request(m, u).status_code == 401, u
    assert c.get("/v1/ola", headers=porta.a).json()["aparelho"] == "iPhone do Zé"
    assert c.post("/v1/foto?nome=a.jpg", headers=porta.a, content=b"x" * 50).json()["pronto"]
    i = porta.cx.prontos()[0]["id"]
    assert c.get("/v1/caixa", headers=porta.a).status_code == 401          # a chave do celular não lê nada
    assert c.get(f"/v1/caixa/{i}", headers=porta.a).status_code == 401
    assert c.get("/dav/a.jpg", headers=porta.a).status_code == 403
    assert c.request("DELETE", "/dav/a.jpg", headers=porta.a).status_code == 403
    assert c.post("/v1/foto?nome=virus.exe", headers=porta.a, content=b"x").status_code == 415
    for u in ("/api/midias", "/api/saude", "/web/", "/docs", "/openapi.json"):
        assert c.get(u, headers=porta.a).status_code == 404                # nada do álbum por esta porta


def test_chave_errada_demais_bloqueia(porta):
    for _ in range(12):
        assert porta.c.get("/v1/ola", headers={"Authorization": "Bearer errada"}).status_code == 401
    assert porta.c.get("/v1/ola", headers=porta.a).status_code == 429


def test_internet_so_com_https(porta):
    assert rede_privada("192.168.0.9") and rede_privada("100.100.1.2") and rede_privada("::ffff:10.0.0.1") and not rede_privada("8.8.8.8")
    t = {**porta.a, "X-Forwarded-For": "200.1.2.3"}
    assert porta.c.get("/v1/ola", headers={**t, "X-Forwarded-Proto": "http"}).status_code == 403
    assert porta.c.get("/v1/ola", headers=t).status_code == 403
    assert porta.c.get("/v1/ola", headers={**t, "X-Forwarded-Proto": "https"}).status_code == 200
    with TestClient(criar_entrada(porta.cx), client=("200.1.2.3", 5)) as fora:       # direto da internet, mentindo no cabeçalho
        assert fora.get("/v1/ola", headers={**porta.a, "X-Forwarded-Proto": "https"}).status_code == 403


def test_envio_em_pedacos_continua_de_onde_parou(porta):
    c, dados = porta.c, bytes(range(256)) * 40
    sha = hashlib.sha256(dados).hexdigest()
    abre = lambda s=sha: c.post("/v1/envios", headers=porta.a, json={"nome": "DCIM/v.mov", "tamanho": len(dados), "sha256": s}).json()  # noqa: E731
    e = abre()
    assert c.put(f"/v1/envios/{e['id']}?inicio=0", headers=porta.a, content=dados[:4000]).json() == {"id": e["id"], "recebido": 4000, "pronto": False}
    assert abre() == {"id": e["id"], "recebido": 4000, "pronto": False}
    assert c.put(f"/v1/envios/{e['id']}?inicio=100", headers=porta.a, content=b"x").status_code == 409
    assert c.put(f"/v1/envios/{e['id']}?inicio=4000", headers=porta.a, content=dados[4000:] + b"sobra").status_code == 413
    assert abre()["recebido"] in (4000, len(dados))
    r = abre()
    if r["recebido"] < len(dados):
        assert c.put(f"/v1/envios/{r['id']}?inicio={r['recebido']}", headers=porta.a, content=dados[r["recebido"]:]).json()["pronto"]
    assert abre()["ja_tinha"]
    assert c.post("/v1/conferir", headers=porta.a, json={"arquivos": [{"nome": "DCIM/v.mov", "tamanho": len(dados)}, {"nome": "b.jpg", "tamanho": 1}]}).json() == {"faltam": [1]}
    x = c.post("/v1/envios", headers=porta.a, json={"nome": "z.jpg", "tamanho": 3, "sha256": "0" * 64}).json()
    assert c.put(f"/v1/envios/{x['id']}", headers=porta.a, content=b"abc").status_code == 422      # chegou corrompido


def test_webdav_como_o_photosync(porta):
    c = porta.c
    b = {"Authorization": "Basic " + base64.b64encode(b"qualquer:" + porta.chave.encode()).decode()}
    assert c.request("OPTIONS", "/dav/").headers["DAV"] == "1"
    assert c.request("MKCOL", "/dav/iPhone/", headers=b).status_code == 201
    assert c.request("MKCOL", "/dav/iPhone/", headers=b).status_code == 405
    assert c.put("/dav/iPhone/IMG%200001.HEIC.jpg", headers=b, content=b"foto").status_code == 201
    x = c.request("PROPFIND", "/dav/iPhone/", headers={**b, "Depth": "1"})
    assert x.status_code == 207 and "IMG%200001" in x.text and "<D:getcontentlength>4<" in x.text
    assert c.request("PROPFIND", "/dav/nada/", headers=b).status_code == 404
    assert c.request("MOVE", "/dav/iPhone/IMG%200001.HEIC.jpg", headers={**b, "Destination": "http://x/dav/iPhone/IMG_1.jpg"}).status_code == 201
    assert porta.cx.prontos()[0]["caminho"] == "iPhone/IMG_1.jpg"
    assert c.put("/dav/iPhone/IMG_1.AAE", headers=b, content=b"<xml/>").status_code == 201 and len(porta.cx.prontos()) == 1


def test_remover_aparelho_corta_na_hora(porta):
    porta.cx.remover_aparelho(1)
    assert porta.c.get("/v1/ola", headers=porta.a).status_code == 401
    with pytest.raises(Recusado):
        porta.cx.criar_aparelho("  ")


# ============================================================================ recepção dentro do app

def _porta_livre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def app_com_pasta(com_filmes, filmes, pastas, monkeypatch):  # noqa: F811
    c, _, app = com_filmes
    c.patch("/api/recepcao", json={"ligada": False})
    from galeria.config import carregar_config, salvar_config
    config = carregar_config(pastas)
    config["pasta_importacao"] = str(filmes / "celular")
    salvar_config(pastas, config)
    monkeypatch.setattr(servico, "INTERVALO", 0.3)
    yield c, app, filmes / "celular"
    import shutil
    shutil.rmtree(filmes / "celular", ignore_errors=True)


def test_vem_desligada(pastas):
    with TestClient(criar_app(pastas, detector=lambda: [], iniciar_motor=False)) as c:
        r = c.get("/api/recepcao").json()
        assert not r["ligada"] and not r["no_ar"] and r["conectores"] == [] and r["aparelhos"] == []
        assert [t["tipo"] for t in r["tipos"]] == ["mini_servidor", "pasta", "webdav"]
        assert not (pastas.raiz / "recepcao").exists()                     # nem cria arquivos
        assert c.app.state.estado is not None


def test_do_celular_ate_o_album(app_com_pasta, tmp_path):
    import urllib.request
    c, app, destino = app_com_pasta
    p = _porta_livre()
    r = c.patch("/api/recepcao", json={"ligada": True, "porta": p}).json()
    assert r["no_ar"] and r["alcance"] == "pc"
    chave = c.post("/api/recepcao/aparelhos", json={"nome": "iPhone"}).json()["chave"]
    assert chave not in c.get("/api/recepcao").text
    foto = _foto(tmp_path, "IMG_7.jpg").read_bytes()
    req = urllib.request.Request(f"http://127.0.0.1:{p}/v1/foto?nome=IMG_7.jpg", data=foto, method="POST", headers={"Authorization": "Bearer " + chave})
    for tentativa in range(50):
        try:
            urllib.request.urlopen(req).read()
            break
        except OSError:
            time.sleep(0.1)
    arq = _esperar(lambda: list(destino.rglob("IMG_7*.jpg")), 15)
    assert arq[0].read_bytes() == foto and arq[0].parts[-4] == "iPhone"
    _esperar(lambda: c.get("/api/recepcao").json()["caixa"]["esperando"] == 0, 10)          # a caixa esvazia
    c.patch("/api/recepcao", json={"ligada": False})
    with pytest.raises(OSError):
        urllib.request.urlopen(req, timeout=2)


def test_mini_servidor_a_parte(app_com_pasta, tmp_path):
    """O mesmo código rodando noutro lugar: o app busca, confere, guarda, e o servidor apaga a cópia dele."""
    c, app, destino = app_com_pasta
    cx = Caixa(tmp_path / "longe")
    cel, dono = cx.criar_aparelho("Galaxy"), cx.criar_aparelho("PC", "dono")
    p = _porta_livre()
    srv = uvicorn.Server(uvicorn.Config(criar_entrada(cx), host="127.0.0.1", port=p, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    _esperar(lambda: srv.started, 10)
    with TestClient(criar_entrada(cx)) as fone:
        foto = _foto(tmp_path, "g.jpg").read_bytes()
        fone.post("/v1/foto?nome=g.jpg", headers={"Authorization": "Bearer " + cel["chave"]}, content=foto)
    u = f"http://127.0.0.1:{p}"
    ruim = c.post("/api/recepcao/conectores", json={"tipo": "mini_servidor", "ligado": True, "dados": {"endereco": u, "chave": cel["chave"]}})
    assert ruim.status_code == 409 and "chave" in ruim.json()["detail"]
    r = c.post("/api/recepcao/conectores", json={"tipo": "mini_servidor", "ligado": True, "dados": {"endereco": u, "chave": dono["chave"]}})
    assert r.status_code == 200 and dono["chave"] not in r.text
    arq = _esperar(lambda: list(destino.rglob("g*.jpg")), 15)
    assert arq[0].read_bytes() == foto
    _esperar(lambda: cx.resumo() == {"esperando": 0, "bytes": 0, "pela_metade": 0, "entregues": 1}, 10)
    c.delete("/api/recepcao/conectores/1")
    srv.should_exit = True


def test_pasta_sincronizada_copia_uma_vez_e_nao_apaga(app_com_pasta, tmp_path):
    import os
    c, app, destino = app_com_pasta
    nuvem = tmp_path / "OneDrive" / "Camera"
    nuvem.mkdir(parents=True)
    f = _foto(nuvem, "n.jpg")
    assert conectores.Pasta({"pasta": str(nuvem)}).listar() == []           # ainda pode estar chegando
    os.utime(f, (time.time() - 300,) * 2)
    (nuvem / "nota.txt").write_text("x")
    c.post("/api/recepcao/conectores", json={"tipo": "pasta", "ligado": True, "dados": {"pasta": str(nuvem), "aparelho": "Moto"}})
    _esperar(lambda: list(destino.rglob("n*.jpg")), 15)
    time.sleep(1)
    assert len(list(destino.rglob("n*.jpg"))) == 1 and f.exists()
    ruim = c.post("/api/recepcao/conectores", json={"tipo": "pasta", "ligado": True, "dados": {"pasta": "/nao/existe"}})
    assert ruim.status_code == 409
    c.delete("/api/recepcao/conectores/1")


def test_webdav_de_fora(porta):
    """O leitor WebDAV conversando com um servidor WebDAV de verdade (o nosso)."""
    p = _porta_livre()
    srv = uvicorn.Server(uvicorn.Config(criar_entrada(porta.cx), host="127.0.0.1", port=p, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    _esperar(lambda: srv.started, 10)
    porta.c.put("/dav/A%20B/x.jpg", headers=porta.a, content=b"12345")
    w = conectores.WebDAV({"endereco": f"http://127.0.0.1:{p}/dav", "usuario": "u", "senha": porta.chave})
    assert [(i.nome, i.tamanho) for i in w.listar()] == [("A B/x.jpg", 5)]
    with pytest.raises(conectores.Falhou):
        conectores.WebDAV({"endereco": f"http://127.0.0.1:{p}/dav", "usuario": "u", "senha": "errada"}).listar()
    with pytest.raises(conectores.Falhou):
        conectores.WebDAV({"endereco": "http://nuvem.exemplo.com/x"}).listar()      # sem https pela internet, não
    srv.should_exit = True


def test_mini_servidor_pela_linha_de_comando(tmp_path):
    import os
    import subprocess
    import sys
    import urllib.request
    from pathlib import Path
    raiz, p = Path(__file__).resolve().parent.parent, _porta_livre()
    amb = {**os.environ, "ALBUM_CAIXA": str(tmp_path / "cx"), "ALBUM_PORTA": str(p), "PYTHONIOENCODING": "utf-8"}
    cmd = [sys.executable, str(raiz / "mini-servidor" / "servir.py")]
    chave = subprocess.run(cmd + ["aparelho", "iPhone"], env=amb, capture_output=True, text=True, encoding="utf-8", check=True).stdout.split()[-1]
    srv = subprocess.Popen(cmd, env=amb, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{p}/v1/ola", headers={"Authorization": "Bearer " + chave})

        def ola():
            try:
                return urllib.request.urlopen(req, timeout=2).read()
            except OSError:
                return None
        assert b"iPhone" in _esperar(ola, 20)
    finally:
        srv.kill()
        srv.wait()
