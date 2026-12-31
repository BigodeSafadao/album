"""Etapa 1: o motor de varredura contra o gabarito e as regras de ouro."""

import hashlib
import json
import os
import shutil
from pathlib import Path

import pytest

from galeria.banco import abrir_banco
from galeria.unidades import cadastrar_unidade
from galeria.varredura import (
    UnidadeIndisponivel,
    processar_pendentes,
    varrer_biblioteca,
)

RAIZ = Path(__file__).resolve().parent.parent
GABARITO = json.loads((RAIZ / "biblioteca-teste" / "esperado.json").read_text(encoding="utf-8"))


def preparar(pastas, detector, padroes=None):
    con = abrir_banco(pastas)
    u = detector.unidade
    unidade_id = cadastrar_unidade(con, u, "HD de teste")
    cur = con.execute(
        "INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome, padroes_exclusao) VALUES (?, '', 'Teste', ?)",
        (unidade_id, json.dumps(padroes or [])),
    )
    return con, unidade_id, cur.lastrowid


def varrer_e_processar(con, bib_id, detector, exiftool, unidade_id):
    resumo = varrer_biblioteca(con, bib_id, detector.unidade.raiz)
    proc = processar_pendentes(con, exiftool, {unidade_id: detector.unidade.raiz})
    return resumo, proc


def midia_de(con, rel):
    return con.execute(
        "SELECT m.*, a.status AS status_arquivo, a.erro FROM arquivos a LEFT JOIN midias m ON m.id = a.midia_id "
        "WHERE a.caminho_relativo = ?", (rel,)
    ).fetchone()


# ---------------------------------------------------------------- gabarito

def test_biblioteca_de_teste_bate_com_o_gabarito(pastas, unidade_teste, exiftool):
    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    resumo, proc = varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)

    falhas = []
    for item in GABARITO["arquivos"]:
        rel = item["arquivo"]
        linha = midia_de(con, rel)
        deve = item.get("deve")
        if deve == "ignorar":
            if linha is not None:
                falhas.append(f"{rel}: deveria ser ignorado")
            continue
        if linha is None:
            falhas.append(f"{rel}: não foi encontrado")
            continue
        if deve == "registrar_erro":
            if linha["status_arquivo"] != "erro":
                falhas.append(f"{rel}: deveria ser erro, ficou {linha['status_arquivo']}")
            continue
        if linha["status_arquivo"] != "ok":
            falhas.append(f"{rel}: status {linha['status_arquivo']} ({linha['erro']})")
            continue

        def conferir(campo, esperado, obtido):
            if esperado != obtido:
                falhas.append(f"{rel}: {campo} esperado {esperado!r}, obtido {obtido!r}")

        if "tipo" in item:
            conferir("tipo", item["tipo"], linha["tipo"])
        if "mime" in item:
            conferir("mime", item["mime"], linha["mime"])
        if "origem" in item:
            conferir("origem", item["origem"], linha["origem"])
        if "origem_data" in item:
            conferir("origem_data", item["origem_data"], linha["origem_data"])
        if item.get("data"):
            obtido = linha["data_local"] or ""
            conferir("data", item["data"], obtido[: len(item["data"])])
        if "confianca_min" in item and linha["confianca_data"] < item["confianca_min"]:
            falhas.append(f"{rel}: confiança {linha['confianca_data']} < {item['confianca_min']}")
        if "confianca_max" in item and linha["confianca_data"] > item["confianca_max"]:
            falhas.append(f"{rel}: confiança {linha['confianca_data']} > {item['confianca_max']}")
        if "gps" in item:
            conferir("gps", item["gps"], linha["latitude"] is not None)
        if "camera" in item:
            conferir("camera", item["camera"], f"{linha['camera_marca']} {linha['camera_modelo']}")
        if "largura" in item:
            conferir("largura x altura", (item["largura"], item["altura"]), (linha["largura"], linha["altura"]))
        if "duracao_s" in item:
            conferir("duracao_s", item["duracao_s"], round((linha["duracao_ms"] or 0) / 1000))
        if "duplicata_de" in item:
            original = midia_de(con, item["duplicata_de"])
            conferir("mesma mídia da duplicata", original["id"], linha["id"])

    assert not falhas, "\n".join(falhas)

    esperadas = {i["sha256"] for i in GABARITO["arquivos"] if i.get("tipo")}
    assert con.execute("SELECT COUNT(*) FROM midias").fetchone()[0] == len(esperadas)


def test_regra1_originais_nao_sao_alterados(pastas, unidade_teste, exiftool):
    raiz = Path(unidade_teste.unidade.raiz)

    def fotografia():
        return {
            str(p.relative_to(raiz)): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in raiz.rglob("*") if p.is_file()
        }

    antes = fotografia()
    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    assert fotografia() == antes


