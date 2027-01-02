"""Backup organizado num disco escolhido (pedido do Wesley).

Copia as fotos e vídeos para "<disco>\\Backup Álbum\\", separados por tipo e ano:

    Fotos\\2024\\   Vídeos\\2025\\   Capturas de tela\\2025\\   WhatsApp\\2024\\
    Da internet\\2023\\   Séries\\<nome da série>\\   (sem data: pasta "Sem data")

- Nunca apaga nem sobrescreve nada no destino: só cria arquivos novos.
- Cada cópia é conferida pelo "resumo" (SHA-256) antes de contar como backup.
- Só copia o que ainda não tem backup ali; rodar de novo continua de onde parou.
- Fotos cujo original já está NESTE disco não vão para ele (se o disco falhar, perde as duas).
- A lixeira fica de fora. O vídeo da Live Photo e o RAW vão junto da foto.
- v0.22.0: a Pasta trancada vai com senha (galeria/cofre.py), em "Pasta trancada\\", com nomes que não dizem nada.
- v0.22.0: a organização (nomes, álbuns, pastas, o que a IA leu e aprendeu) vai em "Organização do Álbum\\": as 3
  últimas cópias do banco. É o que permite trocar de PC sem a IA ler tudo de novo (galeria/restaurar.py).
- A pasta recebe a marca ".appfotos-ignorar": o app não lê o backup como se fossem fotos novas.
"""

from __future__ import annotations

import base64
import ctypes
import errno
import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime

from galeria import caminhos, cofre
from galeria.varredura import calcular_hash

log = logging.getLogger(__name__)

PASTA_PADRAO = "Backup Álbum"
MARCA = ".appfotos-ignorar"
CATEGORIAS = {"print": "Capturas de tela", "whatsapp": "WhatsApp", "internet": "Da internet"}
PASTA_TRANCADA = "Pasta trancada"
PASTA_ORGANIZACAO = "Organização do Álbum"
BANCOS_NO_DISCO = 3
# As escolhas que valem em qualquer PC (pastas e desempenho são de cada um).
VAO_JUNTO = ("nome_usuario", "fuso_padrao", "lixeira_dias", "ia_ligada", "ia_rostos", "ia_texto", "ia_sozinha", "privacidade",
             "privacidade_sozinha", "aprimorar_auto", "aprimorar_gb", "com_jogo")
DIAS_ENTRE_BANCOS = 3                    # no backup automático, sem foto nova para copiar
ORDEM_CATEGORIAS = ["Fotos", "Vídeos", "Capturas de tela", "WhatsApp", "Da internet", "Séries", PASTA_TRANCADA]
FOLGA_BYTES = 512 * 1024 * 1024          # sobra mínima no disco depois do backup
_PROIBIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVADOS = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


class Cancelado(Exception):
    pass


class DestinoIndisponivel(OSError):
    """O disco de backup encheu ou sumiu: não adianta tentar os outros arquivos."""


def limpar_nome(nome: str, maximo: int = 120) -> str:
    """Nome que o Windows aceita (sem : ? * etc., sem ponto/espaço no fim, sem CON/PRN...)."""
    nome = re.sub(r"\s+", " ", _PROIBIDOS.sub(" ", nome or "")).strip().rstrip(". ") or "sem nome"
    base, ponto, ext = nome.rpartition(".")
    if not ponto or len(ext) > 8:
        base, ext = nome, ""
    if base.split(".")[0].lower() in _RESERVADOS:
        base = "_" + base
    base = base[: maximo - len(ext) - 1].rstrip(". ") or "arquivo"
    return f"{base}.{ext}" if ext else base


def _esconder(caminho: str) -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.kernel32.SetFileAttributesW(caminho, 0x2)   # oculto
        except Exception:  # noqa: BLE001
            pass


# ============================================================================ o que vai para onde

@dataclass
class Item:
    id: int
    hash: str
    tamanho: int
    nome: str
    pasta: str          # "Fotos/2024", "Séries/Black Lagoon"...
    categoria: str
    data: str | None = None


