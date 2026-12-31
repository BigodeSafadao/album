"""Etapa 7.2 — Pessoas: achar rostos, juntar por pessoa, dar nome, juntar duas, corrigir.

Como na busca, os modelos de verdade (~180 MB) não entram nos testes. Aqui o "detector de mentira" acha um rosto
quando há um quadrado colorido em dois lugares fixos da foto (640x640), com os 5 pontos (olhos, nariz, boca) nos
lugares certos; e o "reconhecedor de mentira" descreve o rosto pela cor. Mesma cor = mesma pessoa.
"""

import os
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

onnx = pytest.importorskip("onnx")
pytest.importorskip("onnxruntime")
from onnx import TensorProto, helper, numpy_helper  # noqa: E402

from galeria import geracao, ia, rostos  # noqa: E402
from galeria.banco import abrir_banco  # noqa: E402
from galeria.config import carregar_config, salvar_config  # noqa: E402
from galeria.externos import localizar_ffmpeg  # noqa: E402
from galeria.servidor import criar_app  # noqa: E402
from galeria.unidades import UnidadeDetectada, cadastrar_unidade  # noqa: E402
from galeria.varredura import processar_pendentes, varrer_biblioteca  # noqa: E402

# Dois lugares onde o detector de mentira "vê" rostos: células (linha 5, coluna 5) e (5, 15) do passo 32.
LUGARES = [(5, 5), (5, 15)]
LADO = 128


def _caixa(lugar):
    y, x = lugar
    cx, cy = x * 32, y * 32
    return cx - LADO // 2, cy - LADO // 2          # canto de cima/esquerda


def criar_rostos_falsos(base: Path) -> dict[str, bytes]:
    arquivos = {}
    n32 = 20 * 20 * 2
    nos, iniciais = [], []
    soma = None
    for k, lugar in enumerate(LUGARES):
        x0, y0 = _caixa(lugar)
        nos += [helper.make_node("Slice", ["input.1", f"ini{k}", f"fim{k}"], [f"reg{k}"]),
                helper.make_node("Abs", [f"reg{k}"], [f"abs{k}"]),
                helper.make_node("ReduceMean", [f"abs{k}"], [f"nota{k}"], keepdims=0),
                helper.make_node("Mul", [f"mascara{k}", f"nota{k}"], [f"parte{k}"])]
        iniciais += [numpy_helper.from_array(np.array([0, 0, y0, x0], dtype=np.int64), f"ini{k}"),
                     numpy_helper.from_array(np.array([1, 3, y0 + LADO, x0 + LADO], dtype=np.int64), f"fim{k}")]
        m = np.zeros((n32, 1), dtype=np.float32)
        m[(lugar[0] * 20 + lugar[1]) * 2, 0] = 1
        iniciais.append(numpy_helper.from_array(m, f"mascara{k}"))
        if soma is None:
            soma = f"parte{k}"
        else:
            nos.append(helper.make_node("Add", [soma, f"parte{k}"], ["s32"]))
    b32 = np.zeros((n32, 4), dtype=np.float32)
    k32 = np.zeros((n32, 10), dtype=np.float32)
    for lugar in LUGARES:
        i = (lugar[0] * 20 + lugar[1]) * 2
        b32[i] = LADO / 2 / 32
        x0, y0 = _caixa(lugar)
        cx, cy = lugar[1] * 32, lugar[0] * 32
        pts = np.array([x0, y0]) + rostos.ARCFACE * (LADO / 112)
        k32[i] = ((pts - np.array([cx, cy])) / 32).reshape(-1)
    consts = {"s8": np.zeros((12800, 1)), "s16": np.zeros((3200, 1)), "b8": np.zeros((12800, 4)),
              "b16": np.zeros((3200, 4)), "b32": b32, "k8": np.zeros((12800, 10)), "k16": np.zeros((3200, 10)), "k32": k32}
    for nome, valor in consts.items():
        iniciais.append(numpy_helper.from_array(valor.astype(np.float32), "c_" + nome))
        nos.append(helper.make_node("Identity", ["c_" + nome], [nome]))
    formas = {"s8": [12800, 1], "s16": [3200, 1], "s32": [n32, 1], "b8": [12800, 4], "b16": [3200, 4], "b32": [n32, 4],
              "k8": [12800, 10], "k16": [3200, 10], "k32": [n32, 10]}
    saidas = [helper.make_tensor_value_info(n, TensorProto.FLOAT, formas[n])
              for n in ("s8", "s16", "s32", "b8", "b16", "b32", "k8", "k16", "k32")]
    g = helper.make_graph(nos, "det", [helper.make_tensor_value_info("input.1", TensorProto.FLOAT, [1, 3, 640, 640])],
                          saidas, iniciais)
    arquivos["detection/model.onnx"] = helper.make_model(g, opset_imports=[helper.make_opsetid("", 17)],
                                                         ir_version=9).SerializeToString()
    w = np.zeros((3, 8), dtype=np.float32)
    w[0, 0] = w[1, 1] = w[2, 2] = 1
    g = helper.make_graph(
        [helper.make_node("GlobalAveragePool", ["input.1"], ["m"]), helper.make_node("Flatten", ["m"], ["f"]),
         helper.make_node("MatMul", ["f", "W"], ["683"])],
        "rec", [helper.make_tensor_value_info("input.1", TensorProto.FLOAT, [1, 3, 112, 112])],
        [helper.make_tensor_value_info("683", TensorProto.FLOAT, [1, 8])], [numpy_helper.from_array(w, "W")])
    arquivos["recognition/model.onnx"] = helper.make_model(g, opset_imports=[helper.make_opsetid("", 17)],
                                                           ir_version=9).SerializeToString()
    for nome, dados in arquivos.items():
        (base / nome).parent.mkdir(parents=True, exist_ok=True)
        (base / nome).write_bytes(dados)
    (base / ".completo").write_text("{}")
    return arquivos


