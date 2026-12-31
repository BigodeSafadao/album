"""Etapa 4.3: pasta trancada, cópias repetidas, mapa de backup e limpeza."""

import hashlib
import shutil
from pathlib import Path

import pytest

from galeria import servidor
from galeria.banco import abrir_banco
from galeria.varredura import processar_pendentes, varrer_biblioteca
from testes.test_linha import cliente  # noqa: F401  (fixture)
from testes.test_organizacao import _ids_por_nome, _total


# ======================================================================== pasta trancada

def test_pasta_trancada_esconde_em_todo_lugar(cliente):  # noqa: F811
    c = cliente
    ids = _ids_por_nome(c)
    alvo = ids["IMG_0050.HEIC"]                     # Live Photo: o vídeo vai junto
    album = c.post("/api/albuns", json={"nome": "Viagem", "ids": [alvo]}).json()
    c.patch(f"/api/albuns/{album['id']}", json={"capa_midia_id": alvo})
    c.post("/api/marcadores", json={"ids": [alvo], "nome": "Secreto"})
    antes = _total(c, "fotos")

    assert c.post("/api/trancada/mover", json={"ids": [alvo]}).status_code == 409    # sem senha ainda
    assert c.post("/api/trancada/criar", json={"senha": "12"}).status_code == 400    # curta demais
    r = c.post("/api/trancada/criar", json={"senha": "minha senha"})
    codigo = r.json()["codigo"]
    assert len(codigo) == 14 and r.cookies.get(servidor.COOKIE_TRANCADA)
    c.post("/api/trancada/fechar")
    c.cookies.clear()

    assert c.post("/api/trancada/mover", json={"ids": [alvo]}).json()["trancadas"] == 2   # foto + vídeo da Live
    # Sem a senha, some de tudo: linha do tempo, álbum (e capa), marcador, detalhes, miniatura, original, baixar.
    assert _total(c, "fotos") == antes - 1
    a = c.get(f"/api/albuns/{album['id']}").json()
    assert a["quantidade"] == 0 and a["capa_id"] != alvo
    marcador = next(m for m in c.get("/api/marcadores").json() if m["nome"] == "Secreto")
    assert marcador["quantidade"] == 0 and marcador["capa_id"] is None
    for url in (f"/api/midias/{alvo}/detalhes", f"/api/midias/{alvo}/miniatura", f"/api/midias/{alvo}/original"):
        assert c.get(url).status_code == 404, url
    assert c.post("/api/baixar", json={"ids": [alvo]}).status_code == 400
    assert c.get("/api/linha/meses?fonte=trancada").status_code == 403
    assert alvo not in [m["id"] for m in c.get("/api/midias?limite=500").json()]
    assert c.post("/api/midias/acao", json={"ids": [alvo], "acao": "favoritar"}).json()["alteradas"] == 0
    assert c.get("/api/trancada/estado").json() == {"tem_senha": True, "aberta": False}

    # Senha errada x certa.
    assert c.post("/api/trancada/abrir", json={"senha": "errada"}).status_code == 401
    assert c.post("/api/trancada/abrir", json={"senha": "minha senha"}).status_code == 200
    assert c.get("/api/trancada/estado").json()["itens"] == 1
    assert _total(c, "trancada") == 1 and c.get(f"/api/midias/{alvo}/miniatura").status_code in (200, 404)
    assert c.get(f"/api/midias/{alvo}/detalhes").status_code == 200
    # Fechar tranca de novo; o código de recuperação troca a senha.
    c.post("/api/trancada/fechar")
    assert c.get(f"/api/midias/{alvo}/detalhes").status_code == 404
    assert c.post("/api/trancada/recuperar", json={"codigo": "AAAA-BBBB-CCCC", "nova": "nova1"}).status_code == 401
    r = c.post("/api/trancada/recuperar", json={"codigo": codigo.lower().replace("-", " "), "nova": "nova1"})
    assert r.status_code == 200 and r.json()["codigo"] != codigo
    assert c.post("/api/trancada/tirar", json={"ids": [alvo]}).json()["liberadas"] == 2
    assert _total(c, "fotos") == antes


def test_muitas_senhas_erradas_fazem_esperar(cliente):  # noqa: F811
    c = cliente
    c.post("/api/trancada/criar", json={"senha": "certa"})
    c.post("/api/trancada/fechar")
    for _ in range(5):
        assert c.post("/api/trancada/abrir", json={"senha": "x"}).status_code == 401
    assert c.post("/api/trancada/abrir", json={"senha": "certa"}).status_code == 429


# ======================================================================== cópias repetidas

@pytest.fixture
def lixeira_falsa(monkeypatch, tmp_path):
    mandados = []
    destino = tmp_path / "lixeira-do-windows"
    destino.mkdir()

    def mandar(caminho):
        mandados.append(caminho)
        shutil.move(caminho, destino / f"{len(mandados)}-{Path(caminho).name}")

    monkeypatch.setattr(servidor, "mandar_para_lixeira", mandar)
    return mandados