# ---------------------------------------------------------------- regra 4

def test_regra4_hd_desconectado_nao_apaga_nada(pastas, unidade_teste, exiftool, tmp_path):
    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    ok_antes = con.execute("SELECT COUNT(*) FROM arquivos WHERE status = 'ok'").fetchone()[0]

    os.rename(unidade_teste.unidade.raiz, tmp_path / "desconectado")
    with pytest.raises(UnidadeIndisponivel):
        varrer_biblioteca(con, bib_id, unidade_teste.unidade.raiz)
    assert con.execute("SELECT COUNT(*) FROM arquivos WHERE status = 'ausente'").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM arquivos WHERE status = 'ok'").fetchone()[0] == ok_antes


def test_regra4_pasta_vazia_suspeita_nao_marca_ausentes(pastas, unidade_teste, exiftool):
    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    raiz = Path(unidade_teste.unidade.raiz)
    for filho in raiz.iterdir():
        shutil.rmtree(filho) if filho.is_dir() else filho.unlink()
    resumo = varrer_biblioteca(con, bib_id, str(raiz))
    assert resumo["ausentes"] == 0 and resumo["mensagem"]


def test_arquivo_apagado_vira_ausente_e_a_midia_continua(pastas, unidade_teste, exiftool):
    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    rel = "camera/natal na casa da vó.jpg"
    midia_id = midia_de(con, rel)["id"]
    con.execute("UPDATE midias SET favorito = 1, descricao = 'Natal' WHERE id = ?", (midia_id,))

    (Path(unidade_teste.unidade.raiz) / rel).unlink()
    resumo, _ = varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    assert resumo["ausentes"] == 1
    assert midia_de(con, rel)["status_arquivo"] == "ausente"
    m = con.execute("SELECT favorito, descricao FROM midias WHERE id = ?", (midia_id,)).fetchone()
    assert (m["favorito"], m["descricao"]) == (1, "Natal")


def test_pasta_sem_acesso_nao_marca_ausentes(pastas, unidade_teste, exiftool, monkeypatch):
    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)

    original = os.scandir

    def scandir_com_bloqueio(caminho):
        if Path(str(caminho)).name == "camera":
            raise PermissionError("Acesso negado")
        return original(caminho)

    monkeypatch.setattr(os, "scandir", scandir_com_bloqueio)
    resumo = varrer_biblioteca(con, bib_id, unidade_teste.unidade.raiz)
    assert resumo["pastas_sem_acesso"] == 1
    assert resumo["ausentes"] == 0


def test_juncao_do_windows_e_pulada_sem_aviso(pastas, unidade_teste, exiftool, monkeypatch, tmp_path):
    """v0.9.2: "Usuário Padrão", "Minhas Músicas"... são junções que o Windows não deixa abrir: puladas sem
    contar como "sem permissão" (antes o disco C: mostrava 34 pastas sem permissão à toa)."""
    raiz = tmp_path / "hd"
    (raiz / "Fotos").mkdir(parents=True)
    shutil.copy(next(Path(unidade_teste.unidade.raiz).rglob("*.jpg")), raiz / "Fotos" / "a.jpg")
    (raiz / "Usuário Padrão").mkdir()
    unidade_teste.unidade.raiz = str(raiz)
    con, unidade_id, bib_id = preparar(pastas, unidade_teste)

    original = os.scandir

    class Entrada:
        def __init__(self, e):
            self._e = e

        def __getattr__(self, nome):
            return getattr(self._e, nome)

        def is_junction(self):
            return self._e.name == "Usuário Padrão"

    class Lista:
        def __init__(self, caminho):
            if Path(str(caminho)).name == "Usuário Padrão":
                raise PermissionError("Acesso negado")
            self._it = original(caminho)

        def __iter__(self):
            return (Entrada(e) for e in self._it)

    monkeypatch.setattr(os, "scandir", Lista)
    resumo = varrer_biblioteca(con, bib_id, str(raiz))
    assert resumo["pastas_sem_acesso"] == 0
    assert resumo["encontrados"] == 1


# ---------------------------------------------------------------- regra 2

def test_regra2_mover_e_renomear_nao_perde_nada(pastas, unidade_teste, exiftool):
    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    rel = "camera/natal na casa da vó.jpg"
    midia_id = midia_de(con, rel)["id"]
    con.execute("UPDATE midias SET favorito = 1 WHERE id = ?", (midia_id,))
    total = con.execute("SELECT COUNT(*) FROM midias").fetchone()[0]

    raiz = Path(unidade_teste.unidade.raiz)
    (raiz / "Natal 2019").mkdir()
    os.rename(raiz / rel, raiz / "Natal 2019" / "a melhor foto.jpg")
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)

    nova = midia_de(con, "Natal 2019/a melhor foto.jpg")
    assert nova["id"] == midia_id and nova["favorito"] == 1
    assert midia_de(con, rel) is None, "o registro do caminho antigo deveria sair"
    assert con.execute("SELECT COUNT(*) FROM midias").fetchone()[0] == total


