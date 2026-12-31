"""Etapa 2: miniaturas, vídeos para assistir, Live Photos, pilhas e releitura de metadados."""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from galeria import caminhos
from galeria.metadados import ExifTool, Metadados
from galeria.miniaturas import caminho_video, gerar_miniaturas
from galeria.tipos import EXT_RAW, extensao
from galeria.varredura import VERSAO_LEITURA, Interrompido, Progresso, _gravar_midia, analisar
from galeria.videos import ConversaoInterrompida, analisar_video, converter

log = logging.getLogger(__name__)

LOTE = 24


def caminho_disponivel(con: sqlite3.Connection, midia_id: int, raizes: dict[int, str]) -> str | None:
    """Um caminho que existe agora para a mídia (qualquer cópia num HD conectado)."""
    for a in con.execute(
        "SELECT unidade_id, caminho_relativo FROM arquivos WHERE midia_id = ? AND status = 'ok' ORDER BY id",
        (midia_id,),
    ).fetchall():
        raiz = raizes.get(a["unidade_id"])
        if raiz:
            c = caminhos.juntar(raiz, a["caminho_relativo"])
            if os.path.exists(c):
                return c
    return None


def _ids_com_arquivo_conectado(raizes: dict[int, str]) -> str:
    marcas = ",".join(str(int(u)) for u in raizes) or "NULL"
    return (f"EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id AND a.status = 'ok' "
            f"AND a.unidade_id IN ({marcas}))")


# ======================================================================== miniaturas

def gerar_miniaturas_pendentes(con: sqlite3.Connection, pasta: Path, raizes: dict[int, str],
                               exiftool: str | None, ffmpeg: str | None, progresso: Progresso | None = None,
                               parar: threading.Event | None = None, trabalhadores: int = 2, quais: str = "tudo") -> dict:
    """quais: "tudo", "fotos" ou "videos". Sempre fotos antes de vídeos, do mais leve para o mais pesado."""
    progresso = progresso or Progresso()
    parar = parar or threading.Event()
    filtro = _ids_com_arquivo_conectado(raizes)
    so = {"fotos": "AND tipo != 'video'", "videos": "AND tipo = 'video'"}.get(quais, "")
    total = con.execute(f"SELECT COUNT(*) FROM midias m WHERE miniatura_status = 'pendente' AND {filtro} {so}").fetchone()[0]
    progresso.fase, progresso.total, progresso.feitos, progresso.erros = "miniaturas", total, 0, 0
    feitas = erros = 0
    ultimo = (-1, -1, -1)

    # Conexão só de leitura para as threads (sqlite: uma conexão por thread).
    from galeria.banco import conectar

    con_leitura = conectar(Path(con.execute("PRAGMA database_list").fetchone()["file"]))
    con_leitura_trava = threading.Lock()

    def uma_com_trava(m):
        with con_leitura_trava:
            caminho = caminho_disponivel(con_leitura, m["id"], raizes)
        if caminho is None:
            return m["id"], None, "sem_arquivo"
        try:
            dados = gerar_miniaturas(caminho, m["tipo"], m["formato"], m["orientacao"], m["duracao_ms"],
                                     m["hash"], pasta, exiftool, ffmpeg)
            return m["id"], dados, None
        except Exception as erro:  # noqa: BLE001
            return m["id"], None, f"{type(erro).__name__}: {erro}"[:400]

    try:
        with ThreadPoolExecutor(max_workers=max(1, trabalhadores)) as pool:
            while not parar.is_set():
                lote = con.execute(
                    f"""SELECT id, hash, tipo, formato, orientacao, duracao_ms, tamanho FROM midias m
                        WHERE miniatura_status = 'pendente' AND (tipo = 'video', COALESCE(tamanho, 0), id) > (?, ?, ?)
                          AND {filtro} {so} ORDER BY tipo = 'video', COALESCE(tamanho, 0), id LIMIT ?""",
                    (*ultimo, LOTE),
                ).fetchall()
                if not lote:
                    break
                u = lote[-1]
                ultimo = (int(u["tipo"] == "video"), u["tamanho"] or 0, u["id"])
                resultados = list(pool.map(uma_com_trava, lote))
                con.execute("BEGIN IMMEDIATE")
                try:
                    for midia_id, dados, erro in resultados:
                        if erro == "sem_arquivo":
                            continue
                        if erro:
                            con.execute("UPDATE midias SET miniatura_status = 'erro', miniatura_erro = ? WHERE id = ?",
                                        (erro, midia_id))
                            erros += 1
                        else:
                            con.execute(
                                "UPDATE midias SET miniatura_status = 'ok', miniatura_erro = NULL, cor_media = ? "
                                "WHERE id = ?", (dados["cor_media"], midia_id))
                            feitas += 1
                    con.execute("COMMIT")
                except BaseException:
                    con.execute("ROLLBACK")
                    raise
                progresso.feitos, progresso.erros = feitas + erros, erros
    finally:
        con_leitura.close()
    if parar.is_set():
        raise Interrompido()
    return {"feitas": feitas, "erros": erros}


