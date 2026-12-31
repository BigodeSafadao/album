-- 0002: motor de varredura (Etapa 1).

-- Precisão da data: WhatsApp, por exemplo, só informa o dia no nome do arquivo.
ALTER TABLE midias ADD COLUMN precisao_data TEXT NOT NULL DEFAULT 'segundo'
    CHECK (precisao_data IN ('segundo', 'dia', 'mes', 'ano'));
ALTER TABLE midias ADD COLUMN formato TEXT;
ALTER TABLE midias ADD COLUMN orientacao INTEGER;
ALTER TABLE midias ADD COLUMN software TEXT;
ALTER TABLE midias ADD COLUMN nome_original TEXT;

ALTER TABLE bibliotecas ADD COLUMN vigiar INTEGER NOT NULL DEFAULT 1;

-- Em qual varredura o arquivo foi visto pela última vez.
ALTER TABLE arquivos ADD COLUMN varredura_id INTEGER;
CREATE INDEX idx_arquivos_biblioteca ON arquivos (biblioteca_id, status);

CREATE TABLE varreduras (
    id             INTEGER PRIMARY KEY,
    biblioteca_id  INTEGER NOT NULL REFERENCES bibliotecas(id) ON DELETE CASCADE,
    iniciada_em    TEXT NOT NULL,
    concluida_em   TEXT,
    status         TEXT NOT NULL DEFAULT 'rodando'
                   CHECK (status IN ('rodando', 'concluida', 'interrompida', 'falhou')),
    encontrados    INTEGER NOT NULL DEFAULT 0,
    novos          INTEGER NOT NULL DEFAULT 0,
    alterados      INTEGER NOT NULL DEFAULT 0,
    ausentes       INTEGER NOT NULL DEFAULT 0,
    pastas_sem_acesso INTEGER NOT NULL DEFAULT 0,
    mensagem       TEXT
);
