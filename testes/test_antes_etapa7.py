"""Ideias antes da Etapa 7: nome das músicas, backup automático e verificação, fotos do vídeo escolhidas a dedo,
datas pela pasta e importar do celular (iPhone e Android)."""

import json
import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from galeria import geracao
from galeria.banco import abrir_banco
from galeria.config import carregar_config, salvar_config
from galeria.externos import localizar_ffmpeg
from galeria.servidor import criar_app
from galeria.unidades import cadastrar_unidade
from galeria.varredura import processar_pendentes, varrer_biblioteca
from testes.test_discos_backup import _esperar_backup, dois_hds  # noqa: F401
from testes.test_linha import cliente  # noqa: F401
from testes.test_organizacao import _ids_por_nome

FFMPEG = localizar_ffmpeg()


# ---------------------------------------------------------------- nomes das músicas

def test_dar_nome_as_musicas(cliente, pastas):
    for nome in ("Faixa 01.mp3", "Faixa 02.mp3"):
        (pastas.musicas / nome).write_bytes(b"ID3x")
    c = cliente
    c.put("/api/musicas/escolha", json={"chave": "momento:3", "musica": "Faixa 01.mp3"})
    r = c.patch("/api/musicas/Faixa 01.mp3", json={"novo": "Pôr do sol: na praia?.ogg"})
    assert r.status_code == 200 and r.json()["nome"] == "Pôr do sol na praia.mp3"       # extensão continua
    assert (pastas.musicas / "Pôr do sol na praia.mp3").exists() and not (pastas.musicas / "Faixa 01.mp3").exists()
    assert c.get("/api/musicas?chave=momento:3").json()["escolhida"] == "Pôr do sol na praia.mp3"
    assert c.patch("/api/musicas/Faixa 02.mp3", json={"novo": "Pôr do sol na praia"}).status_code == 409
    assert c.patch("/api/musicas/Faixa 02.mp3", json={"novo": "  "}).status_code == 400
    assert c.patch("/api/musicas/nao existe.mp3", json={"novo": "x"}).status_code == 404


# ---------------------------------------------------------------- backup automático e verificação

def _esperar(c, url, segundos=60):
    fim = time.time() + segundos
    while time.time() < fim:
        e = c.get(url).json()
        if not e["rodando"]:
            return e
        time.sleep(0.1)
    raise AssertionError("não terminou")


def test_backup_automatico_ao_ligar_o_hd(dois_hds, pastas):
    c = dois_hds
    auto = c.app.state.backup_automatico
    assert auto() is None                                   # sem destino de backup ainda: nada
    c.post("/api/backup/iniciar", json={"serial": "BKP-0002"})
    assert _esperar_backup(c)["fase"] == "pronto"
    assert auto() is None                                   # nada novo: não roda à toa

    alguma = next((c.hd_backup / "Backup Álbum").rglob("*.jpg"))
    alguma.unlink()                                         # uma cópia sumiu: o automático refaz
    r = auto()
    assert r is not None
    e = _esperar_backup(c)
    assert e["fase"] == "pronto" and "automático" in e["mensagem"] and alguma.exists()

    d = c.get("/api/backup/destinos").json()["destinos"][0]
    assert d["automatico"] == 1
    c.patch(f"/api/backup/destinos/{d['id']}", json={"automatico": False})
    alguma.unlink()
    assert auto() is None                                   # desligado: não mexe
    c.patch(f"/api/backup/destinos/{d['id']}", json={"automatico": True})
    c.conectados["B"] = False
    c.app.state.estado.motor.atualizar_unidades()
    assert auto() is None                                   # HD de backup desligado: nada


