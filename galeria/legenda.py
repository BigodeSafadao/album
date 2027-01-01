"""v0.19.0 — A legenda da foto, em português, no painel de informações: "Ana e João na praia, em Ubatuba".

Junta o que o app já sabe, sem baixar outra IA e sem abrir a foto:
- **quem**: as pessoas que você nomeou (ou quantas aparecem);
- **o quê** e **onde**: a leitura que a IA já fez (o vetor), comparada com uma lista de cenas;
- **cidade**: o lugar da foto.
A frase só diz o que passou em duas provas: ganhar das outras cenas do mesmo grupo e se destacar do resto da sua biblioteca.
Na dúvida, fica quieta: melhor uma legenda curta que uma inventada.
"""

from __future__ import annotations

import logging
import threading
import time

import numpy as np

from galeria import ia

log = logging.getLogger(__name__)

ESCALA = 100.0
DESTAQUE = 1.6                 # quantos desvios acima do comum da biblioteca
VANTAGEM = 0.45                # parte do "voto" dentro do grupo

# grupo -> [(frase para a IA, trecho em português, busca)]. Sem trecho = "nenhuma das outras" (concorre, mas não escreve nada).
TIPOS = [
    ("a screenshot of a chat conversation", "Captura de tela de uma conversa", "conversa do whatsapp"),
    ("a screenshot of a social media post", "Captura de tela de uma rede social", "captura de tela"),
    ("a screenshot of a video game", "Cena de um jogo", "jogo"),
    ("a screenshot of a phone app or settings", "Captura de tela de um aplicativo", "captura de tela"),
    ("a screenshot of a website on a computer", "Captura de tela de um site", "captura de tela"),
    ("a receipt or payment voucher", "Comprovante ou recibo", "comprovante"),
    ("a scanned document with text", "Documento", "documento"),
    ("an identity card or driver's license", "Documento pessoal", "documento"),
    ("a page of a book", "Página de livro", "livro"),
    ("a handwritten note", "Anotação escrita à mão", "caderno"),
    ("a meme with funny text", "Meme", "meme"),
    ("a black and white manga page", "Página de mangá", "manga"),
    ("an anime character illustration", "Desenho de anime", "anime"),
    ("a cartoon drawing", "Desenho", "desenho"),
    ("a movie or tv show scene", "Cena de filme ou série", "filme"),
    ("a map", "Mapa", "mapa"),
    ("a qr code", "QR code", "qr code"),
    ("a logo on a plain background", "Logotipo", "logo"),
    ("a restaurant menu", "Cardápio", "cardapio"),
    ("a photo of people taken with a phone camera", None, None),
    ("a selfie", None, None),
    ("a landscape photo", None, None),
    ("a photo of an object at home", None, None),
    ("a photo of food", None, None),
    ("a photo of an animal", None, None),
    ("a photo of a street", None, None),
    ("a photo of a vehicle", None, None),
    ("an old family photo", None, None),
]
LUGARES = [
    ("at the beach by the sea", "na praia", "praia"),
    ("in a swimming pool", "na piscina", "piscina"),
    ("at a waterfall", "numa cachoeira", "cachoeira"),
    ("by a river or lake", "à beira d'água", "rio"),
    ("in the mountains", "nas montanhas", "montanha"),
    ("in a forest or on a hiking trail", "no meio do mato", "floresta"),
    ("on a farm in the countryside", "no sítio", "sitio"),
    ("in a garden with flowers", "num jardim", "jardim"),
    ("in a public park", "num parque", "parque"),
    ("on a city street", "na rua", "rua"),
    ("on a highway", "na estrada", "estrada"),
    ("inside a car", "dentro do carro", "dentro do carro"),
    ("inside an airplane", "no avião", "aviao"),
    ("at an airport", "no aeroporto", "aeroporto"),
    ("inside a bus", "no ônibus", "onibus"),
    ("in a restaurant", "num restaurante", "restaurante"),
    ("in a bar", "num bar", "bar"),
    ("in a kitchen", "na cozinha", "cozinha"),
    ("in a living room", "na sala", "sala de estar"),
    ("in a bedroom", "no quarto", "quarto"),
    ("in a bathroom mirror", "no espelho do banheiro", "espelho do banheiro"),
    ("in front of a mirror", "na frente do espelho", "na frente do espelho"),
    ("in a gym with weights", "na academia", "academia"),
    ("in a boxing gym or martial arts dojo", "na academia de luta", "luta"),
    ("in an office at a desk", "no escritório", "escritorio"),
    ("in a classroom", "na sala de aula", "sala de aula"),
    ("inside a church", "na igreja", "igreja"),
    ("in a hospital", "no hospital", "hospital"),
    ("in a supermarket or store", "numa loja", "loja"),
    ("at a shopping mall", "no shopping", "shopping"),
    ("at a concert with stage lights", "num show", "show"),
    ("at a football stadium", "no estádio", "estadio"),
    ("on a soccer field", "no campo de futebol", "campo de futebol"),
    ("at an amusement park", "num parque de diversões", "parque de diversao"),
    ("at a zoo", "no zoológico", "zoologico"),
    ("in a museum", "num museu", "museu"),
    ("at a barbecue in the backyard", "num churrasco", "churrasco"),
    ("in a garage or workshop", "na oficina", "oficina"),
    ("a plain wall background", None, None),
    ("indoors in an unclear place", None, None),
    ("outdoors in an unclear place", None, None),
    ("a close-up with a blurry background", None, None),
]
# (frase, sozinho, junto de alguém, busca)
COISAS = [
    ("a dog", "Um cachorro", "com um cachorro", "cachorro"),
    ("a cat", "Um gato", "com um gato", "gato"),
    ("a bird", "Um pássaro", "com um pássaro", "passaro"),
    ("a horse", "Um cavalo", "com um cavalo", "cavalo"),
    ("cows or cattle", "Gado", "perto do gado", "vaca"),
    ("a fish", "Um peixe", "com um peixe", "peixe"),
    ("a motorcycle", "Uma moto", "com uma moto", "moto"),
    ("a car", "Um carro", "com um carro", "carro"),
    ("a car engine", "O motor de um carro", None, "motor de carro"),
    ("a car dashboard", "O painel de um carro", None, "painel do carro"),
    ("car audio speakers", "Som automotivo", None, "som automotivo"),
    ("a truck", "Um caminhão", "com um caminhão", "caminhao"),
    ("a bicycle", "Uma bicicleta", "de bicicleta", "bicicleta"),
    ("a boat", "Um barco", "num barco", "barco"),
    ("a birthday cake with candles", "Um bolo de aniversário", "com um bolo de aniversário", "bolo de aniversario"),
    ("a christmas tree", "Uma árvore de Natal", "com a árvore de Natal", "arvore de natal"),
    ("a plate of food", "Um prato de comida", "com um prato de comida", "comida"),
    ("a pizza", "Uma pizza", "com uma pizza", "pizza"),
    ("a hamburger", "Um hambúrguer", "com um hambúrguer", "hamburguer"),
    ("grilled barbecue meat", "Carne na churrasqueira", "fazendo churrasco", "churrasco"),
    ("a dessert", "Uma sobremesa", "com uma sobremesa", "sobremesa"),
    ("a glass of beer", "Um copo de cerveja", "com uma cerveja", "cerveja"),
    ("a cup of coffee", "Uma xícara de café", "com um café", "cafe"),
    ("a guitar", "Um violão", "com um violão", "violao"),
    ("a flower bouquet", "Um buquê de flores", "com flores", "flores"),
    ("a flower", "Uma flor", "com uma flor", "flor"),
    ("a tree", "Uma árvore", None, "arvore"),
    ("a computer desk setup with monitors", "Uma mesa com computador", "no computador", "computador"),
    ("computer parts", "Peças de computador", None, "peca de computador"),
    ("a smartphone", "Um celular", None, "celular"),
    ("sneakers or shoes", "Um par de calçados", None, "tenis"),
    ("a watch on a wrist", "Um relógio", None, "relogio"),
    ("a tattoo", "Uma tatuagem", "mostrando a tatuagem", "tatuagem"),
    ("a toy", "Um brinquedo", "com um brinquedo", "brinquedo"),
    ("a house facade", "A frente de uma casa", "na frente de uma casa", "casa"),
    ("a tall building", "Um prédio", "na frente de um prédio", "predio"),
    ("the moon", "A lua", None, "lua"),
    ("clouds in the sky", "O céu", None, "ceu"),
    ("fireworks", "Fogos de artifício", "vendo os fogos", "fogos de artificio"),
    ("a trophy or medal", "Um troféu", "com uma medalha", "medalha"),
    ("only a person", None, None, None),
    ("a group of people", None, None, None),
    ("an empty place", None, None, None),
    ("text on a screen", None, None, None),
    ("something unclear", None, None, None),
]
MOMENTOS = [
    ("people celebrating a birthday party", "numa festa de aniversário", "aniversario"),
    ("a wedding ceremony", "num casamento", "casamento"),
    ("a graduation ceremony", "numa formatura", "formatura"),
    ("a baby shower", "num chá de bebê", "cha de bebe"),
    ("a baptism", "num batizado", "batizado"),
    ("people having a meal together at a table", "à mesa", "almoco"),
    ("people playing soccer", "jogando futebol", "futebol"),
    ("a person working out", "treinando", "academia"),
    ("people boxing or fighting in training", "no treino de luta", "luta"),
    ("a person riding a motorcycle", "andando de moto", "moto"),
    ("a person sleeping", "dormindo", "dormindo"),
    ("a person playing guitar", "tocando violão", "violao"),
    ("two people hugging", "num abraço", "abraco"),
    ("two people kissing", "num beijo", "beijo"),
    ("a person posing for a photo", None, None),
    ("people standing", None, None),
    ("a person sitting", None, None),
    ("no people", None, None),
]
LUZES = [
    ("a sunset", "ao pôr do sol", "por do sol"),
    ("the sky at night", "à noite", "noite"),
    ("a rainy day", "num dia de chuva", "chuva"),
    ("fog", "com neblina", "neblina"),
    ("snow", "na neve", "neve"),
    ("a normal day", None, None),
    ("an indoor photo", None, None),
    ("a bright sunny day", None, None),
]
GRUPOS = {"tipo": [(a, b, None, c) for a, b, c in TIPOS], "lugar": [(a, b, None, c) for a, b, c in LUGARES], "coisa": COISAS,
          "momento": [(a, b, None, c) for a, b, c in MOMENTOS], "luz": [(a, b, None, c) for a, b, c in LUZES]}
