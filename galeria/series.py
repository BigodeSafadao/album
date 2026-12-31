"""Séries de vídeos: episódios com o mesmo nome e um número (1, 2, 3...) viram um álbum automático.

Ex.: "Black Lagoon - About - 01 (BD 1080p).mkv" ... "- 12" -> álbum "Black Lagoon", em ordem crescente.
Só vale para VÍDEOS (fotos numeradas, como IMG_1234, não são séries). Nada no HD é alterado.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import unicodedata
from dataclasses import dataclass

log = logging.getLogger(__name__)

# Nomes de câmera/celular: "IMG 1234", "VID 0001", "MVI 0042", "PXL ..." não são séries.
PREFIXOS_CAMERA = {
    "img", "vid", "mov", "mvi", "dsc", "dscn", "dscf", "dcim", "pxl", "gopr", "gh", "gx", "dji", "mah", "sam",
    "wa", "whatsapp video", "video whatsapp", "rpreplay", "screenrecording", "screen recording",
    "gravacao de tela", "captura de tela", "trim", "clip", "snapchat", "signal", "telegram",
}
# Pedaços que só dizem a qualidade/formato do arquivo.
_LIXO = re.compile(
    r"\b(?:2160p|1080p|720p|576p|480p|360p|4k|uhd|fhd|hd|sd|x26[45]|h\.?26[45]|hevc|avc|xvid|divx|10 ?bits?|"
    r"8 ?bits?|hdr|bd|bdrip|brrip|blu-?ray|web-?dl|web-?rip|webrip|dvd(?:rip)?|hdtv|dual(?: audio)?|multi|"
    r"dublado|legendado|leg|dub|aac(?:2\.0)?|ac3|flac|opus|mp3|ddp?5\.1|5\.1|2\.0|remux|proper|repack|"
    r"uncensored|uncut)\b",
    re.IGNORECASE,
)
_DATA_NO_NOME = re.compile(r"(?:19|20)\d\d[-_. ]?[01]\d[-_. ]?[0-3]\d|\d{6,}")
_TEMPORADA_NO_TITULO = re.compile(
    r"(?:\b(?:temporada|season|temp\.?)\s*(\d{1,2})\b|\b(\d{1,2})(?:ª|a|º|o)?\s*temporada\b|\bS(\d{1,2})\b)\s*$",
    re.IGNORECASE,
)
_PASTA_TEMPORADA = re.compile(r"^(?:temporada|season|temp\.?|s)\s*(\d{1,2})$|^(\d{1,2})(?:ª|a|º|o)?\s*temporada$",
                              re.IGNORECASE)

# Do mais explícito para o menos explícito. Grupos: título, [temporada], episódio, resto.
_PADROES = [
    ("se", re.compile(r"^(?P<t>.*?)[\s._-]*\bS(?P<s>\d{1,2})[\s._-]*E(?P<e>\d{1,4})\b(?P<r>.*)$", re.I)),
    ("x", re.compile(r"^(?P<t>.*?)[\s._-]+(?P<s>\d{1,2})x(?P<e>\d{2,3})\b(?P<r>.*)$", re.I)),
    ("ep", re.compile(r"^(?P<t>.*?)[\s._-]*\b(?:epis[oó]dio|episode|ep\.?|cap[ií]tulo|cap\.?|parte|part|e)"
                      r"[\s._#-]*(?P<e>\d{1,4})\b(?P<r>.*)$", re.I)),
    ("traco", re.compile(r"^(?P<t>.*?\S)\s+[-–—]\s*#?(?P<e>\d{1,4})(?:v\d)?(?=\s|$|[-–—])(?P<r>.*)$")),
    ("meio", re.compile(r"^(?P<t>.*?[^\d\s#-])\s+#?(?P<e>\d{1,4})\s+[-–—]\s+(?P<r>\D.*)$")),
    ("fim", re.compile(r"^(?P<t>.*?[^\d\s#])[\s._#-]+(?P<e>\d{1,4})(?:v\d)?$")),
]


@dataclass
class Episodio:
    titulo: str          # como aparece ("Black Lagoon - About")
    chave: str           # para agrupar ("black lagoon about")
    temporada: int | None
    numero: int
    resto: str           # nome do episódio, se houver ("Eu Quero Proteger Você")


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def normalizar(texto: str) -> str:
    t = _sem_acento(texto).casefold()
    t = re.sub(r"[^\w]+", " ", t).replace("_", " ")
    return re.sub(r"\s+", " ", t).strip()


def _limpar(texto: str) -> str:
    t = re.sub(r"\[[^\]]*\]|\{[^}]*\}|【[^】]*】", " ", texto)       # [AnimeFire.plus], {grupo}
    t = re.sub(r"\(([^)]*)\)", lambda m: " " if _LIXO.search(m.group(1)) or re.fullmatch(r"\s*(?:19|20)\d\d\s*", m.group(1))
               or len(m.group(1)) <= 4 else m.group(0), t)            # (BD 1080p), (2006), (SD)
    if " " not in t.strip() and re.search(r"[._]", t):               # Nome.Da.Serie.S01E02.mkv
        t = re.sub(r"[._]+", " ", t)
    t = _LIXO.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip(" -–—_.")


def analisar_nome(nome_arquivo: str, pasta: str = "") -> Episodio | None:
    """Lê "nome - 01.mkv" e devolve título, temporada e número. None se não parece episódio."""
    base = nome_arquivo.rsplit(".", 1)[0] if "." in nome_arquivo else nome_arquivo
    if _DATA_NO_NOME.search(base):
        return None                                   # VID_20230514_1530, Gravação 2023-05-14...
    texto = _limpar(base)
    for tipo, padrao in _PADROES:
        m = padrao.match(texto)
        if not m:
            continue
        numero = int(m.group("e"))
        if tipo in ("traco", "meio", "fim") and 1900 <= numero <= 2099:
            continue                                  # "Copa 2014" é ano, não episódio
        titulo = m.group("t").strip(" -–—_.#:")
        temporada = int(m.group("s")) if "s" in m.groupdict() and m.group("s") else None
        if temporada is None and (t := _TEMPORADA_NO_TITULO.search(titulo)):
            temporada = int(next(g for g in t.groups() if g))
            titulo = titulo[:t.start()].strip(" -–—_.#:")
        if temporada is None and pasta and (p := _PASTA_TEMPORADA.match(pasta.strip())):
            temporada = int(next(g for g in p.groups() if g))
        chave = normalizar(titulo)
        letras = re.sub(r"[^a-z]", "", chave)
        if len(letras) < 2 or chave in PREFIXOS_CAMERA or chave.split(" ")[0] in {"img", "vid", "dsc", "pxl", "mvi"}:
            continue
        resto = _limpar(m.groupdict().get("r") or "").strip(" -–—_.:")
        return Episodio(titulo, chave, temporada, numero, resto)
    return None


def rotulo(ep: Episodio) -> str:
    texto = f"Episódio {ep.numero}"
    return f"{texto} · {ep.resto}" if ep.resto and not ep.resto.isdigit() else texto


# ======================================================================== álbuns

FILTRO_VIDEO = ("m.tipo = 'video' AND m.live_de IS NULL AND m.na_lixeira_em IS NULL AND m.trancada = 0 "
                "AND EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id AND a.status = 'ok' "
                "AND a.backup_id IS NULL)")


def encontrar_series(con: sqlite3.Connection) -> dict[str, dict]:
    """{chave_da_serie: {nome, episodios: [(midia_id, posicao, rotulo)]}} só com 2+ episódios diferentes."""
    linhas = con.execute(
        f"""SELECT m.id, m.nome_original,
                   (SELECT a.caminho_relativo FROM arquivos a WHERE a.midia_id = m.id AND a.status = 'ok'
                    AND a.backup_id IS NULL ORDER BY a.id LIMIT 1) AS caminho
            FROM midias m WHERE {FILTRO_VIDEO}"""
    ).fetchall()
    grupos: dict[tuple[str, int | None], list] = {}
    for r in linhas:
        caminho = r["caminho"] or ""
        partes = caminho.split("/")
        nome = r["nome_original"] or partes[-1]
        pasta = partes[-2] if len(partes) > 1 else ""
        ep = analisar_nome(nome, pasta)
        if ep:
            grupos.setdefault((ep.chave, ep.temporada), []).append((r["id"], ep, partes[:-1]))

    temporadas_por_chave: dict[str, set] = {}
    for (chave, temporada), itens in grupos.items():
        if len({ep.numero for _, ep, _ in itens}) >= 2:
            temporadas_por_chave.setdefault(chave, set()).add(temporada)

    series: dict[str, dict] = {}
    nomes_usados: dict[str, int] = {}
    for (chave, temporada), itens in grupos.items():
        if len({ep.numero for _, ep, _ in itens}) < 2:
            continue
        nome = _nome_do_album(itens)
        if temporada is not None and (len(temporadas_por_chave[chave]) > 1 or temporada > 1):
            nome += f" — Temporada {temporada}"
        identificador = chave + (f"#t{temporada}" if temporada is not None else "")
        itens.sort(key=lambda x: (x[1].numero, x[1].resto, x[0]))
        sufixo = nome[len(_nome_do_album(itens)):]
        series[identificador] = {
            "nome": nome, "chave": chave, "titulo": _bonito(itens[0][1].titulo) + sufixo,
            "episodios": [(mid, ep.numero + i * 1e-6, rotulo(ep)) for i, (mid, ep, _) in enumerate(itens)],
        }
        nomes_usados[nome] = nomes_usados.get(nome, 0) + 1
    # Duas séries diferentes que ficariam com o mesmo nome (mesma pasta): usa o título de cada uma.
    for s in series.values():
        if nomes_usados[s["nome"]] > 1:
            s["nome"] = s["titulo"]
    return series


def _nome_do_album(itens) -> str:
    """O nome da pasta, se a pasta é da série ("Black Lagoon"); senão, o título lido no nome do arquivo."""
    titulo = max((ep.titulo for _, ep, _ in itens), key=lambda t: sum(1 for _, e, _ in itens if e.titulo == t))
    chave = itens[0][1].chave
    pastas = {tuple(p) for _, _, p in itens}
    if len(pastas) == 1:
        partes = list(next(iter(pastas)))
        for pasta in reversed(partes):
            if _PASTA_TEMPORADA.match(pasta.strip()):
                continue
            n = normalizar(_limpar(pasta))
            if n and (chave == n or chave.startswith(n + " ") or n.startswith(chave)):
                return _bonito(re.sub(r"\s+\d{1,2}$", "", _limpar(pasta)) or _limpar(pasta))
            break
    return _bonito(titulo)


def _bonito(nome: str) -> str:
    """"Kuroshitsuji_ Kishuku" -> "Kuroshitsuji: Kishuku" (o Windows não deixa ":" em nome de arquivo)."""
    return re.sub(r"\s*_\s+", ": ", nome).strip()


def atualizar_albuns(con: sqlite3.Connection) -> dict:
    """Cria/atualiza os álbuns automáticos das séries. Não mexe em álbuns feitos por você,
    não renomeia um álbum que você renomeou e não recria um que você apagou."""
    series = encontrar_series(con)
    criados = atualizados = 0
    existentes = {r["serie"]: r for r in con.execute("SELECT id, serie, oculto FROM albuns WHERE serie IS NOT NULL")}
    con.execute("BEGIN IMMEDIATE")
    try:
        for ident, s in series.items():
            album = existentes.get(ident)
            nova = album is None
            if album is None:
                album_id = con.execute("INSERT INTO albuns (nome, serie) VALUES (?, ?)", (s["nome"][:200], ident)).lastrowid
                criados += 1
            elif album["oculto"]:
                continue
            else:
                album_id = album["id"]
            novos = {mid: (pos, rot) for mid, pos, rot in s["episodios"]}
            atuais = {r["midia_id"]: (r["posicao"], r["rotulo"]) for r in con.execute(
                "SELECT midia_id, posicao, rotulo FROM album_midias WHERE album_id = ?", (album_id,))}
            if atuais == novos:
                continue
            for mid in set(atuais) - set(novos):
                con.execute("DELETE FROM album_midias WHERE album_id = ? AND midia_id = ?", (album_id, mid))
            for mid, (pos, rot) in novos.items():
                con.execute(
                    """INSERT INTO album_midias (album_id, midia_id, posicao, rotulo) VALUES (?, ?, ?, ?)
                       ON CONFLICT (album_id, midia_id) DO UPDATE SET posicao = excluded.posicao,
                       rotulo = excluded.rotulo""", (album_id, mid, pos, rot))
            con.execute("UPDATE albuns SET atualizado_em = datetime('now', 'localtime') WHERE id = ?", (album_id,))
            atualizados += 0 if nova else 1
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    if criados or atualizados:
        log.info("Séries de vídeos: %d álbum(ns) novo(s), %d atualizado(s)", criados, atualizados)
    return {"series": len(series), "criados": criados, "atualizados": atualizados}
