"""Etapa 4: favoritos, arquivo, lixeira (e "Excluir para sempre"), descrição e álbuns."""

import hashlib
import shutil
from pathlib import Path

import pytest

from galeria import servidor
from testes.test_linha import _todos_itens, cliente  # noqa: F401  (fixture)


def _ids_por_nome(c, fonte="fotos"):
    meses = c.get(f"/api/linha/meses?fonte={fonte}").json()["meses"]
    if not meses:
        return {}
    itens = c.get("/api/linha/itens?fonte=" + fonte + "&meses=" + ",".join(m for m, _ in meses)).json()
    # Pelo nome de cada cópia: qual cópia vira o "nome_original" depende da ordem das pastas no sistema.
    nomes = {}
    for lista in itens.values():
        for i in lista:
            for a in c.get(f"/api/midias/{i[0]}/detalhes").json()["arquivos"]:
                nomes[Path(a["caminho"]).name] = i[0]
    return nomes


def _total(c, fonte):
    return c.get(f"/api/linha/meses?fonte={fonte}").json()["total"]


def _impressao(pasta: Path) -> dict:
    return {str(p.relative_to(pasta)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(pasta.rglob("*")) if p.is_file()}


def test_favoritar_arquivar_lixeira_e_restaurar(cliente, unidade_teste):  # noqa: F811
    c = cliente
    antes_hd = _impressao(Path(unidade_teste.unidade.raiz))
    ids = _ids_por_nome(c)
    total = _total(c, "fotos")
    a, b, d = ids["IMG_20230514_153012.jpg"], ids["IMG_0050.HEIC"], ids["DSC_0001.JPG"]

    assert c.post("/api/midias/acao", json={"ids": [a, b], "acao": "favoritar"}).json()["alteradas"] == 2
    assert _total(c, "favoritos") == 2
    assert c.get(f"/api/midias/{a}/detalhes").json()["favorito"] == 1

    c.post("/api/midias/acao", json={"ids": [b], "acao": "arquivar"})
    assert _total(c, "fotos") == total - 1 and _total(c, "arquivo") == 1
    assert _total(c, "favoritos") == 2          # favorito arquivado continua nos favoritos

    c.post("/api/midias/acao", json={"ids": [d], "acao": "lixeira"})
    assert _total(c, "fotos") == total - 2 and _total(c, "lixeira") == 1
    c.post("/api/midias/acao", json={"ids": [d, b], "acao": "restaurar"})
    c.post("/api/midias/acao", json={"ids": [b], "acao": "desarquivar"})
    assert _total(c, "fotos") == total and _total(c, "lixeira") == 0

    assert c.post("/api/midias/acao", json={"ids": [a], "acao": "explodir"}).status_code == 400
    assert c.get("/api/linha/meses?fonte=qualquer").status_code == 400

    r = c.patch(f"/api/midias/{a}", json={"descricao": "  Aniversário da vó  "})
    assert r.json()["descricao"] == "Aniversário da vó"
    assert c.patch(f"/api/midias/{a}", json={"descricao": ""}).json()["descricao"] is None

    # Regra 1: organizar não muda nada no HD.
    assert _impressao(Path(unidade_teste.unidade.raiz)) == antes_hd


def test_albuns(cliente):  # noqa: F811
    c = cliente
    ids = _ids_por_nome(c)
    fotos = list(ids.values())[:4]
    album = c.post("/api/albuns", json={"nome": "Viagem", "ids": fotos[:3]}).json()
    assert album["nome"] == "Viagem" and album["quantidade"] == 3 and album["capa_id"] in fotos[:3]
    assert _total(c, f"album:{album['id']}") == 3

    assert c.post(f"/api/albuns/{album['id']}/adicionar", json={"ids": fotos}).json()["adicionadas"] == 1
    assert c.post(f"/api/albuns/{album['id']}/remover", json={"ids": [fotos[0]]}).json()["removidas"] == 1
    r = c.patch(f"/api/albuns/{album['id']}", json={"nome": "Viagem à praia", "capa_midia_id": fotos[1]}).json()
    assert r["nome"] == "Viagem à praia" and r["capa_id"] == fotos[1] and r["quantidade"] == 3
    assert {a["nome"] for a in c.get(f"/api/midias/{fotos[1]}/detalhes").json()["albuns"]} == {"Viagem à praia"}

    # Foto na lixeira some do álbum (e volta ao restaurar).
    c.post("/api/midias/acao", json={"ids": [fotos[2]], "acao": "lixeira"})
    assert c.get(f"/api/albuns/{album['id']}").json()["quantidade"] == 2
    c.post("/api/midias/acao", json={"ids": [fotos[2]], "acao": "restaurar"})

    sem_nome = c.post("/api/albuns", json={"nome": "   "}).json()
    assert sem_nome["nome"] == "Álbum sem nome" and sem_nome["quantidade"] == 0
    assert [a["id"] for a in c.get("/api/albuns").json()][0] == sem_nome["id"]  # mais recente primeiro

    total = _total(c, "fotos")
    assert c.delete(f"/api/albuns/{album['id']}").status_code == 200
    assert c.get(f"/api/albuns/{album['id']}").status_code == 404
    assert _total(c, "fotos") == total            # apagar o álbum não apaga fotos


@pytest.fixture
def lixeira_falsa(tmp_path, monkeypatch):
    """Em vez da Lixeira do Windows, os arquivos vão para uma pasta do teste."""
    destino = tmp_path / "Lixeira do Windows"
    destino.mkdir()
    enviados = []

    def mandar(caminho):
        enviados.append(caminho)
        shutil.move(caminho, destino / f"{len(enviados)}-{Path(caminho).name}")

    monkeypatch.setattr(servidor, "mandar_para_lixeira", mandar)
    return enviados


def test_excluir_para_sempre_manda_para_a_lixeira_do_windows(cliente, unidade_teste, pastas,  # noqa: F811
                                                             lixeira_falsa):
    c = cliente
    raiz = Path(unidade_teste.unidade.raiz)
    ids = _ids_por_nome(c)
    live, outra = ids["IMG_0050.HEIC"], ids["IMG_20230514_153012.jpg"]
    album = c.post("/api/albuns", json={"nome": "A", "ids": [live, outra]}).json()

    # Fora da lixeira do app: nada acontece.
    r = c.post("/api/lixeira/excluir", json={"ids": [live], "confirmar": True}).json()
    assert r["midias"] == 0 and not lixeira_falsa

    c.post("/api/midias/acao", json={"ids": [live, outra], "acao": "lixeira"})
    plano = c.post("/api/lixeira/excluir", json={"ids": [live, outra]}).json()
    assert plano["midias"] == 2
    assert plano["arquivos"] >= 3                 # a Live Photo leva junto o vídeo .MOV
    assert not lixeira_falsa and (raiz / "celular" / "IMG_0050.HEIC").exists()   # só a prévia

    r = c.post("/api/lixeira/excluir", json={"ids": [live, outra], "confirmar": True}).json()
    assert r["excluidas"] == 2 and r["ficaram"] == 0 and not r["falhas"]
    nomes = {Path(p).name for p in lixeira_falsa}
    assert {"IMG_0050.HEIC", "IMG_0050.MOV", "IMG_20230514_153012 - Copia.jpg"} <= nomes  # cópias também
    assert not (raiz / "celular" / "IMG_0050.HEIC").exists()
    assert _total(c, "lixeira") == 0
    assert c.get(f"/api/albuns/{album['id']}").json()["quantidade"] == 0
    assert c.get(f"/api/midias/{live}/detalhes").status_code == 404
    e = cliente.app.state.estado
    assert e.con.execute("SELECT COUNT(*) FROM exclusoes").fetchone()[0] >= 3


def test_excluir_com_hd_desconectado_nao_some(cliente, unidade_teste, lixeira_falsa):  # noqa: F811
    c = cliente
    ids = _ids_por_nome(c)
    foto = ids["IMG_20230514_153012.jpg"]
    c.post("/api/midias/acao", json={"ids": [foto], "acao": "lixeira"})
    unidade_teste.estado["conectada"] = False
    c.app.state.estado.motor.atualizar_unidades()
    plano = c.post("/api/lixeira/excluir", json={"ids": [foto]}).json()
    assert plano["arquivos"] == 0 and plano["em_hd_desconectado"][0]["unidade"] == "HD de teste"
    r = c.post("/api/lixeira/esvaziar", json={"confirmar": True}).json()
    assert r["excluidas"] == 0 and r["ficaram"] == 1 and not lixeira_falsa
    assert _total(c, "lixeira") == 1              # continua na lixeira do app até o HD voltar


@pytest.mark.skipif(__import__("sys").platform == "win32", reason="no PC não enche a sua Lixeira a cada teste")
def test_mandar_para_lixeira_de_verdade(tmp_path, monkeypatch):
    from galeria.sistema import mandar_para_lixeira

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "dados"))
    arq = tmp_path / "apagar mesmo.txt"
    arq.write_text("x")
    mandar_para_lixeira(str(arq))
    assert not arq.exists()
    assert list((tmp_path / "dados" / "Trash" / "files").iterdir())


