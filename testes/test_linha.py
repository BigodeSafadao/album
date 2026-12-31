"""Etapa 3: API da linha do tempo (meses, itens, detalhes, baixar)."""

import io
import json
import re
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from galeria import geracao
from galeria.banco import abrir_banco
from galeria.servidor import MARCA_LIVE, MARCA_PILHA, criar_app
from galeria.unidades import cadastrar_unidade
from galeria.varredura import processar_pendentes, varrer_biblioteca

from testes.test_miniaturas import GABARITO


@pytest.fixture
def cliente(pastas, unidade_teste, exiftool):
    """App com a biblioteca de teste já lida e agrupada (Live Photo e RAW+JPG)."""
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, unidade_teste.unidade, "HD de teste")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'Teste')",
                      (uid,)).lastrowid
    raizes = {uid: unidade_teste.unidade.raiz}
    varrer_biblioteca(con, bid, unidade_teste.unidade.raiz)
    processar_pendentes(con, exiftool, raizes)
    geracao.agrupar(con)
    con.close()
    with TestClient(criar_app(pastas, detector=unidade_teste, iniciar_motor=False)) as c:
        yield c


def _todos_itens(c):
    meses = c.get("/api/linha/meses").json()
    nomes = ",".join(m for m, _ in meses["meses"])
    return meses, c.get(f"/api/linha/itens?meses={nomes}").json()


def test_meses_e_itens_batem(cliente):
    meses, itens = _todos_itens(cliente)
    assert meses["total"] == sum(n for _, n in meses["meses"])
    assert [m for m, _ in meses["meses"]] == sorted((m for m, _ in meses["meses"]), reverse=True)
    for mes, n in meses["meses"]:
        assert len(itens[mes]) == n
        datas = [i[1] for i in itens[mes]]
        assert datas == sorted(datas, reverse=True)  # mais nova primeiro
        assert all(d.startswith(mes) for d in datas)
    # Mídias válidas do gabarito, menos o vídeo da Live Photo e o RAW empilhado.
    validas = {i["sha256"] for i in GABARITO["arquivos"] if i.get("tipo")}  # cópias contam uma vez
    assert meses["total"] == len(validas) - 2


def test_marcas_live_e_pilha(cliente):
    _, itens = _todos_itens(cliente)
    por_id = {i[0]: i for lista in itens.values() for i in lista}
    nomes = {i: cliente.get(f"/api/midias/{i}/detalhes").json()["nome_original"] for i in por_id}
    live = next(i for i, n in nomes.items() if n == "IMG_0050.HEIC")
    raw = next(i for i, n in nomes.items() if n == "DSC_0001.JPG")
    assert por_id[live][7] & MARCA_LIVE
    assert por_id[raw][7] & MARCA_PILHA
    assert "IMG_0050.MOV" not in nomes.values() and "DSC_0001.DNG" not in nomes.values()
    det = cliente.get(f"/api/midias/{live}/detalhes").json()
    assert det["live_video_id"] and det["original_disponivel"]
    assert det["arquivos"][0]["conectada"] and det["arquivos"][0]["unidade"] == "HD de teste"
    pilha = cliente.get(f"/api/midias/{raw}/detalhes").json()["pilha"]
    assert {p["formato"] for p in pilha} >= {"JPEG", "DNG"}


def test_mes_invalido_e_sem_data(cliente):
    assert cliente.get("/api/linha/itens?meses=abc").status_code == 400
    assert cliente.get("/api/linha/itens?meses=").json() == {"": []}


def test_baixar_varias_em_zip(cliente, unidade_teste):
    _, itens = _todos_itens(cliente)
    ids = [i[0] for lista in itens.values() for i in lista][:5]
    r = cliente.post("/api/baixar", json={"ids": ids + ids[:1]})
    assert r.status_code == 200 and r.json()["quantidade"] == 5
    z = cliente.get(f"/api/baixar/{r.json()['codigo']}")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(z.content)) as arq:
        assert arq.testzip() is None
        assert len(arq.namelist()) == 5
    assert cliente.get("/api/baixar/inexistente").status_code == 404
    # HD desconectado: avisa em vez de gerar um ZIP vazio (Regra 4).
    unidade_teste.estado["conectada"] = False
    cliente.app.state.estado.motor.atualizar_unidades()
    assert cliente.post("/api/baixar", json={"ids": ids}).status_code == 409