def itens_para_backup(con: sqlite3.Connection, trancadas: bool = False) -> list[Item]:
    """Tudo o que tem arquivo no álbum, fora da lixeira, com a pasta de destino. trancadas: só as da Pasta trancada."""
    linhas = {r["id"]: dict(r) for r in con.execute(
        """SELECT m.id, m.hash, m.tipo, m.tamanho, m.origem, m.data_local, m.nome_original, m.live_de,
                  m.pilha_id, m.pilha_principal, m.na_lixeira_em, m.trancada,
                  (SELECT al.nome FROM album_midias am JOIN albuns al ON al.id = am.album_id
                    WHERE am.midia_id = m.id AND al.serie IS NOT NULL ORDER BY al.id LIMIT 1) AS serie,
                  (SELECT a.caminho_relativo FROM arquivos a WHERE a.midia_id = m.id AND a.backup_id IS NULL
                    ORDER BY a.id LIMIT 1) AS caminho
           FROM midias m
           WHERE EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id AND a.backup_id IS NULL
                         AND a.status = 'ok')""")}
    principal_da_pilha = {r["pilha_id"]: r["id"] for r in linhas.values()
                          if r["pilha_id"] is not None and r["pilha_principal"]}
    itens = []
    for r in linhas.values():
        # O vídeo da Live Photo e o RAW seguem a foto principal (mesma pasta, mesma regra).
        dono = r
        if r["live_de"] is not None and r["live_de"] in linhas:
            dono = linhas[r["live_de"]]
        elif r["pilha_id"] is not None and not r["pilha_principal"]:
            dono = linhas.get(principal_da_pilha.get(r["pilha_id"]), r)
        if dono["na_lixeira_em"] or r["na_lixeira_em"] or bool(dono["trancada"] or r["trancada"]) != trancadas:
            continue
        ano = (dono["data_local"] or "")[:4]
        ano = ano if ano.isdigit() else "Sem data"
        if dono["serie"]:
            categoria, pasta = "Séries", f"Séries/{limpar_nome(dono['serie'], 80)}"
        else:
            categoria = CATEGORIAS.get(dono["origem"]) or ("Vídeos" if dono["tipo"] == "video" else "Fotos")
            pasta = f"{categoria}/{ano}"
        nome = r["nome_original"] or (r["caminho"] or "").rsplit("/", 1)[-1] or f"{r['hash'][:12]}"
        itens.append(Item(r["id"], r["hash"], r["tamanho"] or 0, limpar_nome(nome), pasta, categoria, r["data_local"]))
    itens.sort(key=lambda i: (i.pasta, i.nome.casefold(), i.id))
    return itens


# ============================================================================ plano

def _copias_feitas(con: sqlite3.Connection, backup_id: int | None) -> dict[int, sqlite3.Row]:
    if backup_id is None:
        return {}
    return {r["midia_id"]: r for r in con.execute(
        "SELECT id, midia_id, caminho_relativo FROM arquivos WHERE backup_id = ? AND status = 'ok'", (backup_id,))}


def _planejar_trancadas(con: sqlite3.Connection, backup_id: int | None, no_disco: set, com_fonte: set, raiz_destino: str | None) -> dict:
    itens = itens_para_backup(con, trancadas=True)
    c = cofre.ler(con)
    feitas = {r["midia_id"]: r["caminho"] for r in con.execute(
        "SELECT midia_id, caminho FROM cofre_copias WHERE backup_id = ?", (backup_id,))} if backup_id is not None else {}
    abertas = {r[0] for r in con.execute("SELECT midia_id FROM arquivos WHERE backup_id = ? AND status = 'ok'", (backup_id,))} if backup_id is not None else set()
    r = {"total": len(itens), "ja_no_backup": 0, "no_mesmo_disco": 0, "origem_desconectada": 0,
         "sem_cofre": bool(itens) and c is None, "abertas": sum(1 for it in itens if it.id in abertas)}
    fila = []
    for it in itens:
        if it.id in feitas and (raiz_destino is None or os.path.exists(caminhos.juntar(raiz_destino, feitas[it.id]))):
            r["ja_no_backup"] += 1
        elif it.id in no_disco:
            r["no_mesmo_disco"] += 1
        elif it.id not in com_fonte:
            r["origem_desconectada"] += 1
        elif c is not None:
            fila.append(it)
    r["_fila"] = fila
    return r


