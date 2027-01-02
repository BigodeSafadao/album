"""Etapa 7 — Inteligência artificial, tudo no próprio PC (nenhuma foto sai do computador).

7.1: **busca por texto** ("praia", "bolo de aniversário", "cachorro na neve") e **fotos parecidas**.
Usa o mesmo modelo do Immich (Regra 14: o modelo, não o código): SigLIP 2 (ViT-B-16), que entende
português. Cada foto vira um "vetor" (768 números) que descreve o que aparece nela; o texto da busca vira
um vetor do mesmo tipo, e as fotos mais próximas são as respostas.

- Regra 13: a IA é opcional (Ferramentas → Inteligência artificial). Sem ela o app funciona igual.
- Os modelos (~1,5 GB) são baixados uma vez do Hugging Face (repositório do Immich) e conferidos pelo
  SHA-256. Ficam na pasta escolhida (padrão: D:\\AppFotos\\modelos).
- Roda na placa de vídeo pelo DirectML (qualquer placa no Windows); sem ela, pelo processador.
- Lê a miniatura (512 px) que o app já gerou: não precisa do HD das fotos conectado.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import string
import threading
import time
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from galeria.externos import RAIZ_PROJETO

from galeria.desempenho import DESEMPENHO

log = logging.getLogger(__name__)

URL_HF = "https://huggingface.co"
CLIP = {
    "nome": "ViT-B-16-SigLIP2__webli",
    "repo": "immich-app/ViT-B-16-SigLIP2__webli",
    "arquivos": ["config.json", "visual/model.onnx", "visual/preprocess_cfg.json", "textual/model.onnx",
                 "textual/tokenizer.json", "textual/tokenizer_config.json", "textual/special_tokens_map.json"],
    "bytes": 1_535_000_000,   # aproximado, só para mostrar antes de baixar
}
# v0.13.0 — "IA reforçada": o SigLIP 2 grande (Google, licença Apache 2.0; 428 milhões de parâmetros só na parte que vê,
# contra 93 do de cima) e foto de 384 px. Roda DEPOIS do outro e as notas dos dois são somadas. Em português, acerto da
# busca medido pelo Immich: 81,7% contra 77,5%. ~4,6 GB no disco e ~10x mais demorado por foto.
CLIP2 = {
    "nome": "ViT-SO400M-16-SigLIP2-384__webli",
    "repo": "immich-app/ViT-SO400M-16-SigLIP2-384__webli",
    "arquivos": ["config.json", "visual/model.onnx", "visual/preprocess_cfg.json", "textual/model.onnx",
                 "textual/text.token_embedding.weight", "textual/tokenizer.json", "textual/tokenizer_config.json",
                 "textual/special_tokens_map.json"],
    "pasta_toda": "textual/",          # os pesos da parte de texto vêm em centenas de arquivos soltos
    "tabela": "ia_vetores2",
    "bytes": 4_600_000_000,
}
# Etapa 7.2 — rostos: o mesmo par do Immich (InsightFace "buffalo_l"): SCRFD acha os rostos, ArcFace os compara.
ROSTOS = {
    "nome": "buffalo_l",
    "repo": "immich-app/buffalo_l",
    "arquivos": ["detection/model.onnx", "recognition/model.onnx"],
    "bytes": 191_307_687,
}


# Etapa 7.3 — texto dentro das fotos: os modelos PP-OCRv5 do PaddleOCR (os mesmos que o Immich usa): um acha as
# linhas de texto, o outro (versão "latin", que conhece acentos do português) lê cada linha. ~13 MB juntos.
TEXTO_DET = {
    "nome": "PP-OCRv5_mobile_det",
    "repo": "PaddlePaddle/PP-OCRv5_mobile_det_onnx",
    "arquivos": ["inference.onnx", "inference.yml"],
    "bytes": 4_827_421,
}
TEXTO_REC = {
    "nome": "latin_PP-OCRv5_mobile_rec",
    "repo": "PaddlePaddle/latin_PP-OCRv5_mobile_rec_onnx",
    "arquivos": ["inference.onnx", "inference.yml"],
    "bytes": 8_048_840,
}


def texto_ligado(config: dict) -> bool:
    return config.get("ia_texto", True) is not False


def texto_pronto(config: dict) -> bool:
    return modelo_pronto(config, TEXTO_DET) and modelo_pronto(config, TEXTO_REC)


def memoria_gb() -> float:
    """Memória do PC (0 se não der para saber)."""
    try:
        if os.name == "nt":
            import ctypes

            class Estado(ctypes.Structure):
                _fields_ = [("tamanho", ctypes.c_ulong), ("uso", ctypes.c_ulong)] + [
                    (n, ctypes.c_ulonglong) for n in ("total", "livre", "tp", "lp", "tv", "lv", "le")]
            e = Estado()
            e.tamanho = ctypes.sizeof(Estado)
            return e.total / 1e9 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e)) else 0.0
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    except Exception:  # noqa: BLE001
        return 0.0


def reforco_ligado(config: dict) -> bool:
    """Sem você escolher: liga sozinha em PC com 14 GB de memória ou mais (o modelo grande ocupa ~4 GB ao buscar)."""
    escolha = config.get("ia_reforco")
    return bool(escolha) if escolha is not None else memoria_gb() >= 14


def reforco_pronto(config: dict) -> bool:
    return reforco_ligado(config) and modelo_pronto(config, CLIP2)


def modelos_necessarios(config: dict) -> list[dict]:
    return ([CLIP] + ([ROSTOS] if config.get("ia_rostos", True) is not False else [])
            + ([TEXTO_DET, TEXTO_REC] if texto_ligado(config) else []))
LOTE = 32                     # fotos gravadas por vez
# Busca: no máximo 300 respostas; ficam as que estão a até FAIXA_TEXTO da melhor (as outras já não têm a ver).
# Calibrado para o SigLIP 2 (nota = cosseno). Parecidas: a partir de 0,55 (fotos da mesma cena/assunto).
MAX_RESULTADOS = 300
MIN_RESULTADOS = 30
FAIXA_TEXTO = 0.10
MAX_PARECIDAS = 150
MINIMO_PARECIDA = 0.55


# Busca por texto (v0.7.6). No SigLIP as notas de "tem a ver" e "não tem a ver" ficam muito perto (diferença de uns
# 0,05), então um corte fixo pega quase tudo. Agora o corte olha a BIBLIOTECA inteira: quanto a foto se destaca da
# média das notas de todas as fotos para aquela busca (em desvios: z = (nota - média) / desvio). Fica só o que se
# destaca de verdade, e no máximo FAIXA abaixo da melhor. Os números vieram de calibrar com as fotos do Wesley
# ("espelho", "banheiro", "biquíni", "praia") e dá para ajustar em configuracoes.json -> "ia_busca".
# Calibrado nas fotos do Wesley (1.711): em inglês as fotos certas se destacam ~35% mais (z médio do top 10: 4,1
# contra 3,1 em português) — por isso a busca é traduzida antes (galeria/traducao.py).
# Duas réguas (medido: "moto" tem 140 fotos certas até z 2,2; "girafa", que não existe, só lixo abaixo de z 3):
# - busca FORTE (a melhor foto tem nota >= "forte": a coisa claramente está nas fotos): z 2,0 e até 0,032 da melhor;
# - busca FRACA (nada se destaca de verdade): z 3,0 e até 0,035 da melhor.
AJUSTE_BUSCA = {
    "forte": 0.11,             # nota da melhor foto a partir da qual a busca é "forte"
    "z_forte": 2.0,
    "faixa_forte": 0.032,
    "z": 3.0,                  # busca fraca: quanto a foto precisa se destacar da média da biblioteca
    "faixa": 0.035,            # e não ficar mais que isso abaixo da melhor
    "minimo": 0,               # sempre mostrar pelo menos estas (0 = só as que passam)
    "frases": ["a photo of a {}", "{}"],      # a busca (em inglês) vira estas frases; o vetor é a média
    "frases_pt": ["{}", "uma foto de {}"],    # para o que o dicionário não sabe traduzir
    "traduzir": True,
}


# As sugestões da tela Explorar (iguais às de Explorar.svelte): a IA já deixa prontas, para abrirem na hora.
SUGESTOES = ["praia", "festa de aniversário com bolo", "cachorro", "gato", "pôr do sol", "prato de comida", "árvore de natal",
             "carro", "montanha", "neve", "bebê", "selfie", "documento de papel", "captura de tela de celular", "flores",
             "cidade à noite"]


# Nota que a melhor foto precisa ter para a coleção existir. Nas fotos do Wesley: moto 0,136, academia 0,140, formatura
# 0,150; coisas que não existem nelas ficam abaixo de 0,10 (girafa 0,075, cavalo 0,097).
NOTA_COLECAO = 0.105
# Coleções que a IA monta sozinha em Explorar: (nome, o que procurar). Só aparecem as que têm fotos de verdade.
COLECOES = [
    ("Praia", "praia"), ("Aniversários", "festa de aniversário com bolo"), ("Cachorros", "cachorro"), ("Gatos", "gato"),
    ("Pôr do sol", "pôr do sol"), ("Comida", "prato de comida"), ("Natal", "árvore de natal"), ("Carros", "carro"),
    ("Motos", "motocicleta"), ("Montanhas", "montanha"), ("Bebês", "bebê"), ("Selfies", "selfie"), ("Flores", "flores"),
    ("Piscina", "piscina"), ("Cachoeira", "cachoeira"), ("Churrasco", "churrasco"), ("Academia", "academia"),
    ("Shows", "show de música"), ("Casamentos", "casamento"), ("Formaturas", "formatura"), ("Crianças", "criança"),
    ("Futebol", "futebol"), ("Restaurantes", "restaurante"), ("Igreja", "igreja"), ("Fogos", "fogos de artifício"),
    ("Cavalos", "cavalo"), ("Pássaros", "pássaro"), ("Tatuagens", "tatuagem"), ("Viagens de avião", "avião"),
    ("Cidade à noite", "cidade à noite"),
]


def ajuste_busca(config: dict) -> dict:
    a = dict(AJUSTE_BUSCA)
    extra = config.get("ia_busca")
    if isinstance(extra, dict):
        for k in a:
            if k in extra:
                a[k] = extra[k]
    for k in ("frases", "frases_pt"):
        if not isinstance(a[k], list) or not a[k] or not all(isinstance(f, str) and "{}" in f for f in a[k]):
            a[k] = list(AJUSTE_BUSCA[k])
    return a


class NaoGuardada(Exception):
    """A busca ainda não está guardada e o modelo de texto está fechado."""


def vetor_da_busca(config: dict, texto: str, ajuste: dict, buscador=None, so_rapido: bool = False):
    """-> (vetor, como a IA entendeu). Traduz para o inglês; se sobrar palavra sem tradução, junta com o português.
    so_rapido: se precisar abrir o modelo de texto, levanta NaoGuardada em vez de esperar."""
    b = buscador or BUSCADOR
    from galeria.traducao import traduzir
    ingles, tudo = traduzir(texto) if ajuste.get("traduzir", True) else (texto, False)
    if not ingles or ingles.lower() == texto.lower():
        return b.vetor_busca(config, texto, ajuste["frases_pt"], so_rapido), texto
    v_en = b.vetor_busca(config, ingles, ajuste["frases"], so_rapido)
    if tudo:
        return v_en, ingles
    v_pt = b.vetor_busca(config, texto, ajuste["frases_pt"], so_rapido)
    return _normalizar(v_en + v_pt), ingles


def cortar_busca(ids, notas, ajuste: dict, maximo: int = 300, melhor_inteira: float | None = None, dentro=None) -> list[int]:
    """Ids (melhor primeiro) que se destacam da biblioteca para esta busca. ids/notas: TODAS as fotos.
    melhor_inteira: a maior nota sem contar as partes (é ela que diz se a busca é "forte").
    dentro: máscara de quem pode sair no resultado. O que é "se destacar" continua medido pela biblioteca inteira."""
    import numpy as np
    if not len(ids):
        return []
    notas = np.asarray(notas, dtype=np.float32)
    media, desvio = float(notas.mean()), float(notas.std()) or 1e-6
    if dentro is not None:
        ids, notas = np.asarray(ids)[dentro], notas[dentro]
        if not len(ids):
            return []
    ordem = np.argsort(-notas)
    melhor = float(notas[ordem[0]])
    if (melhor if melhor_inteira is None else melhor_inteira) >= float(ajuste.get("forte", 9)):
        linha = max(media + float(ajuste["z_forte"]) * desvio, melhor - float(ajuste["faixa_forte"]))
    else:
        linha = max(media + float(ajuste["z"]) * desvio, melhor - float(ajuste["faixa"]))
    saida = []
    for k, i in enumerate(ordem[:maximo]):
        if notas[i] >= linha or k < int(ajuste["minimo"]):
            saida.append(int(ids[i]))
        else:
            break
    return saida


def cortar(prox: list[tuple[int, float]], faixa: float, minimo: int) -> list[int]:
    if not prox:
        return []
    melhor = prox[0][1]
    return [i for k, (i, nota) in enumerate(prox) if k < minimo or nota >= melhor - faixa]


def pasta_modelos(config: dict) -> Path:
    escolhida = (config.get("pasta_modelos") or "").strip()
    return Path(escolhida) if escolhida else RAIZ_PROJETO / "modelos"


def pasta_do_modelo(config: dict, modelo: dict = CLIP) -> Path:
    return pasta_modelos(config) / modelo["nome"]


def modelo_pronto(config: dict, modelo: dict = CLIP) -> bool:
    base = pasta_do_modelo(config, modelo)
    return all((base / a).is_file() for a in modelo["arquivos"]) and (base / ".completo").is_file()


# ============================================================================ download

class Cancelado(Exception):
    pass


@dataclass
class Download:
    rodando: bool = False
    fase: str = "parado"          # parado | baixando | conferindo | pronto | cancelado | erro
    bytes_feitos: int = 0
    bytes_total: int = 0
    atual: str = ""
    mensagem: str = ""
    inicio: float = 0.0
    parar: threading.Event = field(default_factory=threading.Event)

    def como_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "parar"}
        passou = time.time() - self.inicio if self.inicio else 0
        d["restante"] = (round(passou / self.bytes_feitos * (self.bytes_total - self.bytes_feitos))
                         if self.rodando and self.bytes_feitos > 2_000_000 and passou > 3 else None)
        return d


def _abrir(url: str, inicio: int = 0, timeout: float = 30):
    pedido = urllib.request.Request(url, headers={"User-Agent": "Album-AppFotos/1.0"})
    if inicio:
        pedido.add_header("Range", f"bytes={inicio}-")
    return urllib.request.urlopen(pedido, timeout=timeout)


def lista_do_repositorio(modelo: dict = CLIP, url_base: str = URL_HF) -> dict[str, dict]:
    """Tamanho e SHA-256 de cada arquivo (a API do Hugging Face informa)."""
    with _abrir(f"{url_base}/api/models/{modelo['repo']}/tree/main?recursive=true") as r:
        itens = json.loads(r.read().decode("utf-8"))
    saida = {}
    for it in itens:
        caminho = it.get("path") or ""
        pasta = modelo.get("pasta_toda")
        if it.get("type") == "file" and (caminho in modelo["arquivos"] or (
                pasta and caminho.startswith(pasta) and "/" not in caminho[len(pasta):])):
            lfs = it.get("lfs") or {}
            saida[it["path"]] = {"tamanho": int(lfs.get("size") or it.get("size") or 0), "sha256": lfs.get("oid")}
    faltam = [a for a in modelo["arquivos"] if a not in saida]
    if faltam:
        raise OSError(f"O repositório do modelo mudou (faltam {', '.join(faltam)}).")
    return saida


def _sha256(caminho: Path, parar: threading.Event) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(4 * 1024 * 1024), b""):
            if parar.is_set():
                raise Cancelado()
            h.update(bloco)
    return h.hexdigest()


def baixar(config: dict, estado: Download, modelos=(None,), url_base: str = URL_HF) -> None:
    """Baixa o que falta dos modelos (continua de onde parou, se a internet cair) e confere cada arquivo."""
    if isinstance(modelos, dict):
        modelos = (modelos,)
    modelos = [m or CLIP for m in modelos]
    listas = []
    for modelo in modelos:
        base = pasta_do_modelo(config, modelo)
        base.mkdir(parents=True, exist_ok=True)
        listas.append((modelo, base, lista_do_repositorio(modelo, url_base)))

    def ja_tem(base, a, x):
        if (base / a).is_file():
            return min((base / a).stat().st_size, x["tamanho"])
        p = base / (a + ".parcial")
        return p.stat().st_size if p.is_file() else 0
    estado.bytes_total = sum(x["tamanho"] for _, _, lista in listas for x in lista.values())
    estado.bytes_feitos = sum(ja_tem(base, a, x) for _, base, lista in listas for a, x in lista.items())
    for modelo, base, lista in listas:
        if modelo_pronto(config, modelo):
            continue
        (base / ".completo").unlink(missing_ok=True)
        for nome, info in lista.items():
            _baixar_arquivo(modelo, base, nome, info, estado, url_base)
        (base / ".completo").write_text(json.dumps({k: v["sha256"] for k, v in lista.items()}), encoding="utf-8")


def _baixar_arquivo(modelo: dict, base: Path, nome: str, info: dict, estado: Download, url_base: str) -> None:
    destino = base / nome
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.is_file() and destino.stat().st_size == info["tamanho"]:
        return
    estado.atual = nome
    parcial = destino.with_name(destino.name + ".parcial")
    ja = parcial.stat().st_size if parcial.is_file() else 0
    if ja > info["tamanho"]:
        parcial.unlink()
        estado.bytes_feitos -= ja
        ja = 0
    if ja < info["tamanho"]:
        url = f"{url_base}/{modelo['repo']}/resolve/main/{nome}"
        with _abrir(url, ja, timeout=60) as r:
            if ja and r.status != 206:          # o servidor não continuou: começa de novo
                estado.bytes_feitos -= ja
                ja = 0
            with open(parcial, "ab" if ja else "wb") as f:
                while True:
                    if estado.parar.is_set():
                        raise Cancelado()
                    bloco = r.read(1024 * 1024)
                    if not bloco:
                        break
                    f.write(bloco)
                    estado.bytes_feitos += len(bloco)
    if parcial.stat().st_size != info["tamanho"]:
        raise OSError(f"{nome} veio incompleto. Tente de novo.")
    if info["sha256"]:
        estado.fase = "conferindo"
        if _sha256(parcial, estado.parar) != info["sha256"]:
            parcial.unlink()
            raise OSError(f"{nome} veio corrompido (o resumo não bate). Tente de novo.")
        estado.fase = "baixando"
    os.replace(parcial, destino)


# ============================================================================ rodar o modelo

def _sessao(arquivo: Path, usar_placa: bool = True, fios: int | None = None, formas: list[tuple] | None = None):
    """formas: tamanhos de entrada que o app usa. Com elas a placa é medida contra o processador (placa.py); sem elas, processador."""
    import onnxruntime as ort
    from galeria import placa
    try:
        if usar_placa and formas and placa.PLACA.existe():
            return placa.Sessao(Path(arquivo), formas, fios)
        opcoes = ort.SessionOptions()
        opcoes.log_severity_level = 3
        opcoes.intra_op_num_threads = fios if fios is not None else DESEMPENHO.fios()       # o modo de desempenho manda
        DESEMPENHO.abrindo_modelo(30)
        return ort.InferenceSession(str(arquivo), sess_options=opcoes, providers=["CPUExecutionProvider"])
    finally:
        DESEMPENHO.carencia_ate = time.time() + 6


def nome_provedor(sessao) -> str:
    return "placa de vídeo (DirectML)" if "DmlExecutionProvider" in sessao.get_providers() else "processador"


def modelos_da_placa(config: dict) -> list[tuple[str, Path, list[tuple]]]:
    """(nome para você ler, arquivo, tamanhos) dos modelos já baixados que podem ir para a placa."""
    saida = []
    for nome, modelo in (("Entender as fotos", CLIP), ("Entender melhor (modelo grande)", CLIP2)):
        base = pasta_do_modelo(config, modelo)
        if modelo_pronto(config, modelo) and (modelo is CLIP or reforco_ligado(config)):
            t = json.loads((base / "visual" / "preprocess_cfg.json").read_text(encoding="utf-8")).get("size") or 224
            h, w = (t, t) if isinstance(t, int) else t
            saida.append((nome, base / "visual" / "model.onnx", [(1, 3, h, w)]))
    if config.get("ia_rostos", True) is not False and modelo_pronto(config, ROSTOS):
        from galeria import rostos
        base = pasta_do_modelo(config, ROSTOS)
        saida += [("Achar rostos", base / "detection" / "model.onnx", rostos.FORMAS_DETECTOR),
                  ("Reconhecer pessoas", base / "recognition" / "model.onnx", rostos.FORMAS_RECONHECEDOR)]
    if texto_ligado(config) and texto_pronto(config):
        from galeria import texto
        saida += [("Achar texto", pasta_do_modelo(config, TEXTO_DET) / "inference.onnx", texto.FORMAS_DETECTOR),
                  ("Ler texto", pasta_do_modelo(config, TEXTO_REC) / "inference.onnx", texto.FORMAS_LEITOR)]
    return saida


def _normalizar(v):
    import numpy as np
    v = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


class Visual:
    """Foto -> vetor."""

    def __init__(self, base: Path, usar_placa: bool = True):
        cfg = json.loads((base / "visual" / "preprocess_cfg.json").read_text(encoding="utf-8"))
        self.tamanho = tuple(cfg.get("size") or (224, 224))
        if isinstance(self.tamanho, int):
            self.tamanho = (self.tamanho, self.tamanho)
        self.media = cfg.get("mean", [0.5, 0.5, 0.5])
        self.desvio = cfg.get("std", [0.5, 0.5, 0.5])
        self.modo = cfg.get("resize_mode", "squash")
        self.arquivo = base / "visual" / "model.onnx"
        self.sessao = _sessao(self.arquivo, usar_placa, formas=[(1, 3, self.tamanho[0], self.tamanho[1])])
        self.entrada = self.sessao.get_inputs()[0].name

    def preparar(self, imagem):
        import numpy as np
        from PIL import Image
        img = imagem.convert("RGB")
        w, h = self.tamanho[1], self.tamanho[0]
        if self.modo == "squash":
            img = img.resize((w, h), Image.Resampling.BICUBIC)
        else:                                          # "shortest": recorta o centro
            escala = max(w / img.width, h / img.height)
            img = img.resize((max(w, round(img.width * escala)), max(h, round(img.height * escala))),
                             Image.Resampling.BICUBIC)
            x, y = (img.width - w) // 2, (img.height - h) // 2
            img = img.crop((x, y, x + w, y + h))
        a = np.asarray(img, dtype=np.float32) / 255.0
        a = (a - np.array(self.media, dtype=np.float32)) / np.array(self.desvio, dtype=np.float32)
        return a.transpose(2, 0, 1)[None]

    def vetor(self, imagem):
        return _normalizar(self.sessao.run(None, {self.entrada: self.preparar(imagem)})[0][0])


_PONTUACAO = str.maketrans("", "", string.punctuation)


def limpar_texto(texto: str, canonicalizar: bool = True) -> str:
    texto = html.unescape(html.unescape(texto or ""))
    texto = re.sub(r"\s+", " ", texto).strip()
    if canonicalizar:                                  # como o open_clip faz no SigLIP
        texto = re.sub(r"\s+", " ", texto.translate(_PONTUACAO)).strip().lower()
    return texto


class Textual:
    """Texto da busca -> vetor."""

    def __init__(self, base: Path, usar_placa: bool = True):
        from tokenizers import Tokenizer
        cfg = json.loads((base / "config.json").read_text(encoding="utf-8"))
        tcfg = json.loads((base / "textual" / "tokenizer_config.json").read_text(encoding="utf-8"))
        texto_cfg = cfg.get("text_cfg") or (cfg.get("model_cfg") or {}).get("text_cfg") or {}
        self.contexto = int(texto_cfg.get("context_length") or 64)
        kw = texto_cfg.get("tokenizer_kwargs") or {}
        self.canonicalizar = kw.get("clean", "canonicalize") == "canonicalize"
        pad = tcfg.get("pad_token") or "<pad>"
        if isinstance(pad, dict):
            pad = pad.get("content", "<pad>")
        self.tokenizer = Tokenizer.from_file(str(base / "textual" / "tokenizer.json"))
        pad_id = self.tokenizer.token_to_id(pad)
        if pad_id is None:
            raise ValueError(f"O tokenizador não tem o token {pad!r}.")
        self.tokenizer.enable_padding(length=self.contexto, pad_token=pad, pad_id=pad_id)
        self.tokenizer.enable_truncation(max_length=self.contexto)
        self.sessao = _sessao(base / "textual" / "model.onnx", usar_placa, fios=DESEMPENHO.nucleos)     # busca: você está esperando
        entrada = self.sessao.get_inputs()[0]
        self.entrada = entrada.name
        self.tipo = "int64" if "int64" in entrada.type else "int32"     # o do Immich usa int32

    def vetor(self, texto: str):
        import numpy as np
        ids = self.tokenizer.encode(limpar_texto(texto, self.canonicalizar)).ids
        saida = self.sessao.run(None, {self.entrada: np.array([ids], dtype=self.tipo)})[0]
        return _normalizar(saida[0])


# ============================================================================ ler as fotos (tarefa do motor)

_na_frente = 0                     # buscas acontecendo agora
_trava_frente = threading.Lock()


@contextmanager
def na_frente():
    """Enquanto você espera uma busca, a leitura das fotos (que usa o processador inteiro) dá passagem."""
    global _na_frente
    with _trava_frente:
        _na_frente += 1
    try:
        yield
    finally:
        with _trava_frente:
            _na_frente -= 1


def dar_passagem(parar=None, maximo: float = 60.0) -> None:
    fim = time.time() + maximo
    while _na_frente and time.time() < fim and not (parar is not None and parar.is_set()):
        time.sleep(0.05)


def tabela_de(modelo: dict) -> str:
    return "ia_vetores2" if modelo.get("tabela") == "ia_vetores2" else "ia_vetores"


def pendentes(con, modelo: dict = CLIP, limite: int = LOTE) -> list:
    return con.execute(
        f"""SELECT m.id, m.hash FROM midias m LEFT JOIN {tabela_de(modelo)} v ON v.midia_id = m.id AND v.modelo = ?
           WHERE v.midia_id IS NULL AND m.miniatura_status = 'ok' AND m.na_lixeira_em IS NULL
           ORDER BY m.data_local DESC, m.id DESC LIMIT ?""", (modelo["nome"], limite)).fetchall()


def contar(con, modelo: dict = CLIP) -> dict:
    from galeria.banco import lembrar
    return dict(lembrar(con, ("contar", modelo["nome"]), lambda: _contar(con, modelo)))


def _contar(con, modelo: dict) -> dict:
    r = con.execute(
        f"""SELECT COUNT(*) AS total,
                  SUM(CASE WHEN v.vetor IS NOT NULL THEN 1 ELSE 0 END) AS feitas,
                  SUM(CASE WHEN v.midia_id IS NOT NULL AND v.vetor IS NULL THEN 1 ELSE 0 END) AS erros
           FROM midias m LEFT JOIN {tabela_de(modelo)} v ON v.midia_id = m.id AND v.modelo = ?
           WHERE m.miniatura_status = 'ok' AND m.na_lixeira_em IS NULL""", (modelo["nome"],)).fetchone()
    return {"total": r["total"] or 0, "feitas": r["feitas"] or 0, "erros": r["erros"] or 0}


def ler_fotos(con, config: dict, pasta_miniaturas: Path, progresso=None, parar=None, modelo: dict = CLIP) -> dict:
    """Calcula o vetor das fotos que ainda não têm. Devolve {feitas, erros}."""
    import numpy as np
    from PIL import Image
    from galeria.miniaturas import caminho_miniatura
    resumo = {"feitas": 0, "erros": 0}
    if not pendentes(con, modelo, 1):
        return resumo
    visual = Visual(pasta_do_modelo(config, modelo), usar_placa=config.get("ia_placa", True) is not False)
    log.info("IA: lendo as fotos com o %s (%s).", modelo["nome"], nome_provedor(visual.sessao))
    c = contar(con, modelo)
    if progresso is not None:
        progresso.fase, progresso.feitos, progresso.total = "ia" if modelo is CLIP else "reforco", c["feitas"] + c["erros"], c["total"]
    while True:
        lote = pendentes(con, modelo)
        if not lote:
            break
        linhas = []
        for r in lote:
            dar_passagem(parar)
            if parar is not None and parar.is_set():
                break
            try:
                with Image.open(caminho_miniatura(pasta_miniaturas, r["hash"], "m")) as img:
                    v = visual.vetor(img)
                linhas.append((r["id"], modelo["nome"], v.astype(np.float16).tobytes(), None))
                resumo["feitas"] += 1
            except Exception as erro:  # noqa: BLE001 (miniatura sumiu, imagem estragada...)
                linhas.append((r["id"], modelo["nome"], None, str(erro)[:300]))
                resumo["erros"] += 1
        if linhas:
            con.execute("BEGIN IMMEDIATE")
            con.executemany(f"""INSERT INTO {tabela_de(modelo)} (midia_id, modelo, vetor, erro) VALUES (?, ?, ?, ?)
                               ON CONFLICT (midia_id) DO UPDATE SET modelo = excluded.modelo, vetor = excluded.vetor,
                                   erro = excluded.erro, feito_em = datetime('now', 'localtime')""", linhas)
            con.execute("COMMIT")
            if modelo is CLIP:
                INDICE.sujo = True
        if progresso is not None:
            progresso.feitos += len(linhas)
            progresso.atual = f"{progresso.feitos} de {progresso.total}"
        if parar is not None and parar.is_set():
            from galeria.varredura import Interrompido
            raise Interrompido()
    return resumo


# ============================================================================ busca

class Indice:
    """Todos os vetores na memória (50 mil fotos ≈ 75 MB): a busca leva milissegundos."""

    def __init__(self, modelo: dict = CLIP, passo: int = 1):
        self.modelo = modelo
        self.passo = passo             # durante a leitura, só se renova a cada tantas fotos novas
        self.trava = threading.Lock()
        self.ids = None
        self.matriz = None
        self.sujo = True
        self.assinatura = None

    def _assinar(self, con, modelo, tabela) -> tuple:
        if self.passo > 1 and pendentes(con, modelo, 1):
            feitas = con.execute(f"SELECT COUNT(*) FROM {tabela} WHERE modelo = ?", (modelo["nome"],)).fetchone()[0]
            return ("lendo", feitas // self.passo)
        return tuple(con.execute(f"SELECT COUNT(*), MAX(rowid), MAX(feito_em) FROM {tabela} WHERE modelo = ?",
                                 (modelo["nome"],)).fetchone())

    def carregar(self, con):
        import numpy as np
        from galeria.banco import lembrar
        modelo, tabela = self.modelo, tabela_de(self.modelo)
        assinatura = lembrar(con, ("indice", tabela, self.passo), lambda: self._assinar(con, modelo, tabela))
        with self.trava:
            if self.matriz is not None and not self.sujo and assinatura == self.assinatura:
                return self.ids, self.matriz
            linhas = con.execute(f"SELECT midia_id, vetor FROM {tabela} WHERE modelo = ? AND vetor IS NOT NULL",
                                 (modelo["nome"],)).fetchall()
            if linhas:
                self.ids = np.array([r[0] for r in linhas], dtype=np.int64)
                self.matriz = np.frombuffer(b"".join(r[1] for r in linhas), dtype=np.float16).reshape(
                    len(linhas), -1).astype(np.float32)
            else:
                self.ids, self.matriz = np.zeros(0, dtype=np.int64), np.zeros((0, 1), dtype=np.float32)
            self.sujo, self.assinatura = False, assinatura
            return self.ids, self.matriz

    def todas_as_notas(self, con, vetor):
        """(ids, notas) de todas as fotos para este vetor."""
        import numpy as np
        ids, matriz = self.carregar(con)
        if not len(ids) or matriz.shape[1] != vetor.shape[-1]:
            return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.float32)
        return np.asarray(ids), matriz @ vetor.astype(np.float32)

    def mais_proximas(self, con, vetor, limite: int):
        import numpy as np
        ids, matriz = self.carregar(con)
        if not len(ids) or matriz.shape[1] != vetor.shape[-1]:
            return []
        notas = matriz @ vetor.astype(np.float32)
        k = min(limite, len(ids))
        topo = np.argpartition(-notas, k - 1)[:k]
        topo = topo[np.argsort(-notas[topo])]
        return [(int(ids[i]), float(notas[i])) for i in topo]


INDICE = Indice()
INDICE2 = Indice(CLIP2, passo=300)


class Buscador:
    """Guarda o modelo de texto carregado enquanto a pessoa está buscando (solta depois de 10 min parado)."""

    def __init__(self, modelo: dict = CLIP):
        self.modelo = modelo
        self.trava = threading.Lock()
        self.textual = None
        self.usado = 0.0
        self.cache: dict[str, list[int]] = {}
        self.vetores: dict = {}
        # Guardar e ler do banco o que a IA já entendeu (o servidor liga): buscar de novo, mesmo depois de fechar
        # ou atualizar o app, não abre o modelo de texto (1 GB: é ele que demora).
        self.ler = lambda modelo, frase: None
        self.guardar = lambda modelo, frase, vetor: None

    def preparar(self, config: dict) -> None:
        """Abre o modelo de texto antes da hora (quando você clica na caixa de busca)."""
        self.vetor_texto(config, "foto")

    def vetor_texto(self, config: dict, texto: str):
        with self.trava:
            if self.textual is None:
                # O modelo de texto roda no processador: uma busca é só uma frase (rápido), e no PC do Wesley o
                # DirectML falhou com ele (erro do Windows que nem dava para ler). As fotos continuam na placa.
                self.textual = Textual(pasta_do_modelo(config, self.modelo), usar_placa=False)
                threading.Thread(target=self._soltar_depois, name="ia-soltar", daemon=True).start()
            self.usado = time.time()
            return self.textual.vetor(texto)

    def vetor_busca(self, config: dict, texto: str, frases: list[str], so_rapido: bool = False):
        """A busca vira algumas frases ("espelho", "uma foto de espelho"); o vetor é a média delas."""
        import numpy as np
        chave = (texto, tuple(frases))
        with self.trava:
            if chave in self.vetores:
                return self.vetores[chave]
        guardada = json.dumps([texto, *frases], ensure_ascii=False)
        v = self.ler(self.modelo["nome"], guardada)
        if v is not None:
            return v
        if so_rapido and self.textual is None:
            raise NaoGuardada(texto)
        v = np.mean([self.vetor_texto(config, f.replace("{}", texto)) for f in frases], axis=0)
        v = _normalizar(v)
        self.guardar(self.modelo["nome"], guardada, v)
        with self.trava:
            if len(self.vetores) > 50:
                self.vetores.pop(next(iter(self.vetores)))
            self.vetores[chave] = v
        return v

    def _soltar_depois(self):
        while True:
            time.sleep(60)
            with self.trava:
                if self.textual is not None and time.time() - self.usado > 600:
                    self.textual = None
                    log.info("IA: modelo de texto solto da memória.")
                    return

    def soltar(self):
        with self.trava:
            self.textual = None
            self.cache.clear()
            self.vetores.clear()


BUSCADOR = Buscador()
BUSCADOR2 = Buscador(CLIP2)


# ============================================================================ diagnóstico (diagnosticar_ia.bat)

def diagnostico() -> str:
    """Confere a IA no PC de verdade e mostra as notas de algumas buscas (para calibrar o corte)."""
    import sqlite3
    from datetime import datetime
    from galeria.config import carregar_config, obter_pastas
    linhas = [f"Diagnóstico da IA — {datetime.now():%d/%m/%Y %H:%M}", ""]
    try:
        import numpy as np
        import onnxruntime as ort
        linhas.append(f"onnxruntime {ort.__version__} · provedores: {', '.join(ort.get_available_providers())}")
    except Exception as erro:  # noqa: BLE001
        return "\n".join(linhas + [f"ERRO: o onnxruntime não abriu: {erro}"])
    pastas = obter_pastas()
    config = carregar_config(pastas)
    linhas.append(f"IA ligada: {bool(config.get('ia_ligada'))} · pasta dos modelos: {pasta_do_modelo(config)}")
    if not modelo_pronto(config):
        import sqlite3 as _sq
        con = _sq.connect(pastas.arquivo_banco)
        return "\n".join(linhas + ["Busca: modelo ainda não baixado (Ferramentas → Inteligência artificial)."]
                         + _diagnostico_rostos(con, config))
    base = pasta_do_modelo(config)
    for nome, classe in (("visual", Visual), ("texto", Textual)):
        t0 = time.time()
        try:
            m = classe(base, usar_placa=config.get("ia_placa", True) is not False and classe is Visual)
            linhas.append(f"Modelo de {nome}: abriu em {time.time() - t0:.1f} s, na {nome_provedor(m.sessao)}")
        except Exception as erro:  # noqa: BLE001
            linhas.append(f"Modelo de {nome}: ERRO {erro}")
            return "\n".join(linhas)
        if nome == "visual":
            from PIL import Image
            img = Image.new("RGB", (512, 384), (40, 120, 200))
            t0 = time.time()
            for _ in range(5):
                v = m.vetor(img)
            linhas.append(f"  foto -> vetor de {v.shape[-1]} números, {(time.time() - t0) / 5 * 1000:.0f} ms por foto")
        else:
            textual = m
    con = sqlite3.connect(pastas.arquivo_banco)
    con.row_factory = sqlite3.Row
    linhas += _diagnostico_rostos(con, config)
    n = con.execute("SELECT COUNT(*) FROM ia_vetores WHERE vetor IS NOT NULL").fetchone()[0]
    linhas.append(f"Fotos já lidas pela IA: {n}")
    if n:
        ids, matriz = INDICE.carregar(con)
        for q in ("praia", "bolo de aniversário", "cachorro", "captura de tela de celular", "pôr do sol", "carro"):
            t0 = time.time()
            notas = matriz @ textual.vetor(q)
            ordem = np.argsort(-notas)
            linhas.append(f'"{q}" ({(time.time() - t0) * 1000:.0f} ms): melhores ' + ", ".join(f"{notas[i]:.3f}" for i in ordem[:5])
                          + f" · 30ª {notas[ordem[min(29, len(ordem) - 1)]]:.3f} · mediana {float(np.median(notas)):.3f}")
            for i in ordem[:3]:
                r = con.execute("SELECT caminho_relativo FROM arquivos WHERE midia_id = ? LIMIT 1", (int(ids[i]),)).fetchone()
                linhas.append(f"    {notas[i]:.3f}  {r[0] if r else ids[i]}")
    return "\n".join(linhas)


def _diagnostico_rostos(con, config: dict) -> list[str]:
    """Pessoas: os modelos abrem? Quantos rostos e pessoas? Quão parecidos são os rostos da mesma pessoa
    e de pessoas diferentes (para conferir o limite de 0,5)."""
    import numpy as np
    saida = [""]
    if not modelo_pronto(config, ROSTOS):
        return saida + ["Pessoas: modelo de rostos ainda não baixado."]
    from galeria import rostos
    base = pasta_do_modelo(config, ROSTOS)
    try:
        t0 = time.time()
        d = rostos.Detector(base / "detection" / "model.onnx", config.get("ia_placa", True) is not False)
        r = rostos.Reconhecedor(base / "recognition" / "model.onnx", config.get("ia_placa", True) is not False)
        saida.append(f"Pessoas: modelos abriram em {time.time() - t0:.1f} s, na {nome_provedor(d.sessao)}")
        from PIL import Image
        img = Image.new("RGB", (1920, 1080), (90, 90, 90))
        t0 = time.time()
        d.detectar(img)
        saida.append(f"  achar rostos numa foto: {(time.time() - t0) * 1000:.0f} ms")
        t0 = time.time()
        r.vetor(Image.new("RGB", (112, 112), (120, 100, 90)))
        saida.append(f"  descrever um rosto: {(time.time() - t0) * 1000:.0f} ms")
    except Exception as erro:  # noqa: BLE001
        return saida + [f"Pessoas: ERRO ao abrir os modelos: {erro}"]
    try:
        n_r = con.execute("SELECT COUNT(*) FROM rostos").fetchone()[0]
        n_p = con.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0]
        sem = con.execute("SELECT COUNT(*) FROM rostos WHERE pessoa_id IS NULL").fetchone()[0]
        lidas = con.execute("SELECT COUNT(*) FROM ia_rostos_lidos").fetchone()[0]
    except Exception:  # noqa: BLE001
        return saida
    saida.append(f"  {lidas} fotos olhadas · {n_r} rostos · {n_p} pessoas · {sem} rostos sem pessoa")
    tamanhos = [x[0] for x in con.execute(
        "SELECT COUNT(*) FROM rostos WHERE pessoa_id IS NOT NULL GROUP BY pessoa_id ORDER BY 1 DESC LIMIT 15")]
    if tamanhos:
        saida.append("  rostos nas maiores pessoas: " + ", ".join(map(str, tamanhos)))
    linhas = con.execute("SELECT pessoa_id, vetor FROM rostos WHERE pessoa_id IS NOT NULL ORDER BY random() LIMIT 3000").fetchall()
    if len(linhas) > 10:
        p = np.array([x[0] for x in linhas])
        v = np.frombuffer(b"".join(x[1] for x in linhas), dtype=np.float16).reshape(len(linhas), -1).astype(np.float32)
        s = v @ v.T
        mesma = s[(p[:, None] == p[None, :]) & ~np.eye(len(p), dtype=bool)]
        outra = s[p[:, None] != p[None, :]]
        if len(mesma) and len(outra):
            saida.append(f"  parecença mesma pessoa: mediana {np.median(mesma):.2f} (10% abaixo de {np.quantile(mesma, .1):.2f})"
                         f" · pessoas diferentes: mediana {np.median(outra):.2f} (1% acima de {np.quantile(outra, .99):.2f})"
                         f" · limite usado {rostos.LIMIAR}")
    return saida


if __name__ == "__main__":
    import sys
    if "--diagnostico" in sys.argv:
        print(diagnostico())