def test_verificar_o_backup_acha_copia_estragada(dois_hds):
    c = dois_hds
    c.post("/api/backup/iniciar", json={"serial": "BKP-0002"})
    _esperar_backup(c)
    bid = c.get("/api/backup/destinos").json()["destinos"][0]["id"]
    copias = sorted((c.hd_backup / "Backup Álbum").rglob("*.jpg"))
    estragada = copias[0]
    dados = bytearray(estragada.read_bytes())
    dados[len(dados) // 2] ^= 0xFF                          # um byte trocado no disco
    estragada.write_bytes(bytes(dados))

    c.post("/api/backup/verificar", json={"backup_id": bid})
    e = _esperar_backup(c)
    assert e["fase"] == "pronto" and "1 estragada" in e["mensagem"]
    assert Path(str(estragada) + ".estragado").exists() and not estragada.exists()
    resumo = c.get("/api/backup/destinos").json()["destinos"][0]["ultima_verificacao_resumo"]
    assert resumo["quantas_estragadas"] == 1 and resumo["todas"]

    c.post("/api/backup/iniciar", json={"serial": "BKP-0002"})   # o backup refaz a cópia
    _esperar_backup(c)
    c.post("/api/backup/verificar", json={"backup_id": bid})
    assert "perfeitas" in _esperar_backup(c)["mensagem"] and estragada.exists()
    assert c.post("/api/backup/verificar", json={"backup_id": 999}).status_code == 404


# ---------------------------------------------------------------- fotos do vídeo escolhidas a dedo

@pytest.mark.skipif(not FFMPEG, reason="precisa do FFmpeg")
def test_video_com_fotos_escolhidas_e_na_minha_ordem(cliente, pastas, tmp_path):
    salvar_config(pastas, {**carregar_config(pastas), "pasta_videos": str(tmp_path / "v")})
    c = cliente
    ids = list(dict.fromkeys(_ids_por_nome(c, "fotos").values()))
    album = c.post("/api/albuns", json={"nome": "A", "ids": ids}).json()["id"]
    p = c.post("/api/filme/plano", json={"fonte": f"album:{album}", "segundos": 2}).json()
    assert len(p["todos"]) == len(ids) and set(p["escolhidos"]) == set(ids)
    minha = list(reversed([i for i, video in p["todos"] if not video]))[:4]
    m = c.post("/api/filme/plano", json={"ids": minha, "ordem_manual": True, "segundos": 2}).json()
    assert m["escolhidos"] == minha and m["itens"] == 4
    c.post("/api/filme", json={"ids": minha, "ordem_manual": True, "segundos": 2, "titulo": "Minha ordem", "musica": ""})
    e = _esperar(c, "/api/filme/estado", 120)
    assert e["fase"] == "pronto" and abs(e["duracao"] - (3.2 + 4 * 2 - 4 * 0.8)) < 0.2


# ---------------------------------------------------------------- datas pela pasta

def test_datas_pela_pasta(pastas, unidade_teste, exiftool):
    raiz = Path(unidade_teste.unidade.raiz)
    antigo = datetime(2023, 5, 2, 14, 30).timestamp()
    for pasta, n in (("Natal 2019", 3), ("Viagem Julho de 2017", 2), ("2019", 2), ("Natal 2018", 1)):
        (raiz / "sem data" / pasta).mkdir(parents=True)
        for i in range(n):
            f = raiz / "sem data" / pasta / f"foto{i}_{pasta[:3]}.png"
            Image.new("RGB", (30 + i, 20), (i * 40, sum(map(ord, pasta)) % 255, 77)).save(f)   # cada foto diferente
            os.utime(f, (antigo + i * 60, antigo + i * 60))
    con = abrir_banco(pastas)
    uid = cadastrar_unidade(con, unidade_teste.unidade, "HD")
    bid = con.execute("INSERT INTO bibliotecas (unidade_id, caminho_relativo, nome) VALUES (?, '', 'T')", (uid,)).lastrowid
    varrer_biblioteca(con, bid, str(raiz))
    processar_pendentes(con, exiftool, {uid: str(raiz)})
    con.close()
    with TestClient(criar_app(pastas, detector=unidade_teste, iniciar_motor=False)) as c:
        s = {x["nome"]: x for x in c.get("/api/datas/sugestoes").json()}
        assert set(s) == {"Natal 2019", "Viagem Julho de 2017", "Natal 2018"}          # "2019" sozinho não
        assert s["Natal 2019"]["sugestao"]["texto"] == "25 de dezembro de 2019" and s["Natal 2019"]["quantidade"] == 3
        assert s["Viagem Julho de 2017"]["sugestao"]["precisao"] == "mes"
        r = c.post("/api/datas/sugestoes/aplicar", json={"pasta": s["Natal 2019"]["pasta"]}).json()
        assert r["alteradas"] == 3
        con = abrir_banco(pastas)
        datas = sorted(x[0] for x in con.execute(
            "SELECT data_local FROM midias WHERE data_local LIKE '2019-12-25%' AND origem_data = 'manual'"))
        assert len(datas) == 3 and datas[0].endswith("14:30:00")                          # a hora continua
        con.close()
        c.post("/api/midias/data/desfazer", json={"anteriores": r["anteriores"]})       # dá para desfazer
        assert "Natal 2019" in {x["nome"] for x in c.get("/api/datas/sugestoes").json()}
        c.post("/api/datas/sugestoes/ignorar", json={"pasta": s["Natal 2018"]["pasta"]})
        assert "Natal 2018" not in {x["nome"] for x in c.get("/api/datas/sugestoes").json()}
        assert c.post("/api/datas/sugestoes/aplicar", json={"pasta": "1:nao/existe"}).status_code == 404


# ---------------------------------------------------------------- importar do celular

def _foto(caminho: Path, cor, quando: datetime):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 48), cor).save(caminho)
    os.utime(caminho, (quando.timestamp(), quando.timestamp()))


