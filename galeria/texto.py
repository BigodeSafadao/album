"""Etapa 7.3 — Texto dentro das fotos (prints, documentos, placas, cardápios...).

Como o Immich faz (Regra 14: as ideias e os modelos, não o código), com os modelos PP-OCRv5 do PaddleOCR:
1. **Achar as linhas de texto**: o detector (DB) olha a prévia reduzida e devolve um "mapa de texto"; cada mancha
   do mapa vira a caixa de uma linha.
2. **Ler cada linha**: o leitor (versão "latin", que conhece acentos: ç, ã, é...) transforma o recorte da linha em
   letras.
3. **Guardar** o texto no banco do app, num índice de palavras sem acento: buscar "boleto" ou "promocao" acha.

Tudo no PC, pela prévia (1920 px) que o app já gerou. Nada é escrito nas fotos.
Os dois modelos rodam no processador: são pequenos (13 MB) e as linhas têm tamanhos sempre diferentes, o que a
placa de vídeo (DirectML) não lida bem.
"""

from __future__ import annotations

import json
import logging
import math
import re
import unicodedata
from pathlib import Path

import numpy as np

from galeria import ia

log = logging.getLogger(__name__)

MODELO = "PP-OCRv5_latin"          # o que fica gravado em textos.modelo (muda -> lê tudo de novo)
LADO_DETECCAO = 1280               # a prévia é reduzida para no máximo isso antes de procurar texto
LIMIAR_MAPA = 0.3                  # pixel do mapa com nota acima disso "é texto" (padrão do PaddleOCR)
NOTA_CAIXA = 0.6                   # linha achada com nota média menor que isso é descartada (padrão do PaddleOCR)
EXPANDIR = 1.5                     # o detector acha o "miolo" da linha; aumenta a caixa (unclip do PaddleOCR)
NOTA_LEITURA = 0.7                 # leitura com confiança menor que isso é descartada (evita lixo em texturas)
MAX_LINHAS = 300                   # por foto (documentos cheios)
ALTURA = 48                        # altura da linha para o leitor
LOTE_LINHAS = 16
LOTE = 16                          # fotos gravadas por vez
MINIMO_COM_TEXTO = 25              # letras para a foto contar como "tem texto" (prints e documentos)

_MEDIA = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_DESVIO = np.array([0.229, 0.224, 0.225], dtype=np.float32)


# ============================================================================ dicionário de letras

def ler_dicionario(arquivo: Path) -> list[str]:
    """As letras que o leitor conhece, na ordem das saídas do modelo.
    Aceita o inference.yml do PaddleOCR (PostProcess -> character_dict) ou um .txt com uma letra por linha."""
    texto = arquivo.read_text(encoding="utf-8")
    if arquivo.suffix.lower() == ".txt":
        return [linha.rstrip("\r\n") for linha in texto.splitlines() if linha.rstrip("\r\n") != ""]
    letras, dentro, recuo = [], False, None
    for linha in texto.splitlines():
        if not dentro:
            if linha.strip() == "character_dict:":
                dentro, recuo = True, len(linha) - len(linha.lstrip())
            continue
        conteudo = linha.strip()
        if not conteudo:
            continue
        atual = len(linha) - len(linha.lstrip())
        if not conteudo.startswith("- "):
            if conteudo == "-":
                letras.append(" ")
                continue
            if atual <= recuo:
                break
            continue
        letras.append(_valor_yaml(linha.lstrip()[2:]))
    if not letras:
        raise ValueError(f"Lista de letras não encontrada em {arquivo.name}")
    return letras


def _valor_yaml(v: str) -> str:
    """Um item da lista como o PyYAML escreve: '...' (com '' = '), "..." (com escapes) ou sem aspas."""
    if len(v) >= 2 and v[0] == "'" and v[-1] == "'":
        return v[1:-1].replace("''", "'")
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        return json.loads(v.replace("\\x", "\\u00"))
    return v.strip()


# ============================================================================ achar as linhas

