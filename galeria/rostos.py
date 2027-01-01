"""Etapa 7.2 — Pessoas: achar os rostos nas fotos e juntar os da mesma pessoa.

Como o Immich faz (Regra 14: as ideias e os modelos, não o código):
1. **Achar** os rostos: SCRFD (det_10g) na foto reduzida para 640 px -> caixa, nota e 5 pontos (olhos, nariz,
   cantos da boca).
2. **Alinhar** cada rosto pelos 5 pontos num quadrado de 112 px (igual para todo mundo: olhos no mesmo lugar).
3. **Descrever**: ArcFace transforma o rosto alinhado num vetor de 512 números; rostos da mesma pessoa dão
   vetores parecidos (cosseno alto).
4. **Juntar**: cada rosto novo vai para a pessoa do rosto conhecido mais parecido (se for parecido o bastante);
   os que sobram formam pessoas novas quando há pelo menos 3 rostos parecidos entre si (como o DBSCAN do Immich).

Tudo no PC, pela prévia (1920 px) que o app já gerou: não precisa do HD das fotos conectado.
Nada é escrito nas fotos. Nomes, junções e correções ficam só no banco do app.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from galeria import ia

log = logging.getLogger(__name__)

TAMANHO_DETECCAO = 640
NOTA_MINIMA = 0.7          # como o Immich (rostos com nota menor costumam ser falsos)
IOU_NMS = 0.4
MENOR_LADO = 28            # rostos menores que isso (em px da prévia) ficam de fora: o vetor sai ruim
LIMIAR = 0.5               # cosseno >= 0,5 (distância <= 0,5, o padrão do Immich) = mesma pessoa
MINIMO_ROSTOS = 3          # rostos parecidos para virar uma pessoa nova
LOTE = 16
ARCFACE = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                    [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float32)


# ============================================================================ achar e descrever

def _nms(caixas: np.ndarray, notas: np.ndarray, limite: float = IOU_NMS) -> list[int]:
    ordem = np.argsort(-notas)
    area = np.maximum(0, caixas[:, 2] - caixas[:, 0]) * np.maximum(0, caixas[:, 3] - caixas[:, 1])
    ficam = []
    while len(ordem):
        i = int(ordem[0])
        ficam.append(i)
        resto = ordem[1:]
        x1 = np.maximum(caixas[i, 0], caixas[resto, 0])
        y1 = np.maximum(caixas[i, 1], caixas[resto, 1])
        x2 = np.minimum(caixas[i, 2], caixas[resto, 2])
        y2 = np.minimum(caixas[i, 3], caixas[resto, 3])
        inter = np.maximum(0, x2 - x1) * np.maximum(0, y2 - y1)
        iou = inter / np.maximum(area[i] + area[resto] - inter, 1e-9)
        ordem = resto[iou <= limite]
    return ficam


def _rodar(obj, entrada: dict):
    """Roda o modelo; se a placa de vídeo falhar, troca para o processador e tenta de novo."""
    try:
        return obj.sessao.run(None, entrada)
    except Exception:  # noqa: BLE001
        if "DmlExecutionProvider" not in obj.sessao.get_providers():
            raise
        log.warning("IA (rostos): a placa de vídeo falhou; seguindo no processador.")
        obj.sessao = ia._sessao(obj.arquivo, usar_placa=False)
        return obj.sessao.run(None, entrada)


class Detector:
    """SCRFD: foto -> [(caixa x1,y1,x2,y2, nota, 5 pontos)] em pixels da foto."""

    def __init__(self, arquivo: Path, usar_placa: bool = True):
        self.arquivo = arquivo
        self.sessao = ia._sessao(arquivo, usar_placa)
        self.entrada = self.sessao.get_inputs()[0].name

    def detectar(self, imagem, nota_minima: float = NOTA_MINIMA):
        from PIL import Image
        img = imagem.convert("RGB")
        w, h = img.size
        t = TAMANHO_DETECCAO
        escala = t / max(w, h)
        nw, nh = max(1, int(w * escala)), max(1, int(h * escala))
        tela = np.zeros((t, t, 3), dtype=np.uint8)            # a foto no canto de cima, o resto preto
        tela[:nh, :nw] = np.asarray(img.resize((nw, nh), Image.Resampling.BILINEAR))
        blob = ((tela.astype(np.float32) - 127.5) / 128.0).transpose(2, 0, 1)[None]
        saidas = _rodar(self, {self.entrada: blob})
        notas, caixas, pontos = [], [], []
        for nivel, passo in enumerate((8, 16, 32)):
            n = t // passo
            s = np.asarray(saidas[nivel], dtype=np.float32).reshape(-1)
            d = np.asarray(saidas[nivel + 3], dtype=np.float32).reshape(-1, 4) * passo
            k = np.asarray(saidas[nivel + 6], dtype=np.float32).reshape(-1, 10) * passo
            por_celula = max(1, len(s) // (n * n))
            yy, xx = np.mgrid[:n, :n]
            centros = np.repeat(np.stack([xx, yy], axis=-1).reshape(-1, 2).astype(np.float32) * passo, por_celula, axis=0)
            ok = s >= nota_minima
            if not ok.any():
                continue
            c, d, k = centros[ok], d[ok], k[ok]
            notas.append(s[ok])
            caixas.append(np.stack([c[:, 0] - d[:, 0], c[:, 1] - d[:, 1], c[:, 0] + d[:, 2], c[:, 1] + d[:, 3]], axis=1))
            pontos.append(np.tile(c, 5) + k)
        if not notas:
            return []
        notas, caixas, pontos = np.concatenate(notas), np.concatenate(caixas), np.concatenate(pontos)
        ficam = _nms(caixas, notas)
        caixas, pontos = caixas / escala, pontos / escala
        return [(caixas[i], float(notas[i]), pontos[i].reshape(5, 2)) for i in ficam]


def _umeyama(origem: np.ndarray, destino: np.ndarray) -> np.ndarray:
    """Transformação de semelhança (gira, escala, move) que leva os 5 pontos para o modelo -> matriz 2x3."""
    n = origem.shape[0]
    mo, md = origem.mean(0), destino.mean(0)
    oc, dc = origem - mo, destino - md
    cov = dc.T @ oc / n
    u, s, vt = np.linalg.svd(cov)
    sinal = np.diag([1.0, np.sign(np.linalg.det(u @ vt)) or 1.0])
    r = u @ sinal @ vt
    escala = np.trace(np.diag(s) @ sinal) / max((oc ** 2).sum() / n, 1e-12)
    t = md - escala * r @ mo
    return np.hstack([escala * r, t[:, None]]).astype(np.float64)


def alinhar(imagem, pontos: np.ndarray):
    """Recorta o rosto num quadrado de 112 px com os olhos, o nariz e a boca nos lugares do modelo ArcFace."""
    from PIL import Image
    m = _umeyama(np.asarray(pontos, dtype=np.float64), ARCFACE.astype(np.float64))
    a = m[:, :2]
    inv = np.linalg.inv(a)
    t = -inv @ m[:, 2]
    dados = (inv[0, 0], inv[0, 1], t[0], inv[1, 0], inv[1, 1], t[1])
    return imagem.convert("RGB").transform((112, 112), Image.Transform.AFFINE, dados, Image.Resampling.BILINEAR)


class Reconhecedor:
    """ArcFace: rosto alinhado (112x112) -> vetor de 512 números (normalizado)."""

    def __init__(self, arquivo: Path, usar_placa: bool = True):
        self.arquivo = arquivo
        self.sessao = ia._sessao(arquivo, usar_placa)
        self.entrada = self.sessao.get_inputs()[0].name

    def vetor(self, rosto_112):
        a = (np.asarray(rosto_112, dtype=np.float32) - 127.5) / 127.5
        saida = _rodar(self, {self.entrada: a.transpose(2, 0, 1)[None]})[0]
        return ia._normalizar(np.asarray(saida).reshape(-1))


# ============================================================================ tarefa do motor: ler os rostos

def pendentes(con, limite: int = LOTE) -> list:
    return con.execute(
        """SELECT m.id, m.hash FROM midias m LEFT JOIN ia_rostos_lidos l ON l.midia_id = m.id AND l.modelo = ?
           WHERE l.midia_id IS NULL AND m.miniatura_status = 'ok' AND m.na_lixeira_em IS NULL
           ORDER BY m.data_local DESC, m.id DESC LIMIT ?""", (ia.ROSTOS["nome"], limite)).fetchall()


def contar(con) -> dict:
    r = con.execute(
        """SELECT COUNT(*) AS total, SUM(CASE WHEN l.midia_id IS NOT NULL THEN 1 ELSE 0 END) AS feitas,
                  SUM(CASE WHEN l.erro IS NOT NULL THEN 1 ELSE 0 END) AS erros
           FROM midias m LEFT JOIN ia_rostos_lidos l ON l.midia_id = m.id AND l.modelo = ?
           WHERE m.miniatura_status = 'ok' AND m.na_lixeira_em IS NULL""", (ia.ROSTOS["nome"],)).fetchone()
    rostos = con.execute("SELECT COUNT(*) FROM rostos").fetchone()[0]
    pessoas = con.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0]
    return {"total": r["total"] or 0, "feitas": r["feitas"] or 0, "erros": r["erros"] or 0,
            "rostos": rostos, "pessoas": pessoas}


def imagem_da_midia(pasta_miniaturas: Path, hash_: str):
    """A prévia (até 1920 px) ou, se não houver, a miniatura de 512 px."""
    from PIL import Image
    from galeria.miniaturas import caminho_miniatura
    for tamanho in ("p", "m"):
        c = caminho_miniatura(pasta_miniaturas, hash_, tamanho)
        if c.exists():
            img = Image.open(c)
            img.load()
            return img
    raise FileNotFoundError("sem prévia nem miniatura")


def ler_rostos(con, config: dict, pasta_miniaturas: Path, progresso=None, parar=None) -> dict:
    """Acha e descreve os rostos das fotos que ainda não foram olhadas. Devolve {fotos, rostos, erros}."""
    resumo = {"fotos": 0, "rostos": 0, "erros": 0}
    if not pendentes(con, 1):
        return resumo
    base = ia.pasta_do_modelo(config, ia.ROSTOS)
    placa = config.get("ia_placa", True) is not False
    detector = Detector(base / "detection" / "model.onnx", placa)
    reconhecedor = Reconhecedor(base / "recognition" / "model.onnx", placa)
    log.info("IA: procurando rostos (%s).", ia.nome_provedor(detector.sessao))
    c = contar(con)
    if progresso is not None:
        progresso.fase, progresso.feitos, progresso.total = "rostos", c["feitas"], c["total"]
    while True:
        lote = pendentes(con)
        if not lote:
            break
        rostos, lidos = [], []
        for r in lote:
            ia.dar_passagem(parar)
            if parar is not None and parar.is_set():
                break
            try:
                img = imagem_da_midia(pasta_miniaturas, r["hash"])
                w, h = img.size
                achados = 0
                for caixa, nota, pontos in detector.detectar(img):
                    x1, y1, x2, y2 = (float(v) for v in caixa)
                    if min(x2 - x1, y2 - y1) < MENOR_LADO:
                        continue
                    v = reconhecedor.vetor(alinhar(img, pontos))
                    x1, y1 = max(0.0, x1), max(0.0, y1)
                    x2, y2 = min(float(w), x2), min(float(h), y2)
                    rostos.append((r["id"], x1 / w, y1 / h, (x2 - x1) / w, (y2 - y1) / h, nota,
                                   v.astype(np.float16).tobytes(), ia.ROSTOS["nome"]))
                    achados += 1
                lidos.append((r["id"], ia.ROSTOS["nome"], achados, None))
                resumo["fotos"] += 1
                resumo["rostos"] += achados
            except Exception as erro:  # noqa: BLE001 (prévia sumiu, imagem estragada...)
                lidos.append((r["id"], ia.ROSTOS["nome"], 0, str(erro)[:300]))
                resumo["erros"] += 1
        if lidos:
            con.execute("BEGIN IMMEDIATE")
            ids = [x[0] for x in lidos]
            con.execute(f"DELETE FROM rostos WHERE manual = 0 AND midia_id IN ({','.join('?' * len(ids))})", ids)
            con.executemany("""INSERT INTO rostos (midia_id, x, y, w, h, nota, vetor, modelo)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", rostos)
            con.executemany("""INSERT INTO ia_rostos_lidos (midia_id, modelo, quantos, erro) VALUES (?, ?, ?, ?)
                               ON CONFLICT (midia_id) DO UPDATE SET modelo = excluded.modelo, quantos = excluded.quantos,
                                   de_perto = 0, erro = excluded.erro, feito_em = datetime('now', 'localtime')""", lidos)
            con.execute("COMMIT")
        if progresso is not None:
            progresso.feitos += len(lidos)
            progresso.atual = f"{progresso.feitos} de {progresso.total}"
        if parar is not None and parar.is_set():
            from galeria.varredura import Interrompido
            raise Interrompido()
    return resumo


