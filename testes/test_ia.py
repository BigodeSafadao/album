"""Etapa 7.1 — IA: busca por texto e fotos parecidas.

Os modelos de verdade (~1,5 GB) não cabem nos testes: aqui um "modelo de mentira" com as mesmas entradas e
saídas (imagem 224x224 -> vetor; texto -> vetor) entende só três cores. Assim dá para testar o caminho todo:
baixar e conferir, ler as fotos, buscar, ordenar, parecidas, ligar/desligar.
"""

import hashlib
import http.server
import json
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

onnx = pytest.importorskip("onnx")
pytest.importorskip("onnxruntime")
pytest.importorskip("tokenizers")
from onnx import TensorProto, helper, numpy_helper  # noqa: E402

from galeria import geracao, ia  # noqa: E402
from galeria.banco import abrir_banco  # noqa: E402
from galeria.config import carregar_config, salvar_config  # noqa: E402
from galeria.externos import localizar_ffmpeg  # noqa: E402
from galeria.servidor import criar_app  # noqa: E402
from galeria.unidades import UnidadeDetectada, cadastrar_unidade  # noqa: E402
from galeria.varredura import processar_pendentes, varrer_biblioteca  # noqa: E402

CORES = {"vermelho": (1, -1, -1), "verde": (-1, 1, -1), "azul": (-1, -1, 1)}


def criar_modelo_falso(base: Path) -> dict[str, bytes]:
    """Monta a pasta do modelo como o Immich publica. Devolve {arquivo: conteúdo}."""
    arquivos: dict[str, bytes] = {}
    # visual: média de cada canal -> [r, g, b, 0]
    w = np.zeros((3, 4), dtype=np.float32)
    w[0, 0] = w[1, 1] = w[2, 2] = 1
    g = helper.make_graph(
        [helper.make_node("GlobalAveragePool", ["image"], ["m"]),
         helper.make_node("Flatten", ["m"], ["f"]),
         helper.make_node("MatMul", ["f", "W"], ["saida"])],
        "visual", [helper.make_tensor_value_info("image", TensorProto.FLOAT, ["n", 3, 224, 224])],
        [helper.make_tensor_value_info("saida", TensorProto.FLOAT, ["n", 4])], [numpy_helper.from_array(w, "W")])
    arquivos["visual/model.onnx"] = helper.make_model(g, opset_imports=[helper.make_opsetid("", 17)], ir_version=9).SerializeToString()
    # textual: soma dos vetores das palavras
    vocab = {"<pad>": 0, "<unk>": 1, "<eos>": 2, "vermelho": 3, "verde": 4, "azul": 5}
    e = np.zeros((len(vocab), 4), dtype=np.float32)
    for palavra, cor in CORES.items():
        e[vocab[palavra], :3] = cor
    g = helper.make_graph(
        [helper.make_node("Cast", ["text"], ["t64"], to=TensorProto.INT64),
         helper.make_node("Gather", ["E", "t64"], ["g"]),
         helper.make_node("ReduceSum", ["g", "eixo"], ["saida"], keepdims=0)],
        "textual", [helper.make_tensor_value_info("text", TensorProto.INT32, [1, 8])],
        [helper.make_tensor_value_info("saida", TensorProto.FLOAT, [1, 4])],
        [numpy_helper.from_array(e, "E"), numpy_helper.from_array(np.array([1], dtype=np.int64), "eixo")])
    arquivos["textual/model.onnx"] = helper.make_model(g, opset_imports=[helper.make_opsetid("", 17)], ir_version=9).SerializeToString()
    from tokenizers import Tokenizer, models, pre_tokenizers
    tok = Tokenizer(models.WordLevel(vocab, unk_token="<unk>"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    arquivos["textual/tokenizer.json"] = tok.to_str().encode()
    arquivos["textual/tokenizer_config.json"] = json.dumps({"pad_token": "<pad>"}).encode()
    arquivos["textual/special_tokens_map.json"] = b"{}"
    arquivos["visual/preprocess_cfg.json"] = json.dumps({"size": [224, 224], "mean": [0.5] * 3, "std": [0.5] * 3,
                                                         "interpolation": "bicubic", "resize_mode": "squash"}).encode()
    arquivos["config.json"] = json.dumps({"embed_dim": 4, "text_cfg": {"context_length": 8,
                                                                      "tokenizer_kwargs": {"clean": "canonicalize"}}}).encode()
    for nome, dados in arquivos.items():
        (base / nome).parent.mkdir(parents=True, exist_ok=True)
        (base / nome).write_bytes(dados)
    (base / ".completo").write_text("{}")
    return arquivos


@pytest.fixture
def com_ia(tmp_path, pastas, exiftool):
    """Um HD com fotos de três cores, miniaturas prontas e a IA ligada com o modelo de mentira."""
    ffmpeg = localizar_ffmpeg()
    raiz = tmp_path / "HD"
    cores = {"vermelha1": (230, 20, 20), "vermelha2": (200, 40, 30), "verde1": (20, 220, 30), "verde2": (40, 180, 60),
             "azul1": (20, 30, 230), "roxa": (150, 20, 160)}
    for i, (nome, cor) in enumerate(cores.items()):
        (raiz / "fotos").mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (300 + i, 200), cor).save(raiz / "fotos" / f"{nome}.png")
    u = UnidadeDetectada("T", "IA-1", None, "HD", "NTFS", "removivel", None, None, str(raiz))
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, u, "HD")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'T')", (uid,)).lastrowid
    varrer_biblioteca(con, bid, str(raiz))
    processar_pendentes(con, exiftool, {uid: str(raiz)})
    geracao.gerar_miniaturas_pendentes(con, pastas.miniaturas, {uid: str(raiz)}, exiftool.executavel, ffmpeg)
    ids = {r["n"]: r["midia_id"] for r in con.execute(
        "SELECT midia_id, replace(substr(caminho_relativo, 7), '.png', '') AS n FROM arquivos")}
    pasta_modelos = tmp_path / "modelos"
    criar_modelo_falso(pasta_modelos / ia.CLIP["nome"])
    salvar_config(pastas, {**carregar_config(pastas), "ia_ligada": True, "pasta_modelos": str(pasta_modelos)})
    ia.INDICE.sujo = True
    ia.BUSCADOR.soltar()
    yield {"con": con, "ids": ids, "pastas": pastas, "u": u}
    con.close()
    ia.BUSCADOR.soltar()


