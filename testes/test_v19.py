"""v0.19.0 — Placa de vídeo nas IAs, legenda da foto e linha do tempo das pessoas."""

import numpy as np
import pytest

from galeria import ia, legenda, linha_pessoa, placa
from galeria.config import carregar_config, salvar_config
from galeria.desempenho import DESEMPENHO
from testes.test_v14 import _midia, com_filmes, filmes  # noqa: F401

# ============================================================================ placa


class _Entrada:
    name, shape = "x", ["lote", 3, "h", "w"]


class _Falsa:
    def __init__(self, na_placa, defeito=None, demora=0.0):
        self.na_placa, self.defeito, self.demora = na_placa, defeito, demora

    def get_inputs(self):
        return [_Entrada]

    def get_providers(self):
        return ["DmlExecutionProvider", "CPUExecutionProvider"] if self.na_placa else ["CPUExecutionProvider"]

    def run(self, _, entrada):
        import time
        time.sleep(self.demora)
        x = entrada["x"]
        if self.na_placa and self.defeito == "erro":
            raise RuntimeError("falhou")
        return [x.mean(axis=(2, 3)) * (1.5 if self.na_placa and self.defeito == "lixo" else 1)]


@pytest.fixture
def p(tmp_path, monkeypatch):
    monkeypatch.setattr(placa.Placa, "assinatura", staticmethod(lambda: "teste"))
    monkeypatch.setattr(DESEMPENHO, "_pausado", False)
    novo = placa.Placa()
    novo.carregar(tmp_path / "placa.json")
    monkeypatch.setattr(placa, "PLACA", novo)
    arquivo = tmp_path / "modelo" / "visual" / "model.onnx"
    arquivo.parent.mkdir(parents=True)
    arquivo.write_bytes(b"123")
    return novo, arquivo


@pytest.mark.parametrize("defeito, demora_placa, vale, motivo", [
    (None, 0.0, True, ""), (None, 0.03, False, "o processador é mais rápido"),
    ("lixo", 0.0, False, "a resposta saiu diferente"), ("erro", 0.0, False, "a placa não roda esta IA")])
def test_placa_so_vale_se_ganhar_e_acertar(p, defeito, demora_placa, vale, motivo):
    novo, arquivo = p
    novo.abrir = lambda a, na, fios=None, fixas=None: _Falsa(na, defeito, demora_placa if na else 0.012)
    m = novo.medir(arquivo, [(1, 3, 32, 32)])
    assert (m["vale"], m["motivo"]) == (vale, motivo) and m["fixas"] == {"lote": 1, "h": 32, "w": 32}
    outro = placa.Placa()
    outro.carregar(novo.arquivo)                       # fica guardado
    assert outro.medida(arquivo)["vale"] is vale
    arquivo.write_bytes(b"outro modelo")
    assert outro.medida(arquivo) is None


def test_com_jogo_volta_para_o_processador_e_falha_nao_para(p, monkeypatch):
    novo, arquivo = p
    abertas = []

    def abrir(a, na, fios=None, fixas=None):
        abertas.append(na)
        return _Falsa(na, None, 0.0 if na else 0.01)
    novo.abrir = abrir
    s = placa.Sessao(arquivo, [(1, 3, 16, 16)])
    x = {"x": np.ones((1, 3, 16, 16), dtype=np.float32)}
    assert s.na_placa and "DmlExecutionProvider" in s.get_providers()
    monkeypatch.setattr(DESEMPENHO, "_pausado", True)
    assert s.run(None, x)[0][0, 0] == 1 and not s.na_placa
    monkeypatch.setattr(DESEMPENHO, "_pausado", False)
    assert s.run(None, x)[0][0, 0] == 1 and s.na_placa
    s.sessao.defeito = "erro"                          # a placa cai no meio: a mesma foto sai pelo processador
    assert s.run(None, x)[0][0, 0] == 1 and not s.na_placa
    assert novo.medida(arquivo)["vale"] is False and not placa.Sessao(arquivo, [(1, 3, 16, 16)]).na_placa


def test_sem_medida_e_com_jogo_nao_mede(p, monkeypatch):
    novo, arquivo = p
    novo.abrir = lambda a, na, fios=None, fixas=None: _Falsa(na)
    monkeypatch.setattr(DESEMPENHO, "_pausado", True)
    assert not placa.Sessao(arquivo, [(1, 3, 16, 16)]).na_placa and novo.medida(arquivo) is None


def test_jogo_em_janela_com_continuar_pode_usar(p, monkeypatch):
    from galeria import sistema
    novo, _ = p
    cheia = {"v": False}
    monkeypatch.setattr(sistema, "janela_em_tela_cheia", lambda: cheia["v"])
    monkeypatch.setattr(DESEMPENHO, "_pausado", True)
    monkeypatch.setattr(DESEMPENHO, "continuar", False)
    assert not novo.livre()
    monkeypatch.setattr(DESEMPENHO, "continuar", True)
    assert novo.livre()
    cheia["v"], novo._visto = True, (0.0, False)
    assert not novo.livre()