FRASES = [x[0] for g in GRUPOS.values() for x in g]
# Exigência de cada grupo: dizer o tipo errado ("Documento") estraga a legenda toda; errar a luz incomoda menos.
EXIGE = {"tipo": (0.55, 1.4), "lugar": (VANTAGEM, DESTAQUE), "coisa": (VANTAGEM, 1.8), "momento": (0.5, 2.0), "luz": (0.55, 1.8)}
# Lugares que já dizem o que a coisa diria ("Uma cena na praia com o céu").
REPETE = {"num churrasco": {"fazendo churrasco"}, "dentro do carro": {"com um carro", "Um carro", "O painel de um carro", "O motor de um carro", "Som automotivo"}, "na academia": {"treinando"},
          "na academia de luta": {"no treino de luta", "treinando"}, "no campo de futebol": {"jogando futebol"}}


DE_VIDEO = {"Cena de um jogo", "Cena de filme ou série", "Desenho de anime", "Desenho"}


class Leitor:
    """As frases viradas em números (uma vez só) e quanto cada uma combina com a biblioteca inteira."""

    def __init__(self, indice=None, buscador=None):
        self.indice, self.buscador = indice, buscador
        self.trava = threading.Lock()
        self.textos = self.ids = self.media = self.desvio = None
        self.onde: dict[int, int] = {}
        self.matriz, self.visto = None, 0.0

    def preparar(self, con, config: dict, trava=None) -> bool:
        """Abre o modelo de texto se precisar: só o motor chama, nunca a tela."""
        if self.textos is None:
            textos = np.stack([self.buscador.vetor_busca(config, f, ["{}"]) for f in FRASES]).astype(np.float32)
            with self.trava:
                self.textos = textos
        with trava or threading.Lock():
            self._medir(con, agora=True)
        return self.ids is not None

    def _medir(self, con, agora: bool = False) -> None:
        # Perguntar ao banco "mudou alguma coisa?" demora mais que a conta toda: pergunta no máximo uma vez por minuto.
        if not agora and self.ids is not None and time.monotonic() - self.visto < 60:
            return
        ids, matriz = self.indice.carregar(con)
        self.visto = time.monotonic()
        if self.ids is ids or not len(ids):
            return
        s = matriz @ self.textos.T
        with self.trava:
            self.media, self.desvio = s.mean(axis=0), np.maximum(s.std(axis=0), 1e-4)
            self.onde = {int(m): k for k, m in enumerate(ids)}
            self.ids, self.matriz = ids, matriz

    def votos(self, con, midia_id: int) -> tuple[dict, dict] | None:
        """{grupo: voto de cada frase}, {grupo: destaque de cada frase}"""
        if self.textos is None:
            return None
        self._medir(con)
        matriz = self.matriz
        k = self.onde.get(midia_id)
        if k is None or self.media is None:
            return None
        s = self.textos @ matriz[k]
        z, voto, destaque, i = (s - self.media) / self.desvio, {}, {}, 0
        for g, lista in GRUPOS.items():
            p = ESCALA * s[i:i + len(lista)]
            p = np.exp(p - p.max())
            voto[g], destaque[g] = p / p.sum(), z[i:i + len(lista)]
            i += len(lista)
        return voto, destaque


