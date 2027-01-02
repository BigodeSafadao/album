-- v0.22.0: as conferências da busca deixam de percorrer os vetores inteiros.
CREATE INDEX ia_vetores_feito ON ia_vetores (modelo, feito_em);
CREATE INDEX ia_vetores2_feito ON ia_vetores2 (modelo, feito_em);
CREATE INDEX textos_feito ON textos (feito_em);
-- Cópias com senha dos itens da Pasta trancada. Ficam fora de "arquivos": não abrem como foto.
CREATE TABLE cofre_copias (
    id             INTEGER PRIMARY KEY,
    midia_id       INTEGER NOT NULL REFERENCES midias(id) ON DELETE CASCADE,
    backup_id      INTEGER NOT NULL REFERENCES backups(id) ON DELETE CASCADE,
    caminho        TEXT NOT NULL,
    tamanho        INTEGER NOT NULL,
    feito_em       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    verificado_em  TEXT,
    UNIQUE (backup_id, midia_id)
);
CREATE INDEX cofre_copias_midia ON cofre_copias (midia_id);
ALTER TABLE backups ADD COLUMN banco_em TEXT;
