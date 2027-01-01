"""v0.14.0 (Etapa 6) — Mapa e lugares: onde cada foto foi tirada.

Três fontes, da mais certa para a menos:
- **foto**: o GPS gravado dentro do arquivo;
- **voce**: você marcou no mapa ou escolheu a cidade;
- **perto**: a foto não tem GPS, mas outra com lugar conhecido foi tirada até 3 horas antes ou depois.

O nome do lugar funciona nos dois casos:
- **sem internet**: a cidade mais próxima, pela lista que vem com o app (dados/cidades.tsv.gz);
- **com internet**: o bairro, a rua ou o nome do lugar, pelo OpenStreetMap (Nominatim). Uma consulta por quadradinho de
  ~110 m, no máximo uma por segundo, e fica guardada: depois vale também sem internet.
Os quadros do mapa vistos com internet também ficam guardados, e aparecem quando ela cai. Nada é gravado nas fotos.
"""

from __future__ import annotations

import gzip
import json
import logging
import os
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from bisect import bisect_left
from datetime import datetime
from pathlib import Path

import numpy as np

from galeria import __version__

log = logging.getLogger(__name__)

CIDADES = Path(__file__).parent / "dados" / "cidades.tsv.gz"
HORAS_PERTO = 3.0
URL_NOMINATIM = "https://nominatim.openstreetmap.org"
URL_MAPA = "https://tile.openstreetmap.org"
AGENTE = f"Album/{__version__} (+https://github.com/BigodeSafadao/album)"
ESPERA_ENTRE = 1.3                 # segundos entre consultas (a regra do serviço é no máximo 1 por segundo)
TENTAR_DE_NOVO_H = 24


class SemInternet(Exception):
    pass


# ============================================================================ cidades, sem internet

_trava = threading.Lock()
_cidades: tuple | None = None


def _vetor(lat, lon) -> np.ndarray:
    la, lo = np.radians(np.asarray(lat, dtype=np.float64)), np.radians(np.asarray(lon, dtype=np.float64))
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)


def _carregar() -> tuple:
    global _cidades
    with _trava:
        if _cidades is None:
            linhas = [x.split("\t") for x in gzip.decompress(CIDADES.read_bytes()).decode("utf-8").split("\n") if x]
            _cidades = (linhas, _vetor([float(x[3]) for x in linhas], [float(x[4]) for x in linhas]),
                        [sem_acento(x[0]) for x in linhas])
        return _cidades


def sem_acento(t: str | None) -> str:
    return " ".join("".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if not unicodedata.combining(c)).split())


def cidade_mais_perto(lat: float, lon: float) -> dict:
    linhas, v, _ = _carregar()
    c = v @ _vetor(lat, lon)
    i = int(c.argmax())
    km = float(np.arccos(min(1.0, float(c[i]))) * 6371)
    nome, estado, pais = linhas[i][:3]
    return {"cidade": nome, "estado": estado or None, "pais": pais, "km": round(km, 1)}


def procurar_cidade(texto: str, n: int = 8) -> list[dict]:
    """Cidades pelo nome, sem internet ("artur nog" -> Artur Nogueira, São Paulo)."""
    alvo = sem_acento(texto.split(",")[0])
    if len(alvo) < 2:
        return []
    linhas, _, nomes = _carregar()
    resto = sem_acento(texto.split(",", 1)[1]) if "," in texto else ""
    achadas = []
    for i, nome in enumerate(nomes):
        if alvo in nome and (not resto or resto in sem_acento(linhas[i][1] + " " + linhas[i][2])):
            achadas.append((nome != alvo, not nome.startswith(alvo), linhas[i][2] != "Brasil", len(nome), i))
    achadas.sort()
    return [{"nome": ", ".join(p for p in linhas[i][:3] if p), "lat": float(linhas[i][3]), "lon": float(linhas[i][4])}
            for *_, i in achadas[:n]]


# ============================================================================ com internet