def planejar(con: sqlite3.Connection, unidade_id: int | None, backup_id: int | None, raizes: dict[int, str],
             conferir_existentes: bool = True) -> dict:
    """O que o backup faria agora (nada é copiado). raizes: {unidade_id: raiz} das conectadas."""
    itens = itens_para_backup(con)
    feitas = _copias_feitas(con, backup_id)
    raiz_destino = raizes.get(unidade_id) if unidade_id is not None else None
    no_disco = set()
    if unidade_id is not None:
        no_disco = {r[0] for r in con.execute(
            "SELECT DISTINCT midia_id FROM arquivos WHERE unidade_id = ? AND backup_id IS NULL AND status = 'ok'",
            (unidade_id,))}
    com_fonte = {r[0] for r in con.execute(
        f"""SELECT DISTINCT midia_id FROM arquivos WHERE backup_id IS NULL AND status = 'ok'
            AND unidade_id IN ({','.join(str(int(u)) for u in raizes) or 'NULL'})""")}
    plano = {"total": len(itens), "ja_no_backup": 0, "a_copiar": 0, "bytes_a_copiar": 0, "no_mesmo_disco": 0,
             "origem_desconectada": 0, "copias_sumidas": 0, "por_categoria": {}}
    fila = []
    for it in itens:
        feita = feitas.get(it.id)
        if feita is not None:
            if not (conferir_existentes and raiz_destino) or os.path.exists(
                    caminhos.juntar(raiz_destino, feita["caminho_relativo"])):
                plano["ja_no_backup"] += 1
                continue
            plano["copias_sumidas"] += 1      # alguém apagou a cópia do backup: copia de novo
        if it.id in no_disco:
            plano["no_mesmo_disco"] += 1
            continue
        if it.id not in com_fonte:
            plano["origem_desconectada"] += 1
            continue
        plano["a_copiar"] += 1
        plano["bytes_a_copiar"] += it.tamanho
        c = plano["por_categoria"].setdefault(it.categoria, {"arquivos": 0, "bytes": 0})
        c["arquivos"] += 1
        c["bytes"] += it.tamanho
        fila.append(it)
    plano["trancadas"] = _planejar_trancadas(con, backup_id, no_disco, com_fonte, raiz_destino if conferir_existentes else None)
    fila_trancada = plano["trancadas"].pop("_fila")
    if fila_trancada:
        b = sum(it.tamanho for it in fila_trancada)
        plano["a_copiar"] += len(fila_trancada)
        plano["bytes_a_copiar"] += b
        plano["por_categoria"][PASTA_TRANCADA] = {"arquivos": len(fila_trancada), "bytes": b}
    plano["_fila_trancada"] = fila_trancada
    plano["por_categoria"] = [{"categoria": k, **plano["por_categoria"][k]}
                              for k in ORDEM_CATEGORIAS if k in plano["por_categoria"]]
    plano["_fila"] = fila
    return plano


# ============================================================================ cópia

@dataclass
class Progresso:
    rodando: bool = False
    fase: str = "parado"            # parado | conferindo | copiando | pronto | cancelado | erro
    backup_id: int | None = None
    destino: str = ""
    feitos: int = 0
    total: int = 0
    bytes_feitos: int = 0
    bytes_total: int = 0
    atual: str = ""
    erros: list = field(default_factory=list)
    inicio: float = 0.0
    fim: float = 0.0
    mensagem: str = ""

    def como_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "erros"}
        d["erros"] = self.erros[-20:]
        d["quantos_erros"] = len(self.erros)
        decorrido = (self.fim or time.time()) - self.inicio if self.inicio else 0
        d["decorrido"] = round(decorrido)
        d["restante"] = (round(decorrido / self.bytes_feitos * (self.bytes_total - self.bytes_feitos))
                         if self.rodando and self.bytes_feitos > 0 and decorrido > 3 else None)
        return d


