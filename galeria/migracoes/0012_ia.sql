-- Etapa 7 (IA): o "vetor" de cada foto, que descreve o que aparece nela (busca por texto e fotos parecidas).
-- vetor NULL + erro = não deu para ler (ex.: miniatura estragada). Apagar a mídia apaga o vetor.
CREATE TABLE ia_vetores (
    midia_id   INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    modelo     TEXT NOT NULL,
    vetor      BLOB,
    erro       TEXT,
    feito_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX ia_vetores_modelo ON ia_vetores (modelo);
