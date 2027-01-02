"""Banco de dados com migrações versionadas e backup automático (Regra 5).

- Cada mudança na estrutura do banco é um arquivo em galeria/migracoes/,
  numerado: 0001_inicial.sql, 0002_albuns.sql ...
- Ao abrir, o app aplica só as que faltam, em ordem, cada uma numa transação.
- Antes de aplicar qualquer migração num banco que já existe, faz uma cópia
  completa do banco na pasta backups/.
- Se o banco for de uma versão MAIS NOVA que o app (ex.: você voltou para uma
  versão antiga do app), ele se recusa a abrir em vez de estragar os dados.
"""

from __future__ import annotations

import logging
import re
import shutil
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from galeria.config import Pastas, carregar_config

log = logging.getLogger(__name__)

PASTA_MIGRACOES = Path(__file__).parent / "migracoes"
_PADRAO_MIGRACAO = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


class BancoMaisNovoQueOApp(RuntimeError):
    pass


@dataclass(frozen=True)
class Migracao:
    versao: int
    nome: str
    caminho: Path


def listar_migracoes(pasta: Path = PASTA_MIGRACOES) -> list[Migracao]:
    migracoes = []
    for arquivo in pasta.iterdir():
        m = _PADRAO_MIGRACAO.match(arquivo.name)
        if m:
            migracoes.append(Migracao(int(m.group(1)), m.group(2), arquivo))
    migracoes.sort(key=lambda x: x.versao)
    versoes = [m.versao for m in migracoes]
    if versoes != list(range(1, len(versoes) + 1)):
        raise RuntimeError(f"Migrações com numeração quebrada: {versoes}")
    return migracoes


class Conexao(sqlite3.Connection):
    """Conexão que lembra contas já feitas (ver lembrar)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.lembrado: dict = {}


def lembrar(con: sqlite3.Connection, chave, fazer):
    """O resultado de fazer(), guardado até qualquer coisa mudar no banco (por esta conexão ou por outra).
    Perguntar ao SQLite se algo mudou leva microssegundos; as contas que isto evita percorrem tabelas inteiras."""
    guardado = getattr(con, "lembrado", None)
    if guardado is None or con.in_transaction:          # no meio de uma gravação, que ainda pode ser desfeita: não guarda
        return fazer()
    marca = (con.execute("PRAGMA data_version").fetchone()[0], con.total_changes)
    if chave in guardado and guardado[chave][0] == marca:
        return guardado[chave][1]
    if len(guardado) > 100:
        guardado.clear()
    valor = fazer()
    guardado[chave] = (marca, valor)
    return valor


def conectar(caminho: Path) -> sqlite3.Connection:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho, timeout=30, isolation_level=None, check_same_thread=False, factory=Conexao)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA synchronous = NORMAL")
    con.execute("PRAGMA busy_timeout = 30000")
    con.execute("PRAGMA cache_size = -48000")             # até 48 MB do banco na memória (o padrão é 2)
    return con


def versao_atual(con: sqlite3.Connection) -> int:
    existe = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='migracoes_aplicadas'"
    ).fetchone()
    if not existe:
        return 0
    linha = con.execute("SELECT MAX(versao) FROM migracoes_aplicadas").fetchone()
    return linha[0] or 0


def fazer_backup(con: sqlite3.Connection, pastas: Pastas, motivo: str) -> Path:
    pastas.backups.mkdir(parents=True, exist_ok=True)
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    destino = pastas.backups / f"galeria-{carimbo}-{motivo}.db"
    n = 1
    while destino.exists():
        destino = pastas.backups / f"galeria-{carimbo}-{motivo}-{n}.db"
        n += 1
    copia = sqlite3.connect(destino)
    try:
        con.backup(copia)
    finally:
        copia.close()
    log.info("Backup do banco criado: %s", destino)
    _limpar_backups_antigos(pastas)
    return destino


def backup_diario(con: sqlite3.Connection, pastas: Pastas, pasta_extra: Path | None = None,
                  horas: float = 24, manter_extra: int = 7) -> Path | None:
    """Uma cópia do banco por dia (o banco guarda tudo o que você organiza). Se houver
    pasta_extra (outro HD), deixa uma cópia lá também: se o HD do Windows falhar, nada se perde."""
    diarios = list(pastas.backups.glob("galeria-*-diario*.db"))
    if diarios and time.time() - max(p.stat().st_mtime for p in diarios) < horas * 3600:
        return None
    destino = fazer_backup(con, pastas, "diario")
    if pasta_extra:
        try:
            pasta_extra.mkdir(parents=True, exist_ok=True)
            shutil.copy2(destino, pasta_extra / destino.name)
            extras = sorted(pasta_extra.glob("galeria-*-diario*.db"), key=lambda p: p.stat().st_mtime)
            for antigo in extras[:-manter_extra] if manter_extra > 0 else []:
                antigo.unlink()
        except OSError as erro:
            log.warning("Não consegui copiar o backup para %s: %s", pasta_extra, erro)
    return destino


def _limpar_backups_antigos(pastas: Pastas) -> None:
    manter = int(carregar_config(pastas).get("backups_para_manter", 15))
    backups = sorted(pastas.backups.glob("galeria-*.db"), key=lambda p: p.stat().st_mtime)
    for antigo in backups[:-manter] if manter > 0 else []:
        try:
            antigo.unlink()
        except OSError:
            log.warning("Não consegui apagar backup antigo: %s", antigo)


def migrar(con: sqlite3.Connection, pastas: Pastas, pasta_migracoes: Path = PASTA_MIGRACOES) -> list[int]:
    migracoes = listar_migracoes(pasta_migracoes)
    conhecida = migracoes[-1].versao if migracoes else 0
    atual = versao_atual(con)

    if atual > conhecida:
        raise BancoMaisNovoQueOApp(
            f"O banco está na versão {atual}, mas este app só conhece até a {conhecida}. "
            "Atualize o app em vez de usar uma versão antiga."
        )

    pendentes = [m for m in migracoes if m.versao > atual]
    if not pendentes:
        return []

    if atual > 0:
        fazer_backup(con, pastas, f"antes-v{pendentes[0].versao:04d}")

    aplicadas = []
    for m in pendentes:
        sql = m.caminho.read_text(encoding="utf-8")
        log.info("Aplicando migração %04d_%s", m.versao, m.nome)
        try:
            con.execute("BEGIN IMMEDIATE")
            for comando in _dividir_sql(sql):
                con.execute(comando)
            con.execute(
                "INSERT INTO migracoes_aplicadas (versao, nome, aplicada_em) VALUES (?, ?, ?)",
                (m.versao, m.nome, datetime.now().isoformat(timespec="seconds")),
            )
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            log.exception("Migração %04d falhou; banco mantido como estava", m.versao)
            raise
        aplicadas.append(m.versao)
    return aplicadas


def _dividir_sql(sql: str) -> list[str]:
    """Divide um script em comandos, respeitando blocos BEGIN...END de triggers."""
    comandos, atual = [], []
    for linha in sql.splitlines():
        if linha.strip().startswith("--") and not atual:
            continue
        atual.append(linha)
        trecho = "\n".join(atual).strip()
        if trecho and sqlite3.complete_statement(trecho):
            comandos.append(trecho)
            atual = []
    resto = "\n".join(atual).strip()
    if resto:
        comandos.append(resto)
    return comandos


def abrir_banco(pastas: Pastas) -> sqlite3.Connection:
    pastas.criar()
    con = conectar(pastas.arquivo_banco)
    migrar(con, pastas)
    return con
