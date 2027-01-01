"""Ensinar item (v0.10.0): "minha moto", "meu Gol"... a partir de exemplos e das respostas "é" / "não é".

Não treina modelo nenhum: usa o vetor que a IA já calculou de cada foto, então responde em milissegundos no
processador. Para cada foto:
    nota = semelhança com os seus exemplos  −  semelhança com o que você disse que "não é"
As que passam do limite entram no item sozinhas; as que ficam perto dele vão para a fila de revisão. Cada resposta
muda as notas e o limite. Os palpites da IA NUNCA viram exemplo sozinhos (senão ela aprenderia com os próprios erros).
"""

from __future__ import annotations

import numpy as np

from galeria import ia

MINIMO_EXEMPLOS = 3        # com menos que isso só há fila de revisão; nada entra no item sozinho
PESO_NAO = 0.6
MAXIMO_AUTO = 5000
MAXIMO_DUVIDAS = 200


def respostas(con, item_id: int) -> dict[int, int]:
    return {r[0]: r[1] for r in con.execute(
        "SELECT midia_id, sim FROM item_respostas WHERE item_id = ? ORDER BY feito_em, midia_id", (item_id,))}


def _media_dos_maiores(s: np.ndarray, k: int) -> np.ndarray:
    k = min(k, s.shape[1])
    return np.sort(s, axis=1)[:, -k:].mean(axis=1)


def avaliar(ids: np.ndarray, matriz: np.ndarray, resp: dict[int, int]) -> dict:
    """-> {auto: ids que entram sozinhos (melhor primeiro), duvidas: ids para revisar, lidos: exemplos com vetor}."""
    vazio = {"auto": [], "duvidas": [], "lidos": 0}
    if not len(ids):
        return vazio
    posicao = {int(m): i for i, m in enumerate(ids)}
    sim = np.array([posicao[m] for m, s in resp.items() if s and m in posicao], dtype=np.int64)
    nao = np.array([posicao[m] for m, s in resp.items() if not s and m in posicao], dtype=np.int64)
    if not len(sim):
        return vazio
    # Tira o que todas as fotos têm em comum: sobra o que faz cada uma ser diferente.
    x = matriz - matriz.mean(axis=0, keepdims=True) if len(ids) >= 20 else matriz
    x = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-6)

    s_sim = x @ x[sim].T
    s_nao = x @ x[nao].T if len(nao) else None
    # Um exemplo não pode dar nota a si mesmo (seria sempre 1).
    s_sim[sim, np.arange(len(sim))] = -1.0 if len(sim) > 1 else 0.0
    if s_nao is not None:
        s_nao[nao, np.arange(len(nao))] = 0.0
    nota = _media_dos_maiores(s_sim, 3 if len(sim) > 3 else max(1, len(sim) - 1))
    if s_nao is not None:
        nota = nota - PESO_NAO * np.clip(_media_dos_maiores(s_nao, 2), 0, None)

    livre = np.ones(len(ids), dtype=bool)
    livre[sim] = False
    livre[nao] = False
    candidatas = np.nonzero(livre)[0]
    if not len(candidatas):
        return {**vazio, "lidos": len(sim)}
    centro = float(np.median(nota[candidatas]))
    desvio = max(1.4826 * float(np.median(np.abs(nota[candidatas] - centro))), 0.02)
    ordem = candidatas[np.argsort(-nota[candidatas])]

    if len(sim) < MINIMO_EXEMPLOS:
        return {"auto": [], "lidos": len(sim),
                "duvidas": [int(ids[i]) for i in ordem[:MAXIMO_DUVIDAS] if nota[i] >= centro + 2 * desvio]}
    tipica = float(np.median(nota[sim]))
    # Sem nenhum "não é" ainda, o app não sabe onde termina "minha moto" e começa "qualquer moto": só o quase certo entra.
    limite = max(centro + 4 * desvio, centro + (0.75 if len(nao) else 1.0) * (tipica - centro))
    if len(nao):
        # O "não é" mais parecido empurra o limite para cima (mas nunca além do exemplo típico).
        limite = max(limite, min(tipica, (tipica + float(nota[nao].max())) / 2))
    piso = max(centro + 2 * desvio, centro + 0.4 * (limite - centro))
    auto = [int(ids[i]) for i in ordem[:MAXIMO_AUTO] if nota[i] >= limite]
    perto = [i for i in ordem if nota[i] >= piso and nota[i] < limite + 0.25 * (limite - centro)]
    perto.sort(key=lambda i: abs(float(nota[i]) - limite))      # a mais duvidosa primeiro: é a que mais ensina
    return {"auto": auto, "duvidas": [int(ids[i]) for i in perto[:MAXIMO_DUVIDAS]], "lidos": len(sim)}


_cache: dict[int, tuple] = {}


def resultado(con, item_id: int) -> dict:
    """{confirmadas, auto, duvidas, lidos}. Chamar com a trava do banco. Guardado até mudar uma resposta ou um vetor."""
    ids, matriz = ia.INDICE.carregar(con)
    marca = tuple(con.execute("SELECT COUNT(*), COALESCE(SUM(sim), 0), MAX(feito_em) FROM item_respostas WHERE item_id = ?",
                              (item_id,)).fetchone())
    talvez = [r[0] for r in con.execute("SELECT midia_id FROM item_talvez WHERE item_id = ? ORDER BY rowid", (item_id,))]
    marca = (marca, tuple(talvez))
    assinatura = (ia.INDICE.assinatura, marca)
    if item_id in _cache and _cache[item_id][0] == assinatura:
        return _cache[item_id][1]
    resp = respostas(con, item_id)
    r = avaliar(np.asarray(ids), matriz, resp)
    r["confirmadas"] = [m for m, s in resp.items() if s]
    fora = set(talvez)                         # "?": nem entra sozinha nem volta para a fila rápida
    r["auto"], r["duvidas"] = [i for i in r["auto"] if i not in fora], [i for i in r["duvidas"] if i not in fora]
    r["talvez"] = talvez
    if len(_cache) > 200:
        _cache.clear()
    _cache[item_id] = (assinatura, r)
    return r


def responder(con, item_id: int, midias: list[int], sim: bool | None, talvez: bool = False) -> int:
    """sim=None desfaz a resposta; talvez=True é o "?" (guarda para olhar com calma). Só vale para mídias que existem."""
    n = 0
    for m in dict.fromkeys(midias):
        tirou = con.execute("DELETE FROM item_talvez WHERE item_id = ? AND midia_id = ?", (item_id, m)).rowcount
        if talvez:
            con.execute("DELETE FROM item_respostas WHERE item_id = ? AND midia_id = ?", (item_id, m))
            n += con.execute("INSERT INTO item_talvez (item_id, midia_id) SELECT ?, id FROM midias WHERE id = ?",
                             (item_id, m)).rowcount
        elif sim is None:
            n += tirou
            n += con.execute("DELETE FROM item_respostas WHERE item_id = ? AND midia_id = ?", (item_id, m)).rowcount
        else:
            n += con.execute(
                """INSERT INTO item_respostas (item_id, midia_id, sim) SELECT ?, id, ? FROM midias WHERE id = ?
                   ON CONFLICT (item_id, midia_id) DO UPDATE SET sim = excluded.sim,
                       feito_em = strftime('%Y-%m-%d %H:%M:%f', 'now', 'localtime')""", (item_id, int(sim), m)).rowcount
    return n
