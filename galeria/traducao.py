"""Busca em português -> inglês, para a IA (v0.7.7).

O modelo da busca (SigLIP 2) entende português, mas entende MUITO melhor inglês: medido nas fotos do Wesley, as
fotos certas se destacam ~35% mais da biblioteca quando a busca está em inglês ("praia" achava 0 fotos de praia;
"beach" achou 42, todas certas). Então o app traduz a busca antes, com este dicionário próprio (sem internet, sem
mandar nada para fora): frases conhecidas primeiro ("frente do espelho"), depois palavra por palavra. Palavra que
o dicionário não conhece (nomes, gírias) fica como está — e aí a busca usa o português junto.
"""

from __future__ import annotations

import re
import unicodedata

# Palavras que não mudam o sentido da busca
PALAVRAS_VAZIAS = set("""
de do da dos das no na nos nas em num numa com sem o a os as um uma uns umas e ou para pra pro pros pras ao aos
a à às que foto fotos imagem imagens tirada tiradas tirado tirados minha minhas meu meus sua seu
""".split())

# Frases (sem acento, minúsculas) -> inglês. As mais compridas são testadas primeiro.
FRASES = {
    "frente do espelho": "mirror selfie", "na frente do espelho": "mirror selfie", "em frente ao espelho": "mirror selfie",
    "selfie no espelho": "mirror selfie", "foto no espelho": "mirror selfie", "espelho do banheiro": "bathroom mirror selfie",
    "por do sol": "sunset", "nascer do sol": "sunrise", "fim de tarde": "sunset", "ceu estrelado": "starry night sky",
    "festa de aniversario": "birthday party", "bolo de aniversario": "birthday cake", "bolo de chocolate": "chocolate cake",
    "arvore de natal": "christmas tree", "ceia de natal": "christmas dinner", "ano novo": "new year's eve party",
    "fogos de artificio": "fireworks", "dia das maes": "mother's day", "dia dos pais": "father's day",
    "foto em grupo": "group photo", "em grupo": "group photo", "varias pessoas": "group of people",
    "captura de tela": "screenshot", "capturas de tela": "screenshot", "print de tela": "screenshot",
    "print do whatsapp": "whatsapp chat screenshot", "conversa do whatsapp": "whatsapp chat screenshot",
    "nota fiscal": "receipt", "cupom fiscal": "receipt", "carteira de motorista": "driver's license",
    "documento de identidade": "identity card", "codigo de barras": "barcode", "qr code": "qr code",
    "sala de aula": "classroom", "sala de estar": "living room", "quarto de dormir": "bedroom",
    "academia de ginastica": "gym", "campo de futebol": "soccer field", "jogo de futebol": "soccer game",
    "cachoeira": "waterfall", "beira mar": "seaside", "beira da praia": "beach", "areia da praia": "beach sand",
    "roupa de banho": "swimwear", "maio": "swimsuit", "traje de banho": "swimwear",
    "sem camisa": "shirtless", "de oculos": "wearing glasses", "oculos de sol": "sunglasses",
    "cabelo cacheado": "curly hair", "cabelo comprido": "long hair", "barba": "beard",
    "carro antigo": "vintage car", "moto na estrada": "motorcycle on the road", "painel da moto": "motorcycle dashboard",
    "comida japonesa": "japanese food", "comida caseira": "homemade food", "cafe da manha": "breakfast",
    "almoco de domingo": "sunday lunch", "copo de cerveja": "glass of beer", "garrafa de cerveja": "beer bottle",
    "show de musica": "concert", "fila de pessoas": "queue of people", "lua cheia": "full moon",
    "dia de chuva": "rainy day", "dia de sol": "sunny day", "ceu azul": "blue sky", "por do sol na praia": "sunset at the beach",
    "animal de estimacao": "pet", "cachorro filhote": "puppy", "gato filhote": "kitten",
    "trabalho": "office work", "escritorio": "office", "formatura": "graduation ceremony", "casamento": "wedding",
    "batizado": "baptism", "cha de bebe": "baby shower", "cha revelacao": "gender reveal party",
    "peixe frito": "fried fish", "painel solar": "solar panel", "foto antiga": "old photo",
}

