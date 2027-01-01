"""v0.15.0 — Aprimorar fotos com IA: mais resolução, menos granulado e serrilhado, e luz e contraste melhores.

Modelo: Real-ESRGAN "general x4v3" (BSD), 4,7 MB, já vem com o app. Roda no processador; havendo placa de vídeo, o app mede os
dois e fica com o mais rápido. Tudo no PC: nenhuma foto sai daqui.

O que sai: a foto com até 4096 px no lado maior (ou o tamanho original, se já for maior). A IA "desenha" detalhes que não
existiam na foto. Por isso a original nunca muda, parte dela é sempre misturada no resultado, e nos rostos mais ainda.

Ordem: a foto em que você clicou passa na frente de tudo. Com a janela fechada (segundo plano), o app vai aprimorando as outras,
por ordem de chegada: primeiro as que têm menos de 4 mil pixels no lado maior, que são as que mais ganham.
"""

from __future__ import annotations

import json
import logging
import math
import os
import shutil
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from galeria import edicao, organizacao
from galeria.desempenho import DESEMPENHO

log = logging.getLogger(__name__)

VERSAO = 1
MODELO = Path(__file__).parent / "dados" / "aprimorar.onnx"
ESCALA = 4
LADO_ALVO = 4096
ENTRADA_MAX_MP = 3.0               # foto maior entra reduzida: a IA trabalha na estrutura, e o detalhe fino vem da original
BLOCOS, MARGEM = (64, 96, 128, 192, 256, 384), 16
AJUSTE = 1
LIMITE_GB = 20
FOLGA_DISCO = 15 * 1024 ** 3
ESPERA_DEPOIS = 60                 # segundos parado depois de uma foto pedida, antes de voltar às outras
FORMATOS_FORA = ("PNG", "GIF", "SVG", "ICO")     # prints e desenhos: a IA entorta letras


class Cancelado(Exception):
    pass


def caminho(raiz: Path, hash_: str) -> Path:
    return raiz / "aprimoradas" / hash_[:2] / f"{hash_}.jpg"


# ============================================================================ modelo

