"""Etapa 5: momentos especiais (eventos, passeios, feriados, datas especiais, Neste dia, retrospectiva, períodos)."""

import hashlib
from datetime import date, datetime, timedelta

import pytest

from galeria import momentos
from galeria.banco import abrir_banco
from testes.test_linha import cliente  # noqa: F401  (fixture)
from testes.test_organizacao import _total


def test_pascoa_e_feriados():
    assert momentos.pascoa(2025) == date(2025, 4, 20) and momentos.pascoa(2024) == date(2024, 3, 31)
    f = momentos.feriados(2025)
    assert f[date(2025, 3, 3)] == "Carnaval" and f[date(2025, 4, 18)] == "Sexta-feira Santa"
    assert f[date(2025, 5, 11)] == "Dia das Mães" and f[date(2025, 8, 10)] == "Dia dos Pais"
    assert f[date(2025, 6, 19)] == "Corpus Christi" and f[date(2025, 12, 24)] == "Natal"


def test_nomes_em_portugues():
    assert momentos.nome_do_dia(date(2024, 8, 9)) == "Sexta-feira, 9 de agosto de 2024"
    assert momentos.nome_do_intervalo(date(2024, 8, 9), date(2024, 8, 11)) == "9 a 11 de agosto de 2024"
    assert momentos.nome_do_intervalo(date(2024, 7, 30), date(2024, 8, 2)) == "30 de julho a 2 de agosto de 2024"


def _foto(con, uid, quando: datetime, origem="camera", favorito=0, tipo="foto"):
    h = hashlib.sha256(f"{quando}{origem}{tipo}".encode()).hexdigest()
    mid = con.execute(
        """INSERT INTO midias (hash, tipo, tamanho, largura, altura, data_local, origem_data, confianca_data, origem,
                               favorito, miniatura_status)
           VALUES (?, ?, 1000, 4000, 3000, ?, 'exif', 95, ?, ?, 'ok')""",
        (h, tipo, quando.isoformat(timespec="seconds"), origem, favorito)).lastrowid
    con.execute("INSERT INTO arquivos (unidade_id, caminho_relativo, tamanho, modificado_em, status, midia_id) "
                "VALUES (?, ?, 1000, 0, 'ok', ?)", (uid, f"sintetico/{h[:12]}.jpg", mid))
    return mid


@pytest.fixture
def com_momentos(cliente, pastas):  # noqa: F811
    con = abrir_banco(pastas)
    uid = con.execute("SELECT id FROM unidades").fetchone()[0]
    ids = {}
    ids["dia"] = [_foto(con, uid, datetime(2015, 3, 10, 15) + timedelta(minutes=10 * i)) for i in range(10)]
    ids["internet"] = [_foto(con, uid, datetime(2015, 3, 10, 15, 5) + timedelta(minutes=i), origem="internet")
                       for i in range(5)]
    ids["natal"] = [_foto(con, uid, datetime(2015, 12, 25, 10) + timedelta(hours=i)) for i in range(5)]
    ids["passeio"] = ([_foto(con, uid, datetime(2015, 7, 3, 18) + timedelta(minutes=15 * i)) for i in range(8)]
                      + [_foto(con, uid, datetime(2015, 7, 4, 9) + timedelta(hours=i), favorito=(i == 3)) for i in range(10)]
                      + [_foto(con, uid, datetime(2015, 7, 5, 9, 30) + timedelta(minutes=30 * i)) for i in range(6)])
    ids["aniversario"] = [_foto(con, uid, datetime(2015, 5, 20, 20) + timedelta(minutes=i * 20)) for i in range(4)]
    ids["poucas"] = [_foto(con, uid, datetime(2015, 9, 1, 12) + timedelta(minutes=i)) for i in range(3)]
    con.close()
    cliente.ids = ids
    return cliente


def _momentos_2015(c):
    return {m["titulo"]: m for m in c.get("/api/momentos?hoje=2016-03-10").json()["momentos"] if m["inicio"].startswith("2015")}


def test_momentos_encontrados(com_momentos):
    c = com_momentos
    c.post("/api/momentos/atualizar")
    ms = _momentos_2015(c)
    assert ms["Terça-feira, 10 de março de 2015"]["quantidade"] == 10          # sem as imagens da internet
    assert ms["Natal 2015"]["tipo"] == "feriado" and ms["Natal 2015"]["quantidade"] == 5
    fds = ms["Fim de semana · 3 a 5 de julho de 2015"]
    assert fds["tipo"] == "passeio" and fds["quantidade"] == 24 and fds["capa_id"] == c.ids["passeio"][11]   # a favorita
    assert not any(t.startswith("Terça-feira, 1 de setembro") for t in ms)                    # 3 fotos: não vira
    assert not any("20 de maio" in t for t in ms)                                              # 4 fotos num dia comum
    assert _total(c, f"momento:{fds['id']}") == 24