def _baixar(url: str, espera: float = 12.0) -> tuple[bytes, dict]:
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept-Language": "pt-BR,pt;q=0.9"})
    try:
        with urllib.request.urlopen(pedido, timeout=espera) as r:
            return r.read(), dict(r.headers)
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, TimeoutError, OSError) as erro:
        raise SemInternet(str(erro)) from erro


_trava_nominatim = threading.Lock()
_ultima = 0.0


def _nominatim(caminho: str, **params):
    global _ultima
    with _trava_nominatim:
        falta = ESPERA_ENTRE - (time.time() - _ultima)
        if falta > 0:
            time.sleep(falta)
        try:
            dados, _ = _baixar(f"{URL_NOMINATIM}/{caminho}?{urllib.parse.urlencode({'format': 'jsonv2', **params})}")
        finally:
            _ultima = time.time()
    return json.loads(dados)


def nome_do_endereco(r: dict) -> dict:
    """A resposta do OpenStreetMap -> {cidade, estado, pais, detalhe}."""
    e = r.get("address") or {}
    pega = lambda *ks: next((e[k] for k in ks if e.get(k)), None)  # noqa: E731
    cidade = pega("city", "town", "municipality", "village", "county")
    bairro = pega("suburb", "neighbourhood", "quarter", "city_district", "hamlet", "village")
    ponto = (r.get("name") or "").strip()
    if r.get("category") in ("highway", "boundary", "place"):
        ponto = ""                         # é só o nome da rua ou da cidade
    partes = [ponto or pega("road"), bairro]
    detalhe = ", ".join(dict.fromkeys(p for p in partes if p and p != cidade)) or None
    return {"cidade": cidade, "estado": pega("state", "region"), "pais": pega("country"), "detalhe": detalhe}


def procurar_na_internet(texto: str, n: int = 6) -> list[dict]:
    r = _nominatim("search", q=texto[:150], limit=n)
    return [{"nome": x.get("display_name", ""), "lat": float(x["lat"]), "lon": float(x["lon"])} for x in r]


# ============================================================================ juntar fotos e lugares

def celula(lat: float, lon: float) -> str:
    return f"{lat:.3f},{lon:.3f}"


def valida(lat, lon) -> bool:
    return lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180 and not (abs(lat) < 1e-4 and abs(lon) < 1e-4)


