"""Ensinar item (v0.10.0): "minha moto", "meu Gol"... a partir de exemplos e das respostas "é" / "não é".

Não treina modelo nenhum: usa o vetor que a IA já calculou de cada foto, então responde em milissegundos no
processador. Para cada foto:
    nota = semelhança com os seus exemplos  −  semelhança com o que você disse que "não é"
As que passam do limite entram no item sozinhas; as que ficam perto dele vão para a fila de revisão. Cada resposta
muda as notas e o limite. Os palpites da IA NUNCA viram exemplo sozinhos (senão ela aprenderia com os próprios erros).
"""

from __future__ import annotations

import numpy as np

from galeria import detalhes, ia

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


def _centrar(matriz: np.ndarray) -> np.ndarray:
    """Tira o que todas as fotos têm em comum: sobra o que faz cada uma ser diferente."""
    x = matriz - matriz.mean(axis=0, keepdims=True) if len(matriz) >= 20 else matriz
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-6)


def _notas(matriz: np.ndarray, sim: np.ndarray, nao: np.ndarray) -> np.ndarray:
    """Semelhança com os exemplos − semelhança com os "não é"."""
    x = _centrar(matriz)
    s_sim = x @ x[sim].T
    # Um exemplo não pode dar nota a si mesmo (seria sempre 1).
    s_sim[sim, np.arange(len(sim))] = -1.0 if len(sim) > 1 else 0.0
    nota = _media_dos_maiores(s_sim, 3 if len(sim) > 3 else max(1, len(sim) - 1))
    if len(nao):
        s_nao = x @ x[nao].T
        s_nao[nao, np.arange(len(nao))] = 0.0
        nota = nota - PESO_NAO * np.clip(_media_dos_maiores(s_nao, 2), 0, None)
    return nota


def _com_partes(nota: np.ndarray, ids: np.ndarray, matriz: np.ndarray, sim: np.ndarray, partes: tuple) -> np.ndarray:
    em_ids, nas_partes = detalhes.posicoes(ids, partes[0])
    if len(em_ids) < detalhes.MINIMO:
        return nota
    # Até 60 exemplos, espalhados, para continuar rápido.
    usa = np.unique(np.linspace(0, len(sim) - 1, min(len(sim), 60)).astype(int))
    alvos = _centrar(matriz)[sim[usa]].astype(np.float32)
    s_p = detalhes.melhor_parte(partes[1], alvos, _media_das_partes(partes[1]))[nas_partes]
    linha = {int(i): j for j, i in enumerate(em_ids)}
    for col, u in enumerate(usa):                            # nem pela parte um exemplo dá nota a si mesmo
        if int(sim[u]) in linha:
            s_p[linha[int(sim[u])], col] = -1.0
    k = 3 if len(sim) > 3 else max(1, len(sim) - 1)
    p = _media_dos_maiores(s_p, min(k, max(1, len(usa) - 1)))
    saida = nota.copy()
    saida[em_ids] = (nota[em_ids] + detalhes.na_mesma_regua(p, nota[em_ids])) / 2
    return saida


def avaliar(ids: np.ndarray, matriz: np.ndarray, resp: dict[int, int], partes: tuple | None = None,
            reforco: tuple | None = None) -> dict:
    """-> {auto: ids que entram sozinhos (melhor primeiro), duvidas: ids para revisar, lidos: exemplos com vetor}.
    partes = (ids, partes de cada foto): a nota passa a contar também a parte que mais parece com os exemplos.
    reforco = (ids, matriz) do modelo grande: opina junto."""
    vazio = {"auto": [], "duvidas": [], "lidos": 0}
    if not len(ids):
        return vazio
    posicao = {int(m): i for i, m in enumerate(ids)}
    sim = np.array([posicao[m] for m, s in resp.items() if s and m in posicao], dtype=np.int64)
    nao = np.array([posicao[m] for m, s in resp.items() if not s and m in posicao], dtype=np.int64)
    if not len(sim):
        return vazio
    nota = _notas(matriz, sim, nao)
    if partes is not None and len(partes[0]) >= detalhes.MINIMO and len(sim) > 1 and len(ids) >= 20:
        nota = _com_partes(nota, ids, matriz, sim, partes)
    if reforco is not None and len(reforco[0]) >= detalhes.MINIMO:
        ids2, matriz2 = reforco
        onde2 = {int(m): i for i, m in enumerate(ids2)}
        sim2 = np.array([onde2[m] for m, s in resp.items() if s and m in onde2], dtype=np.int64)
        nao2 = np.array([onde2[m] for m, s in resp.items() if not s and m in onde2], dtype=np.int64)
        if len(sim2) > 1:                       # os dois modelos opinam; vale a média
            nota = detalhes.somar_reforco(ids, nota, ids2, _notas(matriz2, sim2, nao2))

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


def _media_das_partes(matriz: np.ndarray) -> np.ndarray:
    """O que as partes têm em comum (uma amostra basta)."""
    v = matriz[:: max(1, len(matriz) // 2000)].astype(np.float32).reshape(-1, matriz.shape[2])
    return (v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-6)).mean(axis=0)


_cache: dict[int, tuple] = {}


def resultado(con, item_id: int) -> dict:
    """{confirmadas, auto, duvidas, lidos}. Chamar com a trava do banco. Guardado até mudar uma resposta ou um vetor."""
    ids, matriz = ia.INDICE.carregar(con)
    marca = tuple(con.execute("SELECT COUNT(*), COALESCE(SUM(sim), 0), MAX(feito_em) FROM item_respostas WHERE item_id = ?",
                              (item_id,)).fetchone())
    talvez = [r[0] for r in con.execute("SELECT midia_id FROM item_talvez WHERE item_id = ? ORDER BY rowid", (item_id,))]
    marca = (marca, tuple(talvez))
    partes = detalhes.PARTES_NA_MEMORIA.carregar(con)
    reforco = ia.INDICE2.carregar(con)
    assinatura = (ia.INDICE.assinatura, detalhes.PARTES_NA_MEMORIA.assinatura, ia.INDICE2.assinatura, marca)
    if item_id in _cache and _cache[item_id][0] == assinatura:
        return _cache[item_id][1]
    resp = respostas(con, item_id)
    r = avaliar(np.asarray(ids), matriz, resp, partes, reforco)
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
