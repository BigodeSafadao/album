"""Etapa 4.3: cópias repetidas, mapa de backup e limpeza.

- Cópias repetidas: a MESMA foto (mesmo conteúdo, Regra 2) guardada em mais de um lugar.
  "Manter só uma" manda as outras para a Lixeira do Windows, com confirmação. É a 2ª exceção
  da Regra 1, decidida pelo Wesley. O app NUNCA apaga a última cópia de uma foto, e só apaga
  quando a cópia que fica está acessível agora.
- Mapa de backup: quais fotos só existem num HD (se ele queimar, elas se perdem).
- Limpeza: tira do app o que não está mais em nenhuma pasta e o cache que sobrou. Nada no HD.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
from pathlib import Path
from typing import Callable

from galeria import caminhos
from galeria.miniaturas import caminho_miniatura, caminho_previa_video, caminho_quadros, caminho_video
from galeria.organizacao import BASE, SEM_LIXEIRA, _lotes, _marcas

log = logging.getLogger(__name__)

# Nomes que costumam ser a cópia (e não o original): "foto (1).jpg", "foto - Cópia.jpg", "copy of ..."
_PARECE_COPIA = re.compile(r"\(\d+\)|\bc[oó]pia\b|\bcopy\b|\bduplicad|\bbackup\b|\bbkp\b", re.IGNORECASE)
VISIVEL = f"{BASE} AND {SEM_LIXEIRA}"


# ======================================================================== cópias repetidas

def _copias_por_midia(con: sqlite3.Connection, midia_ids: list[int]) -> dict[int, list[dict]]:
    copias: dict[int, list[dict]] = {}
    for lote in _lotes(midia_ids):
        for r in con.execute(
            f"""SELECT a.id, a.midia_id, a.unidade_id, a.caminho_relativo, a.tamanho, a.modificado_em,
                       b.nome AS biblioteca, COALESCE(u.apelido, u.rotulo, 'HD') AS unidade, u.ultima_letra
                FROM arquivos a JOIN unidades u ON u.id = a.unidade_id
                LEFT JOIN bibliotecas b ON b.id = a.biblioteca_id
                WHERE a.status = 'ok' AND a.backup_id IS NULL AND a.midia_id IN ({_marcas(lote)})
                ORDER BY a.id""", lote):
            copias.setdefault(r["midia_id"], []).append(dict(r))
    return copias


def _nota(c: dict) -> tuple:
    """Qual cópia manter: a que NÃO parece cópia, a mais antiga no disco e com o caminho mais curto."""
    nome = c["caminho_relativo"].rsplit("/", 1)[-1]
    return (bool(_PARECE_COPIA.search(nome)), bool(_PARECE_COPIA.search(c["caminho_relativo"])),
            c["modificado_em"] or 0, len(c["caminho_relativo"]), c["id"])


def sugerir(copias: list[dict]) -> dict[int, int]:
    """{unidade_id: id do arquivo a manter} — uma por HD (cópias em HDs diferentes são backup)."""
    por_hd: dict[int, list[dict]] = {}
    for c in copias:
        por_hd.setdefault(c["unidade_id"], []).append(c)
    return {u: min(cs, key=_nota)["id"] for u, cs in por_hd.items()}


def _grupos(con: sqlite3.Connection) -> list[sqlite3.Row]:
    return con.execute(
        f"""SELECT m.id, m.tamanho, m.tipo, m.nome_original, m.data_local, m.largura, m.altura,
                   COUNT(a.id) AS copias, COUNT(DISTINCT a.unidade_id) AS hds
            FROM midias m JOIN arquivos a ON a.midia_id = m.id AND a.status = 'ok' AND a.backup_id IS NULL
            WHERE {VISIVEL}
            GROUP BY m.id HAVING COUNT(a.id) > 1
            ORDER BY (COUNT(a.id) - COUNT(DISTINCT a.unidade_id)) * m.tamanho DESC, m.id"""
    ).fetchall()


def resumo_copias(con: sqlite3.Connection) -> dict:
    grupos = _grupos(con)
    mesmo = [g for g in grupos if g["copias"] > g["hds"]]
    return {
        "grupos": len(grupos),
        "mesmo_hd": {"grupos": len(mesmo), "arquivos_a_mais": sum(g["copias"] - g["hds"] for g in mesmo),
                     "bytes": sum((g["copias"] - g["hds"]) * (g["tamanho"] or 0) for g in mesmo)},
        "hds_diferentes": {"grupos": sum(1 for g in grupos if g["copias"] == g["hds"])},
    }


def listar_copias(con: sqlite3.Connection, raizes: dict[int, str], tipo: str = "mesmo_hd",
                  limite: int = 60, deslocamento: int = 0) -> dict:
    """Grupos de cópias. tipo: 'mesmo_hd' (desperdício de espaço), 'hds_diferentes' (são backup) ou 'todas'."""
    grupos = _grupos(con)
    if tipo == "mesmo_hd":
        grupos = [g for g in grupos if g["copias"] > g["hds"]]
    elif tipo == "hds_diferentes":
        grupos = [g for g in grupos if g["copias"] == g["hds"]]
    total = len(grupos)
    pagina = grupos[deslocamento:deslocamento + limite]
    copias = _copias_por_midia(con, [g["id"] for g in pagina])
    saida = []
    for g in pagina:
        cs = copias.get(g["id"], [])
        manter = set(sugerir(cs).values())
        for c in cs:
            raiz = raizes.get(c["unidade_id"])
            c["conectada"] = raiz is not None
            c["caminho"] = (caminhos.juntar(raiz, c["caminho_relativo"]).removeprefix("\\\\?\\") if raiz
                            else c["caminho_relativo"])
            c["sugerida"] = c["id"] in manter
            c.pop("modificado_em", None)
        saida.append({**dict(g), "arquivos": cs})
    return {"total": total, "grupos": saida}


def apagar_copias(con: sqlite3.Connection, arquivo_ids: list[int], raizes: dict[int, str],
                  mandar_para_lixeira: Callable[[str], None], executar: bool) -> dict:
    """Manda cópias para a Lixeira do Windows. Recusa a cópia se, sem ela, a foto ficaria sem
    nenhuma cópia acessível agora (nunca apaga a última). Sem 'executar', só diz o que faria."""
    pedidos = [dict(r) for lote in _lotes(list(dict.fromkeys(arquivo_ids))) for r in con.execute(
        f"""SELECT a.id, a.midia_id, a.unidade_id, a.caminho_relativo, a.tamanho, m.hash, m.nome_original,
                   COALESCE(u.apelido, u.rotulo, 'HD') AS unidade
            FROM arquivos a JOIN midias m ON m.id = a.midia_id JOIN unidades u ON u.id = a.unidade_id
            WHERE a.status = 'ok' AND m.trancada = 0 AND a.id IN ({_marcas(lote)})""", lote)]
    por_midia: dict[int, list[dict]] = {}
    for p in pedidos:
        por_midia.setdefault(p["midia_id"], []).append(p)
    todas = _copias_por_midia(con, list(por_midia))

    def existe(c) -> str | None:
        raiz = raizes.get(c["unidade_id"])
        if not raiz:
            return None
        caminho = caminhos.juntar(raiz, c["caminho_relativo"])
        return caminho if os.path.exists(caminho) else None

    apagar, recusadas = [], []
    for midia_id, lista in por_midia.items():
        sai = {p["id"] for p in lista}
        ficam = [c for c in todas.get(midia_id, []) if c["id"] not in sai]
        if not any(existe(c) for c in ficam):
            recusadas.extend(lista)            # seria a última cópia (ou a que fica não está acessível)
            continue
        for p in lista:
            caminho = existe(p)
            if caminho:
                apagar.append((p, caminho))
            else:
                recusadas.append(p)
    por_hd: dict[str, int] = {}
    for p, _ in apagar:
        por_hd[p["unidade"]] = por_hd.get(p["unidade"], 0) + 1
    plano = {"arquivos": len(apagar), "bytes": sum(p["tamanho"] or 0 for p, _ in apagar),
             "recusadas": len(recusadas), "por_hd": [{"hd": k, "arquivos": v} for k, v in por_hd.items()]}
    if not executar:
        return plano
    feitas, falhas = 0, []
    for p, caminho in apagar:
        try:
            mandar_para_lixeira(caminho)
        except OSError as erro:
            log.warning("Não consegui mandar a cópia para a Lixeira do Windows: %s (%s)", caminho, erro)
            falhas.append({"arquivo": p["caminho_relativo"], "erro": str(erro)})
            continue
        con.execute("DELETE FROM arquivos WHERE id = ?", (p["id"],))
        con.execute("INSERT INTO exclusoes (hash, nome_original, caminhos, motivo) VALUES (?, ?, ?, 'copia')",
                    (p["hash"], p["nome_original"], json.dumps([caminho.removeprefix("\\\\?\\")], ensure_ascii=False)))
        feitas += 1
    plano.update({"apagadas": feitas, "falhas": falhas})
    return plano


def copias_a_mais_no_mesmo_hd(con: sqlite3.Connection) -> list[int]:
    """Todas as cópias extras dentro de um mesmo HD (fica a sugerida de cada HD)."""
    grupos = [g["id"] for g in _grupos(con) if g["copias"] > g["hds"]]
    extras = []
    for cs in _copias_por_midia(con, grupos).values():
        manter = set(sugerir(cs).values())
        extras += [c["id"] for c in cs if c["id"] not in manter]
    return extras


# ======================================================================== mapa de backup

def mapa_backup(con: sqlite3.Connection, raizes: dict[int, str]) -> dict:
    """Quantas fotos estão em 1 HD só (sem backup) e em 2 ou mais, e o que cada HD tem sozinho."""
    linhas = con.execute(
        f"""SELECT m.id, m.tamanho, COUNT(DISTINCT a.unidade_id) AS hds, MIN(a.unidade_id) AS unidade,
                   (SELECT a2.caminho_relativo FROM arquivos a2 WHERE a2.midia_id = m.id AND a2.status = 'ok'
                     ORDER BY a2.id LIMIT 1) AS caminho
            FROM midias m JOIN arquivos a ON a.midia_id = m.id AND a.status = 'ok'
            WHERE {VISIVEL} GROUP BY m.id"""
    ).fetchall()
    unidades = {r["id"]: dict(r) for r in con.execute(
        "SELECT id, COALESCE(apelido, rotulo, 'HD') AS nome, ultima_letra, tamanho_total FROM unidades")}
    por_hd = {u: {"id": u, "nome": d["nome"], "letra": d["ultima_letra"], "conectada": u in raizes,
                  "total": 0, "bytes": 0, "so_aqui": 0, "bytes_so_aqui": 0, "pastas": {}}
              for u, d in unidades.items()}
    for r in con.execute(
            f"""SELECT a.unidade_id, COUNT(DISTINCT m.id) AS n, SUM(m.tamanho) AS b FROM midias m
                JOIN arquivos a ON a.midia_id = m.id AND a.status = 'ok' WHERE {VISIVEL} GROUP BY a.unidade_id"""):
        if r["unidade_id"] in por_hd:
            por_hd[r["unidade_id"]].update(total=r["n"], bytes=r["b"] or 0)
    sem = com = bytes_sem = 0
    for r in linhas:
        if r["hds"] >= 2:
            com += 1
            continue
        sem += 1
        bytes_sem += r["tamanho"] or 0
        hd = por_hd.get(r["unidade"])
        if hd is None:
            continue
        hd["so_aqui"] += 1
        hd["bytes_so_aqui"] += r["tamanho"] or 0
        pasta = (r["caminho"] or "").split("/")[0] if "/" in (r["caminho"] or "") else "(raiz do HD)"
        p = hd["pastas"].setdefault(pasta, [0, 0])
        p[0] += 1
        p[1] += r["tamanho"] or 0
    lista = []
    for hd in por_hd.values():
        if not hd["total"]:
            continue
        hd["pastas"] = [{"pasta": k, "fotos": v[0], "bytes": v[1]}
                        for k, v in sorted(hd["pastas"].items(), key=lambda x: -x[1][0])[:8]]
        lista.append(hd)
    lista.sort(key=lambda h: -h["so_aqui"])
    # Cópias na MESMA unidade não protegem contra o HD queimar: conta quantas fotos só têm "backup" assim.
    falso = con.execute(
        f"""SELECT COUNT(*) FROM (SELECT m.id FROM midias m JOIN arquivos a ON a.midia_id = m.id AND a.status = 'ok'
            WHERE {VISIVEL} GROUP BY m.id HAVING COUNT(a.id) > 1 AND COUNT(DISTINCT a.unidade_id) = 1)""").fetchone()[0]
    return {"total": len(linhas), "com_backup": com, "sem_backup": sem, "bytes_sem_backup": bytes_sem,
            "copias_no_mesmo_hd": falso, "hds": lista}


# ======================================================================== limpeza

SUAS_COISAS = """(m.favorito = 1 OR m.descricao IS NOT NULL OR m.origem_data = 'manual' OR m.arquivada = 1
                 OR m.trancada = 1 OR m.na_lixeira_em IS NOT NULL
                 OR EXISTS (SELECT 1 FROM album_midias am JOIN albuns al ON al.id = am.album_id
                            WHERE am.midia_id = m.id AND al.serie IS NULL)
                 OR EXISTS (SELECT 1 FROM midia_marcadores mm WHERE mm.midia_id = m.id))"""
# Órfã: não está em nenhuma pasta do álbum (uma cópia só no backup não segura a foto no app).
ORFA = "NOT EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id AND a.backup_id IS NULL)"
# Sumiu: todas as cópias conhecidas estão 'ausente' (o HD estava ligado e o arquivo não estava lá).
SUMIDA = ("EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id) AND NOT EXISTS (SELECT 1 FROM arquivos a "
          "WHERE a.midia_id = m.id AND a.status != 'ausente')")


def _contar(con, filtro: str) -> dict:
    r = con.execute(f"""SELECT COUNT(*) AS n, SUM(CASE WHEN {SUAS_COISAS} THEN 1 ELSE 0 END) AS suas
                        FROM midias m WHERE {filtro}""").fetchone()
    return {"midias": r["n"] or 0, "com_coisas_suas": r["suas"] or 0}


_NOME_CACHE = re.compile(r"^([0-9a-f]{64})(?:-[a-z0-9]+)?\.(?:webp|mp4|vtt)$")


def _arquivos_de_cache(pasta: Path) -> list[tuple[Path, str, int]]:
    """(arquivo, hash, tamanho) de tudo o que o app guarda em miniaturas/ (miniaturas, prévias, vídeos, legendas).
    Uma passada só; no Windows o tamanho vem junto com a lista da pasta (rápido com centenas de milhares)."""
    saida = []
    pilha = [str(pasta)]
    while pilha:
        try:
            entradas = list(os.scandir(pilha.pop()))
        except OSError:
            continue
        for e in entradas:
            try:
                if e.is_dir(follow_symlinks=False):
                    pilha.append(e.path)
                    continue
                m = _NOME_CACHE.match(e.name)
                if m:
                    saida.append((Path(e.path), m.group(1), e.stat(follow_symlinks=False).st_size))
            except OSError:
                continue
    return saida


def resumo_limpeza(con: sqlite3.Connection, pasta_miniaturas: Path) -> dict:
    hashes = {r[0] for r in con.execute("SELECT hash FROM midias")}
    cache = _arquivos_de_cache(pasta_miniaturas)
    sobras = [x for x in cache if x[1] not in hashes]
    return {
        "orfas": _contar(con, ORFA),
        "sumidas": _contar(con, SUMIDA),
        "cache": {"bytes": sum(x[2] for x in cache), "sobras": len(sobras), "bytes_sobras": sum(x[2] for x in sobras)},
    }


def _apagar_midias(con: sqlite3.Connection, ids: list[int], pasta_miniaturas: Path) -> int:
    n = 0
    for lote in _lotes(ids):
        m = _marcas(lote)
        hashes = [r[0] for r in con.execute(f"SELECT hash FROM midias WHERE id IN ({m})", lote)]
        con.execute(f"UPDATE midias SET live_de = NULL WHERE live_de IN ({m})", lote)
        con.execute(f"UPDATE midias SET pilha_id = NULL, pilha_principal = 1 WHERE pilha_id IN ({m})", lote)
        con.execute(f"DELETE FROM arquivos WHERE midia_id IN ({m})", lote)
        n += con.execute(f"DELETE FROM midias WHERE id IN ({m})", lote).rowcount
        for h in hashes:
            for arq in (caminho_miniatura(pasta_miniaturas, h, "m"), caminho_miniatura(pasta_miniaturas, h, "p"),
                        caminho_video(pasta_miniaturas, h), caminho_previa_video(pasta_miniaturas, h), caminho_quadros(pasta_miniaturas, h)):
                try:
                    arq.unlink(missing_ok=True)
                except OSError:
                    pass
    return n


def limpar(con: sqlite3.Connection, qual: str, pasta_miniaturas: Path, incluir_suas: bool, executar: bool) -> dict:
    """qual: 'orfas' (de pastas que você tirou do app) ou 'sumidas' (o arquivo não está mais no HD).
    Por padrão deixa guardadas as que têm algo seu (favorito, álbum, descrição, marcador, data corrigida...)."""
    filtro = {"orfas": ORFA, "sumidas": SUMIDA}[qual]
    if not incluir_suas:
        filtro += f" AND NOT {SUAS_COISAS}"
    ids = [r[0] for r in con.execute(f"SELECT m.id FROM midias m WHERE {filtro}")]
    if not executar:
        return {"midias": len(ids)}
    return {"midias": len(ids), "apagadas": _apagar_midias(con, ids, pasta_miniaturas)}


def limpar_cache(con: sqlite3.Connection, pasta_miniaturas: Path, executar: bool) -> dict:
    """Miniaturas, prévias, cópias de vídeo e legendas de fotos que não existem mais no app."""
    hashes = {r[0] for r in con.execute("SELECT hash FROM midias")}
    sobras = [(p, t) for p, h, t in _arquivos_de_cache(pasta_miniaturas) if h not in hashes]
    # Recortes de rostos (Etapa 7.2) de rostos que não existem mais (a foto saiu do app ou foi relida).
    pasta_rostos = pasta_miniaturas / "rostos"
    if pasta_rostos.is_dir():
        try:
            rostos = {r[0] for r in con.execute("SELECT id FROM rostos")}
        except sqlite3.OperationalError:
            rostos = set()
        for p in pasta_rostos.glob("*/*.webp"):
            if p.stem.isdigit() and int(p.stem) not in rostos:
                try:
                    sobras.append((p, p.stat().st_size))
                except OSError:
                    pass
    tamanho = sum(t for _, t in sobras)
    if executar:
        for p, _ in sobras:
            try:
                p.unlink()
            except OSError:
                pass
    return {"arquivos": len(sobras), "bytes": tamanho}


# ============================================================================ cache do app (Ferramentas → Cache)

def resumo_cache(con: sqlite3.Connection, pasta_miniaturas: Path) -> dict:
    """Quanto o app guarda para abrir rápido. Tudo isso pode ser refeito; nada é foto original."""
    partes = {"miniaturas": 0, "videos": 0, "previas": 0, "rostos": 0}
    arquivos = 0
    pilha = [str(pasta_miniaturas)]
    while pilha:
        try:
            entradas = list(os.scandir(pilha.pop()))
        except OSError:
            continue
        for e in entradas:
            try:
                if e.is_dir(follow_symlinks=False):
                    pilha.append(e.path)
                    continue
                rel = os.path.relpath(e.path, pasta_miniaturas).replace("\\", "/")
                topo = rel.split("/", 1)[0]
                parte = "previas" if topo == "quadros" else topo if topo in ("videos", "previas", "rostos") else "miniaturas"
                partes[parte] += e.stat(follow_symlinks=False).st_size
                arquivos += 1
            except OSError:
                continue
    try:
        mem = con.execute("SELECT COUNT(*), COUNT(DISTINCT serial) FROM memoria_arquivos").fetchone()
    except sqlite3.OperationalError:
        mem = (0, 0)
    return {"bytes": sum(partes.values()), "arquivos": arquivos, "partes": partes,
            "memoria": {"arquivos": mem[0], "hds": mem[1]}}


def limpar_cache_todo(con: sqlite3.Connection, pasta_miniaturas: Path, raizes_conectadas: dict[int, str],
                      refazer_miniaturas: bool, apagar_videos: bool) -> dict:
    """Para quando o app estiver travando. Sempre: sobras + recortes de rostos (refeitos quando aparecerem).
    refazer_miniaturas: apaga miniaturas e prévias das fotos dos HDs LIGADOS (o app refaz aos poucos). As dos HDs
    desligados ficam: sem o original não dá para refazer, e elas são o que mostra essas fotos.
    apagar_videos: também as cópias convertidas de vídeo (refazer pode levar horas).
    Fotos, álbuns, nomes, IA e a memória dos HDs não são tocados."""
    apagados, tamanho = 0, 0

    def tirar(p: Path):
        nonlocal apagados, tamanho
        try:
            t = p.stat().st_size
            p.unlink()
            apagados += 1
            tamanho += t
        except OSError:
            pass

    r = limpar_cache(con, pasta_miniaturas, executar=True)
    apagados, tamanho = r["arquivos"], r["bytes"]
    for p in (pasta_miniaturas / "rostos").glob("*/*.webp"):
        tirar(p)
    refazer = []
    if (refazer_miniaturas or apagar_videos) and raizes_conectadas:
        marcas = ",".join("?" * len(raizes_conectadas))
        refazer = con.execute(
            f"""SELECT DISTINCT m.id, m.hash, m.tipo FROM midias m JOIN arquivos a ON a.midia_id = m.id
                WHERE a.status = 'ok' AND a.backup_id IS NULL AND a.unidade_id IN ({marcas})""",
            list(raizes_conectadas)).fetchall()
    from galeria.miniaturas import caminho_previa_video, caminho_video
    ids_mini, ids_video = [], []
    for m in refazer:
        if refazer_miniaturas:
            for p in pasta_miniaturas.glob(f"{m['hash'][:2]}/{m['hash'][2:4]}/{m['hash']}-*.webp"):
                tirar(p)
            if m["tipo"] == "video":
                tirar(caminho_previa_video(pasta_miniaturas, m["hash"]))
                tirar(caminho_quadros(pasta_miniaturas, m["hash"]))
            ids_mini.append(m["id"])
        if apagar_videos and m["tipo"] == "video":
            v = caminho_video(pasta_miniaturas, m["hash"])
            if v.exists():
                tirar(v)
                ids_video.append(m["id"])
    con.execute("BEGIN IMMEDIATE")
    try:
        con.executemany("UPDATE midias SET miniatura_status = 'pendente' WHERE id = ?", [(i,) for i in ids_mini])
        con.executemany("UPDATE video_quadros SET quantos = 0, v1 = NULL, v2 = NULL WHERE midia_id = ?", [(i,) for i in ids_mini])
        con.executemany("UPDATE midias SET video_status = 'pendente' WHERE id = ? AND video_status = 'ok'",
                        [(i,) for i in ids_video])
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return {"arquivos": apagados, "bytes": tamanho, "refazer_miniaturas": len(ids_mini), "refazer_videos": len(ids_video)}
