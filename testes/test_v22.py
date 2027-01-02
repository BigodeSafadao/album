"""v0.22.0 — Backup com a Pasta trancada e a organização, trazer para outro PC e as contas lembradas."""

import io
import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from galeria import cofre
from galeria.banco import abrir_banco, lembrar
from galeria.config import Pastas
from galeria.servidor import criar_app
from testes.test_discos_backup import _esperar_backup, _sha, dois_hds  # noqa: F401

SENHA = "minha senha"


def test_cofre_abre_so_com_a_chave(tmp_path):
    con = abrir_banco(Pastas(tmp_path / "d"))
    c = cofre.garantir(con, senha="abcd", codigo="AAAA-BBBB-CCCC")
    disco = cofre.para_o_disco(c)
    assert "privada" not in disco and c["privada"] not in json.dumps(disco)
    for dado in (b"", b"oi", b"x" * cofre.BLOCO, b"y" * (2 * cofre.BLOCO + 7)):
        f = io.BytesIO()
        cofre.cifrar(io.BytesIO(dado), f, c["publica"], {"nome": "segredo.jpg"})
        fechado = f.getvalue()
        assert b"segredo" not in fechado
        for quem in ("abcd", "aaaa bbbb cccc"):
            g = io.BytesIO()
            assert cofre.decifrar(io.BytesIO(fechado), cofre.abrir_chave(disco, quem), g.write)["nome"] == "segredo.jpg"
            assert g.getvalue() == dado
        chave = cofre.abrir_chave(disco, "abcd")
        mexido = bytearray(fechado)
        mexido[-3] ^= 1
        for ruim in (bytes(mexido), fechado[:-5], fechado[:60], b"nada"):
            with pytest.raises(cofre.NaoAbre):
                cofre.decifrar(io.BytesIO(ruim), chave, lambda b: None)
    f = io.BytesIO()                                       # cortar exatamente entre dois blocos também é percebido
    cofre.cifrar(io.BytesIO(b"z" * (2 * cofre.BLOCO)), f, c["publica"], {})
    with pytest.raises(cofre.NaoAbre):
        cofre.decifrar(io.BytesIO(f.getvalue()[:-(cofre.BLOCO + 20)]), cofre.abrir_chave(disco, "abcd"), lambda b: None)
    with pytest.raises(cofre.NaoAbre):
        cofre.abrir_chave(disco, "errada")
    novo = cofre.para_o_disco(cofre.garantir(con, senha="outra", trocar=True))         # trocou a senha: mesma chave, cadeado novo
    assert cofre.abrir_chave(novo, "outra") == cofre.abrir_chave(disco, "abcd") == cofre.abrir_chave(novo, "AAAABBBBCCCC")
    with pytest.raises(cofre.NaoAbre):
        cofre.abrir_chave(novo, "abcd")
    con.close()


def test_lembrar(tmp_path):
    p = Pastas(tmp_path / "d")
    a, b = abrir_banco(p), abrir_banco(p)
    vezes = []

    def conta():
        vezes.append(1)
        return a.execute("SELECT COUNT(*) FROM trancada_pastas").fetchone()[0]
    assert lembrar(a, "x", conta) == lembrar(a, "x", conta) == 0 and len(vezes) == 1
    a.execute("INSERT INTO trancada_pastas (nome) VALUES ('1')")
    assert lembrar(a, "x", conta) == 1
    b.execute("INSERT INTO trancada_pastas (nome) VALUES ('2')")          # outra conexão mudou
    assert lembrar(a, "x", conta) == 2
    a.execute("BEGIN")
    a.execute("DELETE FROM trancada_pastas")
    assert lembrar(a, "x", conta) == 0
    a.execute("ROLLBACK")
    assert lembrar(a, "x", conta) == 2
    a.close(), b.close()


@pytest.fixture
def com_trancadas(dois_hds):  # noqa: F811
    c = dois_hds
    con = c.app.state.estado.con
    ids = [r[0] for r in con.execute("""SELECT m.id FROM midias m WHERE m.tipo = 'foto' AND m.live_de IS NULL AND m.pilha_id IS NULL
                                        AND m.nome_original IS NOT NULL ORDER BY m.id LIMIT 3""")]
    codigo = c.post("/api/trancada/criar", json={"senha": SENHA}).json()["codigo"]
    c.post("/api/trancada/mover", json={"ids": ids})
    presas = [r[0] for r in con.execute("SELECT id FROM midias WHERE trancada = 1")]
    return c, con, presas, codigo


