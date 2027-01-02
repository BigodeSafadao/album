"""v0.12.0 — A IA olha cada foto também por partes.

O modelo da busca reduz a foto inteira para 224 px: uma chave em cima da mesa vira um borrão. Aqui cada foto é olhada
mais 5 vezes, em pedaços de 60% (os 4 cantos e o meio), pela prévia de 1920 px. Cada pedaço vira um vetor, e a foto
passa a valer pela parte que mais combina com a busca ou com o item.

Medido com 1.000 fotos públicas rotuladas (Pascal VOC) e o mesmo modelo: acerto da busca 0,757 -> 0,807; só objetos
pequenos 0,337 -> 0,407. Nos itens o ganho é menor (0,747 -> 0,762; pequenos 0,428 -> 0,453).
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import numpy as np

from galeria import ia

log = logging.getLogger(__name__)

TAMANHO = 0.6
PARTES = 5
LOTE = 16
RENOVAR = 500              # a memória se renova a cada tantas fotos novas (e não a cada foto, durante a leitura)
MINIMO = 200               # com menos fotos que isso não dá para comparar as notas das partes com as da foto inteira


def recortes(imagem) -> list:
    w, h = imagem.size
    a, b = max(1, int(w * TAMANHO)), max(1, int(h * TAMANHO))
    cantos = [(0, 0), (w - a, 0), (0, h - b), (w - a, h - b), ((w - a) // 2, (h - b) // 2)]
    return [imagem.crop((x, y, x + a, y + b)) for x, y in cantos]


def compactar(vetores: np.ndarray) -> bytes:
    """Cada vetor em 1 byte por número (o maior vira 127). O tamanho volta a 1 na hora de usar."""
    v = np.asarray(vetores, dtype=np.float32)
    v = v / np.maximum(np.abs(v).max(axis=1, keepdims=True), 1e-9)
    return np.round(v * 127).astype(np.int8).tobytes()


_FALTA = """FROM midias m LEFT JOIN ia_partes p ON p.midia_id = m.id AND p.modelo = ?
            WHERE m.miniatura_status = 'ok' AND m.na_lixeira_em IS NULL AND m.tipo <> 'video'"""


def pendentes(con, limite: int = LOTE) -> list:
    return con.execute(f"SELECT m.id, m.hash {_FALTA} AND p.midia_id IS NULL ORDER BY m.data_local DESC, m.id DESC LIMIT ?",
                       (ia.CLIP["nome"], limite)).fetchall()


def contar(con) -> dict:
    r = con.execute(f"SELECT COUNT(*), COUNT(p.midia_id), COUNT(p.erro) {_FALTA}", (ia.CLIP["nome"],)).fetchone()
    return {"total": r[0], "feitas": r[1], "erros": r[2]}


def ler_partes(con, config: dict, pasta_miniaturas: Path, progresso=None, parar=None) -> dict:
    from galeria.rostos import imagem_da_midia
    resumo = {"feitas": 0, "erros": 0}
    if not pendentes(con, 1):
        return resumo
    visual = ia.Visual(ia.pasta_do_modelo(config), usar_placa=config.get("ia_placa", True) is not False)
    log.info("IA: olhando as fotos por partes (%s).", ia.nome_provedor(visual.sessao))
    c = contar(con)
    if progresso is not None:
        progresso.fase, progresso.feitos, progresso.total = "detalhes", c["feitas"], c["total"]
    while lote := pendentes(con):
        linhas = []
        for r in lote:
            ia.dar_passagem(parar)
            if parar is not None and parar.is_set():
                break
            try:
                img = imagem_da_midia(pasta_miniaturas, r["hash"]).convert("RGB")
                linhas.append((r["id"], ia.CLIP["nome"], compactar(np.stack([visual.vetor(p) for p in recortes(img)])), None))
                resumo["feitas"] += 1
            except Exception as erro:  # noqa: BLE001 (prévia sumiu, imagem estragada...)
                linhas.append((r["id"], ia.CLIP["nome"], None, str(erro)[:300]))
                resumo["erros"] += 1
        if linhas:
            con.execute("BEGIN IMMEDIATE")
            con.executemany("""INSERT INTO ia_partes (midia_id, modelo, vetores, erro) VALUES (?, ?, ?, ?)
                               ON CONFLICT (midia_id) DO UPDATE SET modelo = excluded.modelo, vetores = excluded.vetores,
                                   erro = excluded.erro, feito_em = datetime('now', 'localtime')""", linhas)
            con.execute("COMMIT")
        if progresso is not None:
            progresso.feitos += len(linhas)
            progresso.atual = f"{progresso.feitos} de {progresso.total}"
        if parar is not None and parar.is_set():
            from galeria.varredura import Interrompido
            raise Interrompido()
    return resumo


# ============================================================================ usar as partes

class Partes:
    """As partes na memória (50 mil fotos ≈ 190 MB, 1 byte por número)."""

    def __init__(self):
        self.trava = threading.Lock()
        self.assinatura = None
        self.ids = np.zeros(0, dtype=np.int64)
        self.matriz = np.zeros((0, PARTES, 1), dtype=np.int8)

    def assinar(self, con) -> tuple:
        try:
            feitas, falta = con.execute(f"SELECT COUNT(p.vetores), COUNT(*) - COUNT(p.midia_id) {_FALTA}", (ia.CLIP["nome"],)).fetchone()
            fora = con.execute("SELECT COUNT(*) FROM ia_partes").fetchone()[0]
        except Exception:  # noqa: BLE001 (banco antigo)
            return (0, 0)
        return (feitas // RENOVAR if falta else feitas, 0 if falta else fora)

    def carregar(self, con) -> tuple:
        from galeria.banco import lembrar
        a = lembrar(con, "partes", lambda: self.assinar(con))
        with self.trava:
            if a != self.assinatura:
                linhas = con.execute("SELECT midia_id, vetores FROM ia_partes WHERE modelo = ? AND vetores IS NOT NULL",
                                     (ia.CLIP["nome"],)).fetchall()
                self.ids = np.array([r[0] for r in linhas], dtype=np.int64)
                self.matriz = (np.frombuffer(b"".join(r[1] for r in linhas), dtype=np.int8).reshape(len(linhas), PARTES, -1)
                               if linhas else np.zeros((0, PARTES, 1), dtype=np.int8))
                self.assinatura = a
            return self.ids, self.matriz


PARTES_NA_MEMORIA = Partes()


def melhor_parte(matriz: np.ndarray, alvos: np.ndarray, media: np.ndarray | None = None) -> np.ndarray:
    """-> (fotos x alvos): a semelhança da parte que mais combina com cada alvo."""
    saida = np.empty((len(matriz), len(alvos)), dtype=np.float32)
    for ini in range(0, len(matriz), 2048):
        v = matriz[ini:ini + 2048].astype(np.float32)
        v /= np.maximum(np.linalg.norm(v, axis=2, keepdims=True), 1e-6)
        if media is not None:
            v -= media
            v /= np.maximum(np.linalg.norm(v, axis=2, keepdims=True), 1e-6)
        saida[ini:ini + 2048] = (v @ alvos.T).max(axis=1)
    return saida


def posicoes(ids: np.ndarray, ids_partes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Onde está, em ids, cada foto que tem partes -> (linhas em ids, linhas nas partes)."""
    _, em_ids, nas_partes = np.intersect1d(ids, ids_partes, return_indices=True)
    return em_ids, nas_partes