def test_tela_sempre_atualizada_e_tipos_certos(cliente):
    r = cliente.get("/")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
    arquivos = re.findall(r'(?:src|href)="/web/([^"]+)"', r.text)
    assert len(arquivos) >= 2 and any(a.endswith(".js") for a in arquivos) and any(a.endswith(".css") for a in arquivos)
    for arq in arquivos:
        tipo = {"css": "text/css", "js": "javascript", "svg": "image/svg+xml", "png": "image/png"}[arq.rsplit(".", 1)[1]]
        r = cliente.get(f"/web/{arq}")
        assert r.status_code == 200 and tipo in r.headers["content-type"], arq
        assert r.headers["cache-control"] == "no-cache"


def test_50_mil_midias_respondem_rapido(pastas):
    """Pronta quando: navegar por 50 mil fotos sem travar. A API tem que responder num piscar."""
    con = abrir_banco(pastas)
    con.execute("INSERT INTO unidades (serial, rotulo) VALUES ('X', 'HD')")
    con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (1, '', 'B')")
    con.execute("BEGIN")
    for i in range(50_000):
        ano, mes, dia = 2005 + i % 21, 1 + (i // 21) % 12, 1 + i % 28
        con.execute("INSERT INTO midias (id, hash, tipo, tamanho, largura, altura, data_local) "
                    "VALUES (?, ?, 'foto', 1000, 4000, 3000, ?)",
                    (i + 1, f"{i:064x}", f"{ano}-{mes:02d}-{dia:02d}T12:{i % 60:02d}:00"))
        con.execute("INSERT INTO arquivos (unidade_id, biblioteca_id, caminho_relativo, tamanho, modificado_em, "
                    "midia_id, status) VALUES (1, 1, ?, 1000, 0, ?, 'ok')", (f"f/{i}.jpg", i + 1))
    con.execute("COMMIT")
    con.close()
    with TestClient(criar_app(pastas, detector=lambda: [], iniciar_motor=False)) as c:
        t = time.perf_counter()
        meses = c.get("/api/linha/meses").json()
        t_meses = time.perf_counter() - t
        assert meses["total"] == 50_000 and len(meses["meses"]) == 252
        t = time.perf_counter()
        varios = c.get("/api/linha/itens?meses=" + ",".join(m for m, _ in meses["meses"][:6])).json()
        t_itens = time.perf_counter() - t
        assert sum(len(v) for v in varios.values()) == sum(n for _, n in meses["meses"][:6])
        tamanho = len(json.dumps(varios))
    print(f"meses {t_meses:.3f}s, itens {t_itens:.3f}s, {tamanho} bytes")
    assert t_meses < 1.5, t_meses
    assert t_itens < 0.5, t_itens
    assert tamanho / sum(len(v) for v in varios.values()) < 80  # formato compacto


def test_previa_de_video_ao_passar_o_mouse(cliente, pastas, unidade_teste):
    from galeria.externos import localizar_ffmpeg
    from galeria.videos import analisar_video

    ffmpeg = localizar_ffmpeg()
    if not ffmpeg:
        pytest.skip("FFmpeg não disponível")
    _, itens = _todos_itens(cliente)
    videos = [i for lista in itens.values() for i in lista if i[4]]
    fotos = [i for lista in itens.values() for i in lista if not i[4]]
    assert videos
    for v in videos:
        r = cliente.get(f"/api/midias/{v[0]}/previa-video")
        assert r.status_code == 200 and r.headers["content-type"] == "video/mp4", r.text
        assert "immutable" in r.headers["cache-control"]
        arq = pastas.miniaturas / "teste-previa.mp4"
        arq.write_bytes(r.content)
        info = analisar_video(ffmpeg, str(arq))
        assert info.audio is None and info.altura <= 360 and info.duracao <= 4.2
    assert cliente.get(f"/api/midias/{fotos[0][0]}/previa-video").status_code == 400
    # Já feita: continua saindo mesmo com o HD desconectado.
    unidade_teste.estado["conectada"] = False
    cliente.app.state.estado.motor.atualizar_unidades()
    assert cliente.get(f"/api/midias/{videos[0][0]}/previa-video").status_code == 200