@pytest.fixture
def celulares(tmp_path, monkeypatch, unidade_teste):
    base = tmp_path / "celulares"
    ip = base / "Apple iPhone" / "Internal Storage" / "DCIM"
    _foto(ip / "100APPLE" / "IMG_0001.JPG", (200, 10, 10), datetime(2025, 8, 9, 10, 0))
    _foto(ip / "100APPLE" / "IMG_0002.JPG", (10, 200, 10), datetime(2025, 8, 9, 11, 0))
    _foto(ip / "101APPLE" / "IMG_0101.JPG", (10, 10, 200), datetime(2024, 12, 25, 20, 0))
    # uma foto que já está no álbum (veio antes pelo backup do iCloud)
    ja = next(p for p in Path(unidade_teste.unidade.raiz).rglob("*.jpg"))
    shutil.copy2(ja, ip / "100APPLE" / "IMG_0003.JPG")
    (ip / "100APPLE" / "anotacao.txt").write_text("não é foto")
    an = base / "Galaxy A52" / "Armazenamento interno"
    _foto(an / "DCIM" / "Camera" / "20250301_090000.jpg", (90, 90, 10), datetime(2025, 3, 1, 9, 0))
    _foto(an / "Pictures" / "Screenshots" / "Screenshot_1.png", (1, 2, 3), datetime(2025, 3, 2, 9, 0))
    _foto(an / "WhatsApp" / "Media" / "WhatsApp Images" / "IMG-20250303-WA0001.jpg", (5, 50, 150), datetime(2025, 3, 3))
    _foto(an / "WhatsApp" / "Media" / "WhatsApp Images" / "Sent" / "IMG-20250303-WA0002.jpg", (7, 7, 7), datetime(2025, 3, 3))
    _foto(an / "DCIM" / ".thumbnails" / "x.jpg", (9, 9, 9), datetime(2025, 3, 3))
    _foto(an / "Download" / "meme.jpg", (9, 99, 9), datetime(2025, 3, 3))           # fora das pastas de fotos
    monkeypatch.setenv("APPFOTOS_CELULAR_FALSO", str(base))
    return base