def test_tamanhos_que_mudam_ficam_livres():
    assert placa._dimensoes_fixas(_Entrada, [(1, 3, 32, 64), (1, 3, 64, 64)]) == {"lote": 1, "w": 64}


# ============================================================================ legenda

def _cena(**k):
    return {g: next(x[1:] for x in legenda.GRUPOS[g] if x[1] == v or x[2] == v) for g, v in k.items()}


def test_frases():
    e = legenda.escrever
    assert e(_cena(lugar="na praia", coisa="Um cachorro", luz="ao pôr do sol"), "Ana e João", "Ubatuba")[0] == "Ana e João com um cachorro na praia ao pôr do sol, em Ubatuba"
    assert e(_cena(coisa="Uma moto", lugar="na estrada"), None, None) == ("Uma moto na estrada", ["moto", "estrada"])
    assert e(_cena(tipo="Página de mangá", coisa="Um gato"), None, "Campinas") == ("Página de mangá", ["manga"])
    assert e(_cena(lugar="na academia"), None, None, True)[0] == "Vídeo na academia" and e(_cena(momento="num casamento"), None, None)[0] == "Foto num casamento"
    assert e(_cena(coisa="O painel de um carro", lugar="dentro do carro"), None, None)[0] == "O painel de um carro"
    assert e(_cena(tipo="Logotipo"), None, None, True) == (None, []) and e(_cena(tipo="Desenho de anime"), None, None, True)[0] == "Desenho de anime"
    assert e(_cena(tipo="Meme"), "Ana", None)[0] == "Ana"                       # alguém com nome: é foto, não meme
    assert e({}, None, "Campinas")[0] == "Foto tirada em Campinas" and e({}, None, None) == (None, [])
    assert e(_cena(lugar="num churrasco", coisa="Carne na churrasqueira"), "Ana", None)[0] == "Ana num churrasco"


def test_quem():
    q = legenda.quem
    assert q(["Wesley", "Ana"], 0, "wesley") == "Você e Ana" and q(["Ana", "Wesley Silva"], 2, "Wesley") == "Você, Ana e mais duas pessoas"
    assert q(["Ana", "EU - Wesley"], 0, "") == "Você e Ana" and q(["Eugênia"], 0, "Wesley") == "Eugênia"
    assert q([], 1) == "Uma pessoa" and q([], 3) == "Três pessoas" and q([], 14) == "Um grupo de 14 pessoas" and q([], 0) is None


def test_dicionario_de_cenas_sem_repetir():
    assert len(set(legenda.FRASES)) == len(legenda.FRASES)
    assert set(legenda.EXIGE) == set(legenda.GRUPOS)


@pytest.fixture
def app_ia(com_filmes, pastas, monkeypatch):  # noqa: F811
    c, _, app = com_filmes
    con = app.state.estado.con
    config = carregar_config(pastas)
    config.update(ia_ligada=True, nome_usuario="Wesley")
    salvar_config(pastas, config)
    monkeypatch.setattr(ia, "modelo_pronto", lambda *a, **k: True)
    monkeypatch.setattr(ia, "reforco_pronto", lambda *a, **k: False)
    D = len(legenda.FRASES)
    eixo = {f: np.eye(D, dtype=np.float32)[i] for i, f in enumerate(legenda.FRASES)}
    leitor = legenda.Leitor(ia.Indice(), type("B", (), {"vetor_busca": staticmethod(lambda config, f, frases: eixo[f])}))
    monkeypatch.setattr(legenda, "LEITOR", leitor)
    monkeypatch.setattr(legenda, "LEITOR2", legenda.Leitor(ia.Indice(), None))
    un = con.execute("SELECT id FROM unidades").fetchone()[0]

    def foto(n, data, frases=(), **extra):
        extra = {"origem": "camera", "origem_data": "exif", "confianca_data": 90, "miniatura_status": "ok", **extra}
        i = _midia(con, f"v19-{n}", data, **extra)
        con.execute("INSERT INTO arquivos (midia_id, unidade_id, caminho_relativo, tamanho, modificado_em, status) VALUES (?, ?, ?, 1, 0, 'ok')", (i, un, f"C/{n}.jpg"))
        v = np.full(D, 0.01, dtype=np.float32)
        for f in frases:
            v += eixo[f]
        con.execute("INSERT INTO ia_vetores (midia_id, modelo, vetor) VALUES (?, ?, ?)", (i, ia.CLIP["nome"], (v / np.linalg.norm(v)).astype(np.float16).tobytes()))
        return i

    def rosto(midia, pessoa, x=0.1, lado=0.2):
        return con.execute("INSERT INTO rostos (midia_id, x, y, w, h, nota, vetor, modelo, pessoa_id) VALUES (?, ?, 0.1, ?, ?, 0.9, x'00', 'm', ?)",
                           (midia, x, lado, lado, pessoa)).lastrowid
    return c, app, con, foto, rosto


