"""A busca é traduzida para o inglês antes de ir para a IA (o modelo entende bem melhor)."""

from galeria.traducao import traduzir


def test_palavras_e_frases():
    assert traduzir("espelho") == ("mirror selfie", True)            # o Wesley quer as fotos NA FRENTE do espelho
    assert traduzir("frente do espelho") == ("mirror selfie", True)
    assert traduzir("Pôr do Sol na praia") == ("sunset at the beach", True)
    assert traduzir("praia") == ("beach", True)
    assert traduzir("biquíni") == ("bikini", True)
    assert traduzir("banheiro") == ("bathroom", True)
    assert traduzir("festa de aniversário") == ("birthday party", True)


def test_cor_vai_antes_e_palavra_desconhecida_fica():
    assert traduzir("vestido vermelho") == ("red dress", True)
    assert traduzir("cachorro do Wesley") == ("dog Wesley", False)    # nome: fica, e a busca usa o português junto
    assert traduzir("Maria") == ("Maria", False)
    assert traduzir("") == ("", False)
    assert traduzir("de da do") == ("", False)
    assert traduzir("selfie no espelho de novo")[0].count("selfie") == 1
