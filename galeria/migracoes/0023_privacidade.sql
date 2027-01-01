-- v0.18.0: fotos íntimas. "fora" = não aparece no Início, nas histórias, em Neste dia nem em Descobrir. Nada muda no HD.
CREATE TABLE privacidade (
    midia_id   INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    nota       REAL NOT NULL DEFAULT 0,      -- 0 a 1: quanto a IA acha que é íntima
    fora       INTEGER NOT NULL DEFAULT 1,
    motivo     TEXT                          -- ia, pasta (quase tudo na pasta é íntimo), video, voce
) WITHOUT ROWID;
CREATE INDEX privacidade_nota ON privacidade (nota);
CREATE TABLE privacidade_respostas (
    midia_id   INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    sim        INTEGER NOT NULL,             -- 1 = é íntima, 0 = não é
    feito_em   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now', 'localtime'))
);
