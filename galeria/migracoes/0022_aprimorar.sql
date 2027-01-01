-- v0.15.0: fotos aprimoradas pela IA. A original nunca muda: a versão nova fica na pasta de dados do app.
CREATE TABLE aprimoradas (
    midia_id INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    versao   INTEGER NOT NULL,
    largura  INTEGER,
    altura   INTEGER,
    bytes    INTEGER NOT NULL DEFAULT 0,
    segundos REAL,
    onde     TEXT,
    pedida   INTEGER NOT NULL DEFAULT 0,      -- 1 = você clicou; 0 = feita sozinha em segundo plano
    erro     TEXT,
    feita_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
-- Os vídeos e fotos que chegam pela internet (recepção do celular) usam a tabela "importados", que já existe.