# ======================================================================== vídeos

def preparar_videos_pendentes(con: sqlite3.Connection, pasta: Path, raizes: dict[int, str], ffmpeg: str,
                              codificadores: set[str], progresso: Progresso | None = None,
                              parar: threading.Event | None = None, limite_minutos: float = 10) -> dict:
    """Analisa cada vídeo e, se o navegador não toca, gera uma cópia MP4 para assistir."""
    progresso = progresso or Progresso()
    parar = parar or threading.Event()
    filtro = _ids_com_arquivo_conectado(raizes)
    total = con.execute(f"SELECT COUNT(*) FROM midias m WHERE video_status = 'pendente' AND {filtro}").fetchone()[0]
    progresso.fase, progresso.total, progresso.feitos, progresso.erros = "videos", total, 0, 0
    resumo = {"compativeis": 0, "convertidos": 0, "longos": 0, "erros": 0}
    ultimo = (-1, -1)
    while not parar.is_set():
        m = con.execute(
            f"""SELECT id, hash, COALESCE(tamanho, 0) AS peso FROM midias m WHERE video_status = 'pendente'
                AND (COALESCE(tamanho, 0), id) > (?, ?) AND {filtro} ORDER BY COALESCE(tamanho, 0), id LIMIT 1""",
            ultimo,
        ).fetchone()
        if m is None:
            break
        ultimo = (m["peso"], m["id"])
        caminho = caminho_disponivel(con, m["id"], raizes)
        if caminho is None:
            continue
        progresso.atual = os.path.basename(caminho)
        try:
            info = analisar_video(ffmpeg, caminho)
            decisao = info.decisao()
            if decisao == "compativel":
                status = "compativel"
                resumo["compativeis"] += 1
            elif (info.duracao or 0) > limite_minutos * 60:
                status = "longo"
                resumo["longos"] += 1
            else:
                metodo = converter(ffmpeg, caminho, str(caminho_video(pasta, m["hash"])), info, codificadores, parar)
                log.info("Vídeo %s preparado (%s)", os.path.basename(caminho), metodo)
                status = "ok"
                resumo["convertidos"] += 1
            con.execute("UPDATE midias SET video_status = ?, video_erro = NULL, video_codec = ?, audio_codec = ? "
                        "WHERE id = ?", (status, info.video, info.audio, m["id"]))
        except ConversaoInterrompida:
            raise Interrompido()
        except Exception as erro:  # noqa: BLE001
            con.execute("UPDATE midias SET video_status = 'erro', video_erro = ? WHERE id = ?",
                        (f"{erro}"[:400], m["id"]))
            resumo["erros"] += 1
        progresso.feitos = sum(resumo.values())
        progresso.erros = resumo["erros"]
    if parar.is_set():
        raise Interrompido()
    return resumo


# ======================================================================== Live Photos e pilhas

