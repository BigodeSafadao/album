"""Vários HDs no álbum (disco inteiro, tirar um disco), lixeira automática e backup organizado."""

import hashlib
import os
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from galeria import geracao, motor as motor_mod
from galeria.backup import MARCA, limpar_nome
from galeria.banco import abrir_banco
from galeria.config import carregar_config, salvar_config
from galeria.servidor import criar_app
from galeria.unidades import UnidadeDetectada, cadastrar_unidade
from galeria.varredura import processar_pendentes, varrer_biblioteca
from testes.test_organizacao import _ids_por_nome, _total


def _sha(caminho) -> str:
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


@pytest.fixture
def dois_hds(pastas, unidade_teste, exiftool, tmp_path):
    """O HD de teste (com fotos, já lido) e um HD vazio para backup."""
    hd_backup = tmp_path / "HD de backup"
    hd_backup.mkdir()
    b = UnidadeDetectada(letra="B", serial="BKP-0002", guid_volume=None, rotulo="HD de backup",
                         sistema_arquivos="NTFS", tipo="removivel", tamanho_total=None, livre=None,
                         raiz=str(hd_backup))
    conectados = {"B": True}

    def detector():
        return unidade_teste() + ([b] if conectados["B"] else [])

    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, unidade_teste.unidade, "HD de teste")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'Teste')",
                      (uid,)).lastrowid
    varrer_biblioteca(con, bid, unidade_teste.unidade.raiz)
    processar_pendentes(con, exiftool, {uid: unidade_teste.unidade.raiz})
    geracao.agrupar(con)
    con.close()
    with TestClient(criar_app(pastas, detector=detector, iniciar_motor=False)) as c:
        c.hd_backup = hd_backup
        c.conectados = conectados
        yield c


def _esperar_backup(c, segundos=60):
    fim = time.time() + segundos
    while time.time() < fim:
        e = c.get("/api/backup/estado").json()
        if not e["rodando"]:
            return e
        time.sleep(0.1)
    raise AssertionError("o backup não terminou")


def test_limpar_nome_para_o_windows():
    assert limpar_nome('Black Lagoon: "Ep" 1?.mkv') == "Black Lagoon Ep 1.mkv"
    assert limpar_nome("CON.jpg") == "_CON.jpg" and limpar_nome("foto. ") == "foto"
    assert limpar_nome("") == "sem nome" and len(limpar_nome("a" * 300 + ".jpeg")) == 120


def test_backup_organizado_em_outro_disco(dois_hds, pastas):
    c = dois_hds
    total_antes = c.get("/api/linha/meses").json()["total"]
    copias_antes = c.get("/api/copias/resumo").json()
    d = c.get("/api/backup/destinos").json()
    discos = {x["serial"]: x for x in d["discos"]}
    assert discos["BKP-0002"].get("recomendado") and discos["BKP-0002"]["originais"] == 0
    assert discos["TEST-0001"]["originais"] > 0

    # Uma foto na lixeira fica fora do backup.
    lixo = _ids_por_nome(c, "fotos")
    um = next(iter(lixo.values()))
    c.post("/api/midias/acao", json={"ids": [um], "acao": "lixeira"})

    plano = c.post("/api/backup/plano", json={"serial": "BKP-0002"}).json()
    assert plano["a_copiar"] > 0 and plano["ja_no_backup"] == 0 and plano["cabe"]
    assert plano["no_mesmo_disco"] == 0 and plano["destino"].endswith("Backup Álbum")
    assert {x["categoria"] for x in plano["por_categoria"]} <= {"Fotos", "Vídeos", "Capturas de tela", "WhatsApp",
                                                                "Da internet", "Séries"}

    c.post("/api/backup/iniciar", json={"serial": "BKP-0002"})
    e = _esperar_backup(c)
    assert e["fase"] == "pronto" and e["quantos_erros"] == 0 and e["feitos"] == plano["a_copiar"]

    raiz = c.hd_backup / "Backup Álbum"
    assert (raiz / MARCA).exists() and (raiz / "LEIA-ME.txt").exists()
    con = abrir_banco(pastas)
    copias = con.execute("""SELECT a.caminho_relativo, m.hash, m.id FROM arquivos a JOIN midias m ON m.id = a.midia_id
                            WHERE a.backup_id IS NOT NULL""").fetchall()
    assert len(copias) == plano["a_copiar"]
    for r in copias:
        partes = r["caminho_relativo"].split("/")
        assert partes[0] == "Backup Álbum" and partes[1] in plano_categorias(plano)
        arquivo = c.hd_backup.joinpath(*partes)
        assert _sha(arquivo) == r["hash"]          # cópia exata
    assert um not in {r["id"] for r in copias}       # a da lixeira ficou de fora
    assert not list(raiz.rglob("*.parcial"))
    con.close()

    # As cópias protegem (mapa de backup) mas não duplicam nada na tela nem viram "cópias repetidas".
    assert c.get("/api/linha/meses").json()["total"] == total_antes - 1
    assert c.get("/api/backup/mapa").json()["sem_backup"] == 0
    assert c.get("/api/copias/resumo").json()["mesmo_hd"] == copias_antes["mesmo_hd"]
    dest = c.get("/api/backup/destinos").json()["destinos"]
    assert len(dest) == 1 and dest[0]["copias"] == plano["a_copiar"] and dest[0]["ultimo_resumo"]["copiados"]

    # Rodar de novo não copia nada; se uma cópia some do disco de backup, ela é refeita.
    de_novo = c.post("/api/backup/plano", json={"serial": "BKP-0002"}).json()
    assert de_novo["a_copiar"] == 0 and de_novo["ja_no_backup"] == plano["a_copiar"]
    alguma = next(raiz.rglob("*.jpg"))
    alguma.unlink()
    faltou = c.post("/api/backup/plano", json={"serial": "BKP-0002"}).json()
    assert faltou["copias_sumidas"] == 1 and faltou["a_copiar"] == 1
    c.post("/api/backup/iniciar", json={"serial": "BKP-0002"})
    assert _esperar_backup(c)["fase"] == "pronto" and alguma.exists()

    # Backup no mesmo disco das fotos não protege nada: o app não copia para lá.
    mesmo = c.post("/api/backup/plano", json={"serial": "TEST-0001"}).json()
    assert mesmo["a_copiar"] == 0 and mesmo["no_mesmo_disco"] == mesmo["total"]