def _ler(com_ia):
    return ia.ler_fotos(com_ia["con"], carregar_config(com_ia["pastas"]), com_ia["pastas"].miniaturas)


def test_le_as_fotos_e_busca_por_texto(com_ia):
    assert _ler(com_ia) == {"feitas": 6, "erros": 0}
    assert _ler(com_ia) == {"feitas": 0, "erros": 0}                   # só uma vez
    ids = com_ia["ids"]
    # corte aberto (todas as fotos), para conferir a ordem; o corte de verdade tem teste próprio
    salvar_config(com_ia["pastas"], {**carregar_config(com_ia["pastas"]),
                                     "ia_busca": {"z": -99, "faixa": 9, "forte": 99, "frases": ["{}"], "frases_pt": ["{}"],
                                                  "traduzir": False}})
    with TestClient(criar_app(com_ia["pastas"], detector=lambda: [com_ia["u"]], iniciar_motor=False)) as c:
        s = c.get("/api/ia").json()
        assert s["ligada"] and s["modelo"]["pronto"] and s["fotos"] == {"total": 6, "feitas": 6, "erros": 0}
        assert c.get("/api/busca?q=Vermelho!").json()["total"] == 6
        m = c.get("/api/linha/meses?fonte=busca:vermelho&ordem=relevancia").json()["meses"]
        assert m == [["", 6]]                                              # um grupo só
        itens = c.get("/api/linha/itens?fonte=busca:vermelho&ordem=relevancia&meses=").json()[""]
        ordem = [it[0] for it in itens]
        assert set(ordem[:2]) == {ids["vermelha1"], ids["vermelha2"]} and ordem[2] == ids["roxa"]
        primeiro = [it[0] for it in c.get("/api/linha/itens?fonte=busca:azul&ordem=relevancia&meses=").json()[""]][0]
        assert primeiro == ids["azul1"]
        # por data: as mesmas, na linha do tempo normal
        meses = c.get("/api/linha/meses?fonte=busca:vermelho").json()
        assert meses["total"] == 6 and "" not in [x[0] for x in meses["meses"]]
        # parecidas com uma verde: a outra verde primeiro (depois dela mesma)
        p = [it[0] for it in c.get(f"/api/linha/itens?fonte=parecidas:{ids['verde1']}&ordem=relevancia&meses=").json()[""]]
        assert p[:2] == [ids["verde1"], ids["verde2"]]
        assert c.get(f"/api/parecidas/{ids['verde1']}").json()["total"] >= 1
        # vídeo e slides de uma busca
        assert len(c.get("/api/ids?fonte=busca:vermelho").json()) == 6
        assert c.get("/api/busca?q=   ").status_code == 400
        assert c.get("/api/linha/meses?fonte=fotos&ordem=relevancia").status_code == 400
        # lixeira e pasta trancada não aparecem na busca
        c.post("/api/midias/acao", json={"ids": [ids["vermelha1"]], "acao": "lixeira"})
        itens = c.get("/api/linha/itens?fonte=busca:vermelho&ordem=relevancia&meses=").json()[""]
        assert ids["vermelha1"] not in [it[0] for it in itens]