# Tamanhos comuns: a placa se prepara de novo a cada tamanho diferente, então a medida precisa passar por vários.
FORMAS_DETECTOR = [(1, 3, 1280, 960), (1, 3, 704, 1280), (1, 3, 1280, 576), (1, 3, 512, 512)]
FORMAS_LEITOR = [(6, 3, 48, 320), (3, 3, 48, 512), (5, 3, 48, 768), (2, 3, 48, 1200)]


def _manchas(mapa: np.ndarray, limiar: float):
    """Junta os pixels de texto vizinhos (8 vizinhos) em manchas. Sem OpenCV: por trechos de cada linha da imagem,
    unidos com os trechos que encostam na linha de cima. -> lista de (x0, y0, x1, y1, nota média) (x1/y1 exclusivos)."""
    bit = mapa > limiar
    if not bit.any():
        return []
    h, w = bit.shape
    borda = np.zeros((h, 1), dtype=np.int8)
    d = np.diff(np.concatenate([borda, bit.astype(np.int8), borda], axis=1), axis=1)
    ys, xs = np.nonzero(d)
    vals = d[ys, xs]
    inicio_y, inicio_x = ys[vals == 1], xs[vals == 1]
    fim_x = xs[vals == -1]                         # mesma ordem (linha a linha, da esquerda para a direita)
    n = len(inicio_x)
    acumulado = np.concatenate([np.zeros((h, 1), dtype=np.float64), np.cumsum(mapa, axis=1, dtype=np.float64)], axis=1)
    soma = acumulado[inicio_y, fim_x] - acumulado[inicio_y, inicio_x]
    pai = np.arange(n)

    def raiz(i):
        while pai[i] != i:
            pai[i] = pai[pai[i]]
            i = pai[i]
        return i

    # trechos de cada linha da imagem: [comeco, fim) dentro dos arrays
    limites = np.searchsorted(inicio_y, np.arange(h + 1))
    for y in range(1, h):
        a0, a1 = limites[y - 1], limites[y]
        b0, b1 = limites[y], limites[y + 1]
        if a0 == a1 or b0 == b1:
            continue
        i, j = a0, b0
        while i < a1 and j < b1:
            # encostam (8 vizinhos): [x0, x1) e [x0', x1') com folga de 1 pixel
            if inicio_x[i] <= fim_x[j] and inicio_x[j] <= fim_x[i]:
                ri, rj = raiz(i), raiz(j)
                if ri != rj:
                    pai[max(ri, rj)] = min(ri, rj)
            if fim_x[i] < fim_x[j]:
                i += 1
            else:
                j += 1
    raizes = np.array([raiz(i) for i in range(n)])
    grupos, rotulo = np.unique(raizes, return_inverse=True)
    k = len(grupos)
    x0 = np.full(k, w); x1 = np.zeros(k, dtype=np.int64)
    y0 = np.full(k, h); y1 = np.zeros(k, dtype=np.int64)
    np.minimum.at(x0, rotulo, inicio_x); np.maximum.at(x1, rotulo, fim_x)
    np.minimum.at(y0, rotulo, inicio_y); np.maximum.at(y1, rotulo, inicio_y + 1)
    somas = np.bincount(rotulo, weights=soma, minlength=k)
    pixels = np.bincount(rotulo, weights=fim_x - inicio_x, minlength=k)
    return [(int(x0[g]), int(y0[g]), int(x1[g]), int(y1[g]), float(somas[g] / max(1, pixels[g]))) for g in range(k)]