def test_copias_repetidas_e_manter_so_uma(cliente, unidade_teste, exiftool, pastas, lixeira_falsa):  # noqa: F811
    c = cliente
    raiz = Path(unidade_teste.unidade.raiz)
    original = raiz / "camera" / "IMG_20240610_090000.jpg"
    (raiz / "copias").mkdir()
    for nome in ("IMG_20240610_090000 (1).jpg", "IMG_20240610_090000 - Cópia.jpg"):
        shutil.copy2(original, raiz / "copias" / nome)
    con = abrir_banco(pastas)
    bib = con.execute("SELECT id FROM bibliotecas").fetchone()[0]
    uid = con.execute("SELECT id FROM unidades").fetchone()[0]
    varrer_biblioteca(con, bib, str(raiz))
    processar_pendentes(con, exiftool, {uid: str(raiz)})
    con.close()

    resumo = c.get("/api/copias/resumo").json()
    assert resumo["mesmo_hd"]["grupos"] >= 1 and resumo["mesmo_hd"]["bytes"] > 0
    grupos = c.get("/api/copias?tipo=mesmo_hd").json()["grupos"]
    g = next(g for g in grupos if any(a["caminho_relativo"] == "camera/IMG_20240610_090000.jpg" for a in g["arquivos"]))
    sugerida = [a for a in g["arquivos"] if a["sugerida"]]
    assert len(sugerida) == 1 and sugerida[0]["caminho_relativo"] == "camera/IMG_20240610_090000.jpg"   # o "original" fica
    extras = [a["id"] for a in g["arquivos"] if not a["sugerida"]]

    plano = c.post("/api/copias/apagar", json={"arquivo_ids": extras}).json()
    assert plano["arquivos"] == len(extras) and not lixeira_falsa                 # sem confirmar: nada acontece
    # Nunca apaga a última cópia: pedir todas é recusado.
    todas = [a["id"] for a in g["arquivos"]]
    assert c.post("/api/copias/apagar", json={"arquivo_ids": todas, "confirmar": True}).json()["apagadas"] == 0
    r = c.post("/api/copias/apagar", json={"arquivo_ids": extras, "confirmar": True}).json()
    assert r["apagadas"] == len(extras) and len(lixeira_falsa) == len(extras)
    assert original.exists() and not (raiz / "copias" / "IMG_20240610_090000 (1).jpg").exists()
    detalhes = c.get(f"/api/midias/{g['id']}/detalhes").json()
    assert len([a for a in detalhes["arquivos"] if a["status"] == "ok"]) == 1      # a foto continua no app


def test_limpar_todas_as_copias_no_mesmo_hd(cliente, lixeira_falsa):  # noqa: F811
    c = cliente
    antes = c.get("/api/copias/resumo").json()["mesmo_hd"]
    if not antes["grupos"]:
        pytest.skip("A biblioteca de teste não tem cópias no mesmo HD")
    plano = c.post("/api/copias/limpar-mesmo-hd", json={}).json()
    assert plano["arquivos"] == antes["arquivos_a_mais"]
    c.post("/api/copias/limpar-mesmo-hd", json={"confirmar": True})
    assert c.get("/api/copias/resumo").json()["mesmo_hd"]["grupos"] == 0


# ======================================================================== mapa de backup

def test_mapa_de_backup(cliente):  # noqa: F811
    m = cliente.get("/api/backup/mapa").json()
    assert m["total"] == m["com_backup"] + m["sem_backup"] and m["sem_backup"] > 0
    hd = m["hds"][0]
    assert hd["so_aqui"] == m["sem_backup"] and hd["conectada"] and hd["pastas"]
    assert _total(cliente, "sem_backup") > 0
    assert _total(cliente, f"sem_backup:{hd['id']}") == _total(cliente, "sem_backup")


# ======================================================================== limpeza

def test_limpeza_de_orfas_sumidas_e_cache(cliente, pastas):  # noqa: F811
    c = cliente
    ids = list(_ids_por_nome(c).values())
    favorita = ids[0]
    c.post("/api/midias/acao", json={"ids": [favorita], "acao": "favoritar"})
    # Tira todos os arquivos do app (como se a pasta tivesse sido removida): viram "órfãs".
    con = abrir_banco(pastas)
    con.execute("DELETE FROM arquivos")
    total = con.execute("SELECT COUNT(*) FROM midias").fetchone()[0]
    con.close()
    falsa = pastas.miniaturas / "ab" / "cd" / ("ab" + "0" * 62 + "-m.webp")
    falsa.parent.mkdir(parents=True, exist_ok=True)
    falsa.write_bytes(b"x" * 10)

    r = c.get("/api/limpeza/resumo").json()
    assert r["orfas"]["midias"] == total and r["orfas"]["com_coisas_suas"] >= 1
    assert r["cache"]["sobras"] >= 1
    plano = c.post("/api/limpeza/orfas", json={}).json()
    assert plano["midias"] == total - r["orfas"]["com_coisas_suas"]
    c.post("/api/limpeza/orfas", json={"confirmar": True})
    depois = c.get("/api/limpeza/resumo").json()
    assert depois["orfas"]["midias"] == r["orfas"]["com_coisas_suas"]               # a favorita ficou guardada
    assert c.post("/api/limpeza/cache", json={"confirmar": True}).json()["arquivos"] >= 1
    assert not falsa.exists()
    c.post("/api/limpeza/orfas", json={"incluir_suas": True, "confirmar": True})
    assert c.get("/api/limpeza/resumo").json()["orfas"]["midias"] == 0