def test_data_especial_vira_momento_e_nome_editado_fica(com_momentos):
    c = com_momentos
    assert c.post("/api/datas-especiais", json={"nome": "Aniversário da Ana", "dia": 31, "mes": 2}).status_code == 400
    r = c.post("/api/datas-especiais", json={"nome": "Aniversário da Ana", "tipo": "aniversario", "dia": 20, "mes": 5,
                                             "ano": 1990})
    assert r.status_code == 200
    ms = _momentos_2015(c)
    ani = ms["Aniversário da Ana (25 anos) · 2015"]
    assert ani["tipo"] == "especial" and ani["quantidade"] == 4
    # Nome que você muda fica, mesmo recalculando; esconder tira da lista.
    natal = ms["Natal 2015"]
    c.patch(f"/api/momentos/{natal['id']}", json={"titulo": "Natal na casa da vó"})
    c.post("/api/momentos/atualizar")
    ms = _momentos_2015(c)
    assert "Natal na casa da vó" in ms and "Natal 2015" not in ms
    c.patch(f"/api/momentos/{ms['Natal na casa da vó']['id']}", json={"oculto": True})
    assert "Natal na casa da vó" not in _momentos_2015(c)
    # Virar álbum.
    a = c.post(f"/api/momentos/{ani['id']}/album").json()
    assert a["fotos"] == 4 and c.get(f"/api/albuns/{a['album_id']}").json()["nome"] == ani["titulo"]
    prox = c.get("/api/momentos?hoje=2016-05-01").json()["proximas"]
    assert prox[0]["faltam"] == 19 and prox[0]["titulo"] == "Aniversário da Ana (26 anos)"


def test_corrigir_data_muda_a_foto_de_momento(com_momentos):
    c = com_momentos
    c.post("/api/momentos/atualizar")
    natal = _momentos_2015(c)["Natal 2015"]
    c.post("/api/midias/data", json={"ids": c.ids["natal"][:1], "modo": "definir", "data": "2015-01-02T10:00"})
    assert _total(c, f"momento:{natal['id']}") == 4                     # a foto saiu do intervalo do Natal na hora


def test_neste_dia_e_semana(com_momentos):
    c = com_momentos
    nd = c.get("/api/momentos?hoje=2016-03-10").json()["neste_dia"]
    assert nd["modo"] == "dia" and nd["anos"][0]["ano"] == 2015 and nd["anos"][0]["rotulo"] == "Há 1 ano"
    assert set(nd["anos"][0]["ids"]) <= set(c.ids["dia"])               # sem as da internet
    semana = c.get("/api/momentos?hoje=2016-03-12").json()["neste_dia"]
    assert semana["modo"] == "semana" and semana["anos"][0]["ano"] == 2015


def test_retrospectiva(com_momentos):
    c = com_momentos
    c.post("/api/momentos/atualizar")
    r = c.get("/api/retrospectiva/2015").json()
    assert r["total"] == 46 and r["favoritas"] == 1 and c.ids["passeio"][13] in r["ids"]
    assert r["mes_mais"]["mes"] == "julho" and r["dia_mais"]["fotos"] == 10 and r["momentos"] >= 3
    assert not set(r["ids"]) & set(c.ids["internet"])
    assert 2015 in [x["ano"] for x in c.get("/api/momentos?hoje=2016-03-10").json()["retrospectivas"]]


def test_periodos_da_vida(com_momentos):
    c = com_momentos
    assert c.post("/api/periodos", json={"nome": "X", "inicio": "2015-08-01", "fim": "2015-01-01"}).status_code == 400
    pid = c.post("/api/periodos", json={"nome": "Primeiro semestre", "inicio": "2015-01-01", "fim": "2015-06-30"}).json()["id"]
    p = c.get("/api/periodos").json()[0]
    assert p["nome"] == "Primeiro semestre" and p["quantidade"] == 10 + 5 + 4    # internet entra no período
    assert _total(c, f"periodo:{pid}") == 19
    c.delete(f"/api/periodos/{pid}")
    assert c.get("/api/periodos").json() == []


def test_ids_para_apresentacao(com_momentos):
    c = com_momentos
    c.post("/api/momentos/atualizar")
    natal = _momentos_2015(c)["Natal 2015"]
    ids = c.get(f"/api/ids?fonte=momento:{natal['id']}").json()
    assert [i[0] for i in ids] == c.ids["natal"]


def test_musicas_proprias(cliente, pastas):
    """Pasta vazia = o app usa a música gerada; arquivos de áudio na pasta aparecem e tocam."""
    r = cliente.get("/api/musicas").json()
    assert r["musicas"] == [] and r["pasta"].endswith("musicas")
    (pastas.musicas / "b violao.mp3").write_bytes(b"ID3fake")
    (pastas.musicas / "a piano.ogg").write_bytes(b"OggSfake")
    (pastas.musicas / "leia-me.txt").write_text("não é música")
    assert cliente.get("/api/musicas").json()["musicas"] == ["a piano.ogg", "b violao.mp3"]
    tocar = cliente.get("/api/musicas/b violao.mp3")
    assert tocar.status_code == 200 and tocar.content == b"ID3fake" and tocar.headers["content-type"] == "audio/mpeg"
    assert cliente.get("/api/musicas/leia-me.txt").status_code == 404
    assert cliente.get("/api/musicas/..%2Fconfiguracoes.json").status_code == 404