# ============================================================================ procurar de novo, de perto (v0.12.0)

NOTA_DE_PERTO = 0.6        # nos pedaços ampliados; abaixo disso, metade do que aparece não é rosto


def _iou(a, b) -> float:
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return w * h / max((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - w * h, 1e-9)


def detectar_de_perto(detector, img, ja: list) -> list:
    """Rostos que passaram na primeira vez (pequenos, de lado, meio tapados): procura na foto inteira com nota menor e em
    4 pedaços ampliados. ja: caixas já conhecidas (x1, y1, x2, y2)."""
    from galeria.detalhes import recortes
    W, H = img.size
    achados = list(detector.detectar(img, NOTA_DE_PERTO))
    pedacos = recortes(img)[:4]
    a, b = pedacos[0].size
    for (x, y), pedaco in zip([(0, 0), (W - a, 0), (0, H - b), (W - a, H - b)], pedacos):
        for caixa, nota, pontos in detector.detectar(pedaco, NOTA_DE_PERTO):
            c = caixa + np.array([x, y, x, y], dtype=np.float32)
            # Rosto cortado pela borda do pedaço: o pedaço vizinho (ou a foto inteira) mostra ele completo.
            if (x and c[0] < x + 3) or (y and c[1] < y + 3) or (x + a < W and c[2] > x + a - 3) or (y + b < H and c[3] > y + b - 3):
                continue
            achados.append((c, nota, pontos + np.array([x, y], dtype=np.float32)))
    novos, caixas = [], list(ja)
    for caixa, nota, pontos in sorted(achados, key=lambda r: -r[1]):
        if min(caixa[2] - caixa[0], caixa[3] - caixa[1]) < MENOR_LADO or any(_iou(caixa, c) > 0.3 for c in caixas):
            continue
        caixas.append(caixa)
        novos.append((caixa, nota, pontos))
    return novos


def _falta_de_perto(con) -> list:
    return con.execute(
        """SELECT m.id, m.hash, l.quantos FROM midias m JOIN ia_rostos_lidos l ON l.midia_id = m.id AND l.modelo = ?
           WHERE l.de_perto = 0 AND l.erro IS NULL AND m.miniatura_status = 'ok' AND m.na_lixeira_em IS NULL AND m.tipo <> 'video'
           ORDER BY m.data_local DESC, m.id DESC""", (ia.ROSTOS["nome"],)).fetchall()


def contar_de_perto(con) -> dict:
    r = con.execute(
        """SELECT COUNT(*), COALESCE(SUM(l.de_perto), 0) FROM midias m JOIN ia_rostos_lidos l ON l.midia_id = m.id AND l.modelo = ?
           WHERE l.erro IS NULL AND m.miniatura_status = 'ok' AND m.na_lixeira_em IS NULL AND m.tipo <> 'video'""",
        (ia.ROSTOS["nome"],)).fetchone()
    return {"total": r[0], "feitas": r[1]}


def ler_de_perto(con, config: dict, pasta_miniaturas: Path, progresso=None, parar=None) -> dict:
    """Só ACRESCENTA rostos: os que já existem (e o que você ensinou sobre eles) não mudam."""
    from galeria import detalhes
    resumo = {"fotos": 0, "rostos": 0, "erros": 0}
    fila = _falta_de_perto(con)
    if not fila:
        return resumo
    # Primeiro as fotos em que é mais provável haver gente.
    rotulos = {r[0]: r[1] > 0 for r in con.execute("SELECT midia_id, quantos FROM ia_rostos_lidos WHERE erro IS NULL")}
    notas = detalhes.prever(con, rotulos, [r["id"] for r in fila]) or {}
    fila.sort(key=lambda r: -notas.get(r["id"], 0.0))
    base = ia.pasta_do_modelo(config, ia.ROSTOS)
    placa = config.get("ia_placa", True) is not False
    detector = Detector(base / "detection" / "model.onnx", placa)
    reconhecedor = Reconhecedor(base / "recognition" / "model.onnx", placa)
    log.info("IA: procurando de perto os rostos que passaram (%s).", ia.nome_provedor(detector.sessao))
    c = contar_de_perto(con)
    if progresso is not None:
        progresso.fase, progresso.feitos, progresso.total = "de_perto", c["feitas"], c["total"]
    for ini in range(0, len(fila), LOTE):
        rostos, lidos = [], []
        for r in fila[ini:ini + LOTE]:
            ia.dar_passagem(parar)
            if parar is not None and parar.is_set():
                break
            try:
                img = imagem_da_midia(pasta_miniaturas, r["hash"]).convert("RGB")
                w, h = img.size
                ja = [(x * w, y * h, (x + lw) * w, (y + lh) * h) for x, y, lw, lh in con.execute(
                    "SELECT x, y, w, h FROM rostos WHERE midia_id = ? AND w > 0", (r["id"],))]
                for caixa, nota, pontos in detectar_de_perto(detector, img, ja):
                    v = reconhecedor.vetor(alinhar(img, pontos))
                    x1, y1 = max(0.0, float(caixa[0])), max(0.0, float(caixa[1]))
                    x2, y2 = min(float(w), float(caixa[2])), min(float(h), float(caixa[3]))
                    rostos.append((r["id"], x1 / w, y1 / h, (x2 - x1) / w, (y2 - y1) / h, float(nota),
                                   v.astype(np.float16).tobytes(), ia.ROSTOS["nome"]))
                resumo["fotos"] += 1
            except Exception:  # noqa: BLE001 (a primeira leitura continua valendo)
                resumo["erros"] += 1
            lidos.append((r["id"],))
        if lidos:
            con.execute("BEGIN IMMEDIATE")
            # (a foto pode ter sido apagada do app enquanto isso)
            con.executemany("""INSERT INTO rostos (midia_id, x, y, w, h, nota, vetor, modelo)
                               SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8 WHERE EXISTS (SELECT 1 FROM midias WHERE id = ?1)""", rostos)
            con.executemany("UPDATE ia_rostos_lidos SET de_perto = 1 WHERE midia_id = ?", lidos)
            con.execute("COMMIT")
            resumo["rostos"] += len(rostos)
        if progresso is not None:
            progresso.feitos += len(lidos)
            progresso.atual = f"{progresso.feitos} de {progresso.total}"
        if parar is not None and parar.is_set():
            from galeria.varredura import Interrompido
            raise Interrompido()
    return resumo


# ============================================================================ juntar os rostos em pessoas

def _vetores(linhas) -> np.ndarray:
    if not linhas:
        return np.zeros((0, 512), dtype=np.float32)
    return np.frombuffer(b"".join(r["vetor"] for r in linhas), dtype=np.float16).reshape(len(linhas), -1).astype(np.float32)


def limiar_aprendido(con) -> float:
    """O quanto um rosto precisa parecer para entrar sozinho, aprendido com as suas respostas.
    Olha só os casos difíceis que você respondeu (semelhança de 0,35 a 0,60) e escolhe o menor corte em que pelo menos
    97% deles eram mesmo a pessoa. Com menos de 20 respostas assim, fica o padrão."""
    donos: dict[int, tuple[list, list]] = {}
    for r in con.execute("SELECT id, pessoa_id, vetor FROM rostos WHERE pessoa_id IS NOT NULL AND modelo != ?", (MANUAL,)):
        d = donos.setdefault(r[1], ([], []))
        d[0].append(r[0])
        d[1].append(r[2])
    respostas = [(r[0], r[1], r[2], True) for r in con.execute(
        "SELECT id, pessoa_id, vetor FROM rostos WHERE manual = 1 AND pessoa_id IS NOT NULL AND modelo != ? ORDER BY id DESC LIMIT 3000",
        (MANUAL,))]
    respostas += [(r[0], r[1], r[2], False) for r in con.execute(
        "SELECT r.id, n.pessoa_id, r.vetor FROM rostos_negados n JOIN rostos r ON r.id = n.rosto_id WHERE r.modelo != ?", (MANUAL,))]
    matrizes = {p: (np.array(d[0]), np.frombuffer(b"".join(d[1]), dtype=np.float16).reshape(len(d[0]), -1).astype(np.float32))
                for p, d in donos.items()}
    notas, certas = [], []
    for rid, pid, vetor, sim in respostas:
        if pid not in matrizes:
            continue
        ids, m = matrizes[pid]
        s = m @ np.frombuffer(vetor, dtype=np.float16).astype(np.float32)
        s[ids == rid] = -1
        nota = float(s.max())
        if 0.35 <= nota <= 0.60:
            notas.append(nota)
            certas.append(sim)
    if len(notas) < 20:
        return LIMIAR
    notas, certas = np.array(notas), np.array(certas)
    for corte in np.arange(0.38, 0.601, 0.01):
        acima = notas >= corte
        if acima.sum() >= 10 and certas[acima].mean() >= 0.97:
            return round(float(corte), 2)
    return max(LIMIAR, 0.55) if not certas.all() else LIMIAR


def agrupar(con, limiar: float | None = None, minimo: int = MINIMO_ROSTOS) -> dict:
    """Põe cada rosto sem pessoa na pessoa mais parecida, ou cria pessoas novas com os que sobram.
    Rostos que você corrigiu (manual = 1) nunca mudam de pessoa."""
    resumo = {"atribuidos": 0, "pessoas_novas": 0}
    if limiar is None:
        limiar = limiar_aprendido(con)
    limiar_grupo = max(limiar, LIMIAR)       # para criar pessoa NOVA, nunca menos que o padrão
    conhecidos = con.execute("SELECT id, pessoa_id, vetor FROM rostos WHERE pessoa_id IS NOT NULL AND modelo != ?",
                             (MANUAL,)).fetchall()
    livres = con.execute("SELECT id, vetor FROM rostos WHERE pessoa_id IS NULL AND manual = 0").fetchall()
    if not livres:
        return resumo
    vc, vl = _vetores(conhecidos), _vetores(livres)
    pessoa_de = np.array([r["pessoa_id"] for r in conhecidos], dtype=np.int64)
    destino: dict[int, int] = {}          # índice do rosto livre -> pessoa

    def para_conhecidos(indices: np.ndarray, matriz: np.ndarray, pessoas: np.ndarray):
        for ini in range(0, len(indices), 1024):
            bloco = indices[ini:ini + 1024]
            notas = vl[bloco] @ matriz.T
            melhor = notas.argmax(axis=1)
            for k, i in enumerate(bloco):
                if notas[k, melhor[k]] >= limiar:
                    destino[int(i)] = int(pessoas[melhor[k]])

    if len(vc):
        para_conhecidos(np.arange(len(vl)), vc, pessoa_de)
    resto = np.array([i for i in range(len(vl)) if i not in destino], dtype=np.int64)
    novas: list[list[int]] = []
    if len(resto) >= minimo:
        # Vizinhos de cada rosto que sobrou (os parecidos o bastante), em blocos para não estourar a memória.
        vizinhos: list[np.ndarray] = []
        for ini in range(0, len(resto), 1024):
            notas = vl[resto[ini:ini + 1024]] @ vl[resto].T
            vizinhos += [np.nonzero(linha >= limiar_grupo)[0] for linha in notas]
        nucleo = np.array([len(v) >= minimo for v in vizinhos])     # inclui ele mesmo
        grupo = np.full(len(resto), -1, dtype=np.int64)
        for semente in np.argsort([-len(v) for v in vizinhos]):
            if not nucleo[semente] or grupo[semente] >= 0:
                continue
            g = len(novas)
            novas.append([])
            fila = [int(semente)]
            grupo[semente] = g
            while fila:
                a = fila.pop()
                novas[g].append(a)
                if not nucleo[a]:
                    continue
                for b in vizinhos[a]:
                    if grupo[b] < 0:
                        grupo[b] = g
                        fila.append(int(b))
    con.execute("BEGIN IMMEDIATE")
    try:
        for membros in novas:
            pid = con.execute("INSERT INTO pessoas DEFAULT VALUES").lastrowid
            resumo["pessoas_novas"] += 1
            for a in membros:
                destino[int(resto[a])] = pid
        # Quem sobrou ainda pode ser parecido com uma pessoa recém-criada.
        if novas:
            ja = np.array(sorted(destino), dtype=np.int64)
            faltam = np.array([i for i in range(len(vl)) if i not in destino], dtype=np.int64)
            if len(faltam) and len(ja):
                para_conhecidos(faltam, vl[ja], np.array([destino[int(i)] for i in ja], dtype=np.int64))
        # (a pessoa pode ter sido juntada com outra enquanto o cálculo rodava: aí o rosto espera a próxima vez)
        con.executemany("""UPDATE rostos SET pessoa_id = ? WHERE id = ? AND pessoa_id IS NULL AND manual = 0
                           AND EXISTS (SELECT 1 FROM pessoas WHERE id = ?)
                           AND NOT EXISTS (SELECT 1 FROM rostos_negados n WHERE n.rosto_id = rostos.id AND n.pessoa_id = ?)""",
                        [(p, livres[i]["id"], p, p) for i, p in destino.items()])
        resumo["atribuidos"] = len(destino)
        limpar_pessoas_vazias(con)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return resumo


LIMIAR_DUVIDA = 0.30       # abaixo de LIMIAR não entra sozinho, mas vale perguntar "é a Ana?"
MANUAL = "manual"          # "a Ana está nesta foto" dito por você onde a IA não achou o rosto (sem vetor, sem caixa)


def _media_dos_maiores(s: np.ndarray, k: int = 3) -> np.ndarray:
    k = min(k, s.shape[1])
    return np.sort(s, axis=1)[:, -k:].mean(axis=1)


def duvidas(con, pessoa_id: int, limite: int = 300) -> list[dict]:
    """Rostos sem pessoa que podem ser desta (os mais parecidos primeiro), menos os que você já disse que não são
    e os que estão no "?"."""
    dela = con.execute("SELECT vetor FROM rostos WHERE pessoa_id = ? AND modelo != ?", (pessoa_id, MANUAL)).fetchall()
    livres = con.execute(
        """SELECT r.id, r.midia_id, r.vetor FROM rostos r JOIN midias m ON m.id = r.midia_id
           WHERE r.pessoa_id IS NULL AND r.manual = 0 AND m.na_lixeira_em IS NULL AND m.trancada = 0
             AND NOT EXISTS (SELECT 1 FROM rostos_negados n WHERE n.rosto_id = r.id AND n.pessoa_id = ?)
             AND NOT EXISTS (SELECT 1 FROM rostos_talvez t WHERE t.rosto_id = r.id AND t.pessoa_id = ?)""",
        (pessoa_id, pessoa_id)).fetchall()
    if not dela or not livres:
        return []
    notas = np.zeros(len(livres), dtype=np.float32)
    vd, vl = _vetores(dela), _vetores(livres)
    for ini in range(0, len(vl), 2048):
        notas[ini:ini + 2048] = (vl[ini:ini + 2048] @ vd.T).max(axis=1)
    return [{"rosto_id": livres[i]["id"], "midia_id": livres[i]["midia_id"]}
            for i in np.argsort(-notas)[:limite] if notas[i] >= LIMIAR_DUVIDA]


def em_duvida(con, pessoa_id: int) -> list[dict]:
    """Os que você marcou com "?" para esta pessoa e ainda não decidiu."""
    return [{"rosto_id": r[0], "midia_id": r[1]} for r in con.execute(
        """SELECT r.id, r.midia_id FROM rostos_talvez t JOIN rostos r ON r.id = t.rosto_id
           WHERE t.pessoa_id = ? AND (r.pessoa_id IS NULL) ORDER BY t.rowid""", (pessoa_id,))]


def responder(con, pessoa_id: int, rosto_id: int, sim: bool | None, talvez: bool = False) -> bool:
    """"É" / "não é" / "?" de um rosto (sim=None desfaz). False se o rosto não existe ou já é de outra pessoa."""
    r = con.execute("SELECT pessoa_id, modelo FROM rostos WHERE id = ?", (rosto_id,)).fetchone()
    if r is None or r[0] not in (None, pessoa_id):
        return False
    con.execute("DELETE FROM rostos_negados WHERE rosto_id = ? AND pessoa_id = ?", (rosto_id, pessoa_id))
    con.execute("DELETE FROM rostos_talvez WHERE rosto_id = ? AND pessoa_id = ?", (rosto_id, pessoa_id))
    if r[1] == MANUAL and not sim:             # só existia porque você disse que a pessoa estava na foto
        con.execute("DELETE FROM rostos WHERE id = ?", (rosto_id,))
        return True
    con.execute("UPDATE rostos SET pessoa_id = ?, manual = ? WHERE id = ?",
                (pessoa_id if sim else None, 1 if sim else 0, rosto_id))
    if talvez:
        con.execute("INSERT INTO rostos_talvez (rosto_id, pessoa_id) VALUES (?, ?)", (rosto_id, pessoa_id))
    elif sim is False:
        con.execute("INSERT INTO rostos_negados (rosto_id, pessoa_id) VALUES (?, ?)", (rosto_id, pessoa_id))
    return True


def marcar_fotos(con, pessoa_id: int, midias: list[int], sim: bool) -> dict:
    """"A Ana está nestas fotos" / "não é a Ana" para fotos inteiras. Em cada foto escolhe o rosto certo:
    o único da foto, ou o mais parecido com ela entre os que não têm nome. Sem rosto que sirva, guarda só que ela
    está na foto (aparece nas fotos dela, mas não ensina). -> {rostos, so_foto, ja, fora}"""
    resumo = {"rostos": 0, "so_foto": 0, "ja": 0, "fora": 0}
    dela = _vetores(con.execute("SELECT vetor FROM rostos WHERE pessoa_id = ? AND modelo != ?", (pessoa_id, MANUAL)).fetchall())
    for m in dict.fromkeys(midias):
        rs = con.execute("""SELECT r.id, r.pessoa_id, r.vetor, r.modelo, p.nome FROM rostos r
                            LEFT JOIN pessoas p ON p.id = r.pessoa_id WHERE r.midia_id = ?""", (m,)).fetchall()
        meus = [r for r in rs if r["pessoa_id"] == pessoa_id]
        if not sim:
            for r in meus:
                responder(con, pessoa_id, r["id"], False)
            resumo["fora"] += bool(meus)
            continue
        if meus:
            con.execute("UPDATE rostos SET manual = 1 WHERE midia_id = ? AND pessoa_id = ?", (m, pessoa_id))
            resumo["ja"] += 1
            continue
        reais = [r for r in rs if r["modelo"] != MANUAL]
        livres = [r for r in reais if not r["nome"]]          # rosto de alguém com nome não muda sozinho de dono
        escolhido = None
        if len(reais) == 1:
            escolhido = reais[0] if livres else None
        elif livres and len(dela):
            notas = _media_dos_maiores(_vetores(livres) @ dela.T)
            k = int(notas.argmax())
            if notas[k] >= 0.2 or len(livres) == 1:
                escolhido = livres[k]
        if escolhido is not None:
            con.execute("DELETE FROM rostos_negados WHERE rosto_id = ? AND pessoa_id = ?", (escolhido["id"], pessoa_id))
            con.execute("DELETE FROM rostos_talvez WHERE rosto_id = ?", (escolhido["id"],))
            con.execute("UPDATE rostos SET pessoa_id = ?, manual = 1 WHERE id = ?", (pessoa_id, escolhido["id"]))
            resumo["rostos"] += 1
        else:
            n = con.execute("""INSERT INTO rostos (midia_id, x, y, w, h, nota, vetor, modelo, pessoa_id, manual)
                               SELECT id, 0, 0, 0, 0, NULL, ?, ?, ?, 1 FROM midias WHERE id = ?""",
                            (np.zeros(512, dtype=np.float16).tobytes(), MANUAL, pessoa_id, m)).rowcount
            resumo["so_foto"] += n
    limpar_pessoas_vazias(con)
    return resumo


# ============================================================================ a mesma pessoa separada em duas

PAR_CENTRO = 0.25          # semelhança entre as "médias" das duas pessoas
PAR_ROSTOS = 0.30          # ou entre os 5 pares de rostos mais parecidos


def pares_parecidos(con, limite: int = 200) -> list[dict]:
    """Pessoas que podem ser a mesma (ângulo diferente, celular na frente do rosto...), as mais parecidas primeiro.
    Só pergunta: nunca junta sozinho. Ficam de fora as removidas da lista, as que você já respondeu, duas com nomes
    diferentes e as que aparecem juntas nas mesmas fotos (aí são duas pessoas)."""
    linhas = con.execute(
        """SELECT r.pessoa_id, r.midia_id, r.vetor FROM rostos r JOIN pessoas p ON p.id = r.pessoa_id
           JOIN midias m ON m.id = r.midia_id
           WHERE p.oculta = 0 AND r.modelo != ? AND m.na_lixeira_em IS NULL AND m.trancada = 0
           ORDER BY r.pessoa_id""", (MANUAL,)).fetchall()
    if not linhas:
        return []
    nomes = {r[0]: r[1] for r in con.execute("SELECT id, nome FROM pessoas")}
    v, dono = _vetores(linhas), np.array([r["pessoa_id"] for r in linhas], dtype=np.int64)
    ps, inicio = np.unique(dono, return_index=True)
    fim = np.append(inicio[1:], len(dono))
    centros = np.stack([v[a:b].mean(axis=0) for a, b in zip(inicio, fim)])
    centros /= np.maximum(np.linalg.norm(centros, axis=1, keepdims=True), 1e-6)
    fotos = [{r["midia_id"] for r in linhas[a:b]} for a, b in zip(inicio, fim)]
    vistos = {(r[0], r[1]) for r in con.execute("SELECT a, b FROM pessoas_diferentes")}
    c = centros @ centros.T
    saida = []
    for i in range(len(ps)):
        for j in range(i + 1, len(ps)):
            a, b = int(ps[i]), int(ps[j])
            if c[i, j] < 0.12 or (a, b) in vistos or (nomes[a] and nomes[b]):
                continue
            juntas = len(fotos[i] & fotos[j])
            if juntas >= 2 or (juntas and min(len(fotos[i]), len(fotos[j])) <= 5):
                continue
            s = (v[inicio[i]:fim[i]] @ v[inicio[j]:fim[j]].T).ravel()
            k = min(5, len(s))
            topo = float(np.partition(s, -k)[-k:].mean())
            if c[i, j] >= PAR_CENTRO or topo >= PAR_ROSTOS:
                saida.append({"a": a, "b": b, "nota": max(float(c[i, j]), topo), "certeza": 0.0 if juntas else min(float(c[i, j]), topo)})
    saida.sort(key=lambda x: -x["nota"])
    return saida[:limite]


def responder_par(con, a: int, b: int, talvez: bool | None) -> None:
    """Guarda "não são a mesma" (False) ou "?" (True); None esquece a resposta."""
    a, b = min(a, b), max(a, b)
    con.execute("DELETE FROM pessoas_diferentes WHERE a = ? AND b = ?", (a, b))
    if talvez is not None:
        con.execute("INSERT INTO pessoas_diferentes (a, b, talvez) VALUES (?, ?, ?)", (a, b, int(talvez)))


CERTEZA_SOZINHA = 0.52     # as "médias" E os rostos mais parecidos acima disso, e nunca vistas na mesma foto


def juntar_sozinha(con) -> list[dict]:
    """Junta as repetidas de que a IA tem certeza e anota no diário (dá para desfazer). As outras continuam em
    "São a mesma?"."""
    import json
    feitas = []
    for _ in range(50):
        par = next((p for p in pares_parecidos(con) if p["certeza"] >= CERTEZA_SOZINHA), None)
        if par is None:
            break
        info = {r[0]: (r[1], r[2]) for r in con.execute(
            "SELECT p.id, p.nome, COUNT(r.id) FROM pessoas p LEFT JOIN rostos r ON r.pessoa_id = p.id WHERE p.id IN (?, ?) GROUP BY p.id",
            (par["a"], par["b"]))}
        fica, sai = sorted((par["a"], par["b"]), key=lambda p: (info[p][0] is None, -info[p][1]))
        con.execute("BEGIN IMMEDIATE")
        try:
            vieram = juntar(con, fica, sai, por_voce=False)
            con.execute("INSERT INTO ia_acoes (tipo, pessoa_id, dados) VALUES ('juntou', ?, ?)",
                        (fica, json.dumps({"rostos": vieram, "nome": info[sai][0], "certeza": round(par["certeza"], 2)})))
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        feitas.append({"fica": fica, "saiu": sai})
    return feitas


def desfazer_acao(con, acao_id: int) -> int | None:
    """Separa o que a IA juntou sozinha e guarda que não são a mesma. Devolve a pessoa que voltou."""
    import json
    a = con.execute("SELECT * FROM ia_acoes WHERE id = ? AND desfeita = 0", (acao_id,)).fetchone()
    if a is None:
        return None
    d = json.loads(a["dados"])
    nova = separar(con, a["pessoa_id"], d["rostos"], d.get("nome"))
    con.execute("UPDATE ia_acoes SET desfeita = 1 WHERE id = ?", (acao_id,))
    if nova:
        responder_par(con, a["pessoa_id"], nova, False)
    return nova


def juntar(con, destino: int, outra: int, por_voce: bool = True) -> list[int]:
    """A outra vem para o destino e some. Devolve os rostos que vieram (para poder separar de novo)."""
    con.execute("UPDATE pessoas SET nome = COALESCE(nome, (SELECT nome FROM pessoas WHERE id = ?)) WHERE id = ?", (outra, destino))
    ids = [r[0] for r in con.execute("SELECT id FROM rostos WHERE pessoa_id = ?", (outra,))]
    con.execute("UPDATE ia_acoes SET pessoa_id = ? WHERE pessoa_id = ?", (destino, outra))
    # Junção feita por você: esses rostos passam a ser "certos" e o agrupamento não os tira mais daí.
    con.execute("UPDATE rostos SET pessoa_id = ?, manual = MAX(manual, ?) WHERE pessoa_id = ?", (destino, int(por_voce), outra))
    # O que você já ensinou sobre a outra continua valendo.
    con.execute("INSERT OR IGNORE INTO rostos_negados (rosto_id, pessoa_id) SELECT rosto_id, ? FROM rostos_negados WHERE pessoa_id = ?",
                (destino, outra))
    con.execute("INSERT OR IGNORE INTO rostos_talvez (rosto_id, pessoa_id) SELECT rosto_id, ? FROM rostos_talvez WHERE pessoa_id = ?",
                (destino, outra))
    for x, y, talvez in con.execute("SELECT a, b, talvez FROM pessoas_diferentes WHERE a = ? OR b = ?", (outra, outra)).fetchall():
        o = y if x == outra else x
        if o != destino:
            con.execute("INSERT OR IGNORE INTO pessoas_diferentes (a, b, talvez) VALUES (?, ?, ?)",
                        (min(o, destino), max(o, destino), talvez))
    con.execute("DELETE FROM pessoas WHERE id = ?", (outra,))
    return ids


def separar(con, pessoa_id: int, rostos: list[int], nome: str | None = None) -> int | None:
    """Desfaz uma junção: esses rostos voltam a ser uma pessoa à parte."""
    nova = con.execute("INSERT INTO pessoas (nome) VALUES (?)", (nome,)).lastrowid
    n = 0
    for r in rostos:
        # (manual = 1: o agrupamento não devolve esses rostos para a pessoa de onde você acabou de tirar)
        n += con.execute("UPDATE rostos SET pessoa_id = ?, manual = 1 WHERE id = ? AND pessoa_id = ?",
                         (nova, r, pessoa_id)).rowcount
    limpar_pessoas_vazias(con)
    return nova if n else None


def melhores(con, pessoa_id: int, n: int = 6) -> list[int]:
    """Os rostos mais nítidos e grandes da pessoa, de fotos diferentes (para comparar)."""
    return [r[0] for r in con.execute(
        """SELECT r.id, MAX(COALESCE(r.nota, 0) * r.w * r.h) AS q FROM rostos r JOIN midias m ON m.id = r.midia_id
           WHERE r.pessoa_id = ? AND r.w > 0 AND m.na_lixeira_em IS NULL AND m.trancada = 0
           GROUP BY r.midia_id ORDER BY q DESC LIMIT ?""", (pessoa_id, n))]


def limpar_pessoas_vazias(con) -> int:
    """Pessoa sem nenhum rosto (depois de juntar ou corrigir) some. Com nome também: o nome não tem foto."""
    return con.execute("DELETE FROM pessoas WHERE NOT EXISTS (SELECT 1 FROM rostos r WHERE r.pessoa_id = pessoas.id)"
                       ).rowcount


# ============================================================================ recorte do rosto (para a tela)

def recorte(pasta_miniaturas: Path, hash_: str, x: float, y: float, w: float, h: float, lado: int = 192):
    """O rosto com uma folga em volta, quadrado, para os círculos da tela."""
    img = imagem_da_midia(pasta_miniaturas, hash_).convert("RGB")
    W, H = img.size
    if not w or not h:                         # pessoa marcada na foto sem rosto: o meio da foto
        x, y, w, h = 0.25, 0.25, 0.5, 0.5
    cx, cy = (x + w / 2) * W, (y + h / 2) * H
    meio = max(w * W, h * H) * 0.8
    meio = max(min(meio, cx, cy, W - cx, H - cy), max(w * W, h * H) / 2, 1)     # quadrado, sem sair da foto se der
    caixa = (int(cx - meio), int(cy - meio), int(cx + meio), int(cy + meio))
    return img.crop(caixa).resize((lado, lado))