def plano_categorias(plano):
    return {x["categoria"] for x in plano["por_categoria"]}


def test_backup_nao_vira_foto_nova_e_tirar_disco_do_album(dois_hds, pastas):
    c = dois_hds
    c.post("/api/backup/iniciar", json={"serial": "BKP-0002"})
    assert _esperar_backup(c)["fase"] == "pronto"
    total = c.get("/api/linha/meses").json()["total"]

    # O disco de backup inteiro entra no álbum: a pasta do backup é pulada (marca), nada duplica.
    r = c.post("/api/unidades/BKP-0002/disco-inteiro").json()
    con = abrir_banco(pastas)
    varrer_biblioteca(con, r["id"], str(c.hd_backup))
    assert con.execute("SELECT COUNT(*) FROM arquivos WHERE biblioteca_id = ?", (r["id"],)).fetchone()[0] == 0
    con.close()
    assert c.get("/api/linha/meses").json()["total"] == total

    unidades = {u["serial"]: u for u in c.get("/api/unidades").json()}
    assert unidades["BKP-0002"]["disco_inteiro"] and unidades["BKP-0002"]["copias_backup"] > 0
    assert unidades["TEST-0001"]["fotos"] == unidades["TEST-0001"]["so_aqui"] > 0

    # Tirar o HD de teste do álbum: as fotos dele somem (mesmo com backup); nada é apagado do HD.
    plano = c.post("/api/unidades/TEST-0001/tirar-do-album", json={}).json()
    assert plano["somem"] == unidades["TEST-0001"]["so_aqui"] and plano["pastas"] == ["Teste"]
    arquivos_no_hd = sorted(p for p in Path(unidades_raiz(c)).rglob("*") if p.is_file())
    c.post("/api/unidades/TEST-0001/tirar-do-album", json={"confirmar": True})
    assert c.get("/api/linha/meses").json()["total"] == 0
    assert sorted(p for p in Path(unidades_raiz(c)).rglob("*") if p.is_file()) == arquivos_no_hd
    # O disco de backup continua no álbum, e a Limpeza vê as fotos que ficaram só no backup.
    assert [b["nome"] for b in c.get("/api/bibliotecas").json()] == ["HD de backup (B:)"]
    assert c.get("/api/limpeza/resumo").json()["orfas"]["midias"] > 0


def unidades_raiz(c):
    return next(u for u in c.app.state.estado.detector() if u.serial == "TEST-0001").raiz


def test_disco_inteiro_junta_as_pastas_que_ja_estavam(cliente_pastas):
    c, pastas = cliente_pastas
    antes = {b["nome"]: b for b in c.get("/api/bibliotecas").json()}
    assert set(antes) == {"camera", "prints"}
    ids = _ids_por_nome(c, "fotos")
    fav = next(iter(ids.values()))
    c.post("/api/midias/acao", json={"ids": [fav], "acao": "favoritar"})
    total = _total(c, "fotos")

    r = c.post("/api/unidades/TEST-0001/disco-inteiro").json()
    assert sorted(r["juntou"]) == ["camera", "prints"]
    bibs = c.get("/api/bibliotecas").json()
    assert len(bibs) == 1 and bibs[0]["caminho_relativo"] == "" and bibs[0]["pastas_excluidas"] == ["camera/fora"]
    assert _total(c, "fotos") == total and _total(c, "favoritos") == 1
    assert c.post("/api/unidades/TEST-0001/disco-inteiro").status_code == 409


