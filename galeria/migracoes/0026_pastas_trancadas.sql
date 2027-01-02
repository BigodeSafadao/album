-- v0.21.0: pastas suas dentro da Pasta trancada. Com "frase", a IA enche a pasta sozinha.
CREATE TABLE trancada_pastas (
    id         INTEGER PRIMARY KEY,
    nome       TEXT NOT NULL,
    frase      TEXT,
    criada_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
-- sim = 1: você pôs na pasta. sim = 0: você tirou, e a IA não põe de novo.
CREATE TABLE trancada_pasta_itens (
    pasta_id   INTEGER NOT NULL REFERENCES trancada_pastas(id) ON DELETE CASCADE,
    midia_id   INTEGER NOT NULL REFERENCES midias(id) ON DELETE CASCADE,
    sim        INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (pasta_id, midia_id)
) WITHOUT ROWID;
