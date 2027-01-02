"""v0.18.0 — Separar as fotos íntimas, para elas não aparecerem de surpresa. v0.20.0 — e guardar sozinha na Pasta trancada.

Usa o que a IA já leu de cada foto (o vetor): compara com frases do tipo "pessoa nua" e com frases do dia a dia, e dá uma nota de 0
a 1. Tudo no PC; nenhuma imagem é aberta aqui. Na dúvida, a foto fica FORA do Início, das histórias e de Descobrir, mas continua
normal em Fotos. Três regras de cuidado:
- o que a IA ainda não leu conta como "fora";
- vídeo conta como "fora" até a IA olhar os quadros dele (quadros.py);
- se quase tudo numa pasta é íntimo, o resto da pasta também fica fora.
As suas respostas ("é íntima" / "não é") valem mais que a nota e ensinam as parecidas.
Com a senha da Pasta trancada criada, a IA guarda lá sozinha o que passar do corte. Se errar, erra escondendo: você diz "não é" e volta.
Nada muda no HD.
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
# Estilos, para você achar e responder por grupos.
ESTILOS = {
    "manga": ["a black and white manga page", "a comic book page with speech bubbles"],
    "desenho": ["a colored anime drawing", "a hentai illustration in color", "a cartoon or 3d rendered character"],
    "print": ["a screenshot of a website", "a screenshot of a chat or phone app", "a text document"],
    "foto": ["a real photo of a person", "a selfie taken with a phone", "a real photo of a couple", "a close-up photo of skin",
             "a real photo of a place or an object", "a frame of a real video"],
}
SOLTA = 0.35                   # o que a IA guardou só volta sozinho se, com as suas respostas, a nota cair bem abaixo do corte
_trava = threading.Lock()


def ligada(config: dict) -> bool:
    return config.get("privacidade", True) is not False


def sozinha(config: dict) -> bool:
    return ligada(config) and config.get("privacidade_sozinha", True) is not False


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


def _estilos(config: dict, matriz: np.ndarray) -> list[str]:
    nomes = [n for n, l in ESTILOS.items() for _ in l]
    textos = np.stack([ia.BUSCADOR.vetor_busca(config, f, ["{}"]) for l in ESTILOS.values() for f in l]).astype(np.float32)
    z = ESCALA * (matriz @ textos.T)
    z = np.exp(z - z.max(axis=1, keepdims=True))
    soma = np.stack([z[:, [i for i, x in enumerate(nomes) if x == n]].sum(axis=1) for n in ESTILOS], axis=1)
    return [list(ESTILOS)[k] for k in soma.argmax(axis=1)]


def _guardar_sozinha(con, config: dict) -> dict:
    """Põe na Pasta trancada o que a IA acha íntimo e o que você confirmou. Só com a senha criada: sem ela, você não teria como abrir."""
    from galeria import trancada
    if not sozinha(config) or not trancada.tem_senha(con):
        return {"guardou": 0, "devolveu": 0}
    novas = [r[0] for r in con.execute("""SELECT p.midia_id FROM privacidade p JOIN midias m ON m.id = p.midia_id
                WHERE p.fora = 1 AND p.motivo IN ('ia', 'voce') AND m.trancada = 0 AND m.na_lixeira_em IS NULL
                  AND NOT EXISTS (SELECT 1 FROM privacidade_guardadas g WHERE g.midia_id = p.midia_id AND g.liberada = 1)""")]
    volta = [r[0] for r in con.execute("""SELECT g.midia_id FROM privacidade_guardadas g JOIN privacidade p ON p.midia_id = g.midia_id
                JOIN midias m ON m.id = g.midia_id WHERE g.liberada = 0 AND m.trancada = 1 AND COALESCE(p.motivo, '') <> 'voce' AND p.nota < ?""",
                                       (SOLTA,))]
    if novas:
        trancada.trancar(con, novas)
        con.executemany("INSERT OR IGNORE INTO privacidade_guardadas (midia_id) VALUES (?)", [(i,) for i in novas])
    _devolver(con, volta)
    return {"guardou": len(novas), "devolveu": len(volta)}


def _devolver(con, ids: list[int]) -> None:
    from galeria import trancada
    if ids:
        trancada.destrancar(con, ids)
        con.executemany("DELETE FROM privacidade_guardadas WHERE midia_id = ? AND liberada = 0", [(i,) for i in ids])


def devolver_tudo(con) -> int:
    """Desfaz o que a IA guardou sozinha (o que você trancou com a mão fica)."""
    ids = [r[0] for r in con.execute("""SELECT g.midia_id FROM privacidade_guardadas g JOIN midias m ON m.id = g.midia_id
                                        WHERE g.liberada = 0 AND m.trancada = 1""")]
    _devolver(con, ids)
    return len(ids)


def liberar(con, ids: list[int]) -> None:
    """Você tirou da Pasta trancada com a mão: a IA não guarda de novo."""
    con.executemany("""INSERT INTO privacidade_guardadas (midia_id, liberada) SELECT id, 1 FROM midias WHERE id = ?
                       ON CONFLICT (midia_id) DO UPDATE SET liberada = 1""", [(i,) for i in ids])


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
        from galeria import quadros
        with trava:
            dos_videos = quadros.notas_dos_videos(con, lambda v: _nota_do_modelo(config, ia.BUSCADOR, v),
                                                  (lambda v: _nota_do_modelo(config, ia.BUSCADOR2, v)) if ia.reforco_pronto(config) else None)
        for k, i in enumerate(ids):
            if int(i) in dos_videos:
                nota[k] = dos_videos[int(i)]
        estilo = dict(zip((int(i) for i in ids), _estilos(config, matriz)))
        with trava:
            resposta = {r[0]: r[1] for r in con.execute("SELECT midia_id, sim FROM privacidade_respostas ORDER BY feito_em")}
            videos = {r[0] for r in con.execute("SELECT id FROM midias WHERE tipo = 'video'")} - set(dos_videos)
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
                con.executemany("INSERT INTO privacidade (midia_id, nota, fora, motivo, estilo) VALUES (?, ?, ?, ?, ?)",
                                [(*x, estilo.get(x[0])) for x in linhas])
                guardadas = _guardar_sozinha(con, config)
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise
    return {"lidas": len(linhas), "fora": sum(agora.values()), "mudou": antes != agora or any(guardadas.values()), **guardadas}


def responder(con, midias: list[int], sim: bool | None) -> int:
    """Guarda a sua resposta e já muda a situação da foto (as parecidas mudam na próxima conta). None desfaz."""
    n, volta = 0, []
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
        if sim:
            con.execute("DELETE FROM privacidade_guardadas WHERE midia_id = ? AND liberada = 1", (m,))
        else:
            volta.append(m)
    if volta:                                       # "não é": sai da Pasta trancada, se foi a IA que pôs
        marcadas = {r[0] for r in con.execute("SELECT midia_id FROM privacidade_guardadas WHERE liberada = 0")}
        _devolver(con, [m for m in volta if m in marcadas])
    return n