def _backup(c):
    c.post("/api/backup/iniciar", json={"serial": "BKP-0002"})
    e = _esperar_backup(c)
    assert e["fase"] == "pronto" and not e["quantos_erros"], e
    return e


def test_trancada_vai_com_senha(com_trancadas):
    c, con, presas, _ = com_trancadas
    plano = c.post("/api/backup/plano", json={"serial": "BKP-0002"}).json()
    assert next(x for x in plano["por_categoria"] if x["categoria"] == "Pasta trancada")["arquivos"] == len(presas)
    e = _backup(c)
    assert e["feitos"] == e["total"] == plano["a_copiar"] and e["bytes_feitos"] == e["bytes_total"]
    raiz = c.hd_backup / "Backup Álbum"
    copias = list((raiz / "Pasta trancada").rglob("*.album"))
    assert len(copias) == len(presas)
    # Nada no disco entrega o que está lá dentro: nem nome, nem conteúdo, nem a chave.
    nomes = {r[0] for r in con.execute("SELECT nome_original FROM midias WHERE trancada = 1")}
    hashes = {r[0] for r in con.execute("SELECT hash FROM midias WHERE trancada = 1")}
    todos = [p for p in raiz.rglob("*") if p.is_file()]
    assert not {p.name for p in todos} & nomes and not {_sha(p) for p in todos} & hashes
    textos = b"".join(p.read_bytes() for p in todos if p.suffix in (".json", ".txt", ".album"))
    assert not any(n.encode() in textos for n in nomes) and json.loads(con.execute("SELECT valor FROM segredos WHERE chave = 'cofre'").fetchone()[0])["privada"].encode() not in textos
    assert not list((raiz / "Organização do Álbum").glob("*.db")) and not list(raiz.rglob("*.parcial"))
    t = c.get("/api/backup/trancadas").json()
    assert t["com_backup"] == t["total"] and t["pronto"] and t["codigo_serve"]
    # De novo: nada a copiar. Uma estragou: a verificação acha e o próximo backup refaz.
    assert c.post("/api/backup/plano", json={"serial": "BKP-0002"}).json()["a_copiar"] == 0
    b = bytearray(copias[0].read_bytes())
    b[-20] ^= 1
    copias[0].write_bytes(b)
    bid = con.execute("SELECT id FROM backups").fetchone()[0]
    c.post("/api/backup/verificar", json={"backup_id": bid})
    assert "1 estragada" in _esperar_backup(c)["mensagem"]
    assert c.post("/api/backup/plano", json={"serial": "BKP-0002"}).json()["a_copiar"] == 1
    _backup(c)
    for _ in range(4):
        time.sleep(1.05)
        _backup(c)
    assert len(list((raiz / "Organização do Álbum").glob("*.album"))) == 3                 # só as 3 últimas


def test_senha_antiga_sem_chave_ainda(com_trancadas):
    """Quem já tinha senha antes desta versão: a chave nasce na primeira vez que abrir com a senha."""
    c, con, presas, codigo = com_trancadas
    con.execute("DELETE FROM segredos WHERE chave = 'cofre'")
    p = c.post("/api/backup/plano", json={"serial": "BKP-0002"}).json()["trancadas"]
    assert p["sem_cofre"] and p["total"] == len(presas)
    c.post("/api/trancada/abrir", json={"senha": SENHA})
    t = c.get("/api/backup/trancadas").json()
    assert t["pronto"] and not t["codigo_serve"]
    assert c.post("/api/trancada/codigo", json={"senha": "x"}).status_code == 401
    novo = c.post("/api/trancada/codigo", json={"senha": SENHA}).json()["codigo"]
    assert novo != codigo and c.get("/api/backup/trancadas").json()["codigo_serve"]
    assert c.post("/api/trancada/recuperar", json={"codigo": codigo, "nova": "nova1"}).status_code == 401
    assert c.post("/api/trancada/recuperar", json={"codigo": novo, "nova": "nova1"}).status_code == 200


