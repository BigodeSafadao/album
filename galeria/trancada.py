"""Pasta trancada (Etapa 4.3): fotos que só aparecem com a senha.

Escolha do Wesley: "esconder só no app". O arquivo continua no mesmo lugar do HD (Regra 1);
o que muda é que o app não mostra a foto em lugar nenhum (linha do tempo, álbuns, pastas,
marcadores, baixar...) até você digitar a senha. A senha não é guardada: só um resumo scrypt.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import sqlite3
import threading
import time

TEMPO_ABERTA = 10 * 60          # sem usar a pasta por 10 min, ela tranca sozinha
TENTATIVAS_ANTES_DE_ESPERAR = 5
log = logging.getLogger(__name__)

ESPERA_APOS_ERROS = 30          # segundos
_ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # sem 0/O e 1/I, para não confundir ao anotar


class SenhaErrada(ValueError):
    pass


class MuitasTentativas(ValueError):
    pass


def _resumo(texto: str, sal: bytes) -> str:
    return hashlib.scrypt(texto.encode("utf-8"), salt=sal, n=2 ** 14, r=8, p=1, dklen=32).hex()


def _guardar(con: sqlite3.Connection, chave: str, texto: str) -> None:
    sal = secrets.token_bytes(16)
    valor = json.dumps({"sal": sal.hex(), "resumo": _resumo(texto, sal)})
    con.execute("INSERT INTO segredos (chave, valor) VALUES (?, ?) ON CONFLICT (chave) DO UPDATE SET "
                "valor = excluded.valor, atualizado_em = datetime('now', 'localtime')", (chave, valor))


def _confere(con: sqlite3.Connection, chave: str, texto: str) -> bool:
    linha = con.execute("SELECT valor FROM segredos WHERE chave = ?", (chave,)).fetchone()
    if not linha:
        return False
    dados = json.loads(linha[0])
    return hmac.compare_digest(_resumo(texto, bytes.fromhex(dados["sal"])), dados["resumo"])


def _normalizar_codigo(codigo: str) -> str:
    return "".join(c for c in (codigo or "").upper() if c.isalnum())


def novo_codigo() -> str:
    c = "".join(secrets.choice(_ALFABETO) for _ in range(12))
    return f"{c[:4]}-{c[4:8]}-{c[8:]}"


def tem_senha(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT 1 FROM segredos WHERE chave = 'trancada_senha'").fetchone() is not None


def validar_senha(senha: str) -> str:
    senha = senha or ""
    if len(senha) < 4:
        raise ValueError("A senha precisa ter pelo menos 4 caracteres.")
    return senha


def _cofre(con: sqlite3.Connection, **k) -> None:
    """A chave das cópias com senha acompanha a senha (v0.22.0). Um problema aqui não pode trancar você do lado de fora."""
    from galeria import cofre
    try:
        cofre.garantir(con, **k)
    except Exception:  # noqa: BLE001
        log.exception("Cofre: não consegui guardar a chave")


def novo_codigo_de_recuperacao(con: sqlite3.Connection, senha: str) -> str:
    """Perdeu o papel com o código: com a senha, dá para fazer outro (o antigo para de valer)."""
    if not _confere(con, "trancada_senha", senha or ""):
        raise SenhaErrada("Senha errada.")
    codigo = novo_codigo()
    _guardar(con, "trancada_recuperacao", _normalizar_codigo(codigo))
    _cofre(con, senha=senha)
    _cofre(con, codigo=codigo, trocar=True)
    return codigo


def criar_senha(con: sqlite3.Connection, senha: str) -> str:
    """Primeira vez: grava a senha e devolve o código de recuperação (mostrado uma vez só)."""
    if tem_senha(con):
        raise ValueError("A pasta trancada já tem senha.")
    codigo = novo_codigo()
    _guardar(con, "trancada_senha", validar_senha(senha))
    _guardar(con, "trancada_recuperacao", _normalizar_codigo(codigo))
    _cofre(con, senha=senha, codigo=codigo, trocar=True)
    return codigo


class Porteiro:
    """Confere senhas (com espera depois de vários erros) e guarda as sessões abertas, só na memória:
    fechar o app tranca tudo de novo."""

    def __init__(self):
        self._sessoes: dict[str, float] = {}
        self._erros = 0
        self._bloqueado_ate = 0.0
        self._trava = threading.Lock()

    def _antes_de_conferir(self) -> None:
        espera = self._bloqueado_ate - time.time()
        if espera > 0:
            raise MuitasTentativas(f"Muitas tentativas erradas. Espere {int(espera) + 1} segundos.")

    def _errou(self) -> None:
        self._erros += 1
        if self._erros >= TENTATIVAS_ANTES_DE_ESPERAR:
            self._bloqueado_ate = time.time() + ESPERA_APOS_ERROS
            self._erros = 0

    def abrir(self, con: sqlite3.Connection, senha: str) -> str:
        with self._trava:
            self._antes_de_conferir()
            if not _confere(con, "trancada_senha", senha or ""):
                self._errou()
                raise SenhaErrada("Senha errada.")
            self._erros = 0
            _cofre(con, senha=senha)
            return self._nova_sessao()

    def recuperar(self, con: sqlite3.Connection, codigo: str, nova: str) -> tuple[str, str]:
        """Esqueceu a senha: com o código de recuperação, define outra. Devolve (sessão, código novo)."""
        with self._trava:
            self._antes_de_conferir()
            if not _confere(con, "trancada_recuperacao", _normalizar_codigo(codigo)):
                self._errou()
                raise SenhaErrada("Código de recuperação errado.")
            self._erros = 0
            novo = novo_codigo()
            _guardar(con, "trancada_senha", validar_senha(nova))
            _guardar(con, "trancada_recuperacao", _normalizar_codigo(novo))
            _cofre(con, senha=nova, codigo=novo, trocar=True)
            self._sessoes.clear()
            return self._nova_sessao(), novo

    def trocar(self, con: sqlite3.Connection, atual: str, nova: str) -> None:
        with self._trava:
            self._antes_de_conferir()
            if not _confere(con, "trancada_senha", atual or ""):
                self._errou()
                raise SenhaErrada("A senha atual está errada.")
            _guardar(con, "trancada_senha", validar_senha(nova))
            _cofre(con, senha=nova, trocar=True)

    def _nova_sessao(self) -> str:
        token = secrets.token_urlsafe(24)
        self._sessoes[token] = time.time() + TEMPO_ABERTA
        return token

    def criar_sessao(self) -> str:
        with self._trava:
            return self._nova_sessao()

    def aberta(self, token: str | None, renovar: bool = True) -> bool:
        """A sessão vale? Cada uso (renovar) recomeça os 10 minutos."""
        if not token:
            return False
        with self._trava:
            agora = time.time()
            for t in [t for t, fim in self._sessoes.items() if fim < agora]:
                del self._sessoes[t]
            if token not in self._sessoes:
                return False
            if renovar:
                self._sessoes[token] = agora + TEMPO_ABERTA
            return True

    def fechar(self, token: str | None = None) -> None:
        with self._trava:
            if token:
                self._sessoes.pop(token, None)
            else:
                self._sessoes.clear()


def _grupo(con: sqlite3.Connection, ids: list[int]) -> list[int]:
    from galeria.organizacao import _grupo as grupo   # foto + vídeo da Live Photo + RAW: andam juntos
    return grupo(con, ids)


def trancar(con: sqlite3.Connection, ids: list[int]) -> int:
    from galeria.organizacao import _lotes, _marcas
    alvo = _grupo(con, ids)
    return sum(con.execute(f"UPDATE midias SET trancada = 1, atualizada_em = datetime('now', 'localtime') "
                           f"WHERE trancada = 0 AND id IN ({_marcas(l)})", l).rowcount for l in _lotes(alvo))


def destrancar(con: sqlite3.Connection, ids: list[int]) -> int:
    from galeria.organizacao import _lotes, _marcas
    alvo = _grupo(con, ids)
    return sum(con.execute(f"UPDATE midias SET trancada = 0, atualizada_em = datetime('now', 'localtime') "
                           f"WHERE trancada = 1 AND id IN ({_marcas(l)})", l).rowcount for l in _lotes(alvo))