def test_ctrl_a_em_50_mil_nao_estoura_o_banco(cliente):  # noqa: F811
    """O SQLite aceita ~32 mil valores por comando: selecionar tudo em 50 mil fotos tem que funcionar."""
    ids = list(range(1, 50_001))
    assert cliente.post("/api/midias/acao", json={"ids": ids, "acao": "favoritar"}).status_code == 200
    assert cliente.post("/api/midias/acao", json={"ids": ids, "acao": "desfavoritar"}).status_code == 200
    assert cliente.post("/api/lixeira/excluir", json={"ids": ids}).json()["midias"] == 0


def test_excluir_mostra_de_que_pasta_sai_cada_arquivo(cliente):  # noqa: F811
    c = cliente
    ids = _ids_por_nome(c)
    c.post("/api/midias/acao", json={"ids": [ids["IMG_20230514_153012.jpg"]], "acao": "lixeira"})
    plano = c.post("/api/lixeira/excluir", json={"ids": [ids["IMG_20230514_153012.jpg"]]}).json()
    assert plano["por_pasta"] == [{"pasta": "Teste", "arquivos": 2}]   # o original e a "- Copia"


def test_so_o_proprio_pc_conversa_com_o_app(cliente):  # noqa: F811
    assert cliente.get("/api/saude").status_code == 200
    r = cliente.get("/api/saude", headers={"Host": "site-malicioso.com"})
    assert r.status_code == 400