def test_segunda_varredura_nao_reprocessa_nada(pastas, unidade_teste, exiftool):
    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    resumo, proc = varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    assert (resumo["novos"], resumo["alterados"], resumo["ausentes"]) == (0, 0, 0)
    assert proc["processados"] == 0


def test_padroes_de_exclusao(pastas, unidade_teste, exiftool):
    con, unidade_id, bib_id = preparar(pastas, unidade_teste, padroes=["problemas/**", "**/*.mkv"])
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    caminhos_ = {r[0] for r in con.execute("SELECT caminho_relativo FROM arquivos")}
    assert not any(c.startswith("problemas/") or c.endswith(".mkv") for c in caminhos_)
    assert "camera/natal na casa da vó.jpg" in caminhos_


def test_data_corrigida_a_mao_nao_e_sobrescrita(pastas, unidade_teste, exiftool):
    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    rel = "internet/download (1).jpg"
    midia_id = midia_de(con, rel)["id"]
    con.execute("UPDATE midias SET data_local = '2015-03-03T10:00:00', origem_data = 'manual', "
                "confianca_data = 100 WHERE id = ?", (midia_id,))
    caminho = Path(unidade_teste.unidade.raiz) / rel
    os.utime(caminho, (caminho.stat().st_atime, caminho.stat().st_mtime + 100))
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    assert con.execute("SELECT data_local FROM midias WHERE id = ?", (midia_id,)).fetchone()[0] == "2015-03-03T10:00:00"


def test_arquivo_sem_permissao_tenta_de_novo(pastas, unidade_teste, exiftool, monkeypatch):
    """Arquivo travado por outro programa vira erro com mensagem clara e é tentado de novo depois."""
    import builtins

    from galeria import varredura

    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    varrer_biblioteca(con, bib_id, unidade_teste.unidade.raiz)
    abrir_original = builtins.open

    def abrir_travado(caminho, *a, **k):
        if str(caminho).endswith("natal na casa da vó.jpg"):
            raise PermissionError(13, "Permission denied")
        return abrir_original(caminho, *a, **k)

    monkeypatch.setattr(builtins, "open", abrir_travado)
    processar_pendentes(con, exiftool, {unidade_id: unidade_teste.unidade.raiz})
    monkeypatch.setattr(builtins, "open", abrir_original)
    linha = midia_de(con, "camera/natal na casa da vó.jpg")
    assert linha["status_arquivo"] == "erro" and linha["erro"].startswith(varredura.SEM_PERMISSAO)

    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    assert midia_de(con, "camera/natal na casa da vó.jpg")["status_arquivo"] == "ok"


def test_pasta_com_nomedia_ou_appfotos_ignorar_e_pulada(pastas, unidade_teste, exiftool):
    from pathlib import Path

    from galeria.banco import abrir_banco
    from galeria.unidades import cadastrar_unidade
    from galeria.varredura import varrer_biblioteca

    raiz = Path(unidade_teste.unidade.raiz)
    (raiz / "camera" / ".nomedia").write_text("")
    (raiz / "jogo" / "texturas").mkdir(parents=True)
    (raiz / "jogo" / ".appfotos-ignorar").write_text("")
    (raiz / "camera").joinpath("x.jpg").write_bytes((raiz / "internet" / "meme.webp").read_bytes())
    (raiz / "jogo" / "texturas" / "pedra.png").write_bytes(b"\x89PNG qualquer coisa")
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, unidade_teste.unidade, "HD")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'T')", (uid,)).lastrowid
    r = varrer_biblioteca(con, bid, unidade_teste.unidade.raiz)
    caminhos = {x[0] for x in con.execute("SELECT caminho_relativo FROM arquivos")}
    assert not any(c.startswith(("camera/", "jogo/")) for c in caminhos)
    assert any(c.startswith("whatsapp/") for c in caminhos) and r["ausentes"] == 0


def test_mensagem_certa_para_arquivo_sem_permissao():
    from galeria.varredura import motivo_sem_permissao

    em_uso = PermissionError(13, "em uso"); em_uso.winerror = 32
    negado = PermissionError(13, "negado"); negado.winerror = 5
    assert "em uso por outro programa" in motivo_sem_permissao(em_uso)
    assert "negou o acesso" in motivo_sem_permissao(negado) and "liberar_pasta.bat" in motivo_sem_permissao(negado)
    assert motivo_sem_permissao(em_uso).startswith("Sem permissão para ler")   # continua tentando de novo


