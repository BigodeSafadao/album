-- v0.19.0: legendas escritas pela IA e linha do tempo das pessoas.
-- A legenda é montada na hora (muda sozinha quando você dá nome a alguém); aqui fica só a que você disse que está errada.
CREATE TABLE legendas_negadas (
    midia_id  INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    texto     TEXT NOT NULL,
    feito_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
ALTER TABLE pessoas ADD COLUMN nascimento TEXT;      -- AAAA-MM-DD, para mostrar a idade
