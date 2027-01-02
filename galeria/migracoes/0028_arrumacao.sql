-- v0.23.0: o que você pulou na arrumação volta a ser perguntado só depois de um tempo.
CREATE TABLE arrumar_puladas (
    chave    TEXT PRIMARY KEY,
    quando   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
) WITHOUT ROWID;