def test_importar_do_iphone_e_do_android(celulares, cliente, pastas, unidade_teste):
    c = cliente
    r = c.get("/api/celular/aparelhos").json()
    aps = {a["nome"]: a for a in r["aparelhos"]}
    assert aps["Apple iPhone"]["tipo"] == "iphone" and aps["Galaxy A52"]["tipo"] == "android"
    raiz = Path(unidade_teste.unidade.raiz)
    assert r["destino"]["pasta"] == str(raiz / "Fotos do celular")          # dentro da pasta do álbum

    def analisar(nome):
        c.post("/api/celular/analisar", json={"caminho": aps[nome]["caminho"]})
        e = _esperar(c, "/api/celular/estado")
        assert e["fase"] == "analisado", e
        return json.loads(e["mensagem"])

    assert analisar("Apple iPhone")["arquivos"] == 4                       # 4 fotos (o .txt não conta)
    c.post("/api/celular/importar", json={"caminho": aps["Apple iPhone"]["caminho"]})
    e = _esperar(c, "/api/celular/estado")
    assert e["fase"] == "pronto" and e["novos"] == 3 and e["ja_tinha"] == 1 and e["quantos_erros"] == 0
    destino = raiz / "Fotos do celular" / "Apple iPhone"
    assert (destino / "2025" / "2025-08" / "IMG_0001.JPG").exists()
    assert (destino / "2024" / "2024-12" / "IMG_0101.JPG").exists()
    assert not (destino / "2025" / "2025-08" / "IMG_0003.JPG").exists()   # já estava no álbum
    assert (celulares / "Apple iPhone" / "Internal Storage" / "DCIM" / "100APPLE" / "IMG_0001.JPG").exists()  # nada sai do celular
    assert not (raiz / "Fotos do celular" / ".appfotos-importando").exists()
    con = abrir_banco(pastas)
    novos = con.execute("SELECT caminho_relativo, status FROM arquivos WHERE caminho_relativo LIKE 'Fotos do celular/%'").fetchall()
    assert len(novos) == 3 and all(n["status"] == "pendente" for n in novos)    # entram no álbum na hora
    con.close()
    assert analisar("Apple iPhone")["arquivos"] == 0                       # de novo: nada novo

    a = analisar("Galaxy A52")
    assert a["arquivos"] == 3                                              # câmera, print e WhatsApp (sem "Sent", miniaturas e Download)
    # uma foto excluída do álbum antes não volta pelo celular
    import hashlib
    h = hashlib.sha256((celulares / "Galaxy A52" / "Armazenamento interno" / "Pictures" / "Screenshots" /
                        "Screenshot_1.png").read_bytes()).hexdigest()
    con = abrir_banco(pastas)
    con.execute("INSERT INTO exclusoes (hash, caminhos) VALUES (?, '[]')", (h,))
    con.close()
    c.post("/api/celular/importar", json={"caminho": aps["Galaxy A52"]["caminho"]})
    e = _esperar(c, "/api/celular/estado")
    assert e["novos"] == 2 and e["ja_tinha"] == 1
    assert c.post("/api/celular/importar", json={"caminho": aps["Galaxy A52"]["caminho"]}).status_code == 400
    assert c.post("/api/celular/analisar", json={"caminho": "nao existe"}).status_code == 404


def test_importar_para_pasta_fora_do_album_cria_a_pasta_no_album(celulares, cliente, pastas, unidade_teste, tmp_path):
    c = cliente
    ap = next(a for a in c.get("/api/celular/aparelhos").json()["aparelhos"] if a["nome"] == "Apple iPhone")
    # um HD só com a pasta nova (simula escolher outro lugar no mesmo disco das fotos)
    c.post("/api/celular/analisar", json={"caminho": ap["caminho"]})
    _esperar(c, "/api/celular/estado")
    con = abrir_banco(pastas)
    con.execute("UPDATE bibliotecas SET caminho_relativo = 'camera'")            # a pasta do álbum é só "camera"
    con.close()
    destino = Path(unidade_teste.unidade.raiz) / "Celular novo"
    c.post("/api/celular/importar", json={"caminho": ap["caminho"], "destino": str(destino)})
    e = _esperar(c, "/api/celular/estado")
    assert e["fase"] == "pronto" and e["novos"] >= 3
    nomes = [b["caminho_relativo"] for b in c.get("/api/bibliotecas").json()]
    assert "Celular novo" in nomes                                          # virou pasta do álbum
    assert carregar_config(pastas)["pasta_importacao"] == str(destino)      # lembra para a próxima


