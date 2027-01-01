"""v0.13.0 (Etapa 7.4) — Fotos quase iguais: a mesma foto em tamanhos diferentes (a original e a do WhatsApp...).

As "Cópias repetidas" só pegam arquivos idênticos. Aqui o arquivo é outro (menor, mais comprimido), mas a imagem é a
mesma. Em dois passos:
1. **Impressão** de cada foto: 256 bits que dizem se cada pedaço é mais claro ou mais escuro que o vizinho. Fotos com
   poucos bits diferentes viram candidatas.
2. **Conferência** das candidatas lado a lado, pedaço por pedaço. Um único pedaço diferente (um texto do print, a
   pessoa que se mexeu entre duas fotos seguidas) já basta para dizer que NÃO são a mesma.

Só lê as miniaturas que o app já tem. Nada é apagado aqui: a tela mostra, você decide.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

LADO_IMPRESSAO = 16
BITS_PERTO = 26            # de 256: acima disso nem confere
LADO_CONFERIR = 256
PEDACO = 16                # a conferência compara quadradinhos de 16 x 16
DIFERENCA_MEDIA = 5.0      # (0 a 255) média da foto toda
DIFERENCA_PEDACO = 15.0    # e o pior quadradinho
LOTE = 64
SEGUIDAS_S = 120           # duas fotos da mesma câmera com até esse tempo entre elas são fotos seguidas, não cópias
MENOR_FOTO = 200           # px: ícones e figurinhas ficam de fora
DETALHE = 0.55             # os traços finos (letras, contornos) também precisam bater
VERSAO = 2


def impressao(imagem) -> tuple[bytes, float]:
    """-> (256 bits, quanto a foto tem de contraste)."""
    from PIL import Image
    a = np.asarray(imagem.convert("L").resize((LADO_IMPRESSAO + 1, LADO_IMPRESSAO), Image.Resampling.BOX), dtype=np.int16)
    return np.packbits(a[:, 1:] > a[:, :-1]).tobytes(), float(a.std())


def _para_conferir(imagem) -> np.ndarray:
    from PIL import Image
    return np.asarray(imagem.convert("RGB").resize((LADO_CONFERIR, LADO_CONFERIR), Image.Resampling.BOX), dtype=np.float32)


def _tracos(imagem, pequena: bool) -> np.ndarray:
    """Só os traços finos da foto (o que sobra tirando o borrão): é onde duas páginas de texto são diferentes."""
    from PIL import Image, ImageFilter
    lado = 128 if pequena else 384
    g = imagem.convert("L").resize((lado, lado), Image.Resampling.BOX)
    d = np.asarray(g, dtype=np.float32) - np.asarray(g.filter(ImageFilter.GaussianBlur(3)), dtype=np.float32)
    return d - d.mean()


def mesmos_tracos(a, b, pequena: bool = False) -> bool:
    x, y = _tracos(a, pequena), _tracos(b, pequena)
    forca = float(np.sqrt((x * x).sum() * (y * y).sum()))
    return forca > 1e-3 and float((x * y).sum()) / forca >= DETALHE


def _menor(a: np.ndarray, vezes: int) -> np.ndarray:
    n = a.shape[0] // vezes
    return a.reshape(n, vezes, n, vezes, 3).mean(axis=(1, 3))


def mesma_imagem(a: np.ndarray, b: np.ndarray, pequena: bool = False) -> bool:
    """pequena: uma das duas é uma miniatura (menos de 600 px): compara sem os detalhes finos que ela não tem."""
    if pequena:
        a, b = _menor(a, 4), _menor(b, 4)
    d = a - b
    d -= np.clip(d.mean(axis=(0, 1)), -6, 6)            # outra compressão muda um pouco o brilho da foto toda
    n, p = (16, 4) if pequena else (LADO_CONFERIR // PEDACO, PEDACO)
    pedacos = np.abs(d).mean(axis=2).reshape(n, p, n, p).mean(axis=(1, 3))
    return float(pedacos.mean()) <= DIFERENCA_MEDIA and float(pedacos.max()) <= DIFERENCA_PEDACO


_VALE = """m.miniatura_status = 'ok' AND m.na_lixeira_em IS NULL AND m.trancada = 0 AND m.tipo = 'foto'
           AND m.live_de IS NULL"""


def pendentes(con, limite: int = LOTE) -> list:
    return con.execute(f"""SELECT m.id, m.hash FROM midias m LEFT JOIN impressoes i ON i.midia_id = m.id AND i.versao = ?
                           WHERE {_VALE} AND i.midia_id IS NULL ORDER BY m.id LIMIT ?""", (VERSAO, limite)).fetchall()


def _miniatura(pasta: Path, hash_: str):
    from PIL import Image
    from galeria.miniaturas import caminho_miniatura
    with Image.open(caminho_miniatura(pasta, hash_, "m")) as img:
        img.load()
        return img.convert("RGB")


def atualizar(con, pasta_miniaturas: Path, progresso=None, parar=None) -> dict:
    """Tira a impressão das fotos novas e refaz a lista de pares. Devolve {novas, pares}."""
    from galeria.varredura import Interrompido
    novas = 0
    if con.execute("SELECT 1 FROM impressoes WHERE versao <> ? LIMIT 1", (VERSAO,)).fetchone():
        # A comparação melhorou: refaz os pares (o que você disse que NÃO é igual continua valendo).
        con.execute("DELETE FROM quase_iguais WHERE nao = 0")
        con.execute("UPDATE impressoes SET conferida = 0")
    if progresso is not None:
        falta = con.execute(f"""SELECT COUNT(*) FROM midias m LEFT JOIN impressoes i ON i.midia_id = m.id AND i.versao = ?
                                WHERE {_VALE} AND i.midia_id IS NULL""", (VERSAO,)).fetchone()[0]
        if falta:
            progresso.fase, progresso.feitos, progresso.total = "iguais", 0, falta
    while lote := pendentes(con):
        linhas = []
        for r in lote:
            if parar is not None and parar.is_set():
                break
            try:
                bits, contraste = impressao(_miniatura(pasta_miniaturas, r["hash"]))
            except Exception:  # noqa: BLE001 (miniatura sumiu ou estragou: fica sem impressão)
                bits, contraste = None, 0.0
            linhas.append((r["id"], bits, contraste, VERSAO))
        con.execute("BEGIN IMMEDIATE")
        con.executemany("""INSERT INTO impressoes (midia_id, bits, contraste, versao) VALUES (?, ?, ?, ?)
                           ON CONFLICT (midia_id) DO UPDATE SET bits = excluded.bits, contraste = excluded.contraste,
                               versao = excluded.versao, conferida = 0""", linhas)
        con.execute("COMMIT")
        novas += len(linhas)
        if progresso is not None:
            progresso.feitos += len(linhas)
            progresso.atual = f"{progresso.feitos} de {progresso.total}"
        if parar is not None and parar.is_set():
            raise Interrompido()
    return {"novas": novas, "pares": _procurar_pares(con, pasta_miniaturas, parar)}


def _mesma_foto(x, y, pequena: bool) -> bool:
    return mesma_imagem(x[0], y[0], pequena) and mesmos_tracos(x[1], y[1], pequena)


def _pequena(a, b) -> bool:
    return min(max(a["largura"] or 0, a["altura"] or 0), max(b["largura"] or 0, b["altura"] or 0)) < 600


def _pode_ser(a, b) -> bool:
    """Formato parecido, e não são duas fotos seguidas da mesma câmera."""
    wa, ha, wb, hb = a["largura"] or 0, a["altura"] or 0, b["largura"] or 0, b["altura"] or 0
    if min(max(wa, ha), max(wb, hb)) < MENOR_FOTO:
        return False
    if min(wa, ha, wb, hb) > 0:
        # (deitada/em pé: o número pode vir trocado quando a foto tem rotação guardada)
        fa, fb = max(wa, ha) / min(wa, ha), max(wb, hb) / min(wb, hb)
        if abs(fa - fb) > 0.03 * max(fa, fb):
            return False
    exif = a["origem_data"] == "exif" and b["origem_data"] == "exif"
    return not (_seguidas(a, b) or (
        exif and a["data_local"] and b["data_local"] and a["data_local"] != b["data_local"]
        and (a["camera_modelo"] or "") == (b["camera_modelo"] or "") and {wa, ha} == {wb, hb}))


def _seguidas(a, b) -> bool:
    """Duas fotos seguidas da mesma câmera (a cópia menor de uma não pode puxar a outra para o grupo)."""
    if not (a["origem_data"] == "exif" and b["origem_data"] == "exif" and a["data_local"] and b["data_local"]):
        return False
    if (a["camera_modelo"] or "") != (b["camera_modelo"] or "") or a["data_local"] == b["data_local"]:
        return False
    from datetime import datetime
    try:
        return abs((datetime.fromisoformat(a["data_local"]) - datetime.fromisoformat(b["data_local"])).total_seconds()) <= SEGUIDAS_S
    except ValueError:
        return False


def _procurar_pares(con, pasta: Path, parar=None) -> int:
    """Compara as fotos ainda não conferidas com todas. (20 mil x 20 mil: poucos segundos.)"""
    linhas = con.execute(f"""SELECT m.id, m.hash, m.largura, m.altura, m.data_local, m.origem_data, m.camera_modelo,
                                    i.bits, i.contraste, i.conferida
                             FROM impressoes i JOIN midias m ON m.id = i.midia_id
                             WHERE {_VALE} AND i.bits IS NOT NULL AND i.versao = ? ORDER BY m.id""", (VERSAO,)).fetchall()
    # Foto lisa (toda preta, céu limpo) tem impressão sem sentido: fica de fora.
    linhas = [r for r in linhas if r["contraste"] >= 6]
    novas = [k for k, r in enumerate(linhas) if not r["conferida"]]
    if not novas:
        return 0
    bits = np.frombuffer(b"".join(r["bits"] for r in linhas), dtype=np.uint8).reshape(len(linhas), -1)
    vistas: dict[int, tuple | None] = {}

    def ver(k):
        if k not in vistas:
            if len(vistas) > 400:
                vistas.pop(next(iter(vistas)))
            try:
                img = _miniatura(pasta, linhas[k]["hash"])
                vistas[k] = (_para_conferir(img), img)
            except Exception:  # noqa: BLE001
                vistas[k] = None
        return vistas[k]
    achados = 0
    for ini in range(0, len(novas), 256):
        if parar is not None and parar.is_set():
            from galeria.varredura import Interrompido
            raise Interrompido()
        pares = []
        for k in novas[ini:ini + 256]:
            perto = np.nonzero(np.bitwise_count(bits ^ bits[k]).sum(axis=1) <= BITS_PERTO)[0]
            for j in perto:
                j = int(j)
                if j == k or (j > k and not linhas[j]["conferida"]) or not _pode_ser(linhas[k], linhas[j]):
                    continue                 # (o par com outra nova é visto uma vez só)
                x, y = ver(k), ver(j)
                if x is not None and y is not None and _mesma_foto(x, y, _pequena(linhas[k], linhas[j])):
                    a, b = sorted((linhas[k]["id"], linhas[j]["id"]))
                    pares.append((a, b))
        con.execute("BEGIN IMMEDIATE")
        con.executemany("INSERT OR IGNORE INTO quase_iguais (a, b) VALUES (?, ?)", pares)
        con.executemany("UPDATE impressoes SET conferida = 1 WHERE midia_id = ?", [(linhas[k]["id"],) for k in novas[ini:ini + 256]])
        con.execute("COMMIT")
        achados += len(pares)
    return achados


# ============================================================================ grupos para a tela

def grupos(con) -> list[dict]:
    """[{fotos: [{id, ..., melhor}], bytes}] — a melhor primeiro; o grupo que libera mais espaço primeiro."""
    # (CROSS JOIN: no SQLite obriga a começar pelos pares; senão ele cruza todas as fotos com todas)
    pares = con.execute(f"""SELECT q.a, q.b FROM quase_iguais q CROSS JOIN midias m ON m.id = q.a CROSS JOIN midias n ON n.id = q.b
                            WHERE q.nao = 0 AND {_VALE} AND {_VALE.replace('m.', 'n.')}""").fetchall()
    pai: dict[int, int] = {}

    def raiz(x):
        while pai.setdefault(x, x) != x:
            pai[x] = pai[pai[x]]
            x = pai[x]
        return x
    if not pares:
        return []
    import json
    info = {r["id"]: dict(r) for r in con.execute(
        """SELECT m.id, m.largura, m.altura, m.tamanho, m.data_local, m.origem_data, m.origem, m.nome_original, m.favorito,
                  m.camera_modelo, (SELECT COUNT(*) FROM arquivos a WHERE a.midia_id = m.id AND a.status = 'ok') AS arquivos
           FROM midias m WHERE m.id IN (SELECT value FROM json_each(?))""", (json.dumps(sorted({x for p in pares for x in p})),))}
    juntos: dict[int, list[int]] = {}
    for a, b in pares:
        ra, rb = raiz(a), raiz(b)
        ga, gb = juntos.setdefault(ra, [ra]), juntos.setdefault(rb, [rb])
        # Uma cópia pequena não pode ligar duas fotos seguidas: se alguma dupla for assim, os grupos ficam separados.
        if ra == rb or any(_seguidas(info[x], info[y]) for x in ga for y in gb):
            continue
        pai[ra] = rb
        juntos[rb] = gb + ga
        del juntos[ra]
    saida = []
    for ids in juntos.values():
        if len(ids) < 2:
            continue
        fotos = sorted((info[i] for i in ids), key=_qualidade, reverse=True)
        for k, f in enumerate(fotos):
            f["melhor"] = k == 0
            # "certa": dá para tirar sem olhar (é menor que a melhor, ou tem o mesmo nome). Do mesmo tamanho e com outro
            # nome, só você olhando.
            f["certa"] = k > 0 and (_pixels(f) <= 0.9 * _pixels(fotos[0]) or _nome(f) == _nome(fotos[0]))
        saida.append({"id": min(ids), "fotos": fotos, "bytes": sum(f["tamanho"] for f in fotos[1:])})
    saida.sort(key=lambda g: (-g["bytes"], g["id"]))
    return saida


def _pixels(f: dict) -> int:
    return (f["largura"] or 0) * (f["altura"] or 0)


def _nome(f: dict) -> str:
    return (f["nome_original"] or str(f["id"])).rsplit(".", 1)[0].lower()


def _qualidade(f: dict) -> tuple:
    """A melhor: mais pixels; no empate, a que tem os dados da câmera, a que não veio do WhatsApp, a maior, a mais antiga."""
    return ((f["largura"] or 0) * (f["altura"] or 0), f["origem_data"] == "exif", f["origem"] != "whatsapp", f["tamanho"], -f["id"])


def nao_sao_iguais(con, ids: list[int]) -> int:
    """"Não são a mesma foto": o grupo some e não volta."""
    marcas = ",".join("?" * len(ids))
    return con.execute(f"UPDATE quase_iguais SET nao = 1 WHERE a IN ({marcas}) AND b IN ({marcas})", (*ids, *ids)).rowcount


def passar_para_a_melhor(con, melhor: int, outras: list[int]) -> None:
    """Antes de as menores irem para a lixeira: favorito, álbuns e marcadores delas passam para a que fica."""
    marcas = ",".join("?" * len(outras))
    con.execute(f"UPDATE midias SET favorito = 1 WHERE id = ? AND EXISTS (SELECT 1 FROM midias WHERE id IN ({marcas}) AND favorito = 1)",
                (melhor, *outras))
    for tabela, coluna in (("album_midias", "album_id"), ("midia_marcadores", "marcador_id")):
        con.execute(f"INSERT OR IGNORE INTO {tabela} ({coluna}, midia_id) SELECT DISTINCT {coluna}, ? FROM {tabela} "
                    f"WHERE midia_id IN ({marcas})", (melhor, *outras))
