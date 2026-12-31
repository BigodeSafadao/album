"""Teste de estresse (28/11/2026): o que acontece quando as coisas dão errado no meio do caminho."""

import errno
import hashlib
import shutil
import threading
from pathlib import Path

import pytest
from PIL import Image

from galeria import backup as backup_mod, motor as motor_mod
from galeria.banco import abrir_banco
from galeria.config import carregar_config, salvar_config
from testes.test_discos_backup import _esperar_backup, dois_hds  # noqa: F401  (fixture)
from testes.test_organizacao import _ids_por_nome


def _executar(c, pastas, parar=None):
    """Roda o backup direto (sem a thread do servidor), para poder interromper no ponto exato."""
    r = c.post("/api/backup/iniciar", json={"serial": "BKP-0002"})   # cria o destino e cadastra o disco
    assert r.status_code == 200
    _esperar_backup(c)
    con = abrir_banco(pastas)
    con.execute("DELETE FROM arquivos WHERE backup_id IS NOT NULL")
    shutil.rmtree(c.hd_backup / "Backup Álbum")
    uid, bid = con.execute("SELECT unidade_id, id FROM backups").fetchone()
    raizes = {r["id"]: next(u.raiz for u in c.app.state.estado.detector() if u.serial == r["serial"])
              for r in con.execute("SELECT id, serial FROM unidades")}
    return con, uid, bid, raizes


def _conferir(c, con):
    """Toda cópia registrada existe e é idêntica ao original; nada de ".parcial" sobrando."""
    linhas = con.execute("""SELECT a.caminho_relativo, m.hash FROM arquivos a JOIN midias m ON m.id = a.midia_id
                            WHERE a.backup_id IS NOT NULL""").fetchall()
    for r in linhas:
        f = c.hd_backup.joinpath(*r["caminho_relativo"].split("/"))
        assert hashlib.sha256(f.read_bytes()).hexdigest() == r["hash"]
    assert not list(c.hd_backup.rglob("*.parcial"))
    return len(linhas)


def test_backup_cancelado_no_meio_continua_depois(dois_hds, pastas, monkeypatch):
    c = dois_hds
    con, uid, bid, raizes = _executar(c, pastas)
    parar = threading.Event()
    original = backup_mod._copiar_conferindo
    feitos = []

    def copiar(*a, **k):
        if len(feitos) == 3:
            parar.set()            # "Pausar" no meio de uma cópia
        original(*a, **k)
        feitos.append(1)
    monkeypatch.setattr(backup_mod, "_copiar_conferindo", copiar)
    with pytest.raises(backup_mod.Cancelado):
        backup_mod.executar(con, bid, uid, "Backup Álbum", raizes, backup_mod.Progresso(), parar)
    assert _conferir(c, con) == 3
    monkeypatch.setattr(backup_mod, "_copiar_conferindo", original)
    r = backup_mod.executar(con, bid, uid, "Backup Álbum", raizes, backup_mod.Progresso(), threading.Event())
    total = _conferir(c, con)
    assert r["copiados"] == total - 3 and r["erros"] == 0
    con.close()


def test_backup_para_se_o_disco_sair_ou_encher(dois_hds, pastas, monkeypatch):
    c = dois_hds
    con, uid, bid, raizes = _executar(c, pastas)
    original = backup_mod._copiar_conferindo
    n = [0]

    def desconecta(*a, **k):
        n[0] += 1
        if n[0] == 3:
            shutil.rmtree(c.hd_backup / "Backup Álbum")      # o HD de backup foi puxado
        original(*a, **k)
    monkeypatch.setattr(backup_mod, "_copiar_conferindo", desconecta)
    prog = backup_mod.Progresso()
    with pytest.raises(backup_mod.DestinoIndisponivel, match="desconectado"):
        backup_mod.executar(con, bid, uid, "Backup Álbum", raizes, prog, threading.Event())
    assert len(prog.erros) <= 1          # para na hora, sem uma lista enorme de erros

    def cheio(*a, **k):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(backup_mod, "_copiar_conferindo", cheio)
    with pytest.raises(backup_mod.DestinoIndisponivel, match="encheu"):
        backup_mod.executar(con, bid, uid, "Backup Álbum", raizes, backup_mod.Progresso(), threading.Event())
    con.close()