class Detector:
    """DB (PP-OCRv5 det): foto -> caixas das linhas de texto [(x0, y0, x1, y1, nota)] em pixels da foto."""

    def __init__(self, arquivo: Path, usar_placa: bool = False):
        self.arquivo = arquivo
        self.sessao = ia._sessao(arquivo, usar_placa, formas=FORMAS_DETECTOR)
        self.entrada = self.sessao.get_inputs()[0].name

    def detectar(self, imagem) -> list[tuple]:
        from PIL import Image
        img = imagem.convert("RGB")
        w, h = img.size
        escala = min(1.0, LADO_DETECCAO / max(w, h))
        nw = max(32, int(round(w * escala / 32)) * 32)
        nh = max(32, int(round(h * escala / 32)) * 32)
        arr = np.asarray(img.resize((nw, nh), Image.Resampling.BILINEAR), dtype=np.float32)[:, :, ::-1] / 255.0
        blob = ((arr - _MEDIA) / _DESVIO).transpose(2, 0, 1)[None].astype(np.float32)
        mapa = np.asarray(self.sessao.run(None, {self.entrada: blob})[0], dtype=np.float32).reshape(nh, nw)
        fx, fy = w / nw, h / nh
        caixas = []
        for x0, y0, x1, y1, nota in _manchas(mapa, LIMIAR_MAPA):
            bw, bh = x1 - x0, y1 - y0
            if min(bw, bh) < 3 or nota < NOTA_CAIXA:
                continue
            folga = bw * bh * EXPANDIR / (2 * (bw + bh))
            caixas.append((max(0.0, (x0 - folga) * fx), max(0.0, (y0 - folga) * fy),
                           min(float(w), (x1 + folga) * fx), min(float(h), (y1 + folga) * fy), nota))
        caixas.sort(key=lambda c: -c[4])
        return caixas[:MAX_LINHAS]


# ============================================================================ ler cada linha

class Leitor:
    """PP-OCRv5 rec (latin): recorte de uma linha -> (texto, confiança)."""

    def __init__(self, arquivo: Path, dicionario: Path, usar_placa: bool = False):
        self.arquivo = arquivo
        self.sessao = ia._sessao(arquivo, usar_placa, formas=FORMAS_LEITOR)
        self.entrada = self.sessao.get_inputs()[0].name
        self.letras = ler_dicionario(dicionario)

    def _alfabeto(self, classes: int) -> list[str]:
        # 0 = "em branco" do CTC; depois as letras do dicionário; por último o espaço (se o modelo tiver)
        base = [""] + self.letras
        if classes == len(base) + 1:
            base = base + [" "]
        if classes != len(base):
            raise ValueError(f"O leitor tem {classes} saídas, mas o dicionário tem {len(self.letras)} letras.")
        return base

    def ler(self, imagem, caixas) -> list[tuple[str, float]]:
        from PIL import Image
        img = imagem.convert("RGB")
        recortes = []
        for x0, y0, x1, y1, *_ in caixas:
            r = img.crop((int(x0), int(y0), int(math.ceil(x1)), int(math.ceil(y1))))
            if r.height >= r.width * 1.5:                   # texto em pé: deita para ler
                r = r.transpose(Image.Transpose.ROTATE_90)
            recortes.append(r)
        saida: list[tuple[str, float]] = [("", 0.0)] * len(recortes)
        ordem = sorted(range(len(recortes)), key=lambda i: recortes[i].width / max(1, recortes[i].height))
        for k in range(0, len(ordem), LOTE_LINHAS):
            idx = ordem[k:k + LOTE_LINHAS]
            proporcao = max(320 / ALTURA, max(recortes[i].width / max(1, recortes[i].height) for i in idx))
            largura = min(3200, int(math.ceil(ALTURA * proporcao)))
            lote = np.zeros((len(idx), 3, ALTURA, largura), dtype=np.float32)
            for j, i in enumerate(idx):
                r = recortes[i]
                nw = max(1, min(largura, int(math.ceil(ALTURA * r.width / max(1, r.height)))))
                a = np.asarray(r.resize((nw, ALTURA), Image.Resampling.BILINEAR), dtype=np.float32)[:, :, ::-1]
                lote[j, :, :, :nw] = ((a / 255.0 - 0.5) / 0.5).transpose(2, 0, 1)
            probs = np.asarray(self.sessao.run(None, {self.entrada: lote})[0], dtype=np.float32)
            alfabeto = self._alfabeto(probs.shape[2])
            melhores, notas = probs.argmax(axis=2), probs.max(axis=2)
            for j, i in enumerate(idx):
                seq = melhores[j]
                ficam = seq != 0
                ficam[1:] &= seq[1:] != seq[:-1]
                letras = "".join(alfabeto[c] for c in seq[ficam])
                saida[i] = (letras.strip(), float(notas[j][ficam].mean()) if ficam.any() else 0.0)
        return saida