def test_ia_desligada_ou_sem_modelo(com_ia):
    _ler(com_ia)
    with TestClient(criar_app(com_ia["pastas"], detector=lambda: [com_ia["u"]], iniciar_motor=False)) as c:
        c.patch("/api/ia", json={"ligada": False})
        r = c.get("/api/busca?q=verde")
        assert r.status_code == 409 and "ligue" in r.json()["detail"].lower()
        assert c.get("/api/linha/meses?fonte=busca:verde").status_code == 409
        c.patch("/api/ia", json={"ligada": True, "pasta_modelos": str(Path(com_ia["pastas"].raiz) / "vazia")})
        r = c.get("/api/busca?q=verde")
        assert r.status_code == 409 and "baixe" in r.json()["detail"].lower()
        assert c.patch("/api/ia", json={"pasta_modelos": "relativa"}).status_code == 400
        assert c.get("/api/ia").json()["modelo"]["pronto"] is False


def test_tarefa_do_motor_so_roda_com_a_ia_ligada(com_ia):
    from galeria.motor import Motor
    m = Motor(com_ia["pastas"], detector=lambda: [com_ia["u"]], vigiar_pastas=False)
    salvar_config(com_ia["pastas"], {**carregar_config(com_ia["pastas"]), "ia_ligada": False})
    m._executar("ia", {})
    assert ia.contar(com_ia["con"])["feitas"] == 0
    salvar_config(com_ia["pastas"], {**carregar_config(com_ia["pastas"]), "ia_ligada": True})
    m._executar("ia", {})
    assert ia.contar(com_ia["con"])["feitas"] == 6 and m.progresso.fase == "ia"


def test_foto_sem_miniatura_vira_erro_e_nao_trava(com_ia):
    from galeria.miniaturas import caminho_miniatura
    h = com_ia["con"].execute("SELECT hash FROM midias WHERE id = ?", (com_ia["ids"]["azul1"],)).fetchone()[0]
    caminho_miniatura(com_ia["pastas"].miniaturas, h, "m").write_bytes(b"isto nao e imagem")
    assert _ler(com_ia) == {"feitas": 5, "erros": 1}
    assert ia.contar(com_ia["con"]) == {"total": 6, "feitas": 5, "erros": 1}


# ---------------------------------------------------------------- download (servidor de mentira)

