"""Etapa 4: organização — favoritos, arquivo, lixeira, descrição e álbuns.

Tudo isso fica só no banco do app (Regra 1). A única exceção, pedida pelo Wesley, é
"Excluir para sempre" na lixeira: com confirmação, os arquivos vão para a Lixeira do
Windows, de onde ainda dá para recuperar.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from galeria import caminhos
from galeria.datas import _fuso_de_texto
from galeria.miniaturas import caminho_miniatura, caminho_previa_video, caminho_quadros, caminho_video

log = logging.getLogger(__name__)

# O que é uma "foto" para a tela: tem arquivo conhecido, e não é o vídeo escondido de uma
# Live Photo nem o RAW empilhado atrás do JPG.
# Cópias feitas pelo backup organizado (a.backup_id) não contam: elas protegem a foto, mas
# não a colocam no álbum (tirar um disco do álbum tira as fotos dele, mesmo com backup).
BASE = ("m.live_de IS NULL AND m.pilha_principal = 1 "
        "AND EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id AND a.backup_id IS NULL)")
SEM_LIXEIRA = "m.na_lixeira_em IS NULL AND m.trancada = 0"
# v0.18.0: pode aparecer sem você pedir (Início, histórias, Neste dia, Descobrir)? Não, se for íntima ou se a IA ainda não leu.
# Sem nenhuma nota (IA desligada ou privacidade desligada), não há o que separar.
LIMPA = ("(NOT EXISTS (SELECT 1 FROM privacidade) OR EXISTS (SELECT 1 FROM privacidade pv WHERE pv.midia_id = m.id AND pv.fora = 0))")

FILTROS = {
    "fotos": f"{BASE} AND {SEM_LIXEIRA} AND m.arquivada = 0",
    # Datas para revisar: veio só da data do arquivo (ou nem isso) e você ainda não corrigiu.
    "revisar": f"{BASE} AND {SEM_LIXEIRA} AND m.confianca_data < 40 AND m.origem_data != 'manual'",
    "favoritos": f"{BASE} AND {SEM_LIXEIRA} AND m.favorito = 1",
    "arquivo": f"{BASE} AND {SEM_LIXEIRA} AND m.arquivada = 1",
    "lixeira": f"{BASE} AND m.na_lixeira_em IS NOT NULL AND m.trancada = 0",
    # Pasta trancada: só com a senha (o servidor confere antes de usar este filtro).
    "trancada": f"{BASE} AND m.na_lixeira_em IS NULL AND m.trancada = 1",
    # Mapa de backup: fotos que só existem num HD.
    # Etapa 7.3: fotos com bastante texto escrito (prints, documentos, cardápios).
    "com_texto": f"{BASE} AND {SEM_LIXEIRA} AND m.id IN (SELECT t.midia_id FROM textos t WHERE length(t.texto) >= 25)",
    "sem_backup": f"{BASE} AND {SEM_LIXEIRA} AND (SELECT COUNT(DISTINCT a.unidade_id) FROM arquivos a "
                  "WHERE a.midia_id = m.id AND a.status = 'ok') = 1",
}

ACOES = {
    "favoritar": "favorito = 1",
    "desfavoritar": "favorito = 0",
    "arquivar": "arquivada = 1",
    "desarquivar": "arquivada = 0",
    "lixeira": "na_lixeira_em = COALESCE(na_lixeira_em, datetime('now', 'localtime'))",
    "restaurar": "na_lixeira_em = NULL",
}


class FonteInvalida(ValueError):
    pass


def filtro_da_fonte(fonte: str) -> tuple[str, tuple]:
    """'fotos', 'favoritos', 'arquivo', 'lixeira' ou 'album:12' -> (SQL do WHERE, parâmetros)."""
    if fonte in FILTROS:
        return FILTROS[fonte], ()
    if fonte.startswith("album:") and fonte[6:].isdigit():
        return (f"{BASE} AND {SEM_LIXEIRA} AND EXISTS (SELECT 1 FROM album_midias am "
                "WHERE am.midia_id = m.id AND am.album_id = ?)", (int(fonte[6:]),))
    if fonte.startswith("pessoa:") and fonte[7:].isdigit() and len(fonte) < 26:
        # "IN (...)" começa pelos rostos da pessoa (índice), em vez de olhar todas as fotos: 40 mil fotos -> ms
        return (f"{BASE} AND {SEM_LIXEIRA} AND m.id IN (SELECT r.midia_id FROM rostos r WHERE r.pessoa_id = ?)",
                (int(fonte[7:]),))
    if fonte.startswith("marcador:") and fonte[9:].isdigit():
        return (f"{BASE} AND {SEM_LIXEIRA} AND EXISTS (SELECT 1 FROM midia_marcadores mm "
                "WHERE mm.midia_id = m.id AND mm.marcador_id = ?)", (int(fonte[9:]),))
    if fonte.startswith("lugar:") and fonte.count("|") == 2 and len(fonte) < 400:
        # lugar:<cidade>|<estado>|<país>
        partes = [p or None for p in fonte[6:].split("|")]
        return (f"{BASE} AND {SEM_LIXEIRA} AND m.id IN (SELECT l.midia_id FROM lugares g JOIN midia_lugar l ON l.celula = g.celula "
                "WHERE g.cidade IS ? AND g.estado IS ? AND g.pais IS ?)", tuple(partes))
    if fonte.startswith("area:") and len(fonte) < 200:
        # area:<sul>,<oeste>,<norte>,<leste> — um pedaço do mapa
        try:
            sul, oeste, norte, leste = (float(x) for x in fonte[5:].split(","))
        except ValueError:
            raise FonteInvalida(f"Fonte desconhecida: {fonte!r}")
        return (f"{BASE} AND {SEM_LIXEIRA} AND m.id IN (SELECT l.midia_id FROM midia_lugar l "
                "WHERE l.lat BETWEEN ? AND ? AND l.lon BETWEEN ? AND ?)", (sul, norte, oeste, leste))
    if fonte.startswith("momento:") and fonte[8:].isdigit():
        from galeria.momentos import BASE_MOMENTOS
        return (f"{BASE_MOMENTOS} AND m.data_local BETWEEN (SELECT inicio FROM momentos WHERE id = ?) "
                "AND (SELECT fim FROM momentos WHERE id = ?)", (int(fonte[8:]), int(fonte[8:])))
    if fonte.startswith("periodo:") and fonte[8:].isdigit():
        return (f"{FILTROS['fotos']} AND m.data_local >= (SELECT inicio FROM periodos WHERE id = ?) "
                "AND m.data_local < COALESCE((SELECT date(fim, '+1 day') FROM periodos WHERE id = ?), '9999')",
                (int(fonte[8:]), int(fonte[8:])))
    if fonte.startswith("sem_backup:") and fonte[11:].isdigit():
        return (f"{FILTROS['sem_backup']} AND EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id "
                "AND a.status = 'ok' AND a.unidade_id = ?)", (int(fonte[11:]),))
    if fonte.startswith("pasta:"):
        # pasta:<biblioteca>:<caminho na unidade> — tudo dessa pasta, incluindo as subpastas.
        bib, _, rel = fonte[6:].partition(":")
        if not bib.isdigit():
            raise FonteInvalida(f"Fonte desconhecida: {fonte!r}")
        filtro, params = filtro_de_pasta("a", int(bib), rel)
        return (f"{FILTROS['fotos']} AND EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id "
                f"AND a.status = 'ok' AND {filtro})", params)
    raise FonteInvalida(f"Fonte desconhecida: {fonte!r}")


def filtro_de_pasta(apelido: str, biblioteca_id: int, rel: str) -> tuple[str, tuple]:
    """Arquivos de uma biblioteca dentro da pasta 'rel' (caminho na unidade, com "/"). '' = a biblioteca toda.
    Compara por faixa ("pasta/" até "pasta0"): usa o índice e não se confunde com "%" ou "_" no nome."""
    rel = rel.strip("/")
    if not rel:
        return f"{apelido}.biblioteca_id = ?", (biblioteca_id,)
    return (f"{apelido}.biblioteca_id = ? AND {apelido}.caminho_relativo > ? AND {apelido}.caminho_relativo < ?",
            (biblioteca_id, rel + "/", rel + "0"))


def _marcas(ids: list[int]) -> str:
    return ",".join("?" * len(ids))


LOTE = 500  # o SQLite aceita no máximo ~32 mil valores por comando: Ctrl+A em 50 mil fotos vai em lotes


def _lotes(ids: list[int]):
    for i in range(0, len(ids), LOTE):
        yield ids[i:i + LOTE]


def aplicar_acao(con: sqlite3.Connection, ids: list[int], acao: str) -> int:
    if acao not in ACOES:
        raise ValueError(f"Ação desconhecida: {acao!r}")
    total = 0
    for lote in _lotes(ids):
        total += con.execute(
            f"UPDATE midias SET {ACOES[acao]}, atualizada_em = datetime('now', 'localtime') "
            f"WHERE id IN ({_marcas(lote)})", lote).rowcount
    return total


def mudar_descricao(con: sqlite3.Connection, midia_id: int, descricao: str | None) -> None:
    texto = (descricao or "").strip() or None
    con.execute("UPDATE midias SET descricao = ?, atualizada_em = datetime('now', 'localtime') WHERE id = ?",
                (texto[:5000] if texto else None, midia_id))


# ======================================================================== álbuns

def listar_albuns(con: sqlite3.Connection) -> list[dict]:
    """Álbuns visíveis. Os automáticos de séries de vídeo vêm com "serie" preenchido e a capa no 1º episódio."""
    visivel = f"{BASE} AND {SEM_LIXEIRA}"
    v2 = visivel.replace('m.', 'm2.')
    linhas = con.execute(
        f"""SELECT a.id, a.nome, a.descricao, a.capa_midia_id, a.criado_em, a.atualizado_em, a.serie,
                   COUNT(m.id) AS quantidade, MIN(m.data_local) AS inicio, MAX(m.data_local) AS fim,
                   SUM(COALESCE(m.duracao_ms, 0)) AS duracao_ms,
                   (SELECT m2.id FROM album_midias am2 JOIN midias m2 ON m2.id = am2.midia_id
                     WHERE am2.album_id = a.id AND {v2}
                     ORDER BY m2.data_local DESC LIMIT 1) AS mais_recente,
                   (SELECT m2.id FROM album_midias am2 JOIN midias m2 ON m2.id = am2.midia_id
                     WHERE am2.album_id = a.id AND {v2}
                     ORDER BY am2.posicao, m2.data_local LIMIT 1) AS primeiro,
                   (SELECT 1 FROM midias m3 WHERE m3.id = a.capa_midia_id AND m3.trancada = 0
                     AND m3.na_lixeira_em IS NULL) AS capa_visivel
            FROM albuns a
            LEFT JOIN album_midias am ON am.album_id = a.id
            LEFT JOIN midias m ON m.id = am.midia_id AND {visivel}
            WHERE a.oculto = 0
            GROUP BY a.id ORDER BY a.atualizado_em DESC, a.id DESC"""
    ).fetchall()
    albuns = []
    for r in linhas:
        a = dict(r)
        # Série: a capa é o 1º episódio. Álbum seu: a foto mais recente (ou a que você escolheu).
        # (Escolhido aqui e não no SQL: SQLites mais antigos, como o do Python do Windows, não aceitam
        # "a.serie" dentro do ORDER BY da subconsulta.)
        automatica = a.pop("primeiro") if a["serie"] else a.pop("mais_recente")
        a.pop("mais_recente", None), a.pop("primeiro", None)
        a["capa_id"] = (a["capa_midia_id"] if a["capa_midia_id"] and a.pop("capa_visivel") else None) or automatica
        a.pop("capa_visivel", None)
        if a["serie"] and not a["quantidade"]:
            continue                      # série cujos vídeos saíram do app
        albuns.append(a)
    albuns.sort(key=lambda a: (a["serie"] is not None, (a["nome"] or "").casefold() if a["serie"] else ""))
    return albuns


def itens_em_ordem(con: sqlite3.Connection, album_id: int) -> list[dict]:
    """Itens de um álbum de série, na ordem dos episódios."""
    return [dict(r) for r in con.execute(
        f"""SELECT m.id, m.data_local, m.largura, m.altura, m.tipo, m.duracao_ms, m.cor_media, m.favorito,
                   m.miniatura_status, m.nome_original, am.rotulo, am.posicao
            FROM album_midias am JOIN midias m ON m.id = am.midia_id
            WHERE am.album_id = ? AND {BASE} AND {SEM_LIXEIRA}
            ORDER BY am.posicao IS NULL, am.posicao, m.data_local, m.id""", (album_id,))]


def criar_album(con: sqlite3.Connection, nome: str, ids: list[int] | None = None) -> int:
    nome = (nome or "").strip() or "Álbum sem nome"
    album_id = con.execute("INSERT INTO albuns (nome) VALUES (?)", (nome[:200],)).lastrowid
    if ids:
        adicionar_ao_album(con, album_id, ids)
    return album_id


def existentes(con: sqlite3.Connection, ids: list[int]) -> list[int]:
    """Só os ids de mídias que existem (ids velhos ou inventados não podem quebrar nada)."""
    return [r[0] for lote in _lotes(list(dict.fromkeys(i for i in ids if 0 < i < 2 ** 63)))
            for r in con.execute(f"SELECT id FROM midias WHERE id IN ({_marcas(lote)})", lote)]


def adicionar_ao_album(con: sqlite3.Connection, album_id: int, ids: list[int]) -> int:
    ids = existentes(con, ids)
    antes = con.execute("SELECT COUNT(*) FROM album_midias WHERE album_id = ?", (album_id,)).fetchone()[0]
    con.executemany("INSERT OR IGNORE INTO album_midias (album_id, midia_id) VALUES (?, ?)",
                    [(album_id, i) for i in ids])
    depois = con.execute("SELECT COUNT(*) FROM album_midias WHERE album_id = ?", (album_id,)).fetchone()[0]
    con.execute("UPDATE albuns SET atualizado_em = datetime('now', 'localtime') WHERE id = ?", (album_id,))
    return depois - antes


def remover_do_album(con: sqlite3.Connection, album_id: int, ids: list[int]) -> int:
    if not ids:
        return 0
    n = sum(con.execute(f"DELETE FROM album_midias WHERE album_id = ? AND midia_id IN ({_marcas(lote)})",
                        [album_id, *lote]).rowcount for lote in _lotes(ids))
    con.execute("UPDATE albuns SET capa_midia_id = NULL WHERE id = ? AND capa_midia_id NOT IN "
                "(SELECT midia_id FROM album_midias WHERE album_id = ?)", (album_id, album_id))
    con.execute("UPDATE albuns SET atualizado_em = datetime('now', 'localtime') WHERE id = ?", (album_id,))
    return n


# ======================================================================== datas (Etapa 4.2)

CAMPOS_DATA = ("data_local", "data_utc", "fuso", "origem_data", "confianca_data", "precisao_data")


def _ler_local(texto: str) -> datetime:
    texto = texto.strip().replace(" ", "T")
    if len(texto) == 10:
        texto += "T12:00:00"
    elif len(texto) == 16:
        texto += ":00"
    return datetime.fromisoformat(texto[:19])


def _utc(local: datetime, fuso: str | None, fuso_padrao: str) -> str:
    tz = _fuso_de_texto(fuso) or ZoneInfo(fuso_padrao)
    return local.replace(tzinfo=tz).astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def corrigir_datas(con: sqlite3.Connection, ids: list[int], modo: str, data: str | None = None,
                   segundos: int = 0, mesmo_horario: bool = False, so_dia: bool = False,
                   fuso_padrao: str = "America/Sao_Paulo") -> dict:
    """Corrige a data de várias mídias de uma vez. Só no banco do app: o arquivo no HD não muda (Regra 1).
    modo: 'definir' (a mais antiga vai para 'data' e as outras andam junto, mantendo a ordem; ou todas
    na mesma data com mesmo_horario), 'deslocar' (soma/tira 'segundos') ou 'confirmar' (a data está certa).
    Devolve as datas anteriores, para o "Desfazer"."""
    if modo not in ("definir", "deslocar", "confirmar"):
        raise ValueError(f"Modo desconhecido: {modo!r}")
    linhas = [dict(r) for lote in _lotes(ids) for r in con.execute(
        f"SELECT id, {', '.join(CAMPOS_DATA)} FROM midias WHERE id IN ({_marcas(lote)})", lote)]
    alvo = None
    if modo == "definir":
        if not data:
            raise ValueError("Escolha a nova data.")
        alvo = _ler_local(data)
        if alvo.year < 1826 or alvo > datetime.now() + timedelta(days=2):
            raise ValueError("Essa data não parece certa.")
    datadas = [r for r in linhas if r["data_local"]]
    base = min((_ler_local(r["data_local"]) for r in datadas), default=None)
    alteradas = 0
    for r in linhas:
        atual = _ler_local(r["data_local"]) if r["data_local"] else None
        if modo == "confirmar":
            if atual is None:
                continue
            nova = atual
        elif modo == "deslocar":
            if atual is None:
                continue
            nova = atual + timedelta(seconds=int(segundos))
        elif mesmo_horario or atual is None or base is None:
            nova = alvo
        else:
            nova = atual + (alvo - base)
        con.execute(
            """UPDATE midias SET data_local = ?, data_utc = ?, origem_data = 'manual', confianca_data = 100,
                   precisao_data = ?, atualizada_em = datetime('now', 'localtime') WHERE id = ?""",
            (nova.isoformat(timespec="seconds"), _utc(nova, r["fuso"], fuso_padrao),
             "dia" if so_dia else ("segundo" if modo != "confirmar" else (r["precisao_data"] or "segundo")), r["id"]))
        alteradas += 1
    return {"alteradas": alteradas, "anteriores": linhas}


def restaurar_datas(con: sqlite3.Connection, anteriores: list[dict]) -> int:
    n = 0
    for r in anteriores:
        valores = [r.get(c) for c in CAMPOS_DATA]
        n += con.execute(f"UPDATE midias SET {', '.join(c + ' = ?' for c in CAMPOS_DATA)} WHERE id = ?",
                         [*valores, int(r["id"])]).rowcount
    return n


# ======================================================================== marcadores (Etapa 4.2)

def listar_marcadores(con: sqlite3.Connection) -> list[dict]:
    visivel = f"{BASE} AND {SEM_LIXEIRA}"
    return [dict(r) for r in con.execute(
        f"""SELECT k.id, k.nome, COUNT(m.id) AS quantidade,
                   (SELECT m2.id FROM midia_marcadores mm2 JOIN midias m2 ON m2.id = mm2.midia_id
                     WHERE mm2.marcador_id = k.id AND {visivel.replace('m.', 'm2.')}
                     ORDER BY m2.data_local DESC LIMIT 1) AS capa_id
            FROM marcadores k
            LEFT JOIN midia_marcadores mm ON mm.marcador_id = k.id
            LEFT JOIN midias m ON m.id = mm.midia_id AND {visivel}
            GROUP BY k.id ORDER BY k.nome COLLATE NOCASE""")]


def marcar(con: sqlite3.Connection, ids: list[int], nome: str) -> tuple[int, int]:
    """Põe o marcador (cria se não existir) nas mídias. Devolve (id do marcador, quantas ganharam)."""
    nome = re.sub(r"\s+", " ", (nome or "").strip())[:80]
    if not nome:
        raise ValueError("Escreva o nome do marcador.")
    linha = con.execute("SELECT id FROM marcadores WHERE nome = ?", (nome,)).fetchone()
    ids = existentes(con, ids)
    marcador_id = linha[0] if linha else con.execute("INSERT INTO marcadores (nome) VALUES (?)", (nome,)).lastrowid
    antes = con.execute("SELECT COUNT(*) FROM midia_marcadores WHERE marcador_id = ?", (marcador_id,)).fetchone()[0]
    con.executemany("INSERT OR IGNORE INTO midia_marcadores (marcador_id, midia_id) VALUES (?, ?)",
                    [(marcador_id, i) for i in ids])
    depois = con.execute("SELECT COUNT(*) FROM midia_marcadores WHERE marcador_id = ?", (marcador_id,)).fetchone()[0]
    return marcador_id, depois - antes


def desmarcar(con: sqlite3.Connection, marcador_id: int, ids: list[int]) -> int:
    return sum(con.execute(f"DELETE FROM midia_marcadores WHERE marcador_id = ? AND midia_id IN ({_marcas(lote)})",
                           [marcador_id, *lote]).rowcount for lote in _lotes(ids))


# ======================================================================== excluir para sempre

def _grupo(con: sqlite3.Connection, ids: list[int]) -> list[int]:
    """As mídias + o vídeo de cada Live Photo + o RAW empilhado: somem juntos."""
    grupo: set[int] = set()
    for lote in _lotes(ids):
        m = _marcas(lote)
        grupo.update(r[0] for r in con.execute(
            f"""SELECT id FROM midias WHERE id IN ({m})
                UNION SELECT id FROM midias WHERE live_de IN ({m})
                UNION SELECT id FROM midias WHERE pilha_id IS NOT NULL AND pilha_id IN
                      (SELECT pilha_id FROM midias WHERE id IN ({m}) AND pilha_id IS NOT NULL)""",
            [*lote, *lote, *lote]))
    return sorted(grupo)


def excluir_para_sempre(con: sqlite3.Connection, ids: list[int], raizes: dict[int, str], pasta_miniaturas: Path,
                        mandar_para_lixeira: Callable[[str], None], executar: bool) -> dict:
    """Só mídias que já estão na lixeira do app. Com executar=False só conta o que aconteceria
    (para a tela confirmar). Cópias em HD desconectado ficam: a mídia continua na lixeira do app."""
    na_lixeira = [r[0] for lote in _lotes(ids) for r in con.execute(
        f"SELECT id FROM midias WHERE id IN ({_marcas(lote)}) AND na_lixeira_em IS NOT NULL", lote)]
    alvo = _grupo(con, na_lixeira)
    arquivos = [a for lote in _lotes(alvo) for a in con.execute(
        f"""SELECT a.id, a.midia_id, a.unidade_id, a.caminho_relativo, a.status,
                   COALESCE(u.apelido, u.rotulo, 'HD') AS unidade,
                   COALESCE(b.nome, CASE WHEN a.backup_id IS NOT NULL
                            THEN 'Backup (' || COALESCE(u.apelido, u.rotulo, 'HD') || ')' END) AS biblioteca
            FROM arquivos a JOIN unidades u ON u.id = a.unidade_id
            LEFT JOIN bibliotecas b ON b.id = a.biblioteca_id
            WHERE a.midia_id IN ({_marcas(lote)})""", lote)]
    apagar, sumidos, fora, por_pasta = [], [], {}, {}
    for a in arquivos:
        raiz = raizes.get(a["unidade_id"])
        caminho = caminhos.juntar(raiz, a["caminho_relativo"]) if raiz else None
        if caminho and os.path.exists(caminho):
            apagar.append((a, caminho))
            pasta = a["biblioteca"] or a["unidade"]
            por_pasta[pasta] = por_pasta.get(pasta, 0) + 1
        elif raiz or a["status"] != "ok":
            sumidos.append(a)          # HD ligado e o arquivo não está lá: não há o que apagar
        else:
            fora[a["unidade"]] = fora.get(a["unidade"], 0) + 1
    plano = {
        "midias": len(na_lixeira),
        "arquivos": len(apagar),
        "em_hd_desconectado": [{"unidade": k, "arquivos": v} for k, v in fora.items()],
        # De que pasta sai cada arquivo: cópias em pastas de backup também iriam embora.
        "por_pasta": [{"pasta": k, "arquivos": v} for k, v in sorted(por_pasta.items(), key=lambda x: -x[1])],
    }
    if not executar:
        return plano

    falhas = []
    apagados_por_midia: dict[int, list[str]] = {}
    for a, caminho in apagar:
        try:
            mandar_para_lixeira(caminho)
        except OSError as erro:
            log.warning("Não consegui mandar para a Lixeira do Windows: %s (%s)", caminho, erro)
            falhas.append({"arquivo": a["caminho_relativo"], "erro": str(erro)})
            continue
        con.execute("DELETE FROM arquivos WHERE id = ?", (a["id"],))
        apagados_por_midia.setdefault(a["midia_id"], []).append(caminho)
    for a in sumidos:
        con.execute("DELETE FROM arquivos WHERE id = ?", (a["id"],))

    excluidas = 0
    # vídeos de Live Photo e RAW primeiro (apontam para a foto principal)
    for midia_id in sorted(alvo, key=lambda i: i in na_lixeira):
        if con.execute("SELECT 1 FROM arquivos WHERE midia_id = ? LIMIT 1", (midia_id,)).fetchone():
            continue  # ainda há cópia em algum HD desconectado
        m = con.execute("SELECT hash, nome_original FROM midias WHERE id = ?", (midia_id,)).fetchone()
        if not m:
            continue
        con.execute("UPDATE midias SET live_de = NULL WHERE live_de = ?", (midia_id,))
        con.execute("UPDATE albuns SET capa_midia_id = NULL WHERE capa_midia_id = ?", (midia_id,))
        con.execute("INSERT INTO exclusoes (hash, nome_original, caminhos) VALUES (?, ?, ?)",
                    (m["hash"], m["nome_original"], json.dumps(apagados_por_midia.get(midia_id, []),
                                                               ensure_ascii=False)))
        con.execute("DELETE FROM midias WHERE id = ?", (midia_id,))
        for arq in (pasta_miniaturas.parent / "aprimoradas" / m["hash"][:2] / f"{m['hash']}.jpg",
                    caminho_miniatura(pasta_miniaturas, m["hash"], "m"),
                    caminho_miniatura(pasta_miniaturas, m["hash"], "p"),
                    caminho_video(pasta_miniaturas, m["hash"]), caminho_previa_video(pasta_miniaturas, m["hash"]), caminho_quadros(pasta_miniaturas, m["hash"])):
            try:
                arq.unlink(missing_ok=True)
            except OSError:
                pass
        if midia_id in na_lixeira:
            excluidas += 1
    plano.update({"excluidas": excluidas, "falhas": falhas,
                  "ficaram": len(na_lixeira) - excluidas})
    return plano