@pytest.fixture
def cliente_pastas(pastas, unidade_teste, exiftool):
    """Duas pastas do mesmo HD no álbum (uma com uma subpasta excluída)."""
    raiz = Path(unidade_teste.unidade.raiz)
    (raiz / "camera" / "fora").mkdir()
    shutil.copy2(raiz / "camera" / "IMG_20200101_000000.jpg", raiz / "camera" / "fora" / "escondida.jpg")
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, unidade_teste.unidade, "HD de teste")
    for nome, padroes in (("camera", '["fora/**"]'), ("prints", "[]")):
        con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome, padroes_exclusao) "
                    "VALUES (?, ?, ?, ?)", (uid, nome, nome, padroes))
    con.close()
    with TestClient(criar_app(pastas, detector=unidade_teste, iniciar_motor=False)) as c:
        con = abrir_banco(pastas)
        for b in con.execute("SELECT id FROM bibliotecas").fetchall():
            varrer_biblioteca(con, b["id"], str(raiz))
        processar_pendentes(con, exiftool, {uid: str(raiz)})
        con.close()
        yield c, pastas


def test_lixeira_automatica_depois_de_30_dias(dois_hds, pastas, monkeypatch, tmp_path):
    c = dois_hds
    mandados = []
    lixeira = tmp_path / "Lixeira do Windows"
    lixeira.mkdir()

    def mandar(caminho):
        mandados.append(caminho)
        shutil.move(caminho, lixeira / f"{len(mandados)}-{Path(caminho).name}")
    monkeypatch.setattr(motor_mod, "mandar_para_lixeira", mandar)

    ids = list(_ids_por_nome(c, "fotos").values())
    velha, nova = ids[0], ids[1]
    c.post("/api/midias/acao", json={"ids": [velha, nova], "acao": "lixeira"})
    con = abrir_banco(pastas)
    con.execute("UPDATE midias SET na_lixeira_em = datetime('now', 'localtime', '-31 days') WHERE id = ?", (velha,))
    con.execute("UPDATE midias SET na_lixeira_em = datetime('now', 'localtime', '-29 days') WHERE id = ?", (nova,))
    con.close()
    motor = c.app.state.estado.motor

    # Desligado (0 dias): nada acontece.
    config = carregar_config(pastas)
    salvar_config(pastas, {**config, "lixeira_dias": 0})
    motor._executar("lixeira_automatica", {})
    assert not mandados

    salvar_config(pastas, {**config, "lixeira_dias": 30})
    motor._executar("lixeira_automatica", {})
    assert len(mandados) >= 1 and all(os.path.exists(lixeira / f"{i + 1}-{Path(m).name}") for i, m in enumerate(mandados))
    con = abrir_banco(pastas)
    assert con.execute("SELECT COUNT(*) FROM midias WHERE id = ?", (velha,)).fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM midias WHERE id = ?", (nova,)).fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM exclusoes").fetchone()[0] >= 1
    con.close()


def test_vigia_nao_le_a_pasta_do_backup(dois_hds, pastas):
    """O Windows avisa que apareceram arquivos na pasta do backup: o vigia não pode tratá-los como fotos novas."""
    from galeria.varredura import atualizar_caminhos
    c = dois_hds
    c.post("/api/unidades/BKP-0002/disco-inteiro")
    c.post("/api/backup/iniciar", json={"serial": "BKP-0002"})
    assert _esperar_backup(c)["fase"] == "pronto"
    novos = [str(p) for p in (c.hd_backup / "Backup Álbum").rglob("*") if p.is_file()]
    solta = c.hd_backup / "solta.jpg"
    shutil.copy2(next(p for p in novos if p.lower().endswith(".jpg")), solta)
    con = abrir_banco(pastas)
    uid = con.execute("SELECT id FROM unidades WHERE serial = 'BKP-0002'").fetchone()[0]
    antes = con.execute("SELECT COUNT(*) FROM arquivos WHERE backup_id IS NOT NULL").fetchone()[0]
    assert atualizar_caminhos(con, uid, str(c.hd_backup), novos + [str(solta)]) == 1   # só a foto fora do backup
    assert con.execute("SELECT COUNT(*) FROM arquivos WHERE backup_id IS NOT NULL").fetchone()[0] == antes
    assert con.execute("SELECT COUNT(*) FROM arquivos WHERE backup_id IS NULL AND unidade_id = ?",
                       (uid,)).fetchone()[0] == 1
    con.close()
