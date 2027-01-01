-- v0.13.0: modelo grande da busca, o que a IA faz sozinha, coleções e fotos quase iguais.
-- Nada do que já foi lido é refeito: o modelo grande SOMA com o que já existe.
CREATE TABLE ia_vetores2 (
    midia_id   INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    modelo     TEXT NOT NULL,
    vetor      BLOB,
    erro       TEXT,
    feito_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
-- Diário do que a IA fez sem perguntar (para você conferir e desfazer).
CREATE TABLE ia_acoes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo       TEXT NOT NULL,                -- juntou
    pessoa_id  INTEGER,
    dados      TEXT NOT NULL,                -- JSON: o necessário para desfazer
    feito_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    desfeita   INTEGER NOT NULL DEFAULT 0
);
-- Coleções que a IA monta sozinha em Explorar (Motos, Praia, Aniversários...).
CREATE TABLE ia_colecoes (
    nome       TEXT PRIMARY KEY,
    frase      TEXT NOT NULL,
    fotos      INTEGER NOT NULL,
    capa       INTEGER,
    posicao    INTEGER NOT NULL DEFAULT 0
);
-- Fotos quase iguais (a mesma foto em outro tamanho).
CREATE TABLE impressoes (
    midia_id   INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    bits       BLOB,
    contraste  REAL NOT NULL DEFAULT 0,
    versao     INTEGER NOT NULL,
    conferida  INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE quase_iguais (
    a          INTEGER NOT NULL REFERENCES midias(id) ON DELETE CASCADE,
    b          INTEGER NOT NULL REFERENCES midias(id) ON DELETE CASCADE,
    nao        INTEGER NOT NULL DEFAULT 0,   -- 1 = você disse que não são a mesma foto
    PRIMARY KEY (a, b)
);
CREATE INDEX quase_iguais_b ON quase_iguais (b);