class _Repositorio(http.server.BaseHTTPRequestHandler):
    arquivos: dict[str, bytes] = {}
    por_repo: dict[str, dict[str, bytes]] = {}     # outros modelos (ex.: o de rostos)
    falhar_no_meio = False
    hash_errado = False

    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        if self.path.startswith("/api/models/"):
            repo = self.path[len("/api/models/"):].split("/tree/")[0]
            arquivos = self.por_repo.get(repo, self.arquivos)
            lista = [{"type": "file", "path": n, "size": len(d),
                      "lfs": {"oid": ("0" * 64 if self.hash_errado else hashlib.sha256(d).hexdigest()), "size": len(d)}}
                     for n, d in arquivos.items()]
            corpo = json.dumps(lista).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
            return
        repo, nome = self.path.lstrip("/").split("/resolve/main/", 1)
        dados = self.por_repo.get(repo, self.arquivos)[nome]
        inicio = 0
        if self.headers.get("Range"):
            inicio = int(self.headers["Range"].split("=")[1].split("-")[0])
            self.send_response(206)
        else:
            self.send_response(200)
        parte = dados[inicio:]
        self.send_header("Content-Length", str(len(parte)))
        self.end_headers()
        if self.falhar_no_meio and len(parte) > 100:
            self.wfile.write(parte[:len(parte) // 2])
            self.wfile.flush()
            self.connection.close()
            return
        self.wfile.write(parte)


@pytest.fixture
def repositorio(tmp_path):
    arquivos = criar_modelo_falso(tmp_path / "origem")
    _Repositorio.arquivos = arquivos
    _Repositorio.por_repo = {}
    _Repositorio.falhar_no_meio = _Repositorio.hash_errado = False
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Repositorio)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", arquivos
    srv.shutdown()


def test_baixa_confere_e_continua_de_onde_parou(repositorio, tmp_path):
    url, arquivos = repositorio
    config = {"pasta_modelos": str(tmp_path / "m")}
    _Repositorio.falhar_no_meio = True
    with pytest.raises(Exception):
        ia.baixar(config, ia.Download(), url_base=url)
    assert not ia.modelo_pronto(config)
    parciais = list((tmp_path / "m").rglob("*.parcial"))
    assert parciais and parciais[0].stat().st_size > 0                  # guardou o que veio
    _Repositorio.falhar_no_meio = False
    d = ia.Download()
    ia.baixar(config, d, url_base=url)
    assert ia.modelo_pronto(config) and d.bytes_feitos == d.bytes_total == sum(len(x) for x in arquivos.values())
    for nome, dados in arquivos.items():
        assert (tmp_path / "m" / ia.CLIP["nome"] / nome).read_bytes() == dados
    assert not list((tmp_path / "m").rglob("*.parcial"))


def test_arquivo_corrompido_nao_vale(repositorio, tmp_path):
    url, _ = repositorio
    _Repositorio.hash_errado = True
    config = {"pasta_modelos": str(tmp_path / "m")}
    with pytest.raises(OSError, match="corrompido"):
        ia.baixar(config, ia.Download(), url_base=url)
    assert not ia.modelo_pronto(config)


def test_download_pela_api_e_cancelar(repositorio, pastas, unidade_teste, tmp_path):
    url, _ = repositorio
    from testes.test_pessoas import criar_rostos_falsos
    from testes.test_texto import criar_texto_falso
    criar_texto_falso(tmp_path / "origem_texto")

    def arquivos(m):
        base = tmp_path / "origem_texto" / m["nome"]
        return {a: (base / a).read_bytes() for a in m["arquivos"]}
    _Repositorio.por_repo = {ia.ROSTOS["repo"]: criar_rostos_falsos(tmp_path / "origem_rostos"),
                             ia.TEXTO_DET["repo"]: arquivos(ia.TEXTO_DET), ia.TEXTO_REC["repo"]: arquivos(ia.TEXTO_REC)}
    with TestClient(criar_app(pastas, detector=unidade_teste, iniciar_motor=False)) as c:
        c.app.state.ia_url_base = url
        c.patch("/api/ia", json={"pasta_modelos": str(Path(pastas.raiz) / "modelos")})
        assert not c.get("/api/ia").json()["modelo"]["pronto"]
        assert c.post("/api/ia/baixar").json()["rodando"]
        fim = time.time() + 20
        while time.time() < fim and c.get("/api/ia").json()["download"]["rodando"]:
            time.sleep(0.05)
        s = c.get("/api/ia").json()
        assert s["download"]["fase"] == "pronto", s["download"]
        assert s["modelo"]["pronto"] and s["modelo_rostos"]["pronto"] and s["modelo_texto"]["pronto"]
        assert s["faltam_bytes"] == 0


def test_limpar_texto():
    assert ia.limpar_texto("  Festa  de   ANIVERSÁRIO!!! ") == "festa de aniversário"
    assert ia.limpar_texto("&amp; pôr-do-sol", canonicalizar=False) == "& pôr-do-sol"
    assert ia.cortar([(1, 0.30), (2, 0.25), (3, 0.05)], 0.10, 1) == [1, 2]


def test_corte_da_busca_so_o_que_se_destaca():
    """Numa biblioteca grande, a nota de quase todas as fotos fica perto da média; só as que se destacam ficam."""
    import numpy as np
    rng = np.random.default_rng(3)
    notas = rng.normal(0.02, 0.008, 2000).astype(np.float32)       # a biblioteca: nada a ver
    notas[[5, 50, 500]] = [0.09, 0.085, 0.08]                        # 3 fotos que mostram aquilo
    notas[7] = 0.045                                                 # meio parecida: fica de fora
    ids = np.arange(1000, 3000)
    a = {**ia.AJUSTE_BUSCA, "faixa": 0.035, "forte": 9}            # régua "fraca"
    assert ia.cortar_busca(ids, notas, a) == [1005, 1050, 1500]
    # régua "forte" (a melhor passa de "forte"): vai mais longe, até z 2 / 0,032 da melhor
    forte = {**ia.AJUSTE_BUSCA, "forte": 0.05}
    assert ia.cortar_busca(ids, notas, forte)[:3] == [1005, 1050, 1500] and 1007 not in ia.cortar_busca(ids, notas, forte)
    assert 1007 in ia.cortar_busca(ids, notas, {**forte, "faixa_forte": 0.06})
    # nada se destaca (busca sem sentido): quase nada aparece (não a biblioteca inteira, como antes)
    assert len(ia.cortar_busca(ids, rng.normal(0.02, 0.01, 2000), a)) <= 6
    # "minimo" garante algumas; "faixa" corta o que está longe da melhor
    assert len(ia.cortar_busca(ids, rng.normal(0.02, 0.01, 2000), {**a, "minimo": 5})) == 5
    assert ia.cortar_busca(ids, notas, {**a, "faixa": 0.007}) == [1005, 1050]
    # ajuste estragado no arquivo de configuração volta para o padrão
    assert ia.ajuste_busca({"ia_busca": {"frases": "x", "z": 2}})["frases"] == ia.AJUSTE_BUSCA["frases"]
    assert ia.ajuste_busca({"ia_busca": "lixo"}) == ia.AJUSTE_BUSCA
