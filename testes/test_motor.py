"""O motor em segundo plano: fila, pausa, retomada, HD conectando/desconectando, vigia de pastas."""

import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from galeria import motor as motor_mod
from galeria.banco import abrir_banco
from galeria.motor import Motor
from galeria.servidor import criar_app
from galeria.unidades import cadastrar_unidade


OK_ESPERADOS = 26  # biblioteca de teste: 31 arquivos - 2 com erro - 3 ignorados


def esperar(condicao, limite=60.0):
    fim = time.time() + limite
    while time.time() < fim:
        if condicao():
            return True
        time.sleep(0.2)
    return False


def ocioso(m: Motor) -> bool:
    e = m.estado()
    return e["tarefas_na_fila"] == 0 and e["arquivos_pendentes"] == 0 and e["tarefa"] is None


@pytest.fixture
def motor_rapido(monkeypatch):
    monkeypatch.setattr(motor_mod, "INTERVALO_MONITOR", 0.3)
    monkeypatch.setattr(motor_mod, "ESPERA_VIGIA", 0.5)


def criar_biblioteca(pastas, detector):
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, detector.unidade, "HD de teste")
    bid = con.execute(
        "INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'Teste')", (uid,)
    ).lastrowid
    con.close()
    return bid


def test_motor_processa_sozinho(pastas, unidade_teste, exiftool, motor_rapido):
    criar_biblioteca(pastas, unidade_teste)
    m = Motor(pastas, detector=unidade_teste, vigiar_pastas=False)
    m.iniciar()
    try:
        assert esperar(lambda: ocioso(m) and m.con.execute("SELECT COUNT(*) FROM midias").fetchone()[0] > 0, 120)
        assert m.con.execute("SELECT COUNT(*) FROM arquivos WHERE status = 'ok'").fetchone()[0] == OK_ESPERADOS
    finally:
        m.encerrar()


def test_tarefa_interrompida_volta_para_a_fila(pastas, unidade_teste):
    bid = criar_biblioteca(pastas, unidade_teste)
    con = abrir_banco(pastas)
    con.execute("INSERT INTO tarefas (tipo, dados, status) VALUES ('varrer_biblioteca', ?, 'rodando')",
                (f'{{"biblioteca_id": {bid}}}',))
    con.close()
    m = Motor(pastas, detector=unidade_teste, vigiar_pastas=False)
    try:
        assert m.con.execute("SELECT status FROM tarefas").fetchone()[0] == "pendente"
    finally:
        m.encerrar()


def test_pausar_e_retomar(pastas, unidade_teste, exiftool, motor_rapido):
    criar_biblioteca(pastas, unidade_teste)
    m = Motor(pastas, detector=unidade_teste, vigiar_pastas=False)
    m.pausar()
    m.iniciar()
    try:
        time.sleep(1.5)
        assert m.con.execute("SELECT COUNT(*) FROM midias").fetchone()[0] == 0
        assert m.estado()["pausado"] is True
        m.retomar()
        assert esperar(lambda: ocioso(m) and m.con.execute("SELECT COUNT(*) FROM midias").fetchone()[0] > 0, 120)
    finally:
        m.encerrar()


def test_hd_que_volta_e_varrido_de_novo(pastas, unidade_teste, exiftool, motor_rapido):
    criar_biblioteca(pastas, unidade_teste)
    unidade_teste.estado["conectada"] = False
    m = Motor(pastas, detector=unidade_teste, vigiar_pastas=False)
    m.iniciar()
    try:
        time.sleep(1.0)
        assert m.con.execute("SELECT COUNT(*) FROM arquivos").fetchone()[0] == 0
        unidade_teste.estado["conectada"] = True
        assert esperar(lambda: m.con.execute("SELECT COUNT(*) FROM arquivos WHERE status='ok'").fetchone()[0] == OK_ESPERADOS)
        unidade_teste.estado["conectada"] = False
        time.sleep(1.0)
        assert m.con.execute("SELECT COUNT(*) FROM arquivos WHERE status='ausente'").fetchone()[0] == 0
        assert m.con.execute("SELECT conectada FROM unidades").fetchone()[0] == 0
    finally:
        m.encerrar()


def test_vigia_percebe_foto_nova(pastas, unidade_teste, exiftool, motor_rapido):
    criar_biblioteca(pastas, unidade_teste)
    m = Motor(pastas, detector=unidade_teste, vigiar_pastas=True)
    m.iniciar()
    try:
        assert esperar(lambda: ocioso(m) and m.con.execute("SELECT COUNT(*) FROM midias").fetchone()[0] > 0, 120)
        raiz = Path(unidade_teste.unidade.raiz)
        (raiz / "novas").mkdir()
        shutil.copyfile(raiz / "camera" / "IMG_20200101_000000.jpg", raiz / "novas" / "IMG_20990101_x.jpg")
        shutil.copyfile(raiz / "prints" / "Screenshot_20231105-142233_WhatsApp.png",
                        raiz / "novas" / "Screenshot_20240909-101010.png")
        ok = esperar(lambda: m.con.execute(
            "SELECT COUNT(*) FROM arquivos WHERE caminho_relativo LIKE 'novas/%' AND status = 'ok'"
        ).fetchone()[0] == 2, limite=30)
        assert ok, "o vigia não percebeu os arquivos novos"
    finally:
        m.encerrar()


def test_api_de_bibliotecas(pastas, unidade_teste, exiftool, motor_rapido):
    raiz = unidade_teste.unidade.raiz
    with TestClient(criar_app(pastas, detector=unidade_teste, iniciar_motor=True)) as c:
        r = c.post("/api/bibliotecas", json={"caminho": str(Path(raiz) / "camera"), "nome": "Câmera"})
        assert r.status_code == 200, r.text
        assert c.post("/api/bibliotecas", json={"caminho": str(Path(raiz) / "camera")}).status_code == 409
        assert c.post("/api/bibliotecas", json={"caminho": raiz}).status_code == 409
        assert c.post("/api/bibliotecas", json={"caminho": str(Path(raiz) / "nao-existe")}).status_code == 400
        bib_id = r.json()["id"]

        # camera/ tem 6 fotos; o DNG fica empilhado atrás do JPG, então a tela mostra 5.
        assert esperar(lambda: c.get("/api/midias/resumo").json()["por_tipo"].get("foto") == 6)
        assert esperar(lambda: len(c.get("/api/midias").json()) == 5)
        midias = c.get("/api/midias").json()
        assert all(x["caminho"].startswith("camera/") for x in midias)
        ids = sorted(x["id"] for x in midias)

        assert c.get("/api/bibliotecas").json()[0]["arquivos"]["ok"] == 6
        assert c.get("/api/motor/estado").json()["exiftool_ok"] is True
        assert len(c.get("/api/explorar").json()["pastas"]) == 1
        assert any(p["nome"] == "camera" for p in c.get("/api/explorar", params={"caminho": raiz}).json()["pastas"])

        # Remover a biblioteca não apaga nada do disco e guarda as mídias.
        assert c.delete(f"/api/bibliotecas/{bib_id}").status_code == 200
        assert (Path(raiz) / "camera" / "natal na casa da vó.jpg").exists()
        assert c.get("/api/midias").json() == []

        # Voltar com a pasta traz as MESMAS mídias de volta.
        c.post("/api/bibliotecas", json={"caminho": str(Path(raiz) / "camera")})
        assert esperar(lambda: len(c.get("/api/midias").json()) == 5)
        assert sorted(x["id"] for x in c.get("/api/midias").json()) == ids
