-- v0.12.0: a IA também olha cada foto por partes (acha objetos pequenos) e procura de novo os rostos que passaram.
-- Tudo se soma ao que já foi lido: nenhum vetor, rosto ou texto antigo é refeito.
CREATE TABLE ia_partes (
    midia_id   INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    modelo     TEXT NOT NULL,
    vetores    BLOB,                 -- 5 partes x 768 números de 1 byte
    erro       TEXT,
    feito_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
-- 1 = os rostos desta foto já foram procurados também de perto
ALTER TABLE ia_rostos_lidos ADD COLUMN de_perto INTEGER NOT NULL DEFAULT 0;