VERMELHO, AZUL, VERDE = (220, 30, 30), (30, 40, 225), (20, 235, 20)


def _foto(caminho: Path, rostos_cores: list, quando: datetime, ruido: int = 0):
    img = Image.new("RGB", (640, 640), (128, 128, 128))
    for lugar, cor in zip(LUGARES, rostos_cores):
        if cor:
            x0, y0 = _caixa(lugar)
            img.paste(tuple(max(0, min(255, c + ruido)) for c in cor), (x0, y0, x0 + LADO, y0 + LADO))
    caminho.parent.mkdir(parents=True, exist_ok=True)
    img.save(caminho)
    os.utime(caminho, (quando.timestamp(), quando.timestamp()))


@pytest.fixture
def com_rostos(tmp_path, pastas, exiftool):
    raiz = tmp_path / "HD"
    f = raiz / "fotos"
    for i in range(3):
        _foto(f / f"ana{i}.png", [VERMELHO], datetime(2024, 1, 1 + i), ruido=i * 5)
        _foto(f / f"beto{i}.png", [None, AZUL], datetime(2024, 2, 1 + i), ruido=-i * 5)
    _foto(f / "ana_e_beto.png", [VERMELHO, AZUL], datetime(2024, 3, 1), ruido=3)
    _foto(f / "verde_sozinho.png", [VERDE], datetime(2024, 3, 2))
    _foto(f / "paisagem.png", [], datetime(2024, 3, 3))
    u = UnidadeDetectada("T", "RST-1", None, "HD", "NTFS", "removivel", None, None, str(raiz))
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, u, "HD")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'T')", (uid,)).lastrowid
    varrer_biblioteca(con, bid, str(raiz))
    processar_pendentes(con, exiftool, {uid: str(raiz)})
    geracao.gerar_miniaturas_pendentes(con, pastas.miniaturas, {uid: str(raiz)}, exiftool.executavel, localizar_ffmpeg())
    criar_rostos_falsos(tmp_path / "modelos" / ia.ROSTOS["nome"])
    salvar_config(pastas, {**carregar_config(pastas), "ia_ligada": True, "pasta_modelos": str(tmp_path / "modelos")})

    def ids():
        return {r["n"]: r["midia_id"] for r in con.execute(
            "SELECT midia_id, replace(substr(caminho_relativo, 7), '.png', '') AS n FROM arquivos")}
    yield {"con": con, "ids": ids, "pastas": pastas, "u": u, "raiz": raiz, "uid": uid, "bid": bid, "exiftool": exiftool}
    con.close()


def _ler(x):
    return rostos.ler_rostos(x["con"], carregar_config(x["pastas"]), x["pastas"].miniaturas)


def test_alinhamento_leva_os_pontos_para_o_modelo():
    pts = np.array([10, 20]) + rostos.ARCFACE * 2.5
    m = rostos._umeyama(pts, rostos.ARCFACE)
    volta = (m[:, :2] @ pts.T).T + m[:, 2]
    assert np.allclose(volta, rostos.ARCFACE, atol=1e-4)
    girado = pts @ np.array([[0, -1], [1, 0]])               # rosto deitado: continua alinhando
    m = rostos._umeyama(girado, rostos.ARCFACE)
    assert np.allclose((m[:, :2] @ girado.T).T + m[:, 2], rostos.ARCFACE, atol=1e-4)
    caixas = np.array([[0, 0, 10, 10], [1, 1, 11, 11], [50, 50, 60, 60]], dtype=np.float32)
    assert rostos._nms(caixas, np.array([0.9, 0.8, 0.7])) == [0, 2]


