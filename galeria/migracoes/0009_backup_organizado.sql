-- 0009: backup organizado num disco escolhido.

-- Onde o backup é feito: um disco (unidade) e a pasta dentro dele (ex.: "Backup Álbum").
CREATE TABLE backups (
    id                INTEGER PRIMARY KEY,
    unidade_id        INTEGER NOT NULL REFERENCES unidades(id),
    caminho_relativo  TEXT NOT NULL,
    criado_em         TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    ultimo_em         TEXT,
    ultimo_resumo     TEXT,
    UNIQUE (unidade_id, caminho_relativo)
);

-- Cada cópia feita pelo backup é um arquivo da mídia, marcado com o backup de onde veio.
-- Ela conta no mapa de backup e abre a foto se o HD original faltar, mas não faz a foto
-- "pertencer" ao álbum: tirar um disco do álbum tira as fotos dele, mesmo com backup.
ALTER TABLE arquivos ADD COLUMN backup_id INTEGER REFERENCES backups(id);
CREATE INDEX idx_arquivos_backup ON arquivos (backup_id) WHERE backup_id IS NOT NULL;