@pytest.mark.parametrize("com_senha", [True, False])
def test_trazer_para_um_pc_novo(dois_hds, unidade_teste, tmp_path, com_senha):  # noqa: F811
    c = dois_hds
    con = c.app.state.estado.con
    ids = [r[0] for r in con.execute("SELECT id FROM midias WHERE tipo = 'foto' ORDER BY id LIMIT 4")]
    ana = con.execute("INSERT INTO pessoas (nome) VALUES ('Ana')").lastrowid
    con.execute("INSERT INTO rostos (midia_id, x, y, w, h, nota, vetor, modelo, pessoa_id) VALUES (?, 0, 0, .1, .1, 1, x'00', 'm', ?)", (ids[0], ana))
    con.execute("INSERT INTO ia_vetores (midia_id, modelo, vetor) VALUES (?, 'm', x'0102')", (ids[0],))
    con.execute("UPDATE midias SET miniatura_status = 'ok'")
    c.post("/api/albuns", json={"nome": "Viagem", "ids": ids})
    c.patch("/api/inicio", json={"nome": "Fulano"})
    codigo = None
    if com_senha:
        codigo = c.post("/api/trancada/criar", json={"senha": SENHA}).json()["codigo"]
        c.post("/api/trancada/mover", json={"ids": ids[2:3]})
        c.post("/api/trancada/pastas", json={"nome": "Só minha", "ids": ids[2:3]})
    _backup(c)
    presa = con.execute("SELECT hash FROM midias WHERE trancada = 1").fetchone()
    raiz_fotos = unidade_teste.unidade.raiz

    det = c.app.state.estado.detector
    novo = Pastas(tmp_path / "pc-novo")
    with TestClient(criar_app(novo, detector=det, iniciar_motor=False)) as n:
        achados = n.get("/api/restaurar").json()
        assert len(achados) == 1 and achados[0]["com_senha"] is com_senha and achados[0]["itens"]
        pedido = {"serial": "BKP-0002", "pasta": "Backup Álbum"}
        if com_senha:
            assert n.post("/api/restaurar", json={**pedido, "segredo": "errada"}).status_code == 401
            assert n.get("/api/linha/meses").json()["total"] == 0                          # nada mudou
        assert n.post("/api/restaurar", json={**pedido, "pasta": "../fora"}).status_code == 400
        r = n.post("/api/restaurar", json={**pedido, "segredo": codigo or ""})
        assert r.status_code == 200, r.text
        assert r.json()["pessoas"] == 1 and r.json()["lidas"] == 1 and r.json()["miniaturas"] > 0
        assert n.get("/api/inicio").json()["nome"] == "Fulano"
        assert [a["nome"] for a in n.get("/api/albuns").json() if not a.get("serie")] == ["Viagem"]
        assert list(novo.backups.glob("*antes-de-trazer*"))
        assert n.get("/api/linha/meses").json()["total"] == c.get("/api/linha/meses").json()["total"]
        if not com_senha:
            return
        ncon = n.app.state.estado.con
        assert n.get("/api/trancada/estado").json() == {"tem_senha": True, "aberta": False}
        assert n.get("/api/linha/meses?fonte=trancada").status_code == 403
        # O disco das fotos morreu: as da Pasta trancada voltam das cópias.
        assert n.get("/api/restaurar/trancadas").json()["faltam"] == 0
        for r in ncon.execute("SELECT caminho_relativo FROM arquivos a JOIN midias m ON m.id = a.midia_id WHERE m.trancada = 1").fetchall():
            os.remove(os.path.join(raiz_fotos, r[0]))
        assert n.get("/api/restaurar/trancadas").json()["faltam"] >= 1
        assert n.post("/api/restaurar/trancadas", json={"serial": "TEST-0001"}).status_code == 403
        n.post("/api/trancada/abrir", json={"senha": SENHA})
        assert n.get("/api/trancada/minhas").json()[0]["nome"] == "Só minha"
        n.post("/api/restaurar/trancadas", json={"serial": "TEST-0001"})
        e = _esperar_backup(n)
        assert e["fase"] == "pronto" and not e["quantos_erros"], e
        devolvidas = {_sha(p) for p in (Path(raiz_fotos) / "Pasta trancada devolvida").rglob("*") if p.is_file()}
        assert presa[0] in devolvidas