LEITOR = Leitor(ia.INDICE, ia.BUSCADOR)
LEITOR2 = Leitor(ia.INDICE2, ia.BUSCADOR2)


def preparar(con, config: dict, trava=None) -> bool:
    pronto = LEITOR.preparar(con, config, trava)
    if pronto and ia.reforco_pronto(config):
        LEITOR2.preparar(con, config, trava)
    return pronto


def escolher(con, midia_id: int) -> dict | None:
    """{grupo: (sozinho, junto, busca) ou None}. None = ainda não dá para dizer nada desta foto."""
    lidos = [v for v in (x.votos(con, midia_id) for x in (LEITOR, LEITOR2)) if v]
    if not lidos:
        return None
    saida = {}
    for g, lista in GRUPOS.items():
        voto, destaque = (np.mean([v[k][g] for v in lidos], axis=0) for k in (0, 1))
        k = int(np.argmax(voto))
        minimo, acima = EXIGE[g]
        ok = lista[k][1] and voto[k] >= minimo and destaque[k] >= acima
        saida[g] = lista[k][1:] if ok else None
    return saida


def juntar(nomes: list[str]) -> str:
    return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]


POR_EXTENSO = {1: "uma", 2: "duas", 3: "três", 4: "quatro", 5: "cinco", 6: "seis", 7: "sete", 8: "oito", 9: "nove"}


