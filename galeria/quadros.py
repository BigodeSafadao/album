"""v0.20.0 — Os quadros de um vídeo: 12 espalhados do começo ao fim (24 se passar de 30 minutos).

Servem para duas coisas:
- a prévia ao passar o mouse, que mostra o vídeo inteiro, e não só os primeiros segundos;
- a IA, que antes só via um quadro (muitas vezes a abertura) e agora vê o vídeo todo.

Os quadros ficam numa folha só (webp, no cache). O vetor do vídeo passa a ser a média deles: busca, legendas, itens e privacidade
melhoram sem mudar nada no resto do app. Os 5 quadros mais diferentes entre si também entram como "partes" (detalhes.py): uma cena
que só aparece no meio do vídeo também é achada na busca.
"""

from __future__ import annotations

import io
import logging
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from galeria import detalhes, geracao, ia
from galeria.miniaturas import caminho_quadros
from galeria.videos import VIDEO_REAL, _sem_janela, analisar_video

log = logging.getLogger(__name__)

QUANTOS, QUANTOS_LONGO, LONGO = 12, 24, 30 * 60
COLUNAS, LADO = 4, 384
DO_GRANDE = 4                  # o modelo grande é ~17x mais lento: olha 4 quadros espalhados
LOTE = 8


def momentos(duracao: float) -> list[float]:
    """O meio de cada fatia do vídeo: pula a abertura preta e os créditos."""
    n = QUANTOS_LONGO if duracao > LONGO else QUANTOS
    return [duracao * (k + 0.5) / n for k in range(n)]


def _um(ffmpeg: str, caminho: str, t: float, rapido: bool) -> Image.Image | None:
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", *(["-noaccurate_seek"] if rapido else []), "-ss", f"{t:.2f}", "-i", caminho,
           "-map", VIDEO_REAL, "-frames:v", "1", "-vf", f"scale='min({LADO},iw)':'min({LADO},ih)':force_original_aspect_ratio=decrease",
           "-f", "image2pipe", "-c:v", "png", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=60, creationflags=_sem_janela())
        return Image.open(io.BytesIO(r.stdout)).convert("RGB") if r.returncode == 0 and r.stdout else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def tirar(ffmpeg: str, caminho: str, duracao: float) -> list[Image.Image]:
    """Vídeo comprido: pega o quadro-chave mais próximo (não precisa decodificar nada). Curto: o quadro exato."""
    with ThreadPoolExecutor(3) as fila:
        lista = list(fila.map(lambda t: _um(ffmpeg, caminho, t, duracao > 120), momentos(duracao)))
    return [x for x in lista if x is not None]


