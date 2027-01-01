"""v0.12.0: a IA olha cada foto por partes, procura de perto os rostos que passaram e lê primeiro o que tem cara de texto."""

import numpy as np
from fastapi.testclient import TestClient

from galeria import detalhes, ia, itens, rostos, texto
from galeria.config import carregar_config
from galeria.motor import Motor
from galeria.servidor import criar_app
from testes.test_ia import com_ia  # noqa: F401  (fixture)
from testes.test_pessoas import com_rostos  # noqa: F401  (fixture)


def _u(r, *s):
    v = r.normal(size=s)
    return (v / np.linalg.norm(v, axis=-1, keepdims=True)).astype(np.float32)


def test_le_as_partes_uma_vez_so(com_ia):  # noqa: F811
    con, pastas = com_ia["con"], com_ia["pastas"]
    ia.ler_fotos(con, carregar_config(pastas), pastas.miniaturas)
    antes = con.execute("SELECT midia_id, vetor FROM ia_vetores ORDER BY 1").fetchall()
    assert detalhes.ler_partes(con, carregar_config(pastas), pastas.miniaturas) == {"feitas": 6, "erros": 0}
    assert detalhes.ler_partes(con, carregar_config(pastas), pastas.miniaturas) == {"feitas": 0, "erros": 0}
    ids, m = detalhes.PARTES_NA_MEMORIA.carregar(con)
    assert len(ids) == 6 and m.shape[:2] == (6, 5) and m.dtype == np.int8
    assert [tuple(r) for r in con.execute("SELECT midia_id, vetor FROM ia_vetores ORDER BY 1")] == [tuple(r) for r in antes]
    with TestClient(criar_app(pastas, detector=lambda: [com_ia["u"]], iniciar_motor=False)) as c:
        s = c.get("/api/ia").json()
        assert s["partes"] == {"total": 6, "feitas": 6, "erros": 0}
        assert c.get("/api/busca?q=vermelho").status_code == 200          # com poucas fotos, busca como antes


def test_busca_acha_o_objeto_pequeno(monkeypatch):
    r = np.random.default_rng(0)
    ids, x, p = np.arange(600), _u(r, 600, 128), _u(r, 600, 5, 128)
    alvo = _u(r, 128)
    p[77, 3] = alvo * .8 + p[77, 3] * .3                     # aparece só num canto
    m = np.frombuffer(detalhes.compactar(p.reshape(-1, 128)), np.int8).reshape(600, 5, 128)
    monkeypatch.setattr(detalhes.PARTES_NA_MEMORIA, "carregar", lambda con: (ids, m))
    notas = x @ alvo
    novas = detalhes.notas_da_busca(None, ids, notas, alvo)
    assert int(novas.argmax()) == 77 and int(notas.argmax()) != 77
    assert (novas >= notas - 1e-6).all() and novas[np.arange(600) != 77].max() < notas.max() * 1.6


def test_item_usa_as_partes():
    r = np.random.default_rng(1)
    ids, x, p = np.arange(800), _u(r, 800, 128), _u(r, 800, 5, 128)
    moto = _u(r, 128)
    x[:10] = _u(r, 10, 128) * .6 + moto
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    p[10:20, 2] = moto + _u(r, 10, 128) * .6                 # 10 fotos com a moto pequena, num canto
    m = np.frombuffer(detalhes.compactar(p.reshape(-1, 128)), np.int8).reshape(800, 5, 128)
    resp = {i: 1 for i in range(8)}
    sem = itens.avaliar(ids, x, resp)
    com = itens.avaliar(ids, x, resp, (ids, m))
    achou = lambda z: len(set(z["auto"] + z["duvidas"]) & set(range(10, 20)))  # noqa: E731
    assert achou(com) >= 9 > achou(sem)
    assert {8, 9} <= set(com["auto"] + com["duvidas"])       # as grandes continuam


class _DetectorFalso:
    """Acha um rosto grande sempre, e um pequeno só no pedaço ampliado do canto de baixo à direita."""

    def detectar(self, img, nota=0.7):
        pts = np.zeros((5, 2), np.float32)
        if img.size == (1000, 1000):
            return [(np.array([100, 100, 300, 300], np.float32), .9, pts)]
        if img.getpixel((590, 590))[0] > 200:
            return [(np.array([400, 400, 440, 440], np.float32), .65, pts), (np.array([0, 50, 60, 120], np.float32), .9, pts)]
        return []


def test_de_perto_so_acrescenta_o_que_faltava():
    from PIL import Image
    img = Image.new("RGB", (1000, 1000))
    img.paste((255, 0, 0), (980, 980, 1000, 1000))
    novos = rostos.detectar_de_perto(_DetectorFalso(), img, [(105, 98, 305, 300)])
    assert [list(map(int, n[0])) for n in novos] == [[800, 800, 840, 840]]      # o já conhecido e o cortado ficam fora


def test_de_perto_nao_mexe_no_que_ja_existe(com_rostos):  # noqa: F811
    con, pastas = com_rostos["con"], com_rostos["pastas"]
    config = carregar_config(pastas)
    rostos.ler_rostos(con, config, pastas.miniaturas)
    rostos.agrupar(con)
    antes = [tuple(r) for r in con.execute("SELECT id, midia_id, pessoa_id, manual FROM rostos ORDER BY id")]
    r = rostos.ler_de_perto(con, config, pastas.miniaturas)
    assert r["fotos"] == 9 and r["erros"] == 0
    assert [tuple(r) for r in con.execute("SELECT id, midia_id, pessoa_id, manual FROM rostos ORDER BY id")][:len(antes)] == antes
    assert rostos.ler_de_perto(con, config, pastas.miniaturas)["fotos"] == 0
    assert rostos.contar_de_perto(con) == {"total": 9, "feitas": 9}


def test_texto_primeiro_onde_tem_cara_de_texto(monkeypatch):
    import sqlite3
    r = np.random.default_rng(2)
    x = _u(r, 400, 64)
    x[::2] += _u(r, 64) * .8                                 # as pares são "documentos"
    monkeypatch.setattr(ia.INDICE, "carregar", lambda con: (np.arange(400), x))
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE textos (midia_id, texto, erro, modelo, feito_em)")
    con.executemany("INSERT INTO textos VALUES (?, ?, NULL, ?, '')", [(i, "x" * (40 if i % 2 == 0 else 0), texto.MODELO) for i in range(200)])
    con.row_factory = sqlite3.Row
    falta = [{"id": i} for i in range(200, 400)]
    monkeypatch.setattr(texto, "pendentes", lambda c, n=16: falta)
    fila = [f["id"] for f in texto.fila_por_chance(con)]
    assert sorted(fila) == list(range(200, 400))             # nenhuma fica de fora
    assert sum(i % 2 == 0 for i in fila[:100]) >= 85


def test_trabalho_longo_cede_a_vez(pastas):
    from galeria.banco import abrir_banco
    abrir_banco(pastas).close()
    m = Motor(pastas, detector=lambda: [], vigiar_pastas=False)
    m._prioridade_atual = -4
    parada = m._parada(pesada=False, cede=True)
    m.enfileirar("preparar_videos", {}, prioridade=-7)
    assert not parada.is_set()
    m.enfileirar("agrupar_rostos", {}, prioridade=-2)
    assert parada.is_set() and not m._parada().is_set()
