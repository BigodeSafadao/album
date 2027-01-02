-- v0.20.0: a IA olha vários quadros de cada vídeo, e a privacidade guarda sozinha o que achar íntimo.
CREATE TABLE video_quadros (
    midia_id   INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    quantos    INTEGER NOT NULL DEFAULT 0,   -- 0 = a folha precisa ser feita (de novo)
    colunas    INTEGER NOT NULL DEFAULT 4,
    v1         BLOB,                         -- quantos x 768 números de 1 byte
    v2         BLOB,                         -- 4 quadros do modelo grande
    erro       TEXT,
    feito_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
-- estilo: manga, desenho, print, foto
ALTER TABLE privacidade ADD COLUMN estilo TEXT;
-- O que a IA pôs sozinha na Pasta trancada. liberada = 1: você tirou de lá, e ela não guarda de novo.
CREATE TABLE privacidade_guardadas (
    midia_id   INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    liberada   INTEGER NOT NULL DEFAULT 0,
    feito_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