def test_legenda_na_foto(app_ia):
    c, app, con, foto, rosto = app_ia
    for n in range(30):
        foto(f"comum{n}", "2022-01-01T10:00:00", ["a landscape photo", "outdoors in an unclear place", "something unclear", "people standing", "a normal day"])
    praia = foto("praia", "2023-01-01T10:00:00", ["a landscape photo", "at the beach by the sea", "only a person", "people standing", "a normal day"])
    eu, ana = (con.execute("INSERT INTO pessoas (nome) VALUES (?)", (x,)).lastrowid for x in ("Wesley", "Ana"))
    rosto(praia, ana, 0.6), rosto(praia, eu, 0.1)
    url = f"/api/midias/{praia}/frase"
    assert c.get(url).json()["texto"] == "Você e Ana"                            # as cenas ainda não estão prontas
    app.state.estado.motor._executar("legendas", {})
    assert c.get(url).json() == {"texto": "Você e Ana na praia", "buscas": ["praia"], "motivo": None}
    assert c.delete(url).status_code == 200 and c.get(url).json()["motivo"] == "negada"
    assert c.post(url).json()["texto"] == "Você e Ana na praia"
    con.execute("INSERT INTO privacidade (midia_id, nota, fora, motivo) VALUES (?, 0.9, 1, 'ia')", (praia,))
    assert c.get(url).json() == {"texto": None, "buscas": [], "motivo": "intima"}
    assert c.get("/api/midias/999999/frase").status_code == 404


# ============================================================================ linha do tempo da pessoa

def test_linha_da_pessoa(app_ia):
    c, app, con, foto, rosto = app_ia
    ana, joao = (con.execute("INSERT INTO pessoas (nome) VALUES (?)", (x,)).lastrowid for x in ("Ana", "João"))
    velha = [foto(f"a{n}", f"2012-0{n + 1}-10T10:00:00") for n in range(4)]
    nova = [foto(f"b{n}", f"2024-05-1{n}T10:00:00") for n in range(3)]
    duvidosa = foto("sem", "2019-01-01T10:00:00", origem_data="arquivo", confianca_data=20)
    lixo = foto("lixo", "2015-01-01T10:00:00", na_lixeira_em="2026-01-01")
    for m in velha + nova + [duvidosa, lixo]:
        rosto(m, ana)
    melhor = rosto(nova[1], ana, 0.5, 0.4)                                      # espelho: dois rostos dela, vale o maior
    rosto(nova[0], joao, 0.6)
    r = c.get(f"/api/pessoas/{ana}/linha").json()
    assert [(a["ano"], a["fotos"], a["idade"]) for a in r["anos"]] == [(2012, 4, None), (2024, 3, None)] and r["sem_data"] == 1
    assert r["anos"][1]["rosto"] == melhor and r["anos"][1]["com"] == [{"id": joao, "nome": "João", "fotos": 1}] and r["anos"][0]["com"] == []
    assert [x["ano"] for x in r["retratos"]] == [2012] * 4 + [2024]
    con.execute("INSERT INTO datas_especiais (nome, tipo, dia, mes, ano) VALUES ('Aniversário da Ana', 'aniversario', 2, 5, 2000)")
    assert c.get(f"/api/pessoas/{ana}/linha").json()["sugestao"] == "2000-05-02"
    r = c.patch(f"/api/pessoas/{ana}/nascimento", json={"nascimento": "2000-05-02"}).json()
    assert [a["idade"] for a in r["anos"]] == [12, 24] and r["sugestao"] is None
    assert c.patch(f"/api/pessoas/{ana}/nascimento", json={"nascimento": "3000-01-01"}).status_code == 400
    # Foto íntima conta no total, mas não aparece (nem o rosto dela).
    for m in velha + nova:
        con.execute("INSERT INTO privacidade (midia_id, nota, fora, motivo) VALUES (?, 0, ?, 'ia')", (m, int(m == nova[1])))
    a = c.get(f"/api/pessoas/{ana}/linha").json()["anos"][1]
    assert a["fotos"] == 3 and nova[1] not in a["ids"] and a["rosto"] != melhor
    # Juntar não perde o nascimento.
    outra = con.execute("INSERT INTO pessoas DEFAULT VALUES").lastrowid
    rosto(velha[0], outra, 0.7)
    assert c.post(f"/api/pessoas/{outra}/juntar", json={"outra": ana}).status_code == 200
    assert c.get(f"/api/pessoas/{outra}/linha").json()["nascimento"] == "2000-05-02"
    assert c.get("/api/pessoas/99999/linha").status_code == 404


def test_idade():
    assert linha_pessoa.idade_em("2000-05-02", 1999) is None and linha_pessoa.idade_em("2000-05-02", 2000) == 0 and linha_pessoa.idade_em(None, 2020) is None


def test_situacao_da_placa(app_ia, monkeypatch):
    c, *_ = app_ia
    monkeypatch.setattr(ia, "modelos_da_placa", lambda config: [])
    r = c.get("/api/ia/placa").json()
    assert r["existe"] is False and r["ias"] == [] and c.post("/api/ia/placa/medir").status_code == 409
