-- v0.11.0: "?" (não dá para saber agora: olhar com calma), pessoas repetidas e buscas guardadas.
-- "?" não ensina nada: tira a foto da fila rápida e do resultado automático até você decidir.
CREATE TABLE item_talvez (
    item_id    INTEGER NOT NULL REFERENCES itens(id) ON DELETE CASCADE,
    midia_id   INTEGER NOT NULL REFERENCES midias(id) ON DELETE CASCADE,
    PRIMARY KEY (item_id, midia_id)
);
CREATE INDEX item_talvez_midia ON item_talvez (midia_id);
CREATE TABLE rostos_talvez (
    rosto_id   INTEGER NOT NULL REFERENCES rostos(id) ON DELETE CASCADE,
    pessoa_id  INTEGER NOT NULL REFERENCES pessoas(id) ON DELETE CASCADE,
    PRIMARY KEY (rosto_id, pessoa_id)
);
CREATE INDEX rostos_talvez_pessoa ON rostos_talvez (pessoa_id);
-- "Estas duas são a mesma pessoa?" -> não (talvez = 0) ou "?" (talvez = 1). Sempre com a < b.
CREATE TABLE pessoas_diferentes (
    a          INTEGER NOT NULL REFERENCES pessoas(id) ON DELETE CASCADE,
    b          INTEGER NOT NULL REFERENCES pessoas(id) ON DELETE CASCADE,
    talvez     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (a, b)
);
CREATE INDEX pessoas_diferentes_b ON pessoas_diferentes (b);
-- O que a IA já entendeu de cada busca ("árvore de natal"): a segunda vez não precisa abrir o modelo de texto.
CREATE TABLE ia_buscas (
    modelo     TEXT NOT NULL,
    frase      TEXT NOT NULL,
    vetor      BLOB NOT NULL,
    usado_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (modelo, frase)
);