PALAVRAS = {
    # lugares
    "praia": "beach", "mar": "sea", "oceano": "ocean", "areia": "sand", "onda": "wave", "ondas": "waves",
    "piscina": "swimming pool", "rio": "river", "lago": "lake", "montanha": "mountain", "montanhas": "mountains",
    "serra": "mountains", "trilha": "hiking trail", "floresta": "forest", "mata": "forest", "campo": "field",
    "fazenda": "farm", "sitio": "farm", "chacara": "country house", "cidade": "city", "rua": "street", "estrada": "road",
    "rodovia": "highway", "ponte": "bridge", "praca": "town square", "parque": "park", "jardim": "garden",
    "igreja": "church", "templo": "temple", "escola": "school", "faculdade": "university", "universidade": "university",
    "hospital": "hospital", "mercado": "supermarket", "supermercado": "supermarket", "loja": "store", "shopping": "shopping mall",
    "restaurante": "restaurant", "bar": "bar", "lanchonete": "snack bar", "padaria": "bakery", "academia": "gym",
    "estadio": "stadium", "aeroporto": "airport", "rodoviaria": "bus station", "hotel": "hotel", "casa": "house",
    "apartamento": "apartment", "predio": "building", "predios": "buildings", "quarto": "bedroom", "sala": "living room",
    "cozinha": "kitchen", "banheiro": "bathroom", "chuveiro": "shower", "varanda": "balcony", "quintal": "backyard",
    "garagem": "garage", "elevador": "elevator", "escada": "stairs", "corredor": "hallway", "janela": "window",
    "porta": "door", "telhado": "roof", "cama": "bed", "sofa": "sofa", "mesa": "table", "cadeira": "chair",
    "escritorio": "office", "forum": "courthouse", "tribunal": "courthouse", "cartorio": "notary office",
    "deserto": "desert", "neve": "snow", "gelo": "ice", "ceu": "sky", "nuvem": "cloud", "nuvens": "clouds",
    "lua": "moon", "sol": "sun", "estrela": "star", "estrelas": "stars", "chuva": "rain", "noite": "night",
    "dia": "daytime", "tarde": "afternoon", "manha": "morning", "entardecer": "sunset", "amanhecer": "sunrise",
    "arcoiris": "rainbow", "arco-iris": "rainbow", "cachoeira": "waterfall", "ilha": "island", "barco": "boat",
    "navio": "ship", "lancha": "speedboat", "porto": "harbor", "pier": "pier", "paisagem": "landscape", "vista": "view",
    # pessoas e corpo
    "pessoa": "person", "pessoas": "people", "gente": "people", "homem": "man", "homens": "men", "mulher": "woman",
    "mulheres": "women", "crianca": "child", "criancas": "children", "bebe": "baby", "menino": "boy", "menina": "girl",
    "namorada": "girlfriend", "namorado": "boyfriend", "casal": "couple", "familia": "family", "amigos": "friends",
    "amigas": "friends", "grupo": "group photo", "selfie": "selfie", "rosto": "face", "sorriso": "smile",
    "sorrindo": "smiling", "rindo": "laughing", "chorando": "crying", "dormindo": "sleeping", "dancando": "dancing",
    "correndo": "running", "nadando": "swimming", "comendo": "eating", "bebendo": "drinking", "cantando": "singing",
    "jogando": "playing", "trabalhando": "working", "estudando": "studying", "dirigindo": "driving",
    "pilotando": "riding", "beijo": "kiss", "abraco": "hug", "mao": "hand", "maos": "hands", "pe": "feet",
    "pes": "feet", "perna": "legs", "cabelo": "hair", "tatuagem": "tattoo", "olho": "eye", "olhos": "eyes",
    "barriga": "belly", "musculo": "muscles", "musculos": "muscles", "idoso": "elderly person", "velho": "old",
    "avo": "grandparent", "avos": "grandparents", "mae": "mother", "pai": "father", "irmao": "brother", "irma": "sister",
    "espelho": "mirror selfie", "retrovisor": "motorcycle rear view mirror",
    # roupa
    "biquini": "bikini", "bikini": "bikini", "sunga": "swim trunks", "maio": "swimsuit", "roupa": "clothes",
    "vestido": "dress", "camisa": "shirt", "camiseta": "t-shirt", "blusa": "blouse", "calca": "pants",
    "jeans": "jeans", "short": "shorts", "shorts": "shorts", "saia": "skirt", "terno": "suit", "gravata": "tie",
    "uniforme": "uniform", "fantasia": "costume", "bone": "cap", "chapeu": "hat", "oculos": "glasses",
    "tenis": "sneakers", "sapato": "shoes", "sandalia": "sandals", "chinelo": "flip flops", "bolsa": "handbag",
    "mochila": "backpack", "relogio": "watch", "colar": "necklace", "brinco": "earrings", "anel": "ring",
    "pijama": "pajamas", "jaqueta": "jacket", "casaco": "coat", "moletom": "hoodie", "capacete": "helmet",
    "maquiagem": "makeup", "pelado": "shirtless", "descamisado": "shirtless",
    # animais
    "cachorro": "dog", "cachorros": "dogs", "cao": "dog", "caes": "dogs", "cadela": "dog", "filhote": "puppy",
    "gato": "cat", "gatos": "cats", "gata": "cat", "gatinho": "kitten", "passaro": "bird", "passaros": "birds",
    "galinha": "chicken", "cavalo": "horse", "vaca": "cow", "boi": "cattle", "porco": "pig", "peixe": "fish",
    "peixes": "fish", "papagaio": "parrot", "coelho": "rabbit", "tartaruga": "turtle", "cobra": "snake",
    "aranha": "spider", "inseto": "insect", "borboleta": "butterfly", "macaco": "monkey", "leao": "lion",
    "tigre": "tiger", "elefante": "elephant", "girafa": "giraffe", "urso": "bear", "pato": "duck", "pombo": "pigeon",
    "animal": "animal", "animais": "animals", "pet": "pet",
    # comida e bebida
    "comida": "food", "prato": "dish of food", "almoco": "lunch", "jantar": "dinner", "lanche": "snack",
    "churrasco": "barbecue", "carne": "meat", "frango": "chicken meal", "arroz": "rice",
    "feijao": "beans", "salada": "salad", "fruta": "fruit", "frutas": "fruits", "pizza": "pizza",
    "hamburguer": "hamburger", "lanches": "snacks", "batata": "potatoes", "sorvete": "ice cream", "acai": "acai bowl",
    "bolo": "cake", "doce": "dessert", "doces": "sweets", "chocolate": "chocolate", "pao": "bread", "cafe": "coffee",
    "cerveja": "beer", "vinho": "wine", "drink": "cocktail", "drinks": "cocktails", "bebida": "drink", "bebidas": "drinks",
    "refrigerante": "soda", "suco": "juice", "agua": "water", "garrafa": "bottle", "copo": "glass",
    "sushi": "sushi", "macarrao": "pasta", "ovo": "eggs", "ovos": "eggs", "pastel": "pastry", "salgado": "savory snack",
    "salgados": "savory snacks", "marmita": "lunch box", "feira": "street market",
    # coisas e veículos
    "carro": "car", "carros": "cars", "moto": "motorcycle", "motos": "motorcycles", "motocicleta": "motorcycle",
    "bicicleta": "bicycle", "bike": "bicycle", "onibus": "bus", "caminhao": "truck", "trator": "tractor",
    "aviao": "airplane", "trem": "train", "metro": "subway", "helicoptero": "helicopter", "volante": "steering wheel",
    "painel": "dashboard", "pneu": "tire", "rodas": "wheels", "celular": "smartphone", "telefone": "phone",
    "computador": "computer", "notebook": "laptop", "teclado": "keyboard", "tela": "screen", "monitor": "monitor",
    "televisao": "television", "tv": "television", "videogame": "video game", "controle": "game controller",
    "livro": "book", "livros": "books", "caderno": "notebook", "caneta": "pen", "papel": "paper", "documento": "document",
    "documentos": "documents", "boleto": "bank slip document", "contrato": "contract document", "recibo": "receipt",
    "carteira": "wallet", "dinheiro": "money", "cartao": "card", "chave": "keys", "chaves": "keys",
    "print": "screenshot", "prints": "screenshot", "captura": "screenshot", "meme": "meme", "figurinha": "sticker",
    "desenho": "drawing", "pintura": "painting", "quadro": "painting", "cartaz": "poster",
    "placa": "sign", "letreiro": "sign", "bandeira": "flag", "presente": "gift", "presentes": "gifts", "balao": "balloon",
    "baloes": "balloons", "vela": "candle", "velas": "candles", "flor": "flower", "flores": "flowers", "planta": "plant",
    "plantas": "plants", "arvore": "tree", "arvores": "trees", "grama": "grass", "folhas": "leaves",
    "violao": "acoustic guitar", "guitarra": "electric guitar", "piano": "piano", "bateria": "drums",
    "microfone": "microphone", "bola": "ball", "futebol": "soccer", "volei": "volleyball", "basquete": "basketball",
    "skate": "skateboard", "brinquedo": "toy", "brinquedos": "toys", "boneca": "doll", "ferramenta": "tool",
    "ferramentas": "tools", "obra": "construction site", "reforma": "renovation", "parede": "wall", "piso": "floor",
    "lustre": "chandelier", "luzes": "lights", "luz": "light", "fogo": "fire", "fogueira": "campfire",
    "fogos": "fireworks", "panela": "cooking pot", "geladeira": "refrigerator", "fogao": "stove",
    "maquina": "machine", "comprovante": "payment receipt", "pix": "payment receipt",
    # eventos
    "festa": "party", "aniversario": "birthday", "natal": "christmas", "pascoa": "easter", "carnaval": "carnival",
    "show": "concert", "balada": "nightclub party", "viagem": "travel", "ferias": "vacation", "passeio": "outing",
    "churrasco": "barbecue", "jogo": "game", "culto": "church service", "missa": "mass", "reuniao": "meeting",
    "aula": "class", "prova": "exam", "palestra": "lecture", "desfile": "parade", "fila": "queue",
    # cores e jeitos
    "vermelho": "red", "vermelha": "red", "azul": "blue", "verde": "green", "amarelo": "yellow", "amarela": "yellow",
    "preto": "black", "preta": "black", "branco": "white", "branca": "white", "rosa": "pink", "roxo": "purple",
    "roxa": "purple", "laranja": "orange", "cinza": "gray", "marrom": "brown", "dourado": "golden", "prata": "silver",
    "colorido": "colorful", "escuro": "dark", "claro": "bright", "grande": "big", "pequeno": "small", "bonito": "beautiful",
    "bonita": "beautiful", "engracado": "funny", "antigo": "old", "antiga": "old", "novo": "new", "nova": "new",
    "molhado": "wet", "sozinho": "alone", "sozinha": "alone", "juntos": "together", "feliz": "happy", "triste": "sad",
}