def na_mesma_regua(partes: np.ndarray, inteira: np.ndarray) -> np.ndarray:
    """A melhor de 5 partes tem sempre nota maior que a foto inteira: põe as duas com a mesma média e desvio."""
    return (partes - partes.mean()) / max(float(partes.std()), 1e-6) * float(inteira.std()) + float(inteira.mean())


def notas_da_busca(con, ids: np.ndarray, notas: np.ndarray, vetor: np.ndarray) -> np.ndarray:
    """As notas da busca contando também a melhor parte de cada foto (a que for maior)."""
    ids_p, matriz = PARTES_NA_MEMORIA.carregar(con)
    if len(ids_p) < MINIMO or matriz.shape[2] != vetor.shape[-1]:
        return notas
    a, b = posicoes(ids, ids_p)
    if len(a) < MINIMO:
        return notas
    p = melhor_parte(matriz, vetor.reshape(1, -1).astype(np.float32))[:, 0]
    saida = notas.copy()
    saida[a] = np.maximum(notas[a], na_mesma_regua(p[b], notas[a]))
    return saida


def somar_reforco(ids: np.ndarray, notas: np.ndarray, ids2: np.ndarray, notas2: np.ndarray) -> np.ndarray:
    """Média das notas dos dois modelos, na régua do primeiro (o corte da busca foi calibrado nela)."""
    a, b = posicoes(ids, ids2)
    if len(a) < MINIMO:
        return notas
    saida = notas.copy()
    saida[a] = (notas[a] + na_mesma_regua(notas2[b], notas[a])) / 2
    return saida


# ============================================================================ quem olhar primeiro

def prever(con, rotulos: dict[int, bool], candidatos: list[int]) -> dict[int, float] | None:
    """Aprende com o que já foi lido ("esta tinha texto", "esta tinha rosto") e dá uma nota às que faltam, pelo vetor
    da foto. None se ainda há poucos exemplos de um dos lados."""
    sim = sum(rotulos.values())
    if min(sim, len(rotulos) - sim) < 40:
        return None
    ids, matriz = ia.INDICE.carregar(con)
    onde = {int(m): i for i, m in enumerate(ids)}
    treino = [(onde[m], s) for m, s in rotulos.items() if m in onde][-6000:]
    if len(treino) < 100:
        return None
    x = matriz[[i for i, _ in treino]]
    y = np.array([s for _, s in treino], dtype=np.float32)
    media = x.mean(axis=0)
    x = x - media
    w = np.linalg.solve(x.T @ x + 3.0 * np.eye(x.shape[1], dtype=np.float32), x.T @ (y - y.mean()))
    com = [m for m in candidatos if m in onde]
    notas = (matriz[[onde[m] for m in com]] - media) @ w + y.mean() if com else []
    return {m: float(n) for m, n in zip(com, notas)}