def test_shell_do_windows_le_a_saida_dos_scripts(monkeypatch, tmp_path):
    """A parte que conversa com o PowerShell: BOM, linhas de lixo, acentos escapados, desconexão e o "Parar"."""
    import subprocess as sp
    import sys
    import threading
    from galeria import celular

    class R:
        stdout = ('\ufeff{"nome":"iPhone de Wes\\u00e9","caminho":"::{X}\\\\usb","armazenamentos":["Internal Storage"]}\r\n'
                  'AVISO qualquer\r\n').encode("utf-8")
    monkeypatch.setattr(celular.subprocess, "run", lambda *a, **k: R())
    assert celular.ShellWindows().aparelhos() == [{"nome": "iPhone de Wesé", "caminho": "::{X}\\usb",
                                                   "armazenamentos": ["Internal Storage"]}]

    falso = tmp_path / "falso.py"
    falso.write_text("import sys, time\n"
                     "print('{\"i\":0,\"ok\":true,\"arquivo\":\"C:/x/IMG_1.JPG\"}', flush=True)\n"
                     "print('{\"i\":1,\"ok\":false,\"erro\":\"nao encontrado no celular\"}', flush=True)\n"
                     "time.sleep(float(sys.argv[1]))\n"
                     "print('{\"erro\":\"aparelho\"}', flush=True)\n")
    real_popen = sp.Popen

    def popen(espera):
        return lambda cmd, **k: real_popen([sys.executable, str(falso), str(espera)], stdout=sp.PIPE, stderr=sp.DEVNULL)
    vistos = []
    monkeypatch.setattr(celular.subprocess, "Popen", popen(0))
    with pytest.raises(OSError, match="desconectado"):
        celular.ShellWindows().copiar({"caminho": "x"}, ["a/IMG_1.JPG", "a/IMG_2.JPG"], str(tmp_path),
                                      lambda i, arq, erro: vistos.append((i, arq, erro)), threading.Event())
    assert vistos == [(0, "C:/x/IMG_1.JPG", None), (1, None, "nao encontrado no celular")]

    monkeypatch.setattr(celular.subprocess, "Popen", popen(30))   # um arquivo enorme demorando: o Parar funciona
    parar = threading.Event()
    threading.Timer(0.8, parar.set).start()
    t0 = time.time()
    with pytest.raises(celular.Cancelado):
        celular.ShellWindows().copiar({"caminho": "x"}, ["a/1", "a/2"], str(tmp_path), lambda *a: None, parar)
    assert time.time() - t0 < 5


def test_lixeira_manda_quando_cada_item_entrou(cliente):
    """Para o contador de dias da Lixeira: o prazo e a data de entrada de cada item (só na Lixeira)."""
    c = cliente
    ids = list(dict.fromkeys(_ids_por_nome(c, "fotos").values()))[:2]
    c.post("/api/midias/acao", json={"ids": ids, "acao": "lixeira"})
    m = c.get("/api/linha/meses?fonte=lixeira").json()
    assert m["prazo_lixeira"] == 30 and "prazo_lixeira" not in c.get("/api/linha/meses?fonte=fotos").json()
    itens = [it for lista in c.get("/api/linha/itens?fonte=lixeira&meses=" + ",".join(x[0] for x in m["meses"])).json().values()
             for it in lista]
    assert len(itens) == 2 and all(len(it) == 9 and it[8][:4].isdigit() for it in itens)
    fotos = c.get("/api/linha/meses?fonte=fotos").json()["meses"]
    assert all(len(it) == 8 for lista in c.get("/api/linha/itens?fonte=fotos&meses=" + fotos[0][0]).json().values() for it in lista)
    c.patch("/api/lixeira/info", json={"dias": 15})
    assert c.get("/api/linha/meses?fonte=lixeira").json()["prazo_lixeira"] == 15


def test_lixeira_em_ordem_de_saida(cliente, pastas):
    """'Sai primeiro': agrupa pelo dia em que entrou na lixeira, o mais antigo em cima."""
    c = cliente
    ids = list(dict.fromkeys(_ids_por_nome(c, "fotos").values()))[:3]
    c.post("/api/midias/acao", json={"ids": ids, "acao": "lixeira"})
    con = abrir_banco(pastas)
    for i, quando in zip(ids, ("2026-11-20 10:00:00", "2026-10-30 09:00:00", "2026-11-20 08:00:00")):
        con.execute("UPDATE midias SET na_lixeira_em = ? WHERE id = ?", (quando, i))
    con.close()
    m = c.get("/api/linha/meses?fonte=lixeira&ordem=saida").json()["meses"]
    assert m == [["2026-10", 1], ["2026-11", 2]]
    r = c.get("/api/linha/itens?fonte=lixeira&ordem=saida&meses=2026-10,2026-11").json()
    assert [it[0] for it in r["2026-10"] + r["2026-11"]] == [ids[1], ids[2], ids[0]]
    assert r["2026-11"][0][1] == "2026-11-20T08:00:00"
    assert c.get("/api/linha/meses?fonte=fotos&ordem=saida").status_code == 400