def em_ordem_de_leitura(linhas: list) -> list:
    """De cima para baixo e, na mesma altura, da esquerda para a direita. linhas: [(x, y, w, h, texto, nota)]."""
    if not linhas:
        return []
    linhas = sorted(linhas, key=lambda l: l[1] + l[3] / 2)
    faixas, atual = [], [linhas[0]]
    for l in linhas[1:]:
        ref = atual[-1]
        if abs((l[1] + l[3] / 2) - (ref[1] + ref[3] / 2)) < min(l[3], ref[3]) * 0.5:
            atual.append(l)
        else:
            faixas.append(atual)
            atual = [l]
    faixas.append(atual)
    return [l for f in faixas for l in sorted(f, key=lambda l: l[0])]


_SO_SINAIS = re.compile(r"^[\W_]+$")


class LeitorDeTexto:
    """Os dois modelos juntos: foto -> (texto, linhas)."""

    def __init__(self, config: dict):
        det = ia.pasta_do_modelo(config, ia.TEXTO_DET)
        rec = ia.pasta_do_modelo(config, ia.TEXTO_REC)
        placa = config.get("ia_placa", True) is not False
        self.detector = Detector(det / "inference.onnx", placa)
        self.leitor = Leitor(rec / "inference.onnx", rec / "inference.yml", placa)

    def ler(self, imagem) -> tuple[str, list]:
        w, h = imagem.size
        caixas = self.detector.detectar(imagem)
        if not caixas:
            return "", []
        linhas = []
        for (x0, y0, x1, y1, _), (texto, nota) in zip(caixas, self.leitor.ler(imagem, caixas)):
            if not texto or nota < NOTA_LEITURA or _SO_SINAIS.match(texto):
                continue
            linhas.append((round(x0 / w, 4), round(y0 / h, 4), round((x1 - x0) / w, 4), round((y1 - y0) / h, 4),
                           texto, round(nota, 3)))
        linhas = em_ordem_de_leitura(linhas)
        return "\n".join(l[4] for l in linhas), [list(l) for l in linhas]


# ============================================================================ tarefa do motor

def pendentes(con, limite: int = LOTE) -> list:
    return con.execute(
        """SELECT m.id, m.hash FROM midias m LEFT JOIN textos t ON t.midia_id = m.id AND t.modelo = ?
           WHERE t.midia_id IS NULL AND m.miniatura_status = 'ok' AND m.na_lixeira_em IS NULL AND m.tipo <> 'video'
           ORDER BY m.data_local DESC, m.id DESC LIMIT ?""", (MODELO, limite)).fetchall()


def fila_por_chance(con) -> list:
    """Tudo o que falta ler, primeiro as fotos com mais cara de ter texto (prints, documentos, placas). O app aprende isso
    com as que já leu. Nenhuma fica de fora: só muda a ordem. (Medido nas fotos do Wesley: lendo metade do que falta já
    aparecem ~9 de cada 10 prints e documentos.)"""
    from galeria import detalhes
    fila = pendentes(con, 10 ** 9)
    rotulos = {r[0]: r[1] >= MINIMO_COM_TEXTO for r in con.execute(
        "SELECT midia_id, length(texto) FROM textos WHERE erro IS NULL AND modelo = ? ORDER BY feito_em", (MODELO,))}
    notas = detalhes.prever(con, rotulos, [r["id"] for r in fila])
    return sorted(fila, key=lambda r: -notas.get(r["id"], 0.0)) if notas else fila


def contar(con) -> dict:
    r = con.execute(
        """SELECT COUNT(*) AS total, SUM(CASE WHEN t.midia_id IS NOT NULL THEN 1 ELSE 0 END) AS feitas,
                  SUM(CASE WHEN t.erro IS NOT NULL THEN 1 ELSE 0 END) AS erros,
                  SUM(CASE WHEN length(t.texto) >= ? THEN 1 ELSE 0 END) AS com_texto
           FROM midias m LEFT JOIN textos t ON t.midia_id = m.id AND t.modelo = ?
           WHERE m.miniatura_status = 'ok' AND m.na_lixeira_em IS NULL AND m.tipo <> 'video'""",
        (MINIMO_COM_TEXTO, MODELO)).fetchone()
    return {"total": r["total"] or 0, "feitas": r["feitas"] or 0, "erros": r["erros"] or 0,
            "com_texto": r["com_texto"] or 0}


