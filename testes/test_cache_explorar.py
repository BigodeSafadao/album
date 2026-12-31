"""v0.7.3: memória dos HDs (voltar uma pasta/HD sem ler tudo de novo), cache do app (ver e limpar),
Descobrir no Explorar (fotos ao acaso) e pessoas removidas."""

import pytest
from fastapi.testclient import TestClient

from galeria import geracao, varredura
from galeria.banco import abrir_banco
from galeria.externos import localizar_ffmpeg
from galeria.servidor import criar_app
from galeria.unidades import cadastrar_unidade
from galeria.varredura import processar_pendentes, varrer_biblioteca
from testes.test_linha import cliente  # noqa: F401


def test_pasta_que_volta_nao_e_lida_de_novo(pastas, unidade_teste, exiftool, monkeypatch):
    con = abrir_banco(pastas)
    u = unidade_teste.unidade
    uid = cadastrar_unidade(con, u, "HD")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'T')", (uid,)).lastrowid
    varrer_biblioteca(con, bid, u.raiz)
    r1 = processar_pendentes(con, exiftool, {uid: u.raiz})
    antes = {a["caminho_relativo"]: a["midia_id"] for a in con.execute("SELECT * FROM arquivos WHERE status = 'ok'")}
    assert antes and "lembrados" not in r1
    with TestClient(criar_app(pastas, detector=unidade_teste, iniciar_motor=False)) as c:
        assert c.delete(f"/api/bibliotecas/{bid}").status_code == 200          # a pasta sai do álbum
        assert c.get("/api/cache").json()["memoria"] == {"arquivos": len(antes), "hds": 1}
    # Volta a mesma pasta: o app NÃO pode ler os arquivos de novo (nem resumo, nem metadados)
    lidos = []
    original = varredura.calcular_hash
    monkeypatch.setattr(varredura, "calcular_hash", lambda c, *a, **k: lidos.append(c) or original(c, *a, **k))
    bid2 = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'T')", (uid,)).lastrowid
    varrer_biblioteca(con, bid2, u.raiz)
    r2 = processar_pendentes(con, exiftool, {uid: u.raiz})
    assert r2["lembrados"] >= len(antes) and r2["erros"] == r1["erros"]
    assert len(lidos) <= r1["erros"]               # só os que deram erro são lidos de novo (o erro pode ter passado)
    depois = {a["caminho_relativo"]: a["midia_id"] for a in con.execute("SELECT * FROM arquivos WHERE status = 'ok'")}
    assert depois == antes                                                     # as mesmas fotos (álbuns, nomes, IA...)
    assert con.execute("SELECT COUNT(*) FROM memoria_arquivos").fetchone()[0] == 0
    con.close()


def test_arquivo_mudado_e_lido_de_novo(pastas, unidade_teste, exiftool):
    import os
    con = abrir_banco(pastas)
    u = unidade_teste.unidade
    uid = cadastrar_unidade(con, u, "HD")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'T')", (uid,)).lastrowid
    varrer_biblioteca(con, bid, u.raiz)
    processar_pendentes(con, exiftool, {uid: u.raiz})
    a = con.execute("SELECT * FROM arquivos WHERE status = 'ok' AND caminho_relativo LIKE '%.jpg' LIMIT 1").fetchone()
    con.execute("DELETE FROM arquivos WHERE biblioteca_id = ?", (bid,))
    con.execute("DELETE FROM bibliotecas WHERE id = ?", (bid,))
    caminho = os.path.join(u.raiz, a["caminho_relativo"])
    st = os.stat(caminho)
    os.utime(caminho, (st.st_atime, st.st_mtime + 100))                       # mexeram no arquivo enquanto estava fora
    bid2 = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'T')", (uid,)).lastrowid
    varrer_biblioteca(con, bid2, u.raiz)
    r = processar_pendentes(con, exiftool, {uid: u.raiz})
    assert r["processados"] - r.get("lembrados", 0) >= 1                      # esse foi lido de verdade
    con.close()


def test_ver_e_limpar_o_cache(cliente, pastas):
    c = cliente
    con = abrir_banco(pastas)
    geracao.gerar_miniaturas_pendentes(con, pastas.miniaturas, {1: c.app.state.estado.motor.unidades and
                                       next(iter(c.app.state.estado.motor.unidades.values())).raiz}, None, localizar_ffmpeg())
    con.close()
    r = c.get("/api/cache").json()
    assert r["bytes"] > 0 and r["partes"]["miniaturas"] > 0 and r["arquivos"] > 0
    sobra = pastas.miniaturas / "ab" / "cd" / ("ab" + "c" * 62 + "-m.webp")
    sobra.parent.mkdir(parents=True, exist_ok=True)
    sobra.write_bytes(b"x" * 1000)
    l = c.post("/api/cache/limpar", json={})
    assert l.status_code == 200 and l.headers["clear-site-data"] == '"cache"'
    assert l.json()["arquivos"] >= 1 and not sobra.exists() and l.json()["refazer_miniaturas"] == 0
    assert c.get("/api/cache").json()["partes"]["miniaturas"] > 0           # as de verdade continuam
    l = c.post("/api/cache/limpar", json={"refazer_miniaturas": True}).json()
    assert l["refazer_miniaturas"] > 0
    con = abrir_banco(pastas)
    assert con.execute("SELECT COUNT(*) FROM midias WHERE miniatura_status = 'pendente'").fetchone()[0] == l["refazer_miniaturas"]
    con.close()


def test_descobrir_fotos_ao_acaso(cliente, pastas):
    c = cliente
    con = abrir_banco(pastas)
    con.execute("UPDATE midias SET miniatura_status = 'ok'")
    con.close()
    a = c.get("/api/explorar/surpresa?semente=7&n=3").json()
    b = c.get("/api/explorar/surpresa?semente=7&n=3").json()
    assert a == b and len(a["itens"]) == 3 and a["mais"]                     # mesma semente, mesma ordem
    resto = c.get("/api/explorar/surpresa?semente=7&inicio=3&n=200").json()
    ids = [i[0] for i in a["itens"] + resto["itens"]]
    assert len(ids) == len(set(ids)) and not resto["mais"]                    # sem repetir, até acabar
    outra = [i[0] for i in c.get("/api/explorar/surpresa?semente=8&n=200").json()["itens"]]
    assert sorted(outra) == sorted(ids) and outra != ids                      # outra mistura, mesmas fotos
    c.post("/api/midias/acao", json={"ids": [ids[0]], "acao": "lixeira"})
    assert ids[0] not in [i[0] for i in c.get("/api/explorar/surpresa?semente=7&n=200").json()["itens"]]
    assert len(a["itens"][0]) == 8
    assert c.get("/api/explorar/surpresa?semente=-5&inicio=-3&n=99999").status_code == 200


def test_busca_por_texto_usa_o_processador(monkeypatch):
    from galeria import ia
    usou = {}

    class Falso:
        def __init__(self, base, usar_placa=True):
            usou["placa"] = usar_placa

        def vetor(self, texto):
            return [1.0]
    monkeypatch.setattr(ia, "Textual", Falso)
    b = ia.Buscador()
    b.vetor_texto({"ia_placa": True}, "praia")
    assert usou["placa"] is False
