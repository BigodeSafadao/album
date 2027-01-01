"""v0.18.0 — Separar as fotos íntimas, para elas não aparecerem de surpresa.

Usa o que a IA já leu de cada foto (o vetor): compara com frases do tipo "pessoa nua" e com frases do dia a dia, e dá uma nota de 0
a 1. Tudo no PC; nenhuma imagem é aberta aqui. Na dúvida, a foto fica FORA do Início, das histórias e de Descobrir, mas continua
normal em Fotos. Três regras de cuidado:
- o que a IA ainda não leu conta como "fora";
- vídeo conta como "fora", porque a IA só vê um quadro dele (até você dizer que não é);
- se quase tudo numa pasta é íntimo, o resto da pasta também fica fora.
As suas respostas ("é íntima" / "não é") valem mais que a nota e ensinam as parecidas.
"""

from __future__ import annotations

import logging
import os
import threading

import numpy as np

from galeria import ia

log = logging.getLogger(__name__)

# Foto que não se parece com frase nenhuma dá ~0,33 (15 frases em 45); por isso a régua começa bem acima disso.
CORTE = 0.65                   # daqui para cima a IA desconfia e pede para você conferir
CUIDADO = 0.50                 # daqui até o corte: não vale perguntar, mas também não aparece sozinha
CERTEZA = 0.80                 # só as quase certas contam para a pasta inteira
PASTA_MINIMO, PASTA_PARTE = 5, 0.4
ESCALA = 100.0                 # do SigLIP: diferença pequena de semelhança já é muita diferença de sentido
PESO_RESPOSTAS, PARECIDA = 14.0, 0.35

INTIMAS = [
    "a photo of a nude woman", "a photo of a naked man", "a nude selfie in front of a mirror", "a woman showing her bare breasts",
    "a close-up photo of genitals", "a naked couple in bed", "a couple having sex", "a pornographic photo", "an explicit adult photo",
    "a woman posing sensually in lingerie", "a naked person by the pool", "an explicit hentai drawing", "an explicit adult manga page",
    "an anime drawing of a nude adult woman", "an adult website with porn videos",
]
COMUNS = [
    "a photo of a person wearing clothes", "a selfie of a person", "a family photo", "a group of friends", "a person in a swimsuit at the beach",
    "a shirtless man at the gym", "a couple hugging", "a child playing", "a baby", "a photo of food", "a landscape", "a photo of a pet",
    "a car or a motorcycle", "a document with text", "a screenshot of a phone app", "a screenshot of a video game", "a meme with text",
    "an anime character wearing clothes", "a manga page with characters talking", "a comic book page", "a drawing or illustration",
    "a photo of an object", "a building or a street", "a person playing an instrument", "a party or a wedding", "a tattoo on an arm",
    "hands or feet", "a statue", "a dark blurry photo", "a room or furniture",
]
_trava = threading.Lock()


def ligada(config: dict) -> bool:
    return config.get("privacidade", True) is not False


def situacao(con, config: dict) -> str:
    """desligada | sem_ia | preparando | pronta"""
    if not ligada(config):
        return "desligada"
    if not config.get("ia_ligada") or not ia.modelo_pronto(config):
        return "sem_ia"
    return "pronta" if con.execute("SELECT 1 FROM privacidade LIMIT 1").fetchone() else "preparando"


def _nota_do_modelo(config: dict, buscador, matriz: np.ndarray) -> np.ndarray:
    textos = np.stack([buscador.vetor_busca(config, f, ["{}"]) for f in INTIMAS + COMUNS]).astype(np.float32)
    z = ESCALA * (matriz @ textos.T)
    z = np.exp(z - z.max(axis=1, keepdims=True))
    return z[:, :len(INTIMAS)].sum(axis=1) / z.sum(axis=1)


def com_respostas(nota: np.ndarray, matriz: np.ndarray, sim: np.ndarray, nao: np.ndarray) -> np.ndarray:
    """Parecida com o que você disse que é: sobe. Parecida com o que disse que não é: desce."""
    if not len(sim) and not len(nao):
        return nota
    x = matriz - matriz.mean(axis=0, keepdims=True) if len(matriz) >= 20 else matriz
    x = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-6)

    def perto(quem):
        if not len(quem):
            return np.zeros(len(x), dtype=np.float32)
        s = x @ x[quem[-3000:]].T
        k = min(3, s.shape[1])
        return np.clip(np.partition(s, -k, axis=1)[:, -k:].mean(axis=1) - PARECIDA, 0, None)
    p = np.clip(nota, 1e-4, 1 - 1e-4)
    return 1 / (1 + np.exp(-(np.log(p / (1 - p)) + PESO_RESPOSTAS * (perto(sim) - perto(nao)))))


