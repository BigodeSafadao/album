-- 0011: backup automático e verificação das cópias, datas pela pasta, importar do celular.

-- Backup: atualiza sozinho quando o HD de backup é ligado (dá para desligar por destino).
ALTER TABLE backups ADD COLUMN automatico INTEGER NOT NULL DEFAULT 1;
ALTER TABLE backups ADD COLUMN ultima_verificacao TEXT;
ALTER TABLE backups ADD COLUMN ultima_verificacao_resumo TEXT;
-- Quando cada cópia do backup foi relida e conferida pela última vez.
ALTER TABLE arquivos ADD COLUMN verificado_em TEXT;

-- Sugestões de data pela pasta que o usuário mandou ignorar ("uid:caminho/da/pasta").
CREATE TABLE datas_pasta_ignoradas (
    pasta  TEXT PRIMARY KEY,
    em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- O que já veio de cada celular (para importar só o que é novo). Nada é apagado do celular.
CREATE TABLE importados (
    id            INTEGER PRIMARY KEY,
    aparelho      TEXT NOT NULL,            -- nome do celular ("Apple iPhone", "Galaxy A52")
    caminho       TEXT NOT NULL,            -- caminho dentro do celular ("Internal Storage/DCIM/100APPLE/IMG_0001.HEIC")
    tamanho       INTEGER,
    modificado    TEXT,
    resultado     TEXT NOT NULL CHECK (resultado IN ('novo', 'ja_tinha')),
    destino       TEXT,                     -- onde foi salvo no PC (se era novo)
    importado_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (aparelho, caminho, tamanho)
);
