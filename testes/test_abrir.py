"""v0.8.0: abrir sem janela preta — tela de carregamento, motor que desliga quando a janela fecha."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from galeria import __main__ as principal
from galeria.carregando import TelaDeCarregamento


def _livre():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_tela_de_carregamento():
    porta = _livre()
    t = TelaDeCarregamento(porta, "9.9.9")
    try:
        html = urllib.request.urlopen(f"http://127.0.0.1:{porta}/").read().decode("utf-8")
        assert "Álbum" in html and "versão 9.9.9" in html and "/api/saude" in html and "<svg" in html
        # qualquer caminho do app mostra a tela (a janela pode abrir em /#/fotos)
        assert "Álbum" in urllib.request.urlopen(f"http://127.0.0.1:{porta}/qualquer").read().decode("utf-8")
        with pytest.raises(urllib.error.HTTPError) as e:   # o motor ainda não ligou
            urllib.request.urlopen(f"http://127.0.0.1:{porta}/api/saude")
        assert e.value.code == 503
    finally:
        t.fechar()
    with pytest.raises(OSError):
        urllib.request.urlopen(f"http://127.0.0.1:{porta}/", timeout=1)   # porta solta para o motor


class _Servidor:
    should_exit = False


class _App:
    class state:  # noqa: N801
        vida = {"conexoes": 0, "vista": False, "ocupado": lambda: False}


def _rodar_vigia(vida, passos, monkeypatch):
    """Roda o vigia "passos" segundos (de mentira) e diz se ele mandou o motor fechar."""
    app, serv = _App(), _Servidor()
    app.state.vida = vida
    feito = threading.Event()
    contagem = {"n": 0}

    def dormir(_s):
        contagem["n"] += 1
        if contagem["n"] >= passos:
            serv.should_exit = serv.should_exit or "fim"
            feito.set()
    monkeypatch.setattr(principal.time, "sleep", dormir)
    import logging
    principal.vigiar_janela(app, serv, logging.getLogger("teste"))
    feito.wait(5)
    return serv.should_exit is True


def test_motor_desliga_quando_a_janela_fecha(monkeypatch):
    # janela aberta: nunca desliga
    assert not _rodar_vigia({"conexoes": 1, "vista": True, "ocupado": lambda: False}, 200, monkeypatch)
    # janela fechada há 45 s: desliga
    assert _rodar_vigia({"conexoes": 0, "vista": True, "ocupado": lambda: False}, 60, monkeypatch)
    # fechada há só 30 s (recarregando a página): ainda não
    assert not _rodar_vigia({"conexoes": 0, "vista": True, "ocupado": lambda: False}, 30, monkeypatch)
    # importando do celular: espera terminar
    assert not _rodar_vigia({"conexoes": 0, "vista": True, "ocupado": lambda: True}, 200, monkeypatch)
    # a janela nunca abriu: desiste depois de 5 min
    assert _rodar_vigia({"conexoes": 0, "vista": False, "ocupado": lambda: False}, 320, monkeypatch)


def test_conexao_de_vida(pastas, unidade_teste):
    from fastapi.testclient import TestClient

    from galeria.servidor import criar_app
    with TestClient(criar_app(pastas, detector=unidade_teste, iniciar_motor=False)) as c:
        vida = c.app.state.vida
        assert vida["conexoes"] == 0 and not vida["vista"] and vida["ocupado"]() is False
        r = c.get("/api/vida?teste=1")
        assert r.headers["content-type"].startswith("text/event-stream")
        assert r.text.startswith("retry") and ": conexoes 1" in r.text       # contou a janela aberta
        assert vida["conexoes"] == 0 and vida["vista"]                        # e descontou quando fechou


def test_dependencias_e_mensagem(monkeypatch, capsys):
    assert principal.dependencias_mudaram() in (True, False)
    monkeypatch.setattr(principal, "SEM_CONSOLE", False)
    monkeypatch.setattr(principal.sys, "stdin", None)
    principal.mensagem("teste de erro")
    assert "teste de erro" in capsys.readouterr().out
    assert principal.ICONE.name == "album.ico" and principal.ICONE.is_file()
    assert json.loads('{"a": 1}')