def decidir(ids, nota, resposta: dict[int, int], pasta: dict[int, str], videos: set[int]) -> list[tuple]:
    """[(id, nota, fora, motivo)]"""
    por_pasta: dict[str, list[int]] = {}
    forte = {int(i) for i, n in zip(ids, nota) if resposta.get(int(i), 1 if n >= CERTEZA else 0)}
    for i in ids:
        if int(i) in pasta:
            por_pasta.setdefault(pasta[int(i)], []).append(int(i))
    suspeitas = {p for p, l in por_pasta.items() if len(l) >= PASTA_MINIMO and sum(i in forte for i in l) >= PASTA_PARTE * len(l)}
    saida = []
    for i, n in zip(ids, nota):
        i, n = int(i), round(float(n), 4)
        if i in resposta:
            saida.append((i, n, resposta[i], "voce"))
        elif n >= CORTE:
            saida.append((i, n, 1, "ia"))
        elif n >= CUIDADO:
            saida.append((i, n, 1, "cuidado"))
        elif i in videos:
            saida.append((i, n, 1, "video"))
        elif pasta.get(i) in suspeitas:
            saida.append((i, n, 1, "pasta"))
        else:
            saida.append((i, n, 0, None))
    return saida


def atualizar(con, config: dict, trava=None) -> dict:
    """Refaz as notas de tudo que a IA já leu (segundos: não abre foto nenhuma). {lidas, fora, mudou}"""
    trava = trava or threading.RLock()
    with _trava:
        if not ligada(config):
            with trava:
                mudou = con.execute("DELETE FROM privacidade").rowcount > 0
            return {"lidas": 0, "fora": 0, "mudou": mudou}
        with trava:
            ids, matriz = ia.INDICE.carregar(con)
            ids2, matriz2 = ia.INDICE2.carregar(con)
        if not len(ids):
            return {"lidas": 0, "fora": 0, "mudou": False}
        nota = _nota_do_modelo(config, ia.BUSCADOR, matriz)
        if len(ids2) and ia.reforco_pronto(config):              # os dois modelos opinam; vale a média
            onde = {int(m): k for k, m in enumerate(ids2)}
            par = np.array([onde.get(int(i), -1) for i in ids])
            tem = par >= 0
            if tem.any():
                nota[tem] = (nota[tem] + _nota_do_modelo(config, ia.BUSCADOR2, matriz2)[par[tem]]) / 2
        with trava:
            resposta = {r[0]: r[1] for r in con.execute("SELECT midia_id, sim FROM privacidade_respostas ORDER BY feito_em")}
            videos = {r[0] for r in con.execute("SELECT id FROM midias WHERE tipo = 'video'")}
            pasta = {r[0]: f"{r[1]}:{os.path.dirname(r[2])}" for r in con.execute(
                "SELECT midia_id, unidade_id, caminho_relativo FROM arquivos WHERE backup_id IS NULL AND midia_id IS NOT NULL ORDER BY id DESC")}
            existem = {r[0] for r in con.execute("SELECT id FROM midias")}
        onde = {int(m): k for k, m in enumerate(ids)}
        de = lambda s: np.array([onde[m] for m, v in resposta.items() if v == s and m in onde], dtype=np.int64)  # noqa: E731
        linhas = [x for x in decidir(ids, com_respostas(nota, matriz, de(1), de(0)), resposta, pasta, videos) if x[0] in existem]
        vistos = {x[0] for x in linhas}
        linhas += [(m, 1.0 if s else 0.0, s, "voce") for m, s in resposta.items() if m in existem and m not in vistos]
        with trava:
            antes = {r[0]: r[1] for r in con.execute("SELECT midia_id, fora FROM privacidade")}
            agora = {x[0]: x[2] for x in linhas}
            con.execute("BEGIN IMMEDIATE")
            try:
                con.execute("DELETE FROM privacidade")
                con.executemany("INSERT INTO privacidade (midia_id, nota, fora, motivo) VALUES (?, ?, ?, ?)", linhas)
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise
    return {"lidas": len(linhas), "fora": sum(agora.values()), "mudou": antes != agora}


def responder(con, midias: list[int], sim: bool | None) -> int:
    """Guarda a sua resposta e já muda a situação da foto (as parecidas mudam na próxima conta). None desfaz."""
    n = 0
    for m in dict.fromkeys(midias):
        if sim is None:
            n += con.execute("DELETE FROM privacidade_respostas WHERE midia_id = ?", (m,)).rowcount
            con.execute("UPDATE privacidade SET fora = 1, motivo = 'ia' WHERE midia_id = ?", (m,))
            continue
        n += con.execute("""INSERT INTO privacidade_respostas (midia_id, sim) SELECT id, ? FROM midias WHERE id = ?
                            ON CONFLICT (midia_id) DO UPDATE SET sim = excluded.sim, feito_em = strftime('%Y-%m-%d %H:%M:%f', 'now', 'localtime')""",
                         (int(sim), m)).rowcount
        con.execute("""INSERT INTO privacidade (midia_id, nota, fora, motivo) SELECT id, ?, ?, 'voce' FROM midias WHERE id = ?
                       ON CONFLICT (midia_id) DO UPDATE SET fora = excluded.fora, motivo = 'voce'""", (float(sim), int(sim), m))
    return n