def test_acha_os_rostos_e_junta_por_pessoa(com_rostos):
    x = com_rostos
    r = _ler(x)
    assert r == {"fotos": 9, "rostos": 9, "erros": 0}           # 3 Ana + 3 Beto + 2 na foto dos dois + 1 verde
    assert _ler(x)["fotos"] == 0                                # só uma vez
    g = rostos.agrupar(x["con"])
    assert g["pessoas_novas"] == 2 and g["atribuidos"] == 8     # o verde (1 foto só) fica sem pessoa
    ids = x["ids"]()
    por = {}
    for linha in x["con"].execute("SELECT midia_id, pessoa_id FROM rostos WHERE pessoa_id IS NOT NULL"):
        por.setdefault(linha["pessoa_id"], set()).add(linha["midia_id"])
    grupos = sorted(por.values(), key=lambda s: min(s))
    assert {ids["ana0"], ids["ana1"], ids["ana2"], ids["ana_e_beto"]} in grupos
    assert {ids["beto0"], ids["beto1"], ids["beto2"], ids["ana_e_beto"]} in grupos
    caixa = x["con"].execute("SELECT x, y, w, h FROM rostos WHERE midia_id = ?", (ids["ana0"],)).fetchone()
    assert abs(caixa["x"] - 96 / 640) < 0.01 and abs(caixa["w"] - 128 / 640) < 0.01
    assert rostos.agrupar(x["con"]) == {"atribuidos": 0, "pessoas_novas": 0}     # nada novo


def test_telas_de_pessoas(com_rostos):
    x = com_rostos
    _ler(x)
    rostos.agrupar(x["con"])
    ids = x["ids"]()
    with TestClient(criar_app(x["pastas"], detector=lambda: [x["u"]], iniciar_motor=False)) as c:
        lista = c.get("/api/pessoas").json()
        assert len(lista["pessoas"]) == 2 and all(p["fotos"] == 4 and p["capa"] for p in lista["pessoas"])
        assert lista["leitura"]["feitas"] == lista["leitura"]["total"] == 9
        ana = next(p["id"] for p in lista["pessoas"] if ids["ana0"] in
                   [i[0] for v in c.get(f"/api/linha/itens?fonte=pessoa:{p['id']}&meses=2024-01").json().values() for i in v])
        beto = next(p["id"] for p in lista["pessoas"] if p["id"] != ana)
        assert c.patch(f"/api/pessoas/{ana}", json={"nome": "  Ana   Paula "}).json()["nome"] == "Ana Paula"
        r = c.patch(f"/api/pessoas/{beto}", json={"nome": "ana paula"})
        assert r.status_code == 409 and r.json()["detail"]["outra"] == ana          # nome repetido: pergunta
        c.patch(f"/api/pessoas/{beto}", json={"nome": "Beto"})
        assert c.get(f"/api/linha/meses?fonte=pessoa:{beto}").json()["total"] == 4
        # quem está na foto (visualizador) e o recorte do rosto
        nafoto = c.get(f"/api/midias/{ids['ana_e_beto']}/rostos").json()
        assert [r["nome"] for r in nafoto] == ["Ana Paula", "Beto"]
        img = c.get(f"/api/rostos/{nafoto[0]['id']}/imagem")
        assert img.status_code == 200 and img.headers["content-type"] == "image/webp"
        assert Image.open(__import__("io").BytesIO(img.content)).size == (192, 192)
        # "Não é o Beto": sai dele e o agrupamento automático não põe de volta
        c.post(f"/api/rostos/{nafoto[1]['id']}/pessoa", json={"pessoa_id": None})
        assert c.get(f"/api/pessoas/{beto}").json()["fotos"] == 3
        rostos.agrupar(x["con"])
        assert c.get(f"/api/pessoas/{beto}").json()["fotos"] == 3
        # busca pelo nome, mesmo sem o modelo da busca
        b = c.get("/api/busca?q=paula").json()
        assert [p["nome"] for p in b["pessoas"]] == ["Ana Paula"] and b["sem_ia"]
        b = c.get("/api/busca?q=Aná").json()                     # o primeiro nome (sem ligar para acento) = a pessoa
        assert b["pessoa"]["id"] == ana and b["total"] == 4
        # esconder
        c.patch(f"/api/pessoas/{beto}", json={"oculta": True})
        assert [p["nome"] for p in c.get("/api/pessoas").json()["pessoas"]] == ["Ana Paula"]
        assert c.get("/api/pessoas").json()["ocultas"] == 1
        assert len(c.get("/api/pessoas?ocultas=true").json()["pessoas"]) == 2
        # juntar: o Beto vem para a Ana (só para testar) e some
        j = c.post(f"/api/pessoas/{ana}/juntar", json={"outra": beto}).json()
        assert j["fotos"] == 7 and c.get(f"/api/pessoas/{beto}").status_code == 404
        assert c.post(f"/api/pessoas/{ana}/juntar", json={"outra": ana}).status_code == 400
        # foto na lixeira sai da conta; na pasta trancada o rosto "não existe"
        c.post("/api/midias/acao", json={"ids": [ids["ana0"]], "acao": "lixeira"})
        assert c.get(f"/api/pessoas/{ana}").json()["fotos"] == 6
        rid = c.get(f"/api/midias/{ids['ana1']}/rostos").json()[0]["id"]
        x["con"].execute("UPDATE midias SET trancada = 1 WHERE id = ?", (ids["ana1"],))
        assert c.get(f"/api/rostos/{rid}/imagem").status_code == 404
        assert c.get(f"/api/pessoas/{ana}").json()["fotos"] == 5
        # entradas ruins
        assert c.get("/api/pessoas/99999999").status_code == 404
        assert c.patch("/api/pessoas/99999999999999999999", json={"nome": "x"}).status_code in (400, 404, 422)
        assert c.post("/api/rostos/123456/pessoa", json={"pessoa_id": None}).status_code == 404
        assert c.patch(f"/api/pessoas/{ana}", json={"capa_rosto_id": 999999}).status_code == 400
        assert c.get("/api/linha/meses?fonte=pessoa:99999999999999999999999").status_code == 400