def quem(nomes: list[str], sem_nome: int, eu: str = "") -> str | None:
    """Os nomes que você deu, na ordem em que aparecem. O seu vira "Você"."""
    partes = lambda n: ia.limpar_texto(n.replace("-", " ")).split()  # noqa: E731
    eu = ia.limpar_texto(eu)
    lista = list(dict.fromkeys(nomes))
    sou = next((n for n in lista if "eu" in partes(n) or (eu and (ia.limpar_texto(n) == eu or partes(n)[:1] == [eu]))), None)
    if sou:
        lista = ["Você"] + [n for n in lista if n != sou]
    if lista:
        if sem_nome == 1:
            return juntar(lista + ["mais uma pessoa"])
        return juntar(lista + [f"mais {POR_EXTENSO.get(sem_nome, sem_nome)} pessoas"]) if sem_nome else juntar(lista)
    if not sem_nome:
        return None
    return "Uma pessoa" if sem_nome == 1 else f"{POR_EXTENSO[sem_nome].capitalize()} pessoas" if sem_nome <= 9 else f"Um grupo de {sem_nome} pessoas"


def escrever(cena: dict | None, gente: str | None, cidade: str | None, video: bool = False) -> tuple[str | None, list[str]]:
    """(frase, buscas do que a IA viu)"""
    cena = cena or {}
    buscas = []
    tipo = cena.get("tipo")
    if video and tipo and tipo[0] not in DE_VIDEO:      # o quadro de abertura engana: um vídeo não é um "Logotipo"
        tipo = None
    if tipo and not (gente and not gente.endswith(("pessoa", "pessoas"))):      # com alguém que você nomeou, é foto
        return tipo[0], [tipo[2]]
    midia = "Vídeo" if video else "Foto"
    lugar, coisa, momento, luz = (cena.get(k) for k in ("lugar", "coisa", "momento", "luz"))
    partes, usados = [], set()
    if gente:
        partes.append(gente)
        for x, texto in ((momento, momento and momento[0]), (coisa, coisa and coisa[1]), (lugar, lugar and lugar[0])):
            if texto and len(partes) < 3 and not any(texto in REPETE.get(p, ()) for p in (lugar and lugar[0],)):
                partes.append(texto)
                usados.add(x[2])
    elif coisa:
        partes.append(coisa[0])
        usados.add(coisa[2])
        if lugar and coisa[0] not in REPETE.get(lugar[0], ()):
            partes.append(lugar[0])
            usados.add(lugar[2])
    elif momento:
        partes.append(f"{midia} {momento[0]}" if momento[0].startswith(("num", "no ", "à ")) else "Alguém " + momento[0])
        usados.add(momento[2])
    elif lugar:
        partes.append(f"{midia} {lugar[0]}")
        usados.add(lugar[2])
    if luz and (partes or cidade):
        partes.append(luz[0])
        usados.add(luz[2])
    buscas = [x[2] for x in (momento, coisa, lugar, luz) if x and x[2] in usados]
    if not partes:
        return (f"{'Vídeo gravado' if video else 'Foto tirada'} em {cidade}", []) if cidade else (None, [])
    frase = " ".join(partes) + (f", em {cidade}" if cidade else "")
    return frase[0].upper() + frase[1:], list(dict.fromkeys(buscas))