CORES = {"red", "blue", "green", "yellow", "black", "white", "pink", "purple", "orange", "gray", "brown", "golden",
         "silver", "colorful", "dark", "bright", "big", "small", "beautiful", "funny", "old", "new", "wet", "happy", "sad"}


def _chave(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


_MAX_FRASE = max(len(f.split()) for f in FRASES)


def traduzir(busca: str) -> tuple[str, bool]:
    """-> (busca em inglês, tudo_traduzido). Palavras desconhecidas ficam como estão."""
    palavras = re.findall(r"[\w'-]+", busca, flags=re.UNICODE)
    chaves = [_chave(p) for p in palavras]
    saida: list[tuple[str, bool]] = []       # (texto, é_adjetivo_de_cor)
    tudo = True
    i = 0
    while i < len(chaves):
        for n in range(min(_MAX_FRASE, len(chaves) - i), 0, -1):
            pedaco = " ".join(chaves[i:i + n])
            if n > 1 and pedaco in FRASES:
                saida.append((FRASES[pedaco], False))
                i += n
                break
        else:
            c = chaves[i]
            if c in FRASES:
                saida.append((FRASES[c], False))
            elif c in PALAVRAS:
                ing = PALAVRAS[c]
                saida.append((ing, ing in CORES))
            elif c in PALAVRAS_VAZIAS:
                pass
            elif c.isdigit():
                saida.append((palavras[i], False))
            else:
                saida.append((palavras[i], False))
                tudo = False
            i += 1
    # em inglês a cor vem antes: "vestido vermelho" -> "red dress"
    for k in range(1, len(saida)):
        if saida[k][1] and not saida[k - 1][1]:
            saida[k - 1], saida[k] = saida[k], saida[k - 1]
    texto = " ".join(t for t, _ in saida).strip()
    # sem repetir palavras ("selfie" + "mirror selfie")
    vistas, final = set(), []
    for w in texto.split():
        if w.lower() not in vistas:
            final.append(w)
            vistas.add(w.lower())
    return " ".join(final), tudo and bool(final)