def test_fotos_novas_entram_na_pessoa_certa(com_rostos):
    x = com_rostos
    _ler(x)
    rostos.agrupar(x["con"])
    _foto(x["raiz"] / "fotos" / "ana_nova.png", [VERMELHO], datetime(2025, 5, 5), ruido=8)
    varrer_biblioteca(x["con"], x["bid"], str(x["raiz"]))
    processar_pendentes(x["con"], x["exiftool"], {x["uid"]: str(x["raiz"])})
    geracao.gerar_miniaturas_pendentes(x["con"], x["pastas"].miniaturas, {x["uid"]: str(x["raiz"])},
                                       x["exiftool"].executavel, localizar_ffmpeg())
    assert _ler(x)["rostos"] == 1
    g = rostos.agrupar(x["con"])
    assert g == {"atribuidos": 1, "pessoas_novas": 0}
    nova = x["ids"]()["ana_nova"]
    pessoa = x["con"].execute("SELECT pessoa_id FROM rostos WHERE midia_id = ?", (nova,)).fetchone()[0]
    ana0 = x["con"].execute("SELECT pessoa_id FROM rostos WHERE midia_id = ?", (x["ids"]()["ana0"],)).fetchone()[0]
    assert pessoa == ana0


def test_corrigir_um_rosto_para_pessoa_nova_e_limpar_vazias(com_rostos):
    x = com_rostos
    _ler(x)
    rostos.agrupar(x["con"])
    with TestClient(criar_app(x["pastas"], detector=lambda: [x["u"]], iniciar_motor=False)) as c:
        verde = c.get(f"/api/midias/{x['ids']()['verde_sozinho']}/rostos").json()[0]
        assert verde["pessoa_id"] is None
        r = c.post(f"/api/rostos/{verde['id']}/pessoa", json={"nova": True}).json()
        assert r["pessoa_id"] and c.get(f"/api/pessoas/{r['pessoa_id']}").json()["fotos"] == 1
        c.post(f"/api/rostos/{verde['id']}/pessoa", json={"pessoa_id": None})
        assert c.get(f"/api/pessoas/{r['pessoa_id']}").status_code == 404           # ficou vazia: some


