"""v0.22.0 — Trazer de um backup: PC novo, disco novo ou Windows refeito.

1. procurar: acha, nos discos ligados, as pastas de backup que têm a "Organização do Álbum".
2. trazer: o banco do backup toma o lugar do atual (que antes é guardado em backups/). Voltam nomes, álbuns, pastas,
   respostas e tudo o que a IA leu. Depois, ao adicionar os discos das fotos, o app reconhece cada arquivo pelo
   conteúdo (SHA-256), e não pelo lugar: nada precisa ser lido pela IA de novo.
3. devolver_trancadas: se os originais da Pasta trancada se perderam, abre as cópias com senha numa pasta do disco escolhido.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import sqlite3
import tempfile
from pathlib import Path

from galeria import backup, caminhos, cofre
from galeria.config import Pastas, carregar_config, salvar_config

log = logging.getLogger(__name__)

PASTA_DEVOLVIDAS = "Pasta trancada devolvida"


class NaoDeu(ValueError):
    pass


def _ficha(base: str) -> dict | None:
    try:
        with open(os.path.join(base, backup.PASTA_ORGANIZACAO, "organizacao.json"), encoding="utf-8") as f:
            d = json.load(f)
        if not re.fullmatch(r"album-\d{8}-\d{6}\.db(\.album)?", d["arquivo"]):
            return None
        return d if os.path.isfile(os.path.join(base, backup.PASTA_ORGANIZACAO, d["arquivo"])) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def procurar(unidades) -> list[dict]:
    """unidades: as detectadas agora. Olha só as pastas da raiz de cada disco."""
    achados = []
    for u in unidades:
        try:
            nomes = [x.name for x in os.scandir(u.raiz) if x.is_dir()]
        except OSError:
            continue
        for nome in nomes:
            if d := _ficha(caminhos.juntar(u.raiz, nome)):
                achados.append({"serial": u.serial, "letra": u.letra, "disco": u.rotulo or "Disco", "pasta": nome,
                                "quando": d.get("quando"), "itens": d.get("itens"), "com_senha": bool(d.get("com_senha")),
                                "tamanho": d.get("tamanho")})
    return sorted(achados, key=lambda a: a["quando"] or "", reverse=True)


def _chave(base: str, segredo: str) -> bytes:
    try:
        with open(os.path.join(base, "cofre.json"), encoding="utf-8") as f:
            disco = json.load(f)
    except (OSError, ValueError) as erro:
        raise NaoDeu("Este backup pede senha, mas o arquivo cofre.json dele sumiu.") from erro
    return cofre.abrir_chave(disco, segredo)


def trazer(con: sqlite3.Connection, pastas: Pastas, base: str, segredo: str = "") -> dict:
    """con: a conexão do app, com o motor parado. Devolve o que voltou."""
    from galeria.banco import fazer_backup, listar_migracoes, migrar
    ficha = _ficha(base)
    if ficha is None:
        raise NaoDeu("Não achei a organização do Álbum nesta pasta.")
    origem = os.path.join(base, backup.PASTA_ORGANIZACAO, ficha["arquivo"])
    fd, temporario = tempfile.mkstemp(suffix=".db", dir=pastas.banco)
    try:
        config = ficha.get("config") or {}
        with os.fdopen(fd, "wb") as g, open(origem, "rb") as f:
            if ficha["com_senha"]:
                config = cofre.decifrar(f, _chave(base, segredo), g.write).get("config") or {}
            else:
                while bloco := f.read(cofre.BLOCO):
                    g.write(bloco)
        novo = sqlite3.connect(temporario)
        try:
            if novo.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise NaoDeu("Esta cópia da organização está estragada.")
            versao = novo.execute("SELECT MAX(versao) FROM migracoes_aplicadas").fetchone()[0]
            if versao > listar_migracoes()[-1].versao:
                raise NaoDeu("Este backup foi feito por uma versão mais nova do Álbum. Atualize o app antes.")
            guardado = fazer_backup(con, pastas, "antes-de-trazer")
            novo.backup(con)
        except sqlite3.DatabaseError as erro:
            raise NaoDeu("Não consegui ler esta cópia da organização.") from erro
        finally:
            novo.close()
        con.execute("PRAGMA journal_mode = WAL")
        migrar(con, pastas)
        con.execute("DELETE FROM tarefas")                    # a fila era do outro PC
        con.execute("UPDATE varreduras SET status = 'interrompida' WHERE status = 'rodando'")
    finally:
        try:
            os.remove(temporario)
        except OSError:
            pass
    refazer = _miniaturas_que_faltam(con, pastas.miniaturas)
    atual = carregar_config(pastas)
    atual.update({k: v for k, v in config.items() if k in backup.VAO_JUNTO})
    salvar_config(pastas, atual)
    esquecer_contas()
    r = {"itens": con.execute("SELECT COUNT(*) FROM midias").fetchone()[0], "miniaturas": refazer,
         "pessoas": con.execute("SELECT COUNT(*) FROM pessoas WHERE nome IS NOT NULL").fetchone()[0],
         "lidas": con.execute("SELECT COUNT(*) FROM ia_vetores WHERE vetor IS NOT NULL").fetchone()[0], "guardado_em": guardado.name}
    log.info("Organização trazida do backup: %s", r)
    return r


def _miniaturas_que_faltam(con: sqlite3.Connection, pasta: Path) -> int:
    """As miniaturas não vão no backup: são refeitas dos arquivos. O que a IA leu fica."""
    from galeria.miniaturas import caminho_miniatura, caminho_quadros, caminho_video
    faltam = [(r["id"],) for r in con.execute("SELECT id, hash FROM midias WHERE miniatura_status = 'ok'").fetchall()
              if not caminho_miniatura(pasta, r["hash"], "p").exists()]
    videos = [(r["id"],) for r in con.execute("SELECT id, hash FROM midias WHERE video_status = 'ok'").fetchall()
              if not caminho_video(pasta, r["hash"]).exists()]
    folhas = [(r["id"],) for r in con.execute("SELECT m.id, m.hash FROM midias m JOIN video_quadros q ON q.midia_id = m.id WHERE q.quantos > 0").fetchall()
              if not caminho_quadros(pasta, r["hash"]).exists()]
    con.executemany("UPDATE midias SET miniatura_status = 'pendente' WHERE id = ?", faltam)
    con.executemany("UPDATE midias SET video_status = 'pendente' WHERE id = ?", videos)
    con.executemany("UPDATE video_quadros SET quantos = 0 WHERE midia_id = ?", folhas)      # só redesenha: a leitura (v1, v2) fica
    return len(faltam)


def esquecer_contas() -> None:
    """O que estava na memória era do banco anterior."""
    from galeria import detalhes, ia, itens
    ia.INDICE.sujo = ia.INDICE2.sujo = True
    detalhes.PARTES_NA_MEMORIA.assinatura = None
    itens._cache.clear()


def faltando(con: sqlite3.Connection, raizes: dict[int, str]) -> list[sqlite3.Row]:
    """Trancadas cujo original não está em nenhum disco ligado e que têm cópia com senha."""
    linhas = con.execute("""SELECT k.midia_id, k.caminho, k.backup_id, b.unidade_id, m.hash, m.nome_original FROM cofre_copias k
                            JOIN backups b ON b.id = k.backup_id JOIN midias m ON m.id = k.midia_id
                            WHERE m.trancada = 1 ORDER BY k.midia_id""").fetchall()
    saida, vistos = [], set()
    for r in linhas:
        if r["midia_id"] in vistos or r["unidade_id"] not in raizes:
            continue
        if any(a["unidade_id"] in raizes and os.path.exists(caminhos.juntar(raizes[a["unidade_id"]], a["caminho_relativo"]))
               for a in con.execute("SELECT unidade_id, caminho_relativo FROM arquivos WHERE midia_id = ?", (r["midia_id"],))):
            continue
        vistos.add(r["midia_id"])
        saida.append(r)
    return saida


def devolver_trancadas(con: sqlite3.Connection, raizes: dict[int, str], raiz_destino: str, progresso, parar) -> dict:
    """Abre as cópias na pasta "Pasta trancada devolvida" do disco. Quando o app lê essa pasta, reconhece cada uma pelo
    conteúdo, e elas continuam trancadas."""
    import hashlib
    c = cofre.ler(con)
    if c is None:
        raise NaoDeu("A chave das cópias não está neste PC. Traga a organização do backup primeiro.")
    privada = base64.b64decode(c["privada"])
    lista = faltando(con, raizes)
    progresso.fase, progresso.total = "devolvendo", len(lista)
    feitas = 0
    for r in lista:
        if parar.is_set():
            raise backup.Cancelado()
        try:
            h = hashlib.sha256()
            nome = backup.limpar_nome(r["nome_original"] or r["hash"][:12])
            pasta = caminhos.juntar(raiz_destino, f"{PASTA_DEVOLVIDAS}/{r['hash'][:2]}")
            os.makedirs(pasta, exist_ok=True)
            destino = os.path.join(pasta, f"{r['hash'][:8]} {nome}")

            def gravar(g) -> None:
                with open(caminhos.juntar(raizes[r["unidade_id"]], r["caminho"]), "rb") as f:
                    def um(bloco: bytes) -> None:
                        if parar.is_set():
                            raise backup.Cancelado()
                        h.update(bloco)
                        g.write(bloco)
                    cab.update(cofre.decifrar(f, privada, um))
                if h.hexdigest() != r["hash"]:
                    raise OSError("a cópia não confere com o original")
            cab: dict = {}
            if not os.path.exists(destino):
                cofre.gravar_com_seguranca(destino, gravar)
                if cab.get("modificado_em"):
                    os.utime(destino, (cab["modificado_em"], cab["modificado_em"]))
            feitas += 1
        except (OSError, cofre.NaoAbre) as erro:
            log.warning("Não devolvi o item %s: %s", r["midia_id"], erro)
            progresso.erros.append({"arquivo": backup.PASTA_TRANCADA, "erro": str(erro)})
        progresso.feitos += 1
    return {"devolvidas": feitas, "erros": len(progresso.erros)}