def agrupar(con: sqlite3.Connection) -> dict:
    """Recalcula Live Photos (foto + vídeo curto) e pilhas (RAW + JPG)."""
    linhas = con.execute(
        """SELECT m.id, m.tipo, m.duracao_ms, m.id_conteudo, a.unidade_id, a.caminho_relativo
           FROM midias m JOIN arquivos a ON a.midia_id = m.id WHERE a.status = 'ok' AND a.backup_id IS NULL"""
    ).fetchall()

    live: dict[int, int] = {}
    pilhas: dict[int, int] = {}

    # 1. iPhone: foto e vídeo com o mesmo identificador de conteúdo.
    fotos_por_id = {}
    for r in linhas:
        if r["tipo"] == "foto" and r["id_conteudo"]:
            fotos_por_id.setdefault(r["id_conteudo"], r["id"])
    for r in linhas:
        if r["tipo"] == "video" and r["id_conteudo"] in fotos_por_id:
            live[r["id"]] = fotos_por_id[r["id_conteudo"]]

    # 2. Mesmo nome na mesma pasta (IMG_0050.HEIC + IMG_0050.MOV; DSC_1.NEF + DSC_1.JPG).
    grupos = defaultdict(list)
    for r in linhas:
        pasta, _, nome = r["caminho_relativo"].rpartition("/")
        base = nome.rsplit(".", 1)[0].casefold()
        grupos[(r["unidade_id"], pasta.casefold(), base)].append(r)
    for membros in grupos.values():
        if len(membros) < 2:
            continue
        fotos = [m for m in membros if m["tipo"] == "foto"]
        videos = [m for m in membros if m["tipo"] == "video"]
        normais = [f for f in fotos if extensao(f["caminho_relativo"]) not in EXT_RAW]
        raws = [f for f in fotos if extensao(f["caminho_relativo"]) in EXT_RAW]
        if fotos and videos:
            principal = (normais or fotos)[0]["id"]
            for v in videos:
                if (v["duracao_ms"] or 0) <= 4500 and v["id"] not in live:
                    live[v["id"]] = principal
        if normais and raws:
            principal = normais[0]["id"]
            pilhas[principal] = principal
            for f in raws:
                if f["id"] != principal:
                    pilhas[f["id"]] = principal

    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute("UPDATE midias SET live_de = NULL WHERE live_de IS NOT NULL")
        con.execute("UPDATE midias SET pilha_id = NULL, pilha_principal = 1 WHERE pilha_id IS NOT NULL")
        for video, foto in live.items():
            con.execute("UPDATE midias SET live_de = ? WHERE id = ? AND id != ?", (foto, video, foto))
        for midia, principal in pilhas.items():
            con.execute("UPDATE midias SET pilha_id = ?, pilha_principal = ? WHERE id = ?",
                        (principal, 1 if midia == principal else 0, midia))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return {"live_photos": len(live), "pilhas": len({p for p in pilhas.values()})}


# ======================================================================== releitura

def reler_metadados(con: sqlite3.Connection, exiftool: ExifTool, raizes: dict[int, str], fuso: str,
                    progresso: Progresso | None = None, parar: threading.Event | None = None) -> int:
    """Mídias lidas por uma versão antiga do app: lê os metadados de novo (sem recalcular o hash)."""
    progresso = progresso or Progresso()
    parar = parar or threading.Event()
    if not raizes:
        return 0
    filtro = _ids_com_arquivo_conectado(raizes)
    relidas = 0
    progresso.fase = "relendo"
    while not parar.is_set():
        lote = con.execute(
            f"SELECT id, hash, tamanho FROM midias m WHERE versao_leitura < ? AND {filtro} ORDER BY id LIMIT 48",
            (VERSAO_LEITURA,),
        ).fetchall()
        if not lote:
            break
        alvos = []
        for m in lote:
            arq = con.execute(
                "SELECT unidade_id, caminho_relativo FROM arquivos WHERE midia_id = ? AND status = 'ok' "
                "AND unidade_id IN (%s) LIMIT 1" % ",".join(str(int(u)) for u in raizes), (m["id"],)
            ).fetchone()
            c = caminhos.juntar(raizes[arq["unidade_id"]], arq["caminho_relativo"]) if arq else None
            alvos.append((m, arq, c))
        metas = exiftool.ler([c for _, _, c in alvos if c])
        con.execute("BEGIN IMMEDIATE")
        try:
            for m, arq, c in alvos:
                try:
                    st = os.stat(c)
                    analise = analisar(metas.get(c, Metadados()), c, arq["caminho_relativo"], st.st_size, st, fuso)
                except (OSError, TypeError):
                    analise = None
                if analise and analise.tipo:
                    _gravar_midia(con, m["hash"], analise.campos)
                else:
                    con.execute("UPDATE midias SET versao_leitura = ? WHERE id = ?", (VERSAO_LEITURA, m["id"]))
                relidas += 1
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
    if parar.is_set():
        raise Interrompido()
    return relidas