def montar_folha(quadros: list[Image.Image]) -> Image.Image:
    w, h = quadros[0].size
    folha = Image.new("RGB", (w * COLUNAS, h * -(-len(quadros) // COLUNAS)))
    for k, q in enumerate(quadros):
        folha.paste(q if q.size == (w, h) else q.resize((w, h)), (k % COLUNAS * w, k // COLUNAS * h))
    return folha


def abrir_folha(arquivo: Path, quantos: int) -> list[Image.Image]:
    with Image.open(arquivo) as f:
        folha = f.convert("RGB")
    w, h = folha.width // COLUNAS, folha.height // -(-quantos // COLUNAS)
    return [folha.crop((k % COLUNAS * w, k // COLUNAS * h, k % COLUNAS * w + w, k // COLUNAS * h + h)) for k in range(quantos)]


def mais_diferentes(vetores: np.ndarray, n: int = detalhes.PARTES) -> list[int]:
    """Começa pelo mais típico e vai pegando sempre o mais diferente dos já escolhidos."""
    escolhidos = [int(np.argmax(vetores @ vetores.mean(axis=0)))]
    while len(escolhidos) < n:
        if len(escolhidos) >= len(vetores):
            escolhidos.append(escolhidos[0])
            continue
        perto = (vetores @ vetores[escolhidos].T).max(axis=1)
        perto[escolhidos] = np.inf
        escolhidos.append(int(np.argmin(perto)))
    return escolhidos


def desempacotar(dados: bytes, quantos: int) -> np.ndarray:
    v = np.frombuffer(dados, dtype=np.int8).reshape(quantos, -1).astype(np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-6)


def _falta(com_ia: bool) -> str:
    return f"""FROM midias m LEFT JOIN video_quadros q ON q.midia_id = m.id
               WHERE m.tipo = 'video' AND m.live_de IS NULL AND m.na_lixeira_em IS NULL
                 AND (q.midia_id IS NULL OR (q.erro IS NULL AND (q.quantos = 0{" OR q.v1 IS NULL" if com_ia else ""})))"""


def _media(vetores: np.ndarray) -> bytes:
    m = vetores.mean(axis=0)
    return (m / max(float(np.linalg.norm(m)), 1e-6)).astype(np.float16).tobytes()


def _gravar_vetor(con, midia_id: int, modelo: dict, vetores: np.ndarray) -> None:
    con.execute(f"""INSERT INTO {ia.tabela_de(modelo)} (midia_id, modelo, vetor, erro) VALUES (?, ?, ?, NULL)
                    ON CONFLICT (midia_id) DO UPDATE SET modelo = excluded.modelo, vetor = excluded.vetor, erro = NULL,
                        feito_em = datetime('now', 'localtime')""", (midia_id, modelo["nome"], _media(vetores)))


def _de_cada_lote(con, sql: str, params: tuple, progresso, fase: str, parar):
    """Anda pelos pendentes, um por um, na ordem, sem repetir o que falhou por falta do HD."""
    from galeria.varredura import Interrompido
    total = con.execute(f"SELECT COUNT(*) {sql}", params).fetchone()[0]
    if progresso is not None and total:
        progresso.fase, progresso.feitos, progresso.total = fase, 0, total
    ultimo = 0
    while lote := con.execute(f"SELECT m.id, m.hash, m.duracao_ms, q.quantos, q.v1 IS NOT NULL AS lido {sql} AND m.id > ? ORDER BY m.id LIMIT ?",
                              (*params, ultimo, LOTE)).fetchall():
        for m in lote:
            ia.dar_passagem(parar)
            if parar is not None and parar.is_set():
                raise Interrompido()
            ultimo = m["id"]
            yield m
            if progresso is not None:
                progresso.feitos += 1
                progresso.atual = f"{progresso.feitos} de {progresso.total}"


def ler(con, config: dict, pasta: Path, raizes: dict[int, str], ffmpeg: str, progresso=None, parar=None) -> dict:
    """Tira os quadros (prévia) e, com a IA ligada, lê todos com o primeiro modelo."""
    com_ia = bool(config.get("ia_ligada")) and ia.modelo_pronto(config)
    resumo = {"feitos": 0, "erros": 0}
    sql = f"{_falta(com_ia)} AND {geracao._ids_com_arquivo_conectado(raizes)}"
    visual = None
    for m in _de_cada_lote(con, sql, (), progresso, "quadros", parar):
        arquivo, quantos, v1, erro = caminho_quadros(pasta, m["hash"]), m["quantos"] or 0, None, None
        try:
            if quantos and arquivo.exists():
                imagens = abrir_folha(arquivo, quantos)
            else:
                caminho = geracao.caminho_disponivel(con, m["id"], raizes)
                if caminho is None:
                    continue
                duracao = (m["duracao_ms"] or 0) / 1000 or analisar_video(ffmpeg, caminho).duracao or 0
                imagens = tirar(ffmpeg, caminho, duracao)
                if not imagens:
                    raise ValueError("Não consegui tirar quadros deste vídeo")
                arquivo.parent.mkdir(parents=True, exist_ok=True)
                tmp = arquivo.with_name(f"{arquivo.name}.{os.getpid()}-{threading.get_ident()}.tmp")
                montar_folha(imagens).save(tmp, format="WEBP", quality=72, method=3)
                os.replace(tmp, arquivo)
            quantos = len(imagens)
            if com_ia and not m["lido"]:
                if visual is None:
                    visual = ia.Visual(ia.pasta_do_modelo(config), usar_placa=config.get("ia_placa", True) is not False)
                    log.info("IA: olhando os quadros dos vídeos (%s).", ia.nome_provedor(visual.sessao))
                v1 = np.stack([visual.vetor(x) for x in imagens])
            resumo["feitos"] += 1
        except Exception as e:  # noqa: BLE001 (vídeo estragado: fica com a leitura de antes)
            erro = str(e)[:300]
            resumo["erros"] += 1
        con.execute("BEGIN IMMEDIATE")
        try:
            con.execute("""INSERT INTO video_quadros (midia_id, quantos, colunas, v1, erro) VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT (midia_id) DO UPDATE SET quantos = excluded.quantos, colunas = excluded.colunas, erro = excluded.erro,
                               v1 = COALESCE(excluded.v1, v1), feito_em = datetime('now', 'localtime')""",
                        (m["id"], 0 if erro else quantos, COLUNAS, None if v1 is None else detalhes.compactar(v1), erro))
            if v1 is not None:
                _gravar_vetor(con, m["id"], ia.CLIP, v1)
                con.execute("""INSERT INTO ia_partes (midia_id, modelo, vetores) VALUES (?, ?, ?) ON CONFLICT (midia_id) DO UPDATE SET
                               modelo = excluded.modelo, vetores = excluded.vetores, erro = NULL""",
                            (m["id"], ia.CLIP["nome"], detalhes.compactar(v1[mais_diferentes(v1)])))
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        ia.INDICE.sujo = True
    return resumo


def ler_grande(con, config: dict, pasta: Path, progresso=None, parar=None) -> dict:
    """O modelo grande olha 4 quadros de cada vídeo."""
    resumo = {"feitos": 0, "erros": 0}
    sql = """FROM midias m JOIN video_quadros q ON q.midia_id = m.id
             WHERE q.quantos > 0 AND q.v1 IS NOT NULL AND q.v2 IS NULL AND m.na_lixeira_em IS NULL"""
    visual = None
    for m in _de_cada_lote(con, sql, (), progresso, "quadros_reforco", parar):
        try:
            imagens = abrir_folha(caminho_quadros(pasta, m["hash"]), m["quantos"])
        except OSError:                              # a folha sumiu do cache: faz de novo
            con.execute("UPDATE video_quadros SET quantos = 0 WHERE midia_id = ?", (m["id"],))
            continue
        if visual is None:
            visual = ia.Visual(ia.pasta_do_modelo(config, ia.CLIP2), usar_placa=config.get("ia_placa", True) is not False)
        quais = [int((k + 0.5) * len(imagens) / DO_GRANDE) for k in range(DO_GRANDE)]
        v2 = np.stack([visual.vetor(imagens[k]) for k in quais])
        con.execute("BEGIN IMMEDIATE")
        try:
            con.execute("UPDATE video_quadros SET v2 = ? WHERE midia_id = ?", (detalhes.compactar(v2), m["id"]))
            _gravar_vetor(con, m["id"], ia.CLIP2, v2)
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        resumo["feitos"] += 1
    return resumo


def contar(con) -> dict:
    r = con.execute("""SELECT COUNT(*), SUM(q.v1 IS NOT NULL), SUM(q.erro IS NOT NULL) FROM midias m LEFT JOIN video_quadros q ON q.midia_id = m.id
                       WHERE m.tipo = 'video' AND m.live_de IS NULL AND m.na_lixeira_em IS NULL""").fetchone()
    return {"total": r[0] or 0, "feitos": r[1] or 0, "erros": r[2] or 0}


def notas_dos_videos(con, funcao1, funcao2=None) -> dict[int, float]:
    """Nota de cada vídeo a partir dos quadros: a média do quarto mais forte deles (uma cena basta, um quadro perdido não)."""
    saida = {}
    linhas = con.execute("SELECT midia_id, quantos, v1, v2 FROM video_quadros WHERE v1 IS NOT NULL AND quantos > 0").fetchall()

    def topo(funcao, blocos):
        notas = funcao(np.concatenate(blocos))
        ini, r = 0, []
        for b in blocos:
            n = np.sort(notas[ini:ini + len(b)])[::-1]
            r.append(float(n[:max(1, round(len(b) / 4))].mean()))
            ini += len(b)
        return r
    for ini in range(0, len(linhas), 400):
        lote = linhas[ini:ini + 400]
        n1 = topo(funcao1, [desempacotar(r["v1"], r["quantos"]) for r in lote])
        for r, n in zip(lote, n1):
            saida[r["midia_id"]] = n
        grandes = [r for r in lote if r["v2"] and funcao2]
        if grandes:
            for r, n in zip(grandes, topo(funcao2, [desempacotar(r["v2"], DO_GRANDE) for r in grandes])):
                saida[r["midia_id"]] = (saida[r["midia_id"]] + n) / 2
    return saida