def _copiar_conferindo(origem: str, destino: str, hash_esperado: str, parar: threading.Event,
                       ao_avancar) -> None:
    """Copia para "<destino>.parcial", confere o resumo do que leu e do que gravou, e só então dá o nome final."""
    parcial = destino + ".parcial"
    h = hashlib.sha256()
    try:
        with open(origem, "rb") as f, open(parcial, "wb") as g:
            while True:
                if parar.is_set():
                    raise Cancelado()
                bloco = f.read(4 * 1024 * 1024)
                if not bloco:
                    break
                h.update(bloco)
                g.write(bloco)
                ao_avancar(len(bloco))
            g.flush()
            os.fsync(g.fileno())
        if h.hexdigest() != hash_esperado:
            raise ValueError("o arquivo original mudou desde que o app o leu (não foi copiado; a próxima análise da pasta atualiza)")
        if calcular_hash(parcial) != hash_esperado:
            raise OSError("a cópia gravada no disco de backup não confere com o original")
        st = os.stat(origem)
        os.utime(parcial, (st.st_atime, st.st_mtime))
        os.replace(parcial, destino)
    except BaseException:
        try:
            os.remove(parcial)
        except OSError:
            pass
        raise


def _fonte(con: sqlite3.Connection, midia_id: int, raizes: dict[int, str], evitar: int) -> str | None:
    for a in con.execute(
            "SELECT unidade_id, caminho_relativo FROM arquivos WHERE midia_id = ? AND backup_id IS NULL "
            "AND status = 'ok' ORDER BY id", (midia_id,)):
        raiz = raizes.get(a["unidade_id"])
        if raiz and a["unidade_id"] != evitar:
            c = caminhos.juntar(raiz, a["caminho_relativo"])
            if os.path.exists(c):
                return c
    return None


def preparar_pasta(raiz_destino: str, pasta: str) -> str:
    """Cria a pasta do backup com a marca para o app não ler o backup como fotos novas."""
    base = caminhos.juntar(raiz_destino, pasta)
    os.makedirs(base, exist_ok=True)
    marca = os.path.join(base, MARCA)
    if not os.path.exists(marca):
        with open(marca, "w", encoding="utf-8") as f:
            f.write("Pasta de backup do app Álbum. Esta marca faz o app não ler o backup como fotos novas.\n")
        _esconder(marca)
    leia = os.path.join(base, "LEIA-ME.txt")
    if not os.path.exists(leia):
        with open(leia, "w", encoding="utf-8-sig") as f:
            f.write("Backup das suas fotos e vídeos, feito pelo app Álbum.\n\n"
                    "As pastas são separadas por tipo (Fotos, Vídeos, Capturas de tela, WhatsApp, Da internet,\n"
                    "Séries) e por ano. Os arquivos são cópias exatas dos originais, conferidas uma a uma.\n"
                    "O app só acrescenta fotos aqui: nunca apaga nem substitui nenhuma.\n\n"
                    "Pasta trancada: cópias com senha. Só o Álbum abre, com a sua senha ou o código de recuperação.\n"
                    "Organização do Álbum: nomes, álbuns, pastas e o que a IA já leu e aprendeu.\n\n"
                    "Para usar em outro PC: instale o Álbum, ligue este disco e vá em\n"
                    "Ferramentas > Mapa de backup > Trazer de um backup.\n")
    return base