def _criar_celulas(con) -> int:
    """Nome sem internet para cada quadradinho novo."""
    novas = con.execute("""SELECT celula, AVG(lat) AS lat, AVG(lon) AS lon FROM midia_lugar
                           WHERE celula IS NOT NULL AND celula NOT IN (SELECT celula FROM lugares) GROUP BY celula""").fetchall()
    for r in novas:
        c = cidade_mais_perto(r["lat"], r["lon"])
        con.execute("INSERT OR IGNORE INTO lugares (celula, lat, lon, cidade, estado, pais, km) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (r["celula"], r["lat"], r["lon"], c["cidade"], c["estado"], c["pais"], c["km"]))
    return len(novas)


def atualizar(con) -> dict:
    """Põe no mapa as fotos com GPS e refaz as deduzidas. Rápido e sem internet."""
    con.execute("BEGIN IMMEDIATE")
    try:
        novas = 0
        for r in con.execute("""SELECT m.id, m.latitude, m.longitude FROM midias m LEFT JOIN midia_lugar l ON l.midia_id = m.id
                                WHERE m.latitude IS NOT NULL AND m.longitude IS NOT NULL
                                  AND (l.midia_id IS NULL OR l.origem = 'perto'
                                       OR (l.origem = 'foto' AND (l.lat <> m.latitude OR l.lon <> m.longitude)))""").fetchall():
            if valida(r["latitude"], r["longitude"]):
                _gravar(con, r["id"], r["latitude"], r["longitude"], "foto")
                novas += 1
        perto = _deduzir(con)
        celulas = _criar_celulas(con)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return {"novas": novas, "perto": perto, "lugares": celulas}


def _gravar(con, midia_id: int, lat: float | None, lon: float | None, origem: str) -> None:
    con.execute("""INSERT INTO midia_lugar (midia_id, lat, lon, celula, origem) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT (midia_id) DO UPDATE SET lat = excluded.lat, lon = excluded.lon, celula = excluded.celula,
                       origem = excluded.origem""",
                (midia_id, lat, lon, celula(lat, lon) if lat is not None else None, origem))


def _deduzir(con) -> int:
    """Foto sem GPS, com data da câmera, tirada até 3 h de outra com lugar conhecido: fica no mesmo lugar ("perto").
    Se a de antes e a de depois estão a mais de 30 km uma da outra, você estava viajando: não chuta."""
    con.execute("DELETE FROM midia_lugar WHERE origem = 'perto'")
    certas = con.execute("""SELECT m.data_local AS d, l.lat, l.lon FROM midia_lugar l JOIN midias m ON m.id = l.midia_id
                            WHERE l.lat IS NOT NULL AND m.data_local IS NOT NULL AND m.precisao_data = 'segundo'
                              AND m.origem_data IN ('exif', 'manual') ORDER BY m.data_local""").fetchall()
    if not certas:
        return 0
    tempos = []
    validas = []
    for c in certas:
        try:
            tempos.append(datetime.fromisoformat(c["d"]).timestamp())
            validas.append(c)
        except ValueError:
            pass
    limite, n = HORAS_PERTO * 3600, 0
    for r in con.execute("""SELECT m.id, m.data_local AS d FROM midias m LEFT JOIN midia_lugar l ON l.midia_id = m.id
                            WHERE l.midia_id IS NULL AND m.data_local IS NOT NULL AND m.origem_data = 'exif'
                              AND m.precisao_data = 'segundo' AND m.camera_modelo IS NOT NULL""").fetchall():
        try:
            t = datetime.fromisoformat(r["d"]).timestamp()
        except ValueError:
            continue
        i = bisect_left(tempos, t)
        vizinhas = [k for k in (i - 1, i) if 0 <= k < len(tempos) and abs(tempos[k] - t) <= limite]
        if not vizinhas:
            continue
        if len(vizinhas) == 2:
            a, b = (validas[k] for k in vizinhas)
            if float(_vetor(a["lat"], a["lon"]) @ _vetor(b["lat"], b["lon"])) < np.cos(30 / 6371):
                continue
        k = min(vizinhas, key=lambda k: abs(tempos[k] - t))
        _gravar(con, r["id"], validas[k]["lat"], validas[k]["lon"], "perto")
        n += 1
    return n


def marcar(con, ids: list[int], lat: float | None, lon: float | None) -> int:
    """Você disse onde foi. lat None = estas fotos não têm lugar (nem o deduzido)."""
    n = 0
    for i in dict.fromkeys(ids):
        if con.execute("SELECT 1 FROM midias WHERE id = ?", (i,)).fetchone():
            _gravar(con, i, lat, lon, "voce")
            n += 1
    _deduzir(con)
    _criar_celulas(con)
    return n


def desfazer_marca(con, ids: list[int]) -> None:
    """Volta ao que o arquivo diz (ou ao deduzido)."""
    for i in ids:
        con.execute("DELETE FROM midia_lugar WHERE midia_id = ? AND origem = 'voce'", (i,))
        r = con.execute("SELECT latitude, longitude FROM midias WHERE id = ?", (i,)).fetchone()
        if r and valida(r[0], r[1]):
            _gravar(con, i, r[0], r[1], "foto")
    _deduzir(con)
    _criar_celulas(con)


def buscar_detalhes(con, parar=None, maximo: int = 400) -> dict:
    """Com internet: bairro, rua ou nome do lugar de cada quadradinho ainda não conferido. Devolve {feitos, offline}."""
    feitos = 0
    fila = con.execute("""SELECT g.celula, g.lat, g.lon FROM lugares g
                          WHERE g.online = 0 AND EXISTS (SELECT 1 FROM midia_lugar l JOIN midias m ON m.id = l.midia_id
                                                    WHERE l.celula = g.celula AND m.trancada = 0 AND m.na_lixeira_em IS NULL)
                            AND (g.tentado_em IS NULL OR g.tentado_em < datetime('now', 'localtime', ?))
                          ORDER BY (SELECT COUNT(*) FROM midia_lugar l WHERE l.celula = g.celula) DESC LIMIT ?""",
                       (f"-{TENTAR_DE_NOVO_H} hours", maximo)).fetchall()
    for r in fila:
        if parar is not None and parar.is_set():
            break
        try:
            e = nome_do_endereco(_nominatim("reverse", lat=f"{r['lat']:.5f}", lon=f"{r['lon']:.5f}", zoom=18, addressdetails=1))
        except SemInternet:
            return {"feitos": feitos, "offline": True}
        except urllib.error.HTTPError as erro:
            if erro.code in (403, 429):                # o serviço pediu para esperar: tenta outro dia
                log.warning("Lugares: o OpenStreetMap pediu para esperar (%s).", erro.code)
                return {"feitos": feitos, "offline": True, "esperar": True}
            e = {}
        except (ValueError, KeyError):
            e = {}
        if e.get("cidade") or e.get("pais"):
            # Outra grafia da mesma cidade não pode virar duas: no Brasil vale o nome da lista do app.
            perto = cidade_mais_perto(r["lat"], r["lon"])
            if sem_acento(perto["cidade"]) == sem_acento(e.get("cidade")):
                e.update(cidade=perto["cidade"], estado=perto["estado"] or e.get("estado"), pais=perto["pais"])
            con.execute("""UPDATE lugares SET cidade = COALESCE(?, cidade), estado = ?, pais = COALESCE(?, pais), detalhe = ?,
                           km = NULL, online = 1, tentado_em = datetime('now', 'localtime') WHERE celula = ?""",
                        (e.get("cidade"), e.get("estado"), e.get("pais"), e.get("detalhe"), r["celula"]))
            feitos += 1
        else:
            con.execute("UPDATE lugares SET tentado_em = datetime('now', 'localtime') WHERE celula = ?", (r["celula"],))
    return {"feitos": feitos, "offline": False}


def nome_curto(l: dict) -> str:
    """"Bairro, Cidade" ou "perto de Cidade" quando só se sabe a cidade mais próxima."""
    cidade = l["cidade"] or l["pais"] or "Lugar sem nome"
    if l["detalhe"]:
        return f"{l['detalhe']}, {cidade}"
    return f"Perto de {cidade}" if not l["online"] and (l["km"] or 0) > 8 else cidade


# ============================================================================ quadros do mapa

DIAS_QUADRO = 30


def quadro(pasta: Path, z: int, x: int, y: int, online: bool) -> tuple[bytes | None, bool]:
    """Um quadro do mapa: o guardado ou, com internet, o do OpenStreetMap (que fica guardado). -> (png, é novo)"""
    arq = pasta / str(z) / str(x) / f"{y}.png"
    idade = time.time() - arq.stat().st_mtime if arq.exists() else None
    if idade is not None and (idade < DIAS_QUADRO * 86400 or not online):
        return arq.read_bytes(), False
    if online:
        try:
            dados, _ = _baixar(f"{URL_MAPA}/{z}/{x}/{y}.png", 10)
            arq.parent.mkdir(parents=True, exist_ok=True)
            tmp = arq.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
            tmp.write_bytes(dados)
            os.replace(tmp, arq)
            return dados, True
        except (SemInternet, urllib.error.HTTPError, OSError) as erro:
            log.debug("quadro do mapa: %s", erro)
    return (arq.read_bytes(), False) if idade is not None else (None, False)