def ler_textos(con, config: dict, pasta_miniaturas: Path, progresso=None, parar=None) -> dict:
    """Lê o texto das fotos que ainda não foram olhadas. Devolve {fotos, com_texto, erros}."""
    from galeria.rostos import imagem_da_midia
    resumo = {"fotos": 0, "com_texto": 0, "erros": 0}
    if not pendentes(con, 1):
        return resumo
    leitor = LeitorDeTexto(config)
    log.info("IA: lendo o texto dentro das fotos (%s).", ia.nome_provedor(leitor.detector.sessao))
    c = contar(con)
    if progresso is not None:
        progresso.fase, progresso.feitos, progresso.total = "texto", c["feitas"], c["total"]
    fila, lidas = [], 0
    while True:
        if not fila or lidas >= 640:           # de tempos em tempos reordena com o que aprendeu (e vê as fotos novas)
            fila, lidas = fila_por_chance(con), 0
        lote, fila = fila[:LOTE], fila[LOTE:]
        if not lote:
            break
        lidas += len(lote)
        gravar = []
        for r in lote:
            ia.dar_passagem(parar)
            if parar is not None and parar.is_set():
                break
            try:
                texto, linhas = leitor.ler(imagem_da_midia(pasta_miniaturas, r["hash"]))
                gravar.append((r["id"], MODELO, texto, json.dumps(linhas, ensure_ascii=False) if linhas else None, None))
                resumo["fotos"] += 1
                resumo["com_texto"] += len(texto) >= MINIMO_COM_TEXTO
            except Exception as erro:  # noqa: BLE001 (prévia sumiu, imagem estragada...)
                gravar.append((r["id"], MODELO, "", None, str(erro)[:300]))
                resumo["erros"] += 1
        if gravar:
            con.execute("BEGIN IMMEDIATE")
            con.executemany("""INSERT INTO textos (midia_id, modelo, texto, linhas, erro) VALUES (?, ?, ?, ?, ?)
                               ON CONFLICT (midia_id) DO UPDATE SET modelo = excluded.modelo, texto = excluded.texto,
                                   linhas = excluded.linhas, erro = excluded.erro,
                                   feito_em = datetime('now', 'localtime')""", gravar)
            con.execute("COMMIT")
        if progresso is not None:
            progresso.feitos += len(gravar)
            progresso.atual = f"{progresso.feitos} de {progresso.total}"
        if parar is not None and parar.is_set():
            from galeria.varredura import Interrompido
            raise Interrompido()
    return resumo


# ============================================================================ busca

def _sem_acento(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(ch for ch in t if not unicodedata.combining(ch)).lower()


def consulta_fts(q: str) -> str | None:
    """"conta de luz" -> todas as palavras, cada uma podendo ser o começo de uma palavra maior (prefixo)."""
    palavras = re.findall(r"\w+", _sem_acento(q))[:12]
    if not palavras:
        return None
    return " ".join(f'"{p}"*' for p in palavras)


def buscar(con, q: str, limite: int = 2000) -> list[int]:
    """Fotos com essas palavras escritas, a que tem mais a ver primeiro."""
    consulta = consulta_fts(q)
    if not consulta:
        return []
    try:
        return [r[0] for r in con.execute(
            """SELECT rowid FROM textos_busca WHERE textos_busca MATCH ? ORDER BY bm25(textos_busca) LIMIT ?""",
            (consulta, limite))]
    except Exception:  # noqa: BLE001 (banco antigo sem a tabela, consulta estranha)
        log.debug("Busca no texto falhou", exc_info=True)
        return []


def assinatura(con) -> tuple:
    from galeria.banco import lembrar
    return lembrar(con, "textos", lambda: _assinatura(con))


def _assinatura(con) -> tuple:
    try:
        r = con.execute("SELECT COUNT(*), MAX(feito_em) FROM textos").fetchone()
        return (r[0], r[1])
    except Exception:  # noqa: BLE001
        return (0, None)