def executar(con: sqlite3.Connection, backup_id: int, unidade_id: int, pasta: str, raizes: dict[int, str],
             progresso: Progresso, parar: threading.Event, config: dict | None = None) -> dict:
    """Faz (ou continua) o backup. con: conexão só desta tarefa."""
    raiz_destino = raizes.get(unidade_id)
    if not raiz_destino:
        raise OSError("o disco de backup não está conectado")
    progresso.fase = "conferindo"
    base_abs = preparar_pasta(raiz_destino, pasta)
    # Cópia pela metade de quando o app foi fechado no meio (só o app cria ".parcial" aqui dentro).
    for dirpath, _, nomes in os.walk(base_abs):
        for nome in nomes:
            if nome.endswith(".parcial"):
                try:
                    os.remove(os.path.join(dirpath, nome))
                except OSError:
                    pass
    plano = planejar(con, unidade_id, backup_id, raizes)
    # Cópias do backup que sumiram do disco: esquece o registro (vão ser copiadas de novo).
    if plano["copias_sumidas"]:
        for r in _copias_feitas(con, backup_id).values():
            if not os.path.exists(caminhos.juntar(raiz_destino, r["caminho_relativo"])):
                con.execute("DELETE FROM arquivos WHERE id = ?", (r["id"],))
    fila: list[Item] = plano.pop("_fila")
    fila_trancada: list[Item] = plano.pop("_fila_trancada")
    progresso.total = len(fila) + len(fila_trancada)
    progresso.bytes_total = plano["bytes_a_copiar"]
    progresso.fase = "copiando"
    usados: dict[str, set[str]] = {}
    copiados = reaproveitados = 0
    desconectado = DestinoIndisponivel(
        "O disco de backup foi desconectado. O que já foi copiado está guardado; ligue o disco e continue.")
    for it in fila:
        if parar.is_set():
            raise Cancelado()
        if not os.path.isdir(base_abs):      # a pasta do backup sumiu no meio: o disco saiu
            raise desconectado
        progresso.atual = f"{it.pasta}/{it.nome}"
        rel_pasta = f"{pasta}/{it.pasta}"
        pasta_abs = caminhos.juntar(raiz_destino, rel_pasta)
        try:
            os.makedirs(pasta_abs, exist_ok=True)
            nomes = usados.setdefault(rel_pasta, set())
            base, ponto, ext = it.nome.rpartition(".")
            if not ponto:
                base, ext = it.nome, ""
            n, nome, reaproveitar = 1, it.nome, False
            while True:
                destino = caminhos.juntar(raiz_destino, f"{rel_pasta}/{nome}")
                if nome.casefold() not in nomes and not os.path.exists(destino):
                    break
                # Já existe um arquivo com esse nome: se for a mesma foto (de um backup anterior), aproveita.
                if nome.casefold() not in nomes and os.path.getsize(destino) == it.tamanho \
                        and calcular_hash(destino) == it.hash:
                    reaproveitar = True
                    break
                n += 1
                nome = f"{base} ({n}).{ext}" if ext else f"{base} ({n})"
            nomes.add(nome.casefold())
            if not reaproveitar:
                origem = _fonte(con, it.id, raizes, evitar=unidade_id)
                if origem is None:
                    raise OSError("o arquivo original não está acessível agora")

                def avancar(b):
                    progresso.bytes_feitos += b
                _copiar_conferindo(origem, destino, it.hash, parar, avancar)
                copiados += 1
            else:
                progresso.bytes_feitos += it.tamanho
                reaproveitados += 1
            st = os.stat(destino)
            con.execute(
                """INSERT INTO arquivos (midia_id, unidade_id, biblioteca_id, caminho_relativo, tamanho, modificado_em,
                                         status, visto_em, backup_id, verificado_em)
                   VALUES (?, ?, NULL, ?, ?, ?, 'ok', ?, ?, ?)
                   ON CONFLICT (unidade_id, caminho_relativo) DO UPDATE SET midia_id = excluded.midia_id,
                       tamanho = excluded.tamanho, modificado_em = excluded.modificado_em, status = 'ok',
                       erro = NULL, biblioteca_id = NULL, backup_id = excluded.backup_id,
                       verificado_em = excluded.verificado_em""",
                (it.id, unidade_id, f"{rel_pasta}/{nome}", st.st_size, st.st_mtime,
                 datetime.now().isoformat(timespec="seconds"), backup_id,
                 datetime.now().isoformat(timespec="seconds")))   # conferida byte a byte na cópia
        except Cancelado:
            raise
        except OSError as erro:
            if getattr(erro, "errno", None) == errno.ENOSPC or getattr(erro, "winerror", None) in (39, 112):
                raise DestinoIndisponivel(
                    "O disco de backup encheu. O que já foi copiado está guardado; libere espaço e continue.") from erro
            if not os.path.isdir(base_abs):
                raise desconectado from erro
            log.warning("Backup: não copiei %s: %s", it.nome, erro)
            progresso.erros.append({"arquivo": f"{it.pasta}/{it.nome}", "erro": str(erro)})
        except ValueError as erro:
            log.warning("Backup: não copiei %s: %s", it.nome, erro)
            progresso.erros.append({"arquivo": f"{it.pasta}/{it.nome}", "erro": str(erro)})
        progresso.feitos += 1
    trancadas = _copiar_trancadas(con, fila_trancada, backup_id, unidade_id, pasta, raizes, progresso, parar, desconectado)
    progresso.fase, progresso.atual = "organizacao", ""
    organizacao = guardar_organizacao(con, backup_id, base_abs, parar, config)
    resumo = {"copiados": copiados + trancadas, "trancadas": trancadas, "organizacao": organizacao, "reaproveitados": reaproveitados, "erros": len(progresso.erros),
              "ja_no_backup": plano["ja_no_backup"], "no_mesmo_disco": plano["no_mesmo_disco"],
              "origem_desconectada": plano["origem_desconectada"]}
    con.execute("UPDATE backups SET ultimo_em = ?, ultimo_resumo = ? WHERE id = ?",
                (datetime.now().isoformat(timespec="seconds"), json.dumps(resumo), backup_id))
    return resumo