def test_backup_com_nomes_dificeis(pastas, unidade_teste, exiftool, tmp_path):
    """Emoji, nome enorme, nome reservado do Windows e fotos diferentes com o mesmo nome."""
    from fastapi.testclient import TestClient
    from galeria import geracao
    from galeria.servidor import criar_app
    from galeria.unidades import UnidadeDetectada, cadastrar_unidade
    from galeria.varredura import processar_pendentes, varrer_biblioteca
    raiz = Path(unidade_teste.unidade.raiz)
    estranhas = raiz / "nomes estranhos"
    for i, nome in enumerate(["férias 🏖️ 2024.jpg", "a" * 150 + ".jpg", "CON.jpg", "IMG_0001.jpg"]):
        (estranhas / f"sub{i}").mkdir(parents=True)
        Image.new("RGB", (40 + i, 30), (i * 50, 100, 200)).save(estranhas / f"sub{i}" / nome)
        Image.new("RGB", (60 + i, 30), (200, i * 50, 10)).save(estranhas / f"sub{i}" / "mesmo nome.jpg")
    hd_backup = tmp_path / "HD de backup"
    hd_backup.mkdir()
    b = UnidadeDetectada(letra="B", serial="BKP-0002", guid_volume=None, rotulo="HD de backup",
                         sistema_arquivos="NTFS", tipo="removivel", tamanho_total=None, livre=None, raiz=str(hd_backup))
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, unidade_teste.unidade, "HD")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'T')", (uid,)).lastrowid
    varrer_biblioteca(con, bid, str(raiz))
    processar_pendentes(con, exiftool, {uid: str(raiz)})
    geracao.agrupar(con)
    con.close()
    with TestClient(criar_app(pastas, detector=lambda: unidade_teste() + [b], iniciar_motor=False)) as c:
        c.hd_backup = hd_backup
        c.post("/api/backup/iniciar", json={"serial": "BKP-0002"})
        e = _esperar_backup(c)
        assert e["fase"] == "pronto" and e["quantos_erros"] == 0, e
        nomes = {p.name for p in hd_backup.rglob("*.jpg")}
        assert "férias 🏖️ 2024.jpg" in nomes and "_CON.jpg" in nomes
        assert "mesmo nome.jpg" in nomes and "mesmo nome (2).jpg" in nomes and "mesmo nome (4).jpg" in nomes
        assert any(len(n) <= 120 and n.startswith("aaaa") for n in nomes)
        con = abrir_banco(pastas)
        assert _conferir(c, con) > 0
        con.close()


def test_lixeira_automatica_espera_o_hd_voltar(dois_hds, pastas, unidade_teste, monkeypatch, tmp_path):
    c = dois_hds
    mandados = []
    monkeypatch.setattr(motor_mod, "mandar_para_lixeira", lambda caminho: mandados.append(caminho))
    velha = next(iter(_ids_por_nome(c, "fotos").values()))
    c.post("/api/midias/acao", json={"ids": [velha], "acao": "lixeira"})
    con = abrir_banco(pastas)
    con.execute("UPDATE midias SET na_lixeira_em = datetime('now', 'localtime', '-45 days') WHERE id = ?", (velha,))
    con.close()
    salvar_config(pastas, {**carregar_config(pastas), "lixeira_dias": 30})
    motor = c.app.state.estado.motor

    unidade_teste.estado["conectada"] = False          # HD das fotos desligado
    motor.atualizar_unidades()
    motor._executar("lixeira_automatica", {})
    con = abrir_banco(pastas)
    assert not mandados and con.execute("SELECT COUNT(*) FROM midias WHERE id = ?", (velha,)).fetchone()[0] == 1
    con.close()

    unidade_teste.estado["conectada"] = True           # voltou: agora vai
    motor.atualizar_unidades()
    motor._executar("lixeira_automatica", {})
    con = abrir_banco(pastas)
    assert mandados and con.execute("SELECT COUNT(*) FROM midias WHERE id = ?", (velha,)).fetchone()[0] == 0
    con.close()


def test_ids_absurdos_e_fotos_que_nao_existem(dois_hds):
    """Achados do fuzz: números gigantes e ids inexistentes respondem "inválido", nunca erro interno."""
    c = dois_hds
    for url in ["/api/midias/9223372036854775808/detalhes", "/api/midias/1180591620717411303424/miniatura",
                "/api/momentos/9223372036854775808"]:
        assert c.get(url).status_code in (400, 404)
    assert c.get("/api/explorar?caminho=%00").status_code == 400
    r = c.post("/api/albuns", json={"nome": "x", "ids": [-1, 0, 999999, 2 ** 62]})
    assert r.status_code == 200
    assert c.post("/api/marcadores", json={"ids": [999999], "nome": "praia"}).status_code == 200
    assert c.patch(f"/api/albuns/{r.json()['id']}", json={"capa_midia_id": 999999}).status_code == 400
    assert c.post("/api/lixeira/excluir", json={"ids": [2 ** 63], "confirmar": True}).status_code == 400


def test_backup_limpa_copia_pela_metade_de_quando_o_app_fechou(dois_hds, pastas):
    c = dois_hds
    con, uid, bid, raizes = _executar(c, pastas)
    sobra = c.hd_backup / "Backup Álbum" / "Fotos" / "2020" / "IMG_9999.jpg.parcial"
    sobra.parent.mkdir(parents=True)
    sobra.write_bytes(b"metade")
    backup_mod.executar(con, bid, uid, "Backup Álbum", raizes, backup_mod.Progresso(), threading.Event())
    assert not sobra.exists() and _conferir(c, con) > 0
    con.close()


def test_dois_cliques_ao_mesmo_tempo_comecam_um_backup_so(dois_hds):
    """Achado no teste de concorrência: dois pedidos juntos podiam começar dois backups na mesma pasta."""
    from concurrent.futures import ThreadPoolExecutor
    c = dois_hds
    barreira = threading.Barrier(8)

    def clicar(_):
        barreira.wait()
        return c.post("/api/backup/iniciar", json={"serial": "BKP-0002"}).status_code
    with ThreadPoolExecutor(8) as pool:
        codigos = list(pool.map(clicar, range(8)))
    assert codigos.count(200) == 1 and codigos.count(409) == 7
    assert _esperar_backup(c)["quantos_erros"] == 0