class _Motor:
    """Abre o modelo uma vez e solta a memória depois de um tempo sem uso."""

    def __init__(self) -> None:
        self.trava = threading.Lock()
        self.sessoes: dict[bool, object] = {}
        self.placa: bool | None = None
        self.usado = 0.0
        self.fios: int | None = None                # quantos núcleos e que tamanho de bloco dão o melhor tempo neste PC
        self.bloco = 256
        self.bloco_placa = 256
        self.placa_testada = False
        self.medidas: dict[str, float] = {}
        self.guardar_em: Path | None = None         # a medição é feita uma vez e fica guardada

    def usar_ajuste(self, fios: int, bloco: int, bloco_placa: int | None = None) -> None:
        """O teste de desempenho já mediu: vale o resultado dele. Com `bloco_placa`, a placa de vídeo ganhou e acertou as contas."""
        with self.trava:
            self.placa_testada = bool(bloco_placa)
            if bloco_placa:
                self.placa, self.bloco_placa = True, bloco_placa
            if bloco in BLOCOS and fios >= 1:
                self.fios, self.bloco = fios, bloco
                self.sessoes = {k: v for k, v in self.sessoes.items() if k == "placa"}

    def _ajustar(self) -> int:
        """Bloco grande demais não cabe no cache do processador e fica lento; núcleo demais disputa a memória. Mede e escolhe."""
        if self.fios is not None:
            return self.fios
        n = os.cpu_count() or 2
        try:
            g = json.loads(self.guardar_em.read_text("utf-8"))
            if g["ajuste"] == AJUSTE and g["nucleos_do_pc"] == n and g["bloco"] in BLOCOS and 1 <= g["fios"] <= n:
                self.fios, self.bloco, self.medidas = g["fios"], g["bloco"], g["medidas"]
                return self.fios
        except (AttributeError, OSError, ValueError, KeyError, TypeError):
            pass
        melhor = None
        for fios in sorted({n, max(1, n // 2)}, reverse=True):
            sessao = self._abrir(False, False, fios)
            for bloco in BLOCOS:
                t = self._tempo(sessao, bloco) / (bloco * bloco / 1e6)      # segundos por megapixel
                self.medidas[f"{fios} núcleos, bloco {bloco}"] = round(t, 1)
                if melhor is None or t < melhor[0]:
                    melhor = (t, fios, bloco)
        _, self.fios, self.bloco = melhor
        log.info("Aprimorar: segundos por megapixel: %s → %s núcleos, bloco %s", self.medidas, self.fios, self.bloco)
        if self.guardar_em is not None:
            try:
                self.guardar_em.write_text(json.dumps({"ajuste": AJUSTE, "nucleos_do_pc": n, "fios": self.fios, "bloco": self.bloco,
                                                       "medidas": self.medidas}, ensure_ascii=False), "utf-8")
            except OSError:
                pass
        return self.fios

    def _abrir(self, placa: bool, devagar: bool, fios: int | None = None):
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.log_severity_level = 3
        if placa:
            o.enable_mem_pattern = False
            o.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            return ort.InferenceSession(str(MODELO), sess_options=o, providers=["DmlExecutionProvider", "CPUExecutionProvider"])
        o.intra_op_num_threads = fios or self._ajustar()
        if devagar:                                 # segundo plano: o modo de desempenho manda
            o.intra_op_num_threads = min(o.intra_op_num_threads, DESEMPENHO.fios())
        return ort.InferenceSession(str(MODELO), sess_options=o, providers=["CPUExecutionProvider"])

    def _tempo(self, sessao, bloco: int = 256) -> float:
        x = np.zeros((1, 3, bloco + 2 * MARGEM, bloco + 2 * MARGEM), dtype=np.float32) + 0.5
        sessao.run(None, {"x": x})                  # a primeira é sempre mais lenta
        t = time.perf_counter()
        y = sessao.run(None, {"x": x})[0]
        if not np.isfinite(y).all() or abs(float(y.mean()) - 0.5) > 0.2:
            return math.inf                         # placa que devolve lixo: não serve
        return time.perf_counter() - t

    def sessao(self, usar_placa: bool, devagar: bool = False):
        import onnxruntime as ort
        with self.trava:
            self.usado = time.time()
            usar_placa = usar_placa or (self.placa_testada and bool(self.placa))
            if usar_placa and self.placa is None and "DmlExecutionProvider" in ort.get_available_providers():
                try:
                    p = self._abrir(True, False)
                    c = self._abrir(False, False)
                    tp, tc = self._tempo(p), self._tempo(c)
                    self.medidas["placa"] = tp
                    self.placa = tp < tc * 0.9
                    log.info("Aprimorar: placa %.2f s, processador %.2f s por bloco → %s", tp, tc, "placa" if self.placa else "processador")
                    self.sessoes["placa" if self.placa else "cpu"] = p if self.placa else c
                except Exception:  # noqa: BLE001
                    log.warning("Aprimorar: a placa de vídeo não abriu o modelo; usando o processador.", exc_info=True)
                    self.placa = False
            if usar_placa and self.placa:
                chave = "placa"
            else:
                chave = f"cpu-{DESEMPENHO.fios()}" if devagar else "cpu"
                self.sessoes = {k: v for k, v in self.sessoes.items() if k in ("placa", "cpu", chave)}
            if chave not in self.sessoes:
                self.sessoes[chave] = self._abrir(chave == "placa", devagar)
            return self.sessoes[chave], ("placa de vídeo" if chave == "placa" else "processador")

    def sem_placa(self) -> None:
        with self.trava:
            self.placa = False
            self.sessoes.pop("placa", None)

    def soltar(self) -> None:
        with self.trava:
            self.sessoes.clear()


MOTOR = _Motor()


def _blocos(w: int, h: int, BLOCO: int) -> list[tuple[int, int, int, int]]:
    return [(x, y, min(BLOCO, w - x), min(BLOCO, h - y)) for y in range(0, h, BLOCO) for x in range(0, w, BLOCO)]


def ampliar(img: Image.Image, sessao, avancar=None, parar=None) -> Image.Image:
    """A foto 4x maior, feita em blocos com sobra dos lados (sem emenda aparente)."""
    BLOCO = MOTOR.bloco_placa if "DmlExecutionProvider" in sessao.get_providers() else MOTOR.bloco
    a = np.asarray(img.convert("RGB"))
    h, w = a.shape[:2]
    cheia = np.pad(a, ((MARGEM, BLOCO + MARGEM), (MARGEM, BLOCO + MARGEM), (0, 0)),
                   mode="symmetric")
    saida = np.empty((h * ESCALA, w * ESCALA, 3), dtype=np.uint8)
    lista = _blocos(w, h, BLOCO)
    lado = BLOCO + 2 * MARGEM
    for i, (x, y, bw, bh) in enumerate(lista):
        if parar is not None and parar.is_set():
            raise Cancelado()
        peca = cheia[y:y + lado, x:x + lado].astype(np.float32).transpose(2, 0, 1)[None] / 255
        r = sessao.run(None, {"x": peca})[0][0]
        m = MARGEM * ESCALA
        r = r[:, m:m + bh * ESCALA, m:m + bw * ESCALA].transpose(1, 2, 0)
        saida[y * ESCALA:(y + bh) * ESCALA, x * ESCALA:(x + bw) * ESCALA] = np.clip(r * 255 + 0.5, 0, 255).astype(np.uint8)
        if avancar:
            avancar((i + 1) / len(lista))
    return Image.fromarray(saida)


def tamanho_final(w: int, h: int) -> tuple[int, int]:
    maior = max(w, h)
    k = min(ESCALA, max(1.0, LADO_ALVO / maior))
    return max(1, round(w * k)), max(1, round(h * k))


def aprimorar(img: Image.Image, rostos: list[tuple[float, float, float, float]], sessao, avancar=None, parar=None) -> Image.Image:
    img = img.convert("RGB")
    W, H = tamanho_final(*img.size)
    mp = img.width * img.height / 1e6
    entrada = img
    if mp > ENTRADA_MAX_MP:
        k = math.sqrt(ENTRADA_MAX_MP / mp)
        entrada = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.Resampling.LANCZOS)
    nova = ampliar(entrada, sessao, avancar, parar).resize((W, H), Image.Resampling.LANCZOS)
    base = img if img.size == (W, H) else img.resize((W, H), Image.Resampling.LANCZOS)
    # Quanto da IA entra: foto pequena ganha mais; na que já é grande, o detalhe de verdade está na original.
    ganho = W / img.width
    forca = 0.55 + 0.27 * min(1.0, (ganho - 1) / 1.0)
    mascara = Image.new("L", (max(1, W // 8), max(1, H // 8)), round(forca * 255))
    if rostos:
        d = ImageDraw.Draw(mascara)
        mw, mh = mascara.size
        for x, y, w, h in rostos:
            d.ellipse(((x - w * .15) * mw, (y - h * .15) * mh, (x + w * 1.15) * mw, (y + h * 1.15) * mh), fill=round(min(forca, 0.5) * 255))
        mascara = mascara.filter(ImageFilter.GaussianBlur(max(1, mw / 150)))
    final = Image.composite(nova, base, mascara.resize((W, H), Image.Resampling.BILINEAR))
    return edicao.tons(final, {"melhorar": 0.4}, {**edicao.medir(img), "escura": False, "ganho": [1.0, 1.0, 1.0]})


# ============================================================================ vale a pena?

NITIDEZ_MINIMA = 0.38      # medido em fotos reais: borradas dão 0,30 ou menos; nítidas, 0,48 ou mais


def nitidez(img: Image.Image) -> float:
    """0 = toda borrada, 1 = bem nítida. Borra a foto de propósito e vê quanto detalhe se perde: foto que já era borrada não perde
    quase nada. Olha por pedaços e fica com os melhores: fundo desfocado atrás de uma pessoa nítida não conta como borrada."""
    def media(a, k: int, eixo: int):
        soma = np.cumsum(np.pad(a, [(k // 2 + 1, k // 2) if e == eixo else (0, 0) for e in (0, 1)], mode="edge"), axis=eixo, dtype=np.float64)
        n = a.shape[eixo]
        return (np.take(soma, range(k, n + k), axis=eixo) - np.take(soma, range(0, n), axis=eixo)) / k

    g = img.convert("L")
    g.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
    a = media(media(np.asarray(g, dtype=np.float32), 3, 0), 3, 1)                  # o granulado não é detalhe
    notas = []
    for eixo in (0, 1):
        b = media(a, 9, eixo)
        da, db = np.abs(np.diff(a, axis=eixo)), np.abs(np.diff(b, axis=eixo))
        perdido = np.maximum(0, da - db)
        h, w = da.shape
        for y in range(6):
            for x in range(6):
                p = (slice(h * y // 6, h * (y + 1) // 6), slice(w * x // 6, w * (x + 1) // 6))
                total = float(da[p].mean())
                if total > 0.25:                               # céu, parede lisa: não diz nada
                    notas.append((total, float(perdido[p].mean()) / total))
    fortes = [n for t, n in notas if t > 0.8]                  # borrada demais quase não tem pedaço forte: vale o que houver
    usar = fortes if len(fortes) >= 4 else [n for _, n in notas]
    return float(np.percentile(usar, 80)) if len(usar) >= 4 else 1.0


def aviso(img: Image.Image, largura: int, altura: int) -> str | None:
    if max(largura or 0, altura or 0) < 400:
        return "Qualidade muito baixa"
    return "Foto borrada" if nitidez(img) < NITIDEZ_MINIMA else None


# ============================================================================ banco e fila

def pendentes(con, unidades: list[int], limite: int = 20) -> list:
    """As próximas do segundo plano: já lidas pela IA, sem texto (a IA entorta letras), por ordem de chegada."""
    if not unidades:
        return []
    return con.execute(
        f"""SELECT m.* FROM midias m WHERE {organizacao.BASE} AND {organizacao.SEM_LIXEIRA} AND m.tipo = 'foto'
              AND m.largura >= 160 AND m.altura >= 160 AND COALESCE(m.formato, '') NOT IN ({','.join('?' * len(FORMATOS_FORA))})
              AND EXISTS (SELECT 1 FROM ia_vetores v WHERE v.midia_id = m.id AND v.vetor IS NOT NULL)
              AND NOT EXISTS (SELECT 1 FROM textos t WHERE t.midia_id = m.id AND length(t.texto) >= 25)
              AND NOT EXISTS (SELECT 1 FROM aprimoradas p WHERE p.midia_id = m.id AND p.versao >= ?)
              AND EXISTS (SELECT 1 FROM arquivos a WHERE a.midia_id = m.id AND a.status = 'ok'
                          AND a.unidade_id IN ({','.join('?' * len(unidades))}))
            ORDER BY MAX(m.largura, m.altura) >= ?, m.id LIMIT ?""",
        (*FORMATOS_FORA, VERSAO, *unidades, LADO_ALVO - 96, limite)).fetchall()


def contar(con) -> dict:
    r = con.execute("SELECT COUNT(*), COALESCE(SUM(bytes), 0), COALESCE(SUM(pedida), 0), AVG(segundos) FROM aprimoradas WHERE erro IS NULL").fetchone()
    falta = con.execute(
        f"""SELECT COUNT(*) FROM midias m WHERE {organizacao.BASE} AND {organizacao.SEM_LIXEIRA} AND m.tipo = 'foto'
              AND m.largura >= 160 AND m.altura >= 160 AND COALESCE(m.formato, '') NOT IN ({','.join('?' * len(FORMATOS_FORA))})
              AND NOT EXISTS (SELECT 1 FROM textos t WHERE t.midia_id = m.id AND length(t.texto) >= 25)
              AND NOT EXISTS (SELECT 1 FROM aprimoradas p WHERE p.midia_id = m.id AND p.versao >= ?)""", (*FORMATOS_FORA, VERSAO)).fetchone()[0]
    return {"feitas": r[0], "bytes": r[1], "pedidas": r[2], "segundos": r[3], "faltam": falta}


def fazer(con, raiz: Path, m, original: str, exiftool, usar_placa: bool, pedida: bool, avancar=None, parar=None) -> dict:
    """Aprimora uma foto e guarda. A original só é lida."""
    from galeria.miniaturas import FORMATOS_RAW, _para_srgb, abrir_imagem
    from PIL import ImageOps
    t = time.time()
    if (m["formato"] or "").upper() in FORMATOS_RAW:
        img = abrir_imagem(original, m["formato"], m["orientacao"], exiftool)
    else:
        with Image.open(original) as f:
            f.load()
            img = ImageOps.exif_transpose(f)
    img = _para_srgb(img)
    rostos = [tuple(r) for r in con.execute("SELECT x, y, w, h FROM rostos WHERE midia_id = ?", (m["id"],))]
    sessao, onde = MOTOR.sessao(usar_placa, devagar=not pedida)
    try:
        nova = aprimorar(img, rostos, sessao, avancar, parar)
    except Cancelado:
        raise
    except Exception:  # noqa: BLE001 (placa sem memória, driver...: tenta no processador)
        if onde != "placa de vídeo":
            raise
        log.warning("Aprimorar: a placa de vídeo falhou; usando o processador.", exc_info=True)
        MOTOR.sem_placa()
        sessao, onde = MOTOR.sessao(False, devagar=not pedida)
        nova = aprimorar(img, rostos, sessao, avancar, parar)
    destino = caminho(raiz, m["hash"])
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(f".{threading.get_ident()}.tmp")
    try:
        nova.save(tmp, "JPEG", quality=90, subsampling=0 if max(nova.size) < 3000 else 2)
        os.replace(tmp, destino)
    finally:
        tmp.unlink(missing_ok=True)
    dados = {"largura": nova.width, "altura": nova.height, "bytes": destino.stat().st_size, "segundos": round(time.time() - t, 1), "onde": onde}
    _anotar(con, m["id"], pedida, **dados)
    return dados


def _anotar(con, midia_id: int, pedida: bool, largura=None, altura=None, bytes=0, segundos=None, onde=None, erro=None) -> None:
    con.execute("""INSERT INTO aprimoradas (midia_id, versao, largura, altura, bytes, segundos, onde, pedida, erro)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (midia_id) DO UPDATE SET versao = excluded.versao, largura = excluded.largura, altura = excluded.altura,
                     bytes = excluded.bytes, segundos = excluded.segundos, onde = excluded.onde, erro = excluded.erro,
                     pedida = MAX(pedida, excluded.pedida), feita_em = datetime('now', 'localtime')""",
                (midia_id, VERSAO, largura, altura, bytes, segundos, onde, int(pedida), erro))


def cabe(con, raiz: Path, limite_gb: float) -> bool:
    usado = con.execute("SELECT COALESCE(SUM(bytes), 0) FROM aprimoradas").fetchone()[0]
    return usado < limite_gb * 1024 ** 3 and shutil.disk_usage(raiz).free > FOLGA_DISCO


def em_segundo_plano(con, config: dict, raiz: Path, caminho_de, unidades: list[int], exiftool, progresso, parar) -> dict:
    """Uma foto depois da outra, até acabar, encher o espaço combinado ou alguém pedir a vez. `parar` é conferido a cada bloco."""
    resumo = {"feitas": 0, "erros": 0, "cheio": False}
    vistos: set[int] = set()
    falta = None
    while not parar.is_set():
        fila = [m for m in pendentes(con, unidades, 20 + len(vistos)) if m["id"] not in vistos]
        if not fila:
            break
        if falta is None:
            falta = contar(con)["faltam"]
        for m in fila:
            if parar.is_set():
                break
            if not cabe(con, raiz, float(config.get("aprimorar_gb") or LIMITE_GB)):
                resumo["cheio"] = True
                return resumo
            vistos.add(m["id"])
            progresso.fase, progresso.feitos, progresso.total, progresso.atual = "aprimorar", resumo["feitas"], falta, m["nome_original"]
            original = caminho_de(con, m["id"])
            if not original:
                continue
            try:
                fazer(con, raiz, m, original, exiftool, config.get("ia_placa", True) is not False, False, parar=parar)
                resumo["feitas"] += 1
            except Cancelado:
                return resumo
            except Exception as erro:  # noqa: BLE001 (uma foto estragada não para as outras)
                log.warning("Aprimorar: não deu com a mídia %s: %s", m["id"], erro)
                _anotar(con, m["id"], False, erro=str(erro)[:300])
                resumo["erros"] += 1
    return resumo


class Pedidos:
    """As fotos em que você clicou. Uma de cada vez, a última pedida primeiro; enquanto houver, o resto do app espera."""

    def __init__(self, abrir_con, raiz: Path, caminho_de, config_de, exiftool, focar) -> None:
        self.abrir_con, self.raiz, self.caminho_de, self.config_de, self.exiftool, self.focar = (
            abrir_con, raiz, caminho_de, config_de, exiftool, focar)
        self.trava = threading.Lock()
        self.fila: list[int] = []
        self.estados: dict[int, dict] = {}
        self.atual: int | None = None
        self.parar_atual = threading.Event()
        self.fechando = False
        self.fio: threading.Thread | None = None

    def pedir(self, midia_id: int) -> dict:
        with self.trava:
            if self.atual != midia_id:
                if midia_id in self.fila:
                    self.fila.remove(midia_id)
                self.fila.append(midia_id)
                self.estados[midia_id] = {"fase": "fila", "fracao": 0.0}
                while len(self.fila) > 30:
                    self.estados.pop(self.fila.pop(0), None)
            self.focar(True)
            if self.fio is None or not self.fio.is_alive():
                self.fio = threading.Thread(target=self._trabalhar, name="aprimorar", daemon=True)
                self.fio.start()
        return self.estado(midia_id)

    def cancelar(self, midia_id: int) -> None:
        with self.trava:
            if midia_id in self.fila:
                self.fila.remove(midia_id)
                self.estados.pop(midia_id, None)
            if self.atual == midia_id:
                self.parar_atual.set()

    def estado(self, midia_id: int) -> dict:
        return dict(self.estados.get(midia_id) or {"fase": "nada", "fracao": 0.0})

    def encerrar(self) -> None:
        self.fechando = True
        self.parar_atual.set()
        if self.fio is not None:
            self.fio.join(timeout=10)

    def _trabalhar(self) -> None:
        con = self.abrir_con()
        try:
            while True:
                with self.trava:
                    if self.fechando or not self.fila:
                        self.fio = None
                        self.atual = None
                        self.focar(False)
                        return
                    i = self.atual = self.fila.pop()
                    self.parar_atual.clear()
                    e = self.estados[i] = {"fase": "trabalhando", "fracao": 0.0}
                try:
                    m = con.execute("SELECT * FROM midias WHERE id = ?", (i,)).fetchone()
                    original = m and self.caminho_de(con, i)
                    if not original:
                        raise ValueError("A foto original não está acessível (o HD está conectado?).")
                    config = self.config_de()
                    r = fazer(con, self.raiz, m, original, self.exiftool, config.get("ia_placa", True) is not False, True,
                              avancar=lambda f, e=e: e.update(fracao=f), parar=self.parar_atual)
                    self.estados[i] = {"fase": "pronta", "fracao": 1.0, **r}
                except Cancelado:
                    self.estados.pop(i, None)
                except Exception as erro:  # noqa: BLE001
                    log.warning("Aprimorar: não deu com a mídia %s", i, exc_info=True)
                    self.estados[i] = {"fase": "erro", "fracao": 0.0, "erro": str(erro)}
                while len(self.estados) > 200:
                    self.estados.pop(next(iter(self.estados)))
        finally:
            con.close()


def apagar(con, raiz: Path, midia_id: int | None = None) -> int:
    """Apaga a versão aprimorada de uma foto, ou de todas (a original continua)."""
    if midia_id is not None:
        m = con.execute("SELECT hash FROM midias WHERE id = ?", (midia_id,)).fetchone()
        if m:
            caminho(raiz, m["hash"]).unlink(missing_ok=True)
        return con.execute("DELETE FROM aprimoradas WHERE midia_id = ?", (midia_id,)).rowcount
    shutil.rmtree(raiz / "aprimoradas", ignore_errors=True)
    return con.execute("DELETE FROM aprimoradas").rowcount