def _copiar_trancadas(con, fila: list[Item], backup_id: int, unidade_id: int, pasta: str, raizes: dict[int, str],
                      progresso: Progresso, parar: threading.Event, desconectado: Exception) -> int:
    """Cada uma vira um arquivo com senha e nome sorteado. Depois de gravada, é aberta de novo e conferida com o original."""
    if not fila:
        return 0
    c, raiz, n = cofre.ler(con), raizes[unidade_id], 0
    privada = base64.b64decode(c["privada"])
    guardar_chave(c, caminhos.juntar(raiz, pasta))
    base = caminhos.juntar(raiz, f"{pasta}/{PASTA_TRANCADA}")
    for it in fila:
        if parar.is_set():
            raise Cancelado()
        if not os.path.isdir(caminhos.juntar(raiz, pasta)):
            raise desconectado
        progresso.atual = PASTA_TRANCADA                      # a tela de backup abre sem senha: nada de nomes aqui
        nome = secrets.token_hex(16)
        rel = f"{pasta}/{PASTA_TRANCADA}/{nome[:2]}/{nome}{cofre.EXTENSAO}"
        destino = caminhos.juntar(raiz, rel)
        try:
            origem = _fonte(con, it.id, raizes, evitar=unidade_id)
            if origem is None:
                raise OSError("o arquivo original não está acessível agora")
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            h = hashlib.sha256()

            def passou(bloco: bytes) -> None:
                if parar.is_set():
                    raise Cancelado()
                h.update(bloco)
                progresso.bytes_feitos += len(bloco)

            def escrever(g) -> None:
                with open(origem, "rb") as f:
                    cofre.cifrar(f, g, c["publica"], {"nome": it.nome, "hash": it.hash, "data": it.data, "pasta": it.pasta,
                                                      "modificado_em": os.stat(origem).st_mtime}, passou)
                if h.hexdigest() != it.hash:
                    raise ValueError("o arquivo original mudou desde que o app o leu")
            cofre.gravar_com_seguranca(destino, escrever)
            if cofre.resumo_de(destino, privada) != it.hash:
                os.remove(destino)
                raise OSError("a cópia gravada no disco de backup não confere com o original")
            agora = datetime.now().isoformat(timespec="seconds")
            con.execute("""INSERT INTO cofre_copias (midia_id, backup_id, caminho, tamanho, verificado_em) VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT (backup_id, midia_id) DO UPDATE SET caminho = excluded.caminho, tamanho = excluded.tamanho,
                               feito_em = datetime('now', 'localtime'), verificado_em = excluded.verificado_em""",
                        (it.id, backup_id, rel, os.path.getsize(destino), agora))
            n += 1
        except Cancelado:
            raise
        except (OSError, ValueError) as erro:
            if getattr(erro, "errno", None) == errno.ENOSPC or getattr(erro, "winerror", None) in (39, 112):
                raise DestinoIndisponivel("O disco de backup encheu. O que já foi copiado está guardado; libere espaço e continue.") from erro
            if not os.path.isdir(caminhos.juntar(raiz, pasta)):
                raise desconectado from erro
            log.warning("Backup: não copiei o item %s da Pasta trancada: %s", it.id, erro)
            progresso.erros.append({"arquivo": PASTA_TRANCADA, "erro": str(erro)})
        progresso.feitos += 1
    return n