def da_midia(con, midia_id: int, eu: str = "") -> dict:
    """{texto, buscas, motivo}. motivo: negada, intima, preparando, nada"""
    vazia = lambda motivo: {"texto": None, "buscas": [], "motivo": motivo}  # noqa: E731
    if con.execute("SELECT 1 FROM legendas_negadas WHERE midia_id = ?", (midia_id,)).fetchone():
        return vazia("negada")
    if con.execute("SELECT 1 FROM privacidade WHERE midia_id = ? AND fora = 1 AND motivo IN ('ia', 'cuidado', 'voce')", (midia_id,)).fetchone():
        return vazia("intima")
    nomes, sem_nome = [], 0
    for nome, oculta in con.execute("""SELECT p.nome, COALESCE(p.oculta, 0) FROM rostos r LEFT JOIN pessoas p ON p.id = r.pessoa_id
                                       WHERE r.midia_id = ? AND r.w > 0 ORDER BY r.x""", (midia_id,)):
        if nome and not oculta:
            nomes.append(nome)
        else:
            sem_nome += 1
    lugar = con.execute("""SELECT g.cidade FROM midia_lugar l JOIN lugares g ON g.celula = l.celula
                           WHERE l.midia_id = ? AND l.lat IS NOT NULL""", (midia_id,)).fetchone()
    cena = escolher(con, midia_id)
    gente = quem(nomes, sem_nome, eu)
    if cena is None and not nomes:
        return vazia("preparando")
    tipo = con.execute("SELECT tipo FROM midias WHERE id = ?", (midia_id,)).fetchone()
    texto, buscas = escrever(cena, gente, lugar[0] if lugar else None, bool(tipo) and tipo[0] == "video")
    return {"texto": texto, "buscas": buscas, "motivo": None if texto else "nada"}
