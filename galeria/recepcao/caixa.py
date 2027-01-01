"""A caixa de correio: aparelhos autorizados e arquivos que chegaram e ainda não foram recolhidos.

Só biblioteca padrão do Python, para o mesmo código rodar no app e num mini servidor."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from pathlib import Path

EXTENSOES = set("""jpg jpeg jpe png gif webp heic heif avif bmp tif tiff jxl dng cr2 cr3 nef arw orf rw2 raf pef srw
mp4 mov m4v 3gp 3g2 avi mkv webm mts m2ts mpg mpeg wmv""".split())
MAX_ARQUIVO = 60 * 1024 ** 3
FOLGA_DISCO = 2 * 1024 ** 3

ESQUEMA = """
CREATE TABLE IF NOT EXISTS aparelhos (
    id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE, chave TEXT NOT NULL UNIQUE, papel TEXT NOT NULL DEFAULT 'celular',
    criado REAL NOT NULL, visto REAL, bloqueado INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS arquivos (
    id TEXT PRIMARY KEY, aparelho_id INTEGER NOT NULL, caminho TEXT NOT NULL, tamanho INTEGER NOT NULL, sha256 TEXT,
    quando TEXT, estado TEXT NOT NULL, criado REAL NOT NULL, mexido REAL NOT NULL);
CREATE INDEX IF NOT EXISTS arquivos_caminho ON arquivos (aparelho_id, caminho);
CREATE INDEX IF NOT EXISTS arquivos_estado ON arquivos (estado, criado);
"""


class Recusado(Exception):
    def __init__(self, codigo: int, motivo: str) -> None:
        super().__init__(motivo)
        self.codigo = codigo


def resumo_da_chave(chave: str) -> str:
    return hashlib.sha256(chave.encode()).hexdigest()


def limpar_caminho(caminho: str) -> str:
    """'../DCIM\\\\100APPLE/IMG_1.HEIC' -> 'DCIM/100APPLE/IMG_1.HEIC' (nunca sai da caixa; serve só de nome)."""
    partes = []
    for p in re.split(r"[\\/]+", caminho or ""):
        p = re.sub(r'[\x00-\x1f<>:"|?*]', " ", p).strip().strip(".").strip() if p not in (".", "..") else ""
        if p:
            partes.append(p[:150])
    return "/".join(partes[-6:])


class Caixa:
    def __init__(self, pasta: Path) -> None:
        self.pasta = Path(pasta)
        self.dados = self.pasta / "arquivos"
        self.dados.mkdir(parents=True, exist_ok=True)
        self.trava = threading.RLock()
        self.con = sqlite3.connect(self.pasta / "caixa.db", check_same_thread=False, isolation_level=None, timeout=20)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode = WAL")
        self.con.executescript(ESQUEMA)
        self.escrevendo: set[str] = set()
        self.ao_chegar = lambda: None            # o app recolhe na hora

    def fechar(self) -> None:
        with self.trava:
            self.con.close()

    def _q(self, sql: str, p=()) -> list[dict]:
        with self.trava:
            return [dict(r) for r in self.con.execute(sql, p).fetchall()]

    # ------------------------------------------------------------------ aparelhos

    def criar_aparelho(self, nome: str, papel: str = "celular") -> dict:
        nome = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", nome or "")).strip().strip(".")[:40]
        if not nome:
            raise Recusado(400, "Dê um nome para o aparelho.")
        if papel not in ("celular", "dono"):
            raise Recusado(400, "papel inválido")
        chave = secrets.token_urlsafe(24)
        try:
            with self.trava:
                i = self.con.execute("INSERT INTO aparelhos (nome, chave, papel, criado) VALUES (?, ?, ?, ?)",
                                     (nome, resumo_da_chave(chave), papel, time.time())).lastrowid
        except sqlite3.IntegrityError:
            raise Recusado(409, f"Já existe um aparelho chamado “{nome}”.") from None
        return {"id": i, "nome": nome, "papel": papel, "chave": chave}      # a chave só aparece agora: guardamos o resumo dela

    def aparelhos(self) -> list[dict]:
        return self._q("""SELECT p.id, p.nome, p.papel, p.criado, p.visto, p.bloqueado,
                                 (SELECT COUNT(*) FROM arquivos a WHERE a.aparelho_id = p.id AND a.estado IN ('pronto', 'entregue')) AS enviados
                          FROM aparelhos p ORDER BY p.id""")

    def remover_aparelho(self, aparelho_id: int) -> None:
        """A chave deixa de valer na hora. O que já chegou continua."""
        with self.trava:
            self.con.execute("DELETE FROM aparelhos WHERE id = ?", (aparelho_id,))

    def entrar(self, chave: str | None) -> dict | None:
        if not chave or len(chave) > 200:
            return None
        r = self._q("SELECT * FROM aparelhos WHERE chave = ? AND bloqueado = 0", (resumo_da_chave(chave),))
        if not r:
            return None
        if time.time() - (r[0]["visto"] or 0) > 30:
            with self.trava:
                self.con.execute("UPDATE aparelhos SET visto = ? WHERE id = ?", (time.time(), r[0]["id"]))
        return r[0]

    # ------------------------------------------------------------------ receber

    def ja_tem(self, aparelho_id: int, caminho: str, tamanho: int) -> bool:
        return bool(self._q("SELECT 1 FROM arquivos WHERE aparelho_id = ? AND caminho = ? AND tamanho = ? AND estado IN ('pronto', 'entregue')",
                            (aparelho_id, limpar_caminho(caminho), tamanho)))

    def achar(self, aparelho_id: int, caminho: str) -> dict | None:
        r = self._q("SELECT * FROM arquivos WHERE aparelho_id = ? AND caminho = ? AND estado IN ('pronto', 'entregue') ORDER BY criado DESC LIMIT 1",
                    (aparelho_id, limpar_caminho(caminho)))
        return r[0] if r else None

    def comecar(self, aparelho_id: int, caminho: str, tamanho: int, sha256: str | None = None, quando: str | None = None) -> dict:
        """Abre um envio, ou continua de onde parou o mesmo arquivo (caiu a internet no meio)."""
        caminho = limpar_caminho(caminho)
        if caminho.rpartition(".")[2].lower() not in EXTENSOES:
            raise Recusado(415, "Só fotos e vídeos.")
        if not 0 < tamanho <= MAX_ARQUIVO:
            raise Recusado(413, "Tamanho inválido.")
        if sha256 is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
            raise Recusado(400, "sha256 inválido.")
        quando = quando if quando and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", quando) else None
        with self.trava:
            velho = self._q("SELECT * FROM arquivos WHERE aparelho_id = ? AND caminho = ? AND tamanho = ? AND estado = 'parcial' "
                            "AND sha256 IS ?", (aparelho_id, caminho, tamanho, sha256 and sha256.lower()))
            if velho:
                return {"id": velho[0]["id"], "recebido": self._recebido(velho[0]["id"])}
            if shutil.disk_usage(self.pasta).free < tamanho + FOLGA_DISCO:
                raise Recusado(507, "Sem espaço no servidor.")
            i = secrets.token_hex(12)
            agora = time.time()
            self.con.execute("INSERT INTO arquivos VALUES (?, ?, ?, ?, ?, ?, 'parcial', ?, ?)",
                             (i, aparelho_id, caminho, tamanho, sha256 and sha256.lower(), quando, agora, agora))
            (self.dados / i).touch()
        return {"id": i, "recebido": 0}

    def _recebido(self, i: str) -> int:
        try:
            return (self.dados / i).stat().st_size
        except OSError:
            return 0

    def abrir_pedaco(self, aparelho_id: int, i: str, inicio: int) -> "Pedaco":
        r = self._q("SELECT * FROM arquivos WHERE id = ? AND aparelho_id = ? AND estado = 'parcial'", (i, aparelho_id))
        if not r:
            raise Recusado(404, "Envio não encontrado.")
        with self.trava:
            if i in self.escrevendo:
                raise Recusado(409, "Este envio já está recebendo um pedaço.")
            tem = self._recebido(i)
            if inicio != tem:
                raise Recusado(409, f"Continue do byte {tem}.")
            self.escrevendo.add(i)
        try:
            return Pedaco(self, r[0], tem)
        except BaseException:
            self.escrevendo.discard(i)
            raise

    def _concluir(self, r: dict) -> bool:
        """Chegou inteiro: confere (se o celular mandou o resumo) e põe na fila para o app recolher."""
        arq = self.dados / r["id"]
        h = hashlib.sha256()
        with open(arq, "rb") as f:
            while b := f.read(1 << 20):
                h.update(b)
        if r["sha256"] and h.hexdigest() != r["sha256"]:
            self.descartar(r["id"])
            raise Recusado(422, "O arquivo chegou diferente do enviado. Mande de novo.")
        with self.trava:
            self.con.execute("UPDATE arquivos SET estado = 'pronto', sha256 = ?, mexido = ? WHERE id = ?", (h.hexdigest(), time.time(), r["id"]))
        self.ao_chegar()
        return True

    def descartar(self, i: str) -> None:
        with self.trava:
            self.con.execute("DELETE FROM arquivos WHERE id = ? AND estado = 'parcial'", (i,))
        (self.dados / i).unlink(missing_ok=True)

    def renomear(self, aparelho_id: int, de: str, para: str) -> bool:
        """Alguns apps mandam com nome provisório e trocam no fim."""
        para = limpar_caminho(para)
        r = self.achar(aparelho_id, de)
        if not r or para.rpartition(".")[2].lower() not in EXTENSOES:
            return False
        with self.trava:
            self.con.execute("UPDATE arquivos SET caminho = ? WHERE id = ?", (para, r["id"]))
        return True

    # ------------------------------------------------------------------ recolher (o app)

    def prontos(self, limite: int = 200) -> list[dict]:
        return self._q("""SELECT a.id, a.caminho, a.tamanho, a.sha256, a.quando, a.criado, COALESCE(p.nome, 'Celular') AS aparelho
                          FROM arquivos a LEFT JOIN aparelhos p ON p.id = a.aparelho_id WHERE a.estado = 'pronto' ORDER BY a.criado LIMIT ?""", (limite,))

    def arquivo(self, i: str) -> Path | None:
        if not re.fullmatch(r"[0-9a-f]{24}", i) or not self._q("SELECT 1 FROM arquivos WHERE id = ? AND estado = 'pronto'", (i,)):
            return None
        return self.dados / i

    def entregue(self, i: str) -> None:
        """O app já guardou: o arquivo sai da caixa, e fica anotado para o celular não mandar de novo."""
        if not re.fullmatch(r"[0-9a-f]{24}", i):
            return
        with self.trava:
            n = self.con.execute("UPDATE arquivos SET estado = 'entregue', mexido = ? WHERE id = ? AND estado = 'pronto'", (time.time(), i)).rowcount
        if n:
            (self.dados / i).unlink(missing_ok=True)

    def resumo(self) -> dict:
        r = {x["estado"]: x for x in self._q("SELECT estado, COUNT(*) AS n, COALESCE(SUM(tamanho), 0) AS bytes FROM arquivos GROUP BY estado")}
        z = {"n": 0, "bytes": 0}
        return {"esperando": r.get("pronto", z)["n"], "bytes": r.get("pronto", z)["bytes"], "pela_metade": r.get("parcial", z)["n"],
                "entregues": r.get("entregue", z)["n"]}

    def limpar_velhos(self, dias: int = 7) -> int:
        """Envios abandonados no meio."""
        velhos = self._q("SELECT id FROM arquivos WHERE estado = 'parcial' AND mexido < ?", (time.time() - dias * 86400,))
        for r in velhos:
            if r["id"] not in self.escrevendo:
                self.descartar(r["id"])
        return len(velhos)


class Pedaco:
    """Escrita de um pedaço. `gravar` recusa o que passar do tamanho combinado; `fechar` conclui se chegou tudo."""

    def __init__(self, caixa: Caixa, r: dict, inicio: int) -> None:
        self.caixa, self.r, self.tem = caixa, r, inicio
        self.f = open(caixa.dados / r["id"], "ab")

    def gravar(self, b: bytes) -> None:
        if self.tem + len(b) > self.r["tamanho"]:
            raise Recusado(413, "Veio mais do que o combinado.")
        self.f.write(b)
        self.tem += len(b)

    def fechar(self) -> dict:
        try:
            self.f.flush()
            os.fsync(self.f.fileno())
            self.f.close()
            with self.caixa.trava:
                self.caixa.con.execute("UPDATE arquivos SET mexido = ? WHERE id = ?", (time.time(), self.r["id"]))
            pronto = self.tem == self.r["tamanho"] and self.caixa._concluir(self.r)
            return {"id": self.r["id"], "recebido": self.tem, "pronto": bool(pronto)}
        finally:
            self.f.close()
            self.caixa.escrevendo.discard(self.r["id"])