def test_pastas_de_sistema_e_jogos_sao_puladas():
    from galeria.tipos import pasta_ignorada

    for nome in ["found.000", "FOUND.009", "Recovery", "msdownld.tmp", "Genshin Impact game", "Riot Games", "$RECYCLE.BIN"]:
        assert pasta_ignorada(nome), nome
    for nome in ["found", "found.photos", "Fotos", "ANIMES", "BACKUP", "DOWNLOADS Atualizado", "Jogos com a família"]:
        assert not pasta_ignorada(nome), nome


def test_pasta_do_proprio_app_tem_a_marca_de_ignorar():
    from pathlib import Path

    from galeria.tipos import MARCAS_IGNORAR

    raiz = Path(__file__).resolve().parent.parent
    assert (raiz / ".appfotos-ignorar").exists() and ".appfotos-ignorar" in MARCAS_IGNORAR


def test_hd_externo_que_pisca(pastas, unidade_teste, exiftool, monkeypatch):
    """HD externo em USB que "dorme" por um instante: o Windows responde "dispositivo inexistente" (WinError 433).
    O app espera e tenta de novo; se continuar falhando, vira erro e a próxima varredura (ou o Atualizar) tenta
    outra vez."""
    from galeria import varredura

    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    varrer_biblioteca(con, bib_id, unidade_teste.unidade.raiz)
    monkeypatch.setattr(varredura.time, "sleep", lambda s: None)
    original = varredura.calcular_hash
    falhas = {"n": 0}

    def pisca(caminho, *a, **k):
        if str(caminho).endswith("natal na casa da vó.jpg") and falhas["n"] < 2:
            falhas["n"] += 1
            raise OSError(22, "Invalid argument")
        return original(caminho, *a, **k)
    monkeypatch.setattr(varredura, "calcular_hash", pisca)
    processar_pendentes(con, exiftool, {unidade_id: unidade_teste.unidade.raiz})
    assert midia_de(con, "camera/natal na casa da vó.jpg")["status_arquivo"] == "ok" and falhas["n"] == 2

    # o disco falhou de vez: erro claro...
    def quebrado(caminho, *a, **k):
        if str(caminho).endswith("meme.webp"):
            raise OSError(433, "Foi especificado um dispositivo inexistente")
        return original(caminho, *a, **k)
    con.execute("UPDATE arquivos SET status = 'pendente' WHERE caminho_relativo LIKE '%meme.webp'")
    monkeypatch.setattr(varredura, "calcular_hash", quebrado)
    processar_pendentes(con, exiftool, {unidade_id: unidade_teste.unidade.raiz})
    linhas = con.execute("SELECT status, erro FROM arquivos WHERE caminho_relativo LIKE '%meme.webp'").fetchall()
    assert linhas and all(l["status"] == "erro" and l["erro"].startswith(varredura.FALHA_LEITURA) for l in linhas)
    assert varredura.erro_passageiro(linhas[0]["erro"]) and not varredura.erro_passageiro("Arquivo vazio (0 bytes)")
    # ... e na próxima varredura o disco voltou: entra
    monkeypatch.setattr(varredura, "calcular_hash", original)
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    assert all(l["status"] == "ok" for l in con.execute(
        "SELECT status FROM arquivos WHERE caminho_relativo LIKE '%meme.webp'").fetchall())


def test_botao_atualizar(pastas, unidade_teste, exiftool):
    """POST /api/atualizar: varre de novo as pastas/HDs conectados e põe os erros passageiros para tentar de novo."""
    from fastapi.testclient import TestClient

    from galeria import varredura
    from galeria.servidor import criar_app

    con, unidade_id, bib_id = preparar(pastas, unidade_teste)
    varrer_e_processar(con, bib_id, unidade_teste, exiftool, unidade_id)
    con.execute("UPDATE arquivos SET status = 'erro', erro = ? WHERE caminho_relativo LIKE '%meme.webp'",
                (varredura.FALHA_LEITURA + ": [WinError 433]",))
    con.execute("UPDATE arquivos SET status = 'erro', erro = 'Arquivo vazio (0 bytes)' "
                "WHERE caminho_relativo LIKE '%vó.jpg'")
    with TestClient(criar_app(pastas, detector=unidade_teste, iniciar_motor=False)) as c:
        r = c.post("/api/atualizar").json()
        assert r["varrendo"] == 1 and r["tentar_de_novo"] >= 1 and r["hds_conectados"] == 1
    assert con.execute("SELECT status FROM arquivos WHERE caminho_relativo LIKE '%meme.webp'").fetchone()[0] == "pendente"
    assert con.execute("SELECT status FROM arquivos WHERE caminho_relativo LIKE '%vó.jpg'").fetchone()[0] == "erro"
