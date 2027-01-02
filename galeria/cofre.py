"""v0.22.0 — O cofre: cópias com senha da Pasta trancada (e da organização do Álbum) no disco de backup.

O cofre tem duas chaves. Com a PÚBLICA só dá para guardar, então o backup automático trabalha sem pedir a senha.
Com a PRIVADA dá para abrir: no disco de backup ela só vai embrulhada pela senha da Pasta trancada e pelo código
de recuperação (arquivo cofre.json). Sem um dos dois, ninguém abre as cópias, nem o próprio app.

Neste PC a chave privada fica no banco: aqui as fotos já estão abertas no HD, então ela não protegeria nada.

Arquivo .album = MAGICA + chave pública de uso único (32) + blocos AES-256-GCM. O 1º bloco é um JSON com o nome,
a data e o resumo do original. O número do bloco e a marca de "último" entram na conta: cortar, trocar a ordem ou
mudar um byte faz a leitura falhar.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sqlite3
import struct
from typing import BinaryIO, Callable, Iterator

MAGICA = b"ALBUM-COFRE-1\n"
BLOCO = 1024 * 1024
EXTENSAO = ".album"


class NaoAbre(ValueError):
    """Senha errada, arquivo estragado ou de outro cofre."""


def _b(x: bytes) -> str:
    return base64.b64encode(x).decode()


def _chave_da_senha(texto: str, sal: bytes) -> bytes:
    return hashlib.scrypt(texto.encode("utf-8"), salt=sal, n=2 ** 16, r=8, p=1, dklen=32, maxmem=128 * 1024 * 1024)


def _normalizar_codigo(codigo: str) -> str:
    return "".join(c for c in (codigo or "").upper() if c.isalnum())


def _embrulhar(privada: bytes, texto: str) -> dict:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    sal, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    return {"sal": _b(sal), "nonce": _b(nonce), "dado": _b(AESGCM(_chave_da_senha(texto, sal)).encrypt(nonce, privada, b"cofre"))}


def _desembrulhar(pacote: dict, texto: str) -> bytes:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    sal, nonce, dado = (base64.b64decode(pacote[k]) for k in ("sal", "nonce", "dado"))
    try:
        return AESGCM(_chave_da_senha(texto, sal)).decrypt(nonce, dado, b"cofre")
    except InvalidTag as erro:
        raise NaoAbre("Senha errada.") from erro


# ============================================================================ as chaves (no banco)

def ler(con: sqlite3.Connection) -> dict | None:
    r = con.execute("SELECT valor FROM segredos WHERE chave = 'cofre'").fetchone()
    return json.loads(r[0]) if r else None


def garantir(con: sqlite3.Connection, senha: str | None = None, codigo: str | None = None, trocar: bool = False) -> dict:
    """Cria o cofre na primeira vez e embrulha a chave com a senha e o código. Só dá para fazer na hora em que eles
    são digitados (o app guarda apenas o resumo deles). trocar: a senha ou o código mudaram."""
    d = ler(con)
    antes = json.dumps(d)
    if d is None:
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
        k = X25519PrivateKey.generate()
        d = {"publica": _b(k.public_key().public_bytes_raw()), "privada": _b(k.private_bytes_raw())}
    privada = base64.b64decode(d["privada"])
    if senha and (trocar or "por_senha" not in d):
        d["por_senha"] = _embrulhar(privada, senha)
    if codigo and (trocar or "por_codigo" not in d):
        d["por_codigo"] = _embrulhar(privada, _normalizar_codigo(codigo))
    if json.dumps(d) != antes:
        con.execute("INSERT INTO segredos (chave, valor) VALUES ('cofre', ?) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor, "
                    "atualizado_em = datetime('now', 'localtime')", (json.dumps(d),))
    return d


def para_o_disco(d: dict) -> dict:
    """O que pode ir para o disco de backup: tudo, menos a chave aberta."""
    return {"formato": 1, **{k: d[k] for k in ("publica", "por_senha", "por_codigo") if k in d}}


def abrir_chave(disco: dict, segredo: str) -> bytes:
    """A chave privada a partir do cofre.json e da senha OU do código de recuperação."""
    for pacote, texto in (("por_senha", segredo or ""), ("por_codigo", _normalizar_codigo(segredo))):
        if pacote in disco and texto:
            try:
                return _desembrulhar(disco[pacote], texto)
            except NaoAbre:
                continue
    raise NaoAbre("A senha (ou o código de recuperação) não abre este backup. Vale a que você usava quando ele foi feito.")


# ============================================================================ arquivos

def _aes(segredo: bytes, unica: bytes, publica: bytes):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=unica + publica, info=b"album-cofre-1").derive(segredo))


def _nonce(n: int, ultimo: bool) -> bytes:
    return struct.pack(">QxxxB", n, 1 if ultimo else 0)


def cifrar(origem: BinaryIO, destino: BinaryIO, publica: str, cabecalho: dict, a_cada: Callable[[bytes], None] | None = None) -> None:
    """a_cada(bloco) recebe o conteúdo ABERTO (para conferir o resumo e parar no meio)."""
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    pub, k = base64.b64decode(publica), X25519PrivateKey.generate()
    unica = k.public_key().public_bytes_raw()
    aes = _aes(k.exchange(X25519PublicKey.from_public_bytes(pub)), unica, pub)
    destino.write(MAGICA + unica)

    def gravar(n: int, dado: bytes, ultimo: bool) -> None:
        c = aes.encrypt(_nonce(n, ultimo), dado, None)
        destino.write(struct.pack(">I", len(c)) + c)
    gravar(0, json.dumps(cabecalho, ensure_ascii=False).encode("utf-8"), False)
    n, atual = 1, origem.read(BLOCO)
    while True:
        seguinte = origem.read(BLOCO) if atual else b""
        if a_cada:
            a_cada(atual)
        gravar(n, atual, not seguinte)
        if not seguinte:
            return
        n, atual = n + 1, seguinte


def _blocos(origem: BinaryIO, privada: bytes) -> Iterator[bytes]:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    if origem.read(len(MAGICA)) != MAGICA or len(unica := origem.read(32)) != 32:
        raise NaoAbre("Não é uma cópia do cofre.")
    k = X25519PrivateKey.from_private_bytes(privada)
    aes = _aes(k.exchange(X25519PublicKey.from_public_bytes(unica)), unica, k.public_key().public_bytes_raw())

    def ler_bloco() -> bytes:
        t = origem.read(4)
        if not t:
            return b""
        n = struct.unpack(">I", t)[0] if len(t) == 4 else 0
        c = origem.read(n) if 16 <= n <= BLOCO + 16 else b""
        if len(c) != n or not c:
            raise NaoAbre("Cópia estragada ou incompleta.")
        return c
    n, atual = 0, ler_bloco()
    while atual:
        seguinte = ler_bloco()
        try:
            yield aes.decrypt(_nonce(n, not seguinte), atual, None)
        except InvalidTag as erro:
            raise NaoAbre("Cópia estragada, incompleta ou de outro cofre.") from erro
        n, atual = n + 1, seguinte
    if n < 2:
        raise NaoAbre("Cópia estragada ou incompleta.")


def decifrar(origem: BinaryIO, privada: bytes, gravar: Callable[[bytes], None]) -> dict:
    """Devolve o cabeçalho. Só confie no que foi gravado depois que esta função terminar sem erro."""
    b = _blocos(origem, privada)
    cabecalho = json.loads(next(b, b"") or b"{}")
    for dado in b:
        gravar(dado)
    return cabecalho


def resumo_de(caminho: str, privada: bytes) -> str:
    """O SHA-256 do conteúdo original, lido de dentro da cópia."""
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        decifrar(f, privada, h.update)
    return h.hexdigest()


def gravar_com_seguranca(destino: str, escrever: Callable[[BinaryIO], None]) -> None:
    """Grava em "<destino>.parcial" e só dá o nome final no fim."""
    parcial = destino + ".parcial"
    try:
        with open(parcial, "wb") as g:
            escrever(g)
            g.flush()
            os.fsync(g.fileno())
        os.replace(parcial, destino)
    except BaseException:
        try:
            os.remove(parcial)
        except OSError:
            pass
        raise
