"""Etapa 7.3 — Texto dentro das fotos (prints, documentos).

Como na busca e nas pessoas, os modelos de verdade não entram nos testes. Aqui o "detector de mentira" vê como
texto todo pixel escuro (cada bloco escuro vira uma linha), e o "leitor de mentira" lê uma frase pela cor do bloco:
vermelho escuro = "boleto bancario vencimento", azul escuro = "Promoção de Natal 2026".
O dicionário de letras é um inference.yml no formato do PaddleOCR (com aspas, apóstrofo, barra...).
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

from galeria import geracao, ia, texto  # noqa: E402
from galeria.banco import abrir_banco  # noqa: E402
from galeria.config import carregar_config, salvar_config  # noqa: E402
from galeria.externos import localizar_ffmpeg  # noqa: E402
from galeria.servidor import criar_app  # noqa: E402
from galeria.unidades import UnidadeDetectada, cadastrar_unidade  # noqa: E402
from galeria.varredura import processar_pendentes, varrer_biblioteca  # noqa: E402

FRASE_VERMELHA = "boleto bancario vencimento"
FRASE_AZUL = "Promoção de Natal 2026"
VERMELHO_ESCURO = (110, 0, 0)
AZUL_ESCURO = (0, 0, 110)
# O dicionário: letras comuns + as difíceis de escrever no YAML (apóstrofo, aspas, barra, dois-pontos)
LETRAS = list("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZçãõáéíóúâêô") + ["'", '"', "\\", ":", "-"]


def _yml(letras) -> str:
    linhas = ["Global:", "  model_name: latin_PP-OCRv5_mobile_rec", "PostProcess:", "  name: CTCLabelDecode",
              "  character_dict:"]
    for c in letras:
        if c == "'":
            linhas.append("  - ''''")
        elif c == "\\":
            linhas.append("  - \\")
        elif c.isalnum() and not c.isdigit():
            linhas.append(f"  - {c}")
        else:
            linhas.append(f"  - '{c}'")
    linhas += ["PreProcess:", "  transform_ops:", "  - DecodeImage:", "      channel_first: false"]
    return "\n".join(linhas) + "\n"


def _modelo(nos, entradas, saidas, iniciais, caminho: Path):
    g = helper.make_graph(nos, "falso", entradas, saidas, iniciais)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(helper.make_model(g, opset_imports=[helper.make_opsetid("", 17)], ir_version=9).SerializeToString())


def criar_texto_falso(pasta_modelos: Path):
    # Detector: média dos 3 canais (normalizados) * -3 -> sigmoide. Escuro ~ 1, claro ~ 0.
    det = pasta_modelos / ia.TEXTO_DET["nome"]
    _modelo([helper.make_node("ReduceMean", ["x"], ["m"], axes=[1], keepdims=1),
             helper.make_node("Mul", ["m", "k"], ["mk"]),
             helper.make_node("Sigmoid", ["mk"], ["fetch_name_0"])],
            [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 3, "h", "w"])],
            [helper.make_tensor_value_info("fetch_name_0", TensorProto.FLOAT, [1, 1, "h", "w"])],
            [numpy_helper.from_array(np.array(-3.0, dtype=np.float32), "k")], det / "inference.onnx")
    (det / "inference.yml").write_text("Global:\n  model_name: PP-OCRv5_mobile_det\n", encoding="utf-8")
    (det / ".completo").write_text("{}")
    # Leitor: d = (vermelho - azul) da linha; cada passo de tempo aponta uma letra de uma frase ou da outra.
    rec = pasta_modelos / ia.TEXTO_REC["nome"]
    alfabeto = [""] + LETRAS + [" "]
    classes = len(alfabeto)
    passos = 2 * max(len(FRASE_VERMELHA), len(FRASE_AZUL)) + 1
    a = np.zeros((1, passos * classes), dtype=np.float32)
    base = np.zeros((1, passos * classes), dtype=np.float32)

    def letra(t, frase):
        k = t // 2
        if t % 2 == 0 or k >= len(frase):
            return None
        return alfabeto.index(frase[k])
    for t in range(passos):
        v, z = letra(t, FRASE_VERMELHA), letra(t, FRASE_AZUL)
        if v is not None:
            a[0, t * classes + v] += 400
        if z is not None:
            a[0, t * classes + z] -= 400
        base[0, t * classes] = 1.0          # em branco quando nenhuma das frases tem letra ali
    _modelo([helper.make_node("GlobalAveragePool", ["x"], ["g"]),
             helper.make_node("Flatten", ["g"], ["f"]),                       # (n, 3) em B, G, R
             helper.make_node("MatMul", ["f", "sel"], ["d"]),                 # (n, 1) = R - B
             helper.make_node("MatMul", ["d", "A"], ["l"]),
             helper.make_node("Add", ["l", "B0"], ["lb"]),
             helper.make_node("Reshape", ["lb", "forma"], ["r"]),
             helper.make_node("Softmax", ["r"], ["fetch_name_0"], axis=2)],
            [helper.make_tensor_value_info("x", TensorProto.FLOAT, ["n", 3, 48, "w"])],
            [helper.make_tensor_value_info("fetch_name_0", TensorProto.FLOAT, ["n", passos, classes])],
            [numpy_helper.from_array(np.array([[-1.0], [0.0], [1.0]], dtype=np.float32), "sel"),
             numpy_helper.from_array(a, "A"), numpy_helper.from_array(base, "B0"),
             numpy_helper.from_array(np.array([-1, passos, classes], dtype=np.int64), "forma")], rec / "inference.onnx")
    (rec / "inference.yml").write_text(_yml(LETRAS), encoding="utf-8")
    (rec / ".completo").write_text("{}")


def _foto(caminho: Path, blocos: list, quando: datetime):
    img = Image.new("RGB", (900, 600), (245, 245, 245))
    for cor, caixa in blocos:
        img.paste(cor, caixa)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    img.save(caminho)
    os.utime(caminho, (quando.timestamp(), quando.timestamp()))


@pytest.fixture
def com_textos(tmp_path, pastas, exiftool):
    raiz = tmp_path / "HD"
    f = raiz / "fotos"
    _foto(f / "boleto.png", [(VERMELHO_ESCURO, (60, 60, 700, 110))], datetime(2025, 1, 1))
    _foto(f / "promo.png", [(AZUL_ESCURO, (100, 300, 600, 340))], datetime(2025, 1, 2))
    _foto(f / "doc.png", [(VERMELHO_ESCURO, (60, 60, 700, 110)), (AZUL_ESCURO, (60, 300, 600, 340))], datetime(2025, 1, 3))
    _foto(f / "paisagem.png", [], datetime(2025, 1, 4))
    u = UnidadeDetectada("T", "TXT-1", None, "HD", "NTFS", "removivel", None, None, str(raiz))
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, u, "HD")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'T')", (uid,)).lastrowid
    varrer_biblioteca(con, bid, str(raiz))
    processar_pendentes(con, exiftool, {uid: str(raiz)})
    geracao.gerar_miniaturas_pendentes(con, pastas.miniaturas, {uid: str(raiz)}, exiftool.executavel, localizar_ffmpeg())
    criar_texto_falso(tmp_path / "modelos")
    salvar_config(pastas, {**carregar_config(pastas), "ia_ligada": True, "pasta_modelos": str(tmp_path / "modelos")})
    ids = {r["n"]: r["midia_id"] for r in con.execute(
        "SELECT midia_id, replace(substr(caminho_relativo, 7), '.png', '') AS n FROM arquivos")}
    yield {"con": con, "ids": ids, "pastas": pastas, "u": u}
    con.close()


def test_dicionario_do_paddleocr(tmp_path):
    p = tmp_path / "inference.yml"
    p.write_text(_yml(LETRAS), encoding="utf-8")
    assert texto.ler_dicionario(p) == LETRAS
    t = tmp_path / "dict.txt"
    t.write_text("a\nb\nç\n", encoding="utf-8")
    assert texto.ler_dicionario(t) == ["a", "b", "ç"]


def test_manchas_viram_linhas():
    mapa = np.zeros((40, 60), dtype=np.float32)
    mapa[5:10, 5:30] = 0.9            # uma linha
    mapa[20:25, 10:20] = 0.8          # outra
    mapa[25, 20] = 0.8                # encosta na diagonal: é a mesma mancha
    mapa[30:35, 40:58] = 0.2          # fraca demais: não é texto
    m = sorted(texto._manchas(mapa, 0.3))
    assert [(x0, y0, x1, y1) for x0, y0, x1, y1, _ in m] == [(5, 5, 30, 10), (10, 20, 21, 26)]
    assert all(abs(n - 0.85) < 0.06 for *_, n in m)
    assert texto._manchas(np.zeros((8, 8), dtype=np.float32), 0.3) == []


def test_ordem_de_leitura():
    linhas = [(0.5, 0.1, 0.2, 0.05, "B", 1), (0.1, 0.11, 0.2, 0.05, "A", 1), (0.1, 0.5, 0.2, 0.05, "C", 1)]
    assert [l[4] for l in texto.em_ordem_de_leitura(linhas)] == ["A", "B", "C"]
    assert texto.consulta_fts("Conta de LUZ!") == '"conta"* "de"* "luz"*'
    assert texto.consulta_fts("  ... ") is None


def test_le_o_texto_e_a_busca_acha(com_textos):
    x = com_textos
    con, ids = x["con"], x["ids"]
    r = texto.ler_textos(con, carregar_config(x["pastas"]), x["pastas"].miniaturas)
    assert r == {"fotos": 4, "com_texto": 2, "erros": 0}
    lidos = {row["midia_id"]: row["texto"] for row in con.execute("SELECT midia_id, texto FROM textos")}
    assert lidos[ids["boleto"]] == FRASE_VERMELHA
    assert lidos[ids["promo"]] == FRASE_AZUL
    assert lidos[ids["doc"]] == FRASE_VERMELHA + "\n" + FRASE_AZUL        # de cima para baixo
    assert lidos[ids["paisagem"]] == ""
    assert texto.ler_textos(con, carregar_config(x["pastas"]), x["pastas"].miniaturas)["fotos"] == 0   # não relê
    # busca sem acento e por começo de palavra
    assert set(texto.buscar(con, "promocao")) == {ids["promo"], ids["doc"]}
    assert set(texto.buscar(con, "BOLET venc")) == {ids["boleto"], ids["doc"]}
    assert texto.buscar(con, "natal boleto") == [ids["doc"]]
    assert texto.buscar(con, "xyz") == [] and texto.buscar(con, "\"*(") == []
    # trocar o texto atualiza o índice; apagar a foto apaga o texto
    con.execute("UPDATE textos SET texto = 'outra coisa' WHERE midia_id = ?", (ids["boleto"],))
    assert ids["boleto"] not in texto.buscar(con, "boleto")
    assert texto.buscar(con, "outra") == [ids["boleto"]]


def test_api_busca_texto_da_foto_e_lista(com_textos):
    x = com_textos
    ids = x["ids"]
    texto.ler_textos(x["con"], carregar_config(x["pastas"]), x["pastas"].miniaturas)
    with TestClient(criar_app(x["pastas"], detector=lambda: [x["u"]], iniciar_motor=False)) as c:
        # Sem o modelo da busca (SigLIP), o texto escrito ainda acha
        b = c.get("/api/busca", params={"q": "Promoção"}).json()
        assert b["total"] == 2 and b["no_texto"] == 2
        assert c.get("/api/linha/meses", params={"fonte": "busca:Promoção", "ordem": "relevancia"}).json()["total"] == 2
        assert c.get("/api/busca", params={"q": "girafa"}).status_code == 409       # nada escrito e sem SigLIP
        t = c.get(f"/api/midias/{ids['doc']}/texto").json()
        assert t["lido"] and t["texto"].startswith("boleto") and len(t["linhas"]) == 2
        x0, y0, w, h = t["linhas"][0][:4]
        assert 0.02 < x0 < 0.07 and 0.04 < y0 < 0.1 and 0.7 < w < 0.85 and 0.05 < h < 0.25
        assert c.get(f"/api/midias/{ids['paisagem']}/texto").json()["texto"] == ""
        assert c.get("/api/midias/999999/texto").status_code == 404
        # "Prints e documentos": só as com bastante texto
        com = c.get("/api/linha/meses", params={"fonte": "com_texto"}).json()
        assert com["total"] == 2
        estado = c.get("/api/ia").json()
        assert estado["texto_ligado"] and estado["modelo_texto"]["pronto"]
        assert estado["textos"] == {"total": 4, "feitas": 4, "erros": 0, "com_texto": 2}
        assert c.patch("/api/ia", json={"texto": False}).json()["texto_ligado"] is False
        assert ia.TEXTO_DET not in ia.modelos_necessarios(carregar_config(x["pastas"]))
        # foto na lixeira sai da busca pelo texto
        c.post("/api/midias/acao", json={"ids": [ids["promo"]], "acao": "lixeira"})
        assert c.get("/api/busca", params={"q": "natal"}).json()["no_texto"] == 1


def test_motor_le_o_texto_sozinho(com_textos):
    """Com a IA ligada e os modelos de texto prontos, a tarefa "texto" do motor lê as fotos."""
    x = com_textos
    from galeria.motor import Motor
    m = Motor(x["pastas"], detector=lambda: [x["u"]], vigiar_pastas=False)
    m.con_trabalho = abrir_banco(x["pastas"])
    try:
        m._executar("texto", {})
    finally:
        m.con_trabalho.close()
    assert texto.contar(x["con"])["feitas"] == 4