def guardar_chave(c: dict, base_abs: str) -> None:
    texto = json.dumps(cofre.para_o_disco(c), indent=1).encode()
    cofre.gravar_com_seguranca(os.path.join(base_abs, "cofre.json"), lambda g: g.write(texto))


def guardar_organizacao(con: sqlite3.Connection, backup_id: int, base_abs: str, parar: threading.Event, config: dict | None = None) -> bool:
    """Uma cópia do banco no disco de backup. Com a Pasta trancada criada, vai com a mesma senha dela: o banco tem os
    nomes, as legendas e os textos dos itens de lá."""
    from galeria.banco import versao_atual
    pasta = os.path.join(base_abs, PASTA_ORGANIZACAO)
    os.makedirs(pasta, exist_ok=True)
    c = cofre.ler(con)
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    nome = f"album-{carimbo}.db" + (cofre.EXTENSAO if c else "")
    fd, temporario = tempfile.mkstemp(suffix=".db", dir=os.path.dirname(con.execute("PRAGMA database_list").fetchone()[2]) or None)
    os.close(fd)
    try:
        copia = sqlite3.connect(temporario)
        try:
            con.backup(copia)
            copia.execute("PRAGMA journal_mode = DELETE")
        finally:
            copia.close()
        config = {k: v for k, v in (config or {}).items() if k in VAO_JUNTO}

        def conferir_parada(_bloco: bytes = b"") -> None:
            if parar.is_set():
                raise Cancelado()

        def escrever(g) -> None:
            with open(temporario, "rb") as f:
                if c:
                    cofre.cifrar(f, g, c["publica"], {"config": config}, conferir_parada)
                else:
                    while bloco := f.read(cofre.BLOCO):
                        conferir_parada()
                        g.write(bloco)
        cofre.gravar_com_seguranca(os.path.join(pasta, nome), escrever)
        if c:
            guardar_chave(c, base_abs)
        ficha = {"formato": 1, "arquivo": nome, "com_senha": bool(c), "versao_banco": versao_atual(con),
                 "quando": datetime.now().isoformat(timespec="seconds"), "tamanho": os.path.getsize(os.path.join(pasta, nome)),
                 "itens": con.execute("SELECT COUNT(*) FROM midias").fetchone()[0], "config": {} if c else config}
        texto = json.dumps(ficha, ensure_ascii=False, indent=1).encode("utf-8")
        cofre.gravar_com_seguranca(os.path.join(pasta, "organizacao.json"), lambda g: g.write(texto))
        antigos = sorted(x for x in os.listdir(pasta) if re.fullmatch(r"album-\d{8}-\d{6}\.db(\.album)?", x))
        abertos = [x for x in antigos if c and x.endswith(".db")]         # de antes de existir senha: não ficam para trás
        for velho in {*antigos[:-BANCOS_NO_DISCO], *abertos}:
            try:
                os.remove(os.path.join(pasta, velho))
            except OSError:
                pass
        con.execute("UPDATE backups SET banco_em = ? WHERE id = ?", (ficha["quando"], backup_id))
        return True
    finally:
        try:
            os.remove(temporario)
        except OSError:
            pass