def test_tarefa_do_motor(com_rostos):
    from galeria.motor import Motor
    x = com_rostos
    m = Motor(x["pastas"], detector=lambda: [x["u"]], vigiar_pastas=False)
    salvar_config(x["pastas"], {**carregar_config(x["pastas"]), "ia_rostos": False})
    m._executar("rostos", {})
    assert rostos.contar(x["con"])["feitas"] == 0
    salvar_config(x["pastas"], {**carregar_config(x["pastas"]), "ia_rostos": True})
    m._executar("rostos", {})
    assert rostos.contar(x["con"])["feitas"] == 9 and m.progresso.fase == "rostos"
    assert x["con"].execute("SELECT 1 FROM tarefas WHERE tipo = 'agrupar_rostos' AND status = 'pendente'").fetchone()
    m._executar("agrupar_rostos", {})
    assert rostos.contar(x["con"])["pessoas"] == 2
    # o "ia" (busca) sem o modelo da busca chama os rostos mesmo assim
    x["con"].execute("DELETE FROM tarefas")
    x["con"].execute("DELETE FROM ia_rostos_lidos")
    m._executar("ia", {})
    assert x["con"].execute("SELECT 1 FROM tarefas WHERE tipo = 'rostos'").fetchone()


def test_apagar_a_midia_apaga_os_rostos(com_rostos):
    x = com_rostos
    _ler(x)
    rostos.agrupar(x["con"])
    mid = x["ids"]()["verde_sozinho"]
    rid = x["con"].execute("SELECT id FROM rostos WHERE midia_id = ?", (mid,)).fetchone()[0]
    with TestClient(criar_app(x["pastas"], detector=lambda: [x["u"]], iniciar_motor=False)) as c:
        assert c.get(f"/api/rostos/{rid}/imagem").status_code == 200           # recorte guardado no disco
    x["con"].execute("DELETE FROM arquivos WHERE midia_id = ?", (mid,))
    x["con"].execute("DELETE FROM midias WHERE id = ?", (mid,))
    assert not x["con"].execute("SELECT 1 FROM rostos WHERE midia_id = ?", (mid,)).fetchone()
    assert not x["con"].execute("SELECT 1 FROM ia_rostos_lidos WHERE midia_id = ?", (mid,)).fetchone()
    from galeria.ferramentas import limpar_cache
    r = limpar_cache(x["con"], x["pastas"].miniaturas, executar=True)      # o recorte que sobrou sai na Limpeza
    assert r["arquivos"] >= 1 and not list((x["pastas"].miniaturas / "rostos").glob(f"*/{rid}.webp"))


def test_pessoa_removida_nao_volta(com_rostos):
    """O × em Pessoas: some da lista, do Explorar e da foto aberta; rostos novos parecidos caem nela e também
    não aparecem. Dá para desfazer."""
    x = com_rostos
    _ler(x)
    rostos.agrupar(x["con"])
    with TestClient(criar_app(x["pastas"], detector=lambda: [x["u"]], iniciar_motor=False)) as c:
        ps = c.get("/api/pessoas").json()["pessoas"]
        alvo = ps[0]["id"]
        c.patch(f"/api/pessoas/{alvo}", json={"oculta": True})
        assert alvo not in [p["id"] for p in c.get("/api/pessoas").json()["pessoas"]]
        mid = [i[0] for i in c.get(f"/api/ids?fonte=pessoa:{alvo}").json()][0]
        assert all(r["pessoa_id"] != alvo for r in c.get(f"/api/midias/{mid}/rostos").json())
        # uma foto nova da mesma pessoa: entra na removida (não cria outra pessoa)
        cor = VERMELHO if ids_cor(x, alvo) == "vermelho" else AZUL
        _foto(x["raiz"] / "fotos" / "nova.png", [cor, None] if cor == VERMELHO else [None, cor], datetime(2025, 1, 1), ruido=6)
        varrer_biblioteca(x["con"], 1, str(x["raiz"]))
        processar_pendentes(x["con"], x["exiftool"], {x["uid"]: str(x["raiz"])})
        geracao.gerar_miniaturas_pendentes(x["con"], x["pastas"].miniaturas, {x["uid"]: str(x["raiz"])},
                                           x["exiftool"].executavel, localizar_ffmpeg())
        _ler(x)
        assert rostos.agrupar(x["con"])["pessoas_novas"] == 0
        assert len(c.get("/api/pessoas").json()["pessoas"]) == len(ps) - 1
        c.patch(f"/api/pessoas/{alvo}", json={"oculta": False})                    # desfazer
        assert len(c.get("/api/pessoas").json()["pessoas"]) == len(ps)


def ids_cor(x, pessoa_id):
    mid = x["con"].execute("SELECT midia_id FROM rostos WHERE pessoa_id = ? LIMIT 1", (pessoa_id,)).fetchone()[0]
    nome = x["con"].execute("SELECT caminho_relativo FROM arquivos WHERE midia_id = ?", (mid,)).fetchone()[0]
    return "vermelho" if "ana" in nome and "beto" not in nome else "azul"