# ============================================================================ verificar as cópias

def verificar(con: sqlite3.Connection, backup_id: int, raiz_destino: str, progresso: Progresso,
              parar: threading.Event, limite_bytes: int | None = None) -> dict:
    """Relê as cópias do backup e confere com o original (resumo SHA-256).
    - Começa pelas que estão há mais tempo sem conferir; com limite_bytes, confere só até esse tanto
      (o backup automático usa isso para, aos poucos, reler tudo).
    - Cópia que sumiu: o registro sai (o próximo backup copia de novo).
    - Cópia estragada: vira "nome.estragado" (nada é apagado) e o próximo backup faz uma nova."""
    linhas = con.execute(
        """SELECT * FROM (SELECT 'arquivos' AS tabela, a.id AS id, a.caminho_relativo, a.tamanho, m.hash, a.verificado_em AS v FROM arquivos a
           JOIN midias m ON m.id = a.midia_id WHERE a.backup_id = ? AND a.status = 'ok'
           UNION ALL SELECT 'cofre_copias', k.id, k.caminho, k.tamanho, m.hash, k.verificado_em FROM cofre_copias k
           JOIN midias m ON m.id = k.midia_id WHERE k.backup_id = ?)
           ORDER BY v IS NOT NULL, v, id""", (backup_id, backup_id)).fetchall()
    c = cofre.ler(con)
    privada = base64.b64decode(c["privada"]) if c else None
    if limite_bytes is not None:
        escolhidas, soma = [], 0
        for r in linhas:
            if soma >= limite_bytes:
                break
            escolhidas.append(r)
            soma += r["tamanho"] or 0
        linhas = escolhidas
    progresso.fase = "verificando"
    progresso.total, progresso.feitos = len(linhas), 0
    progresso.bytes_total, progresso.bytes_feitos = sum(r["tamanho"] or 0 for r in linhas), 0
    boas, estragadas, sumidas = 0, [], []
    agora = datetime.now().isoformat(timespec="seconds")
    for r in linhas:
        if parar.is_set():
            raise Cancelado()
        if not os.path.isdir(raiz_destino):
            raise DestinoIndisponivel("O disco de backup foi desconectado durante a verificação.")
        caminho = caminhos.juntar(raiz_destino, r["caminho_relativo"])
        trancada = r["tabela"] == "cofre_copias"
        if trancada and privada is None:
            continue
        progresso.atual = PASTA_TRANCADA if trancada else r["caminho_relativo"]
        if not os.path.exists(caminho):
            sumidas.append(r["caminho_relativo"])
            con.execute(f"DELETE FROM {r['tabela']} WHERE id = ?", (r["id"],))
        else:
            try:
                igual = (cofre.resumo_de(caminho, privada) if trancada else calcular_hash(caminho)) == r["hash"]
            except (OSError, cofre.NaoAbre):
                igual = False
            if igual:
                boas += 1
                con.execute(f"UPDATE {r['tabela']} SET verificado_em = ? WHERE id = ?", (agora, r["id"]))
            else:
                estragadas.append(r["caminho_relativo"])
                con.execute(f"DELETE FROM {r['tabela']} WHERE id = ?", (r["id"],))
                try:
                    os.replace(caminho, caminho + ".estragado")
                except OSError:
                    pass
                log.warning("Backup: cópia estragada %s (será copiada de novo)", r["caminho_relativo"])
        progresso.feitos += 1
        progresso.bytes_feitos += r["tamanho"] or 0
    resumo = {"conferidas": len(linhas), "boas": boas, "estragadas": estragadas[:50], "sumidas": sumidas[:50],
              "quantas_estragadas": len(estragadas), "quantas_sumidas": len(sumidas),
              "todas": limite_bytes is None}
    con.execute("UPDATE backups SET ultima_verificacao = ?, ultima_verificacao_resumo = ? WHERE id = ?",
                (agora, json.dumps(resumo, ensure_ascii=False), backup_id))
    return resumo
