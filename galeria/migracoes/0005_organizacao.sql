-- Etapa 4: organização (álbuns, marcadores, pasta trancada e registro de exclusões).
-- Favorito, arquivada, descrição e lixeira já existiam desde a 0001.

CREATE TABLE albuns (
    id             INTEGER PRIMARY KEY,
    nome           TEXT NOT NULL,
    descricao      TEXT,
    capa_midia_id  INTEGER REFERENCES midias(id) ON DELETE SET NULL,
    criado_em      TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    atualizado_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE album_midias (
    album_id       INTEGER NOT NULL REFERENCES albuns(id) ON DELETE CASCADE,
    midia_id       INTEGER NOT NULL REFERENCES midias(id) ON DELETE CASCADE,
    adicionada_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (album_id, midia_id)
);
CREATE INDEX idx_album_midias_midia ON album_midias (midia_id);

CREATE TABLE marcadores (
    id         INTEGER PRIMARY KEY,
    nome       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    criado_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE midia_marcadores (
    marcador_id  INTEGER NOT NULL REFERENCES marcadores(id) ON DELETE CASCADE,
    midia_id     INTEGER NOT NULL REFERENCES midias(id) ON DELETE CASCADE,
    PRIMARY KEY (marcador_id, midia_id)
);
CREATE INDEX idx_midia_marcadores_midia ON midia_marcadores (midia_id);

-- "Excluir para sempre" manda o arquivo para a Lixeira do Windows. Fica registrado aqui.
CREATE TABLE exclusoes (
    id             INTEGER PRIMARY KEY,
    hash           TEXT NOT NULL,
    nome_original  TEXT,
    caminhos       TEXT NOT NULL,
    excluida_em    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Pasta trancada: some do app até digitar a senha. O arquivo continua no lugar (Regra 1).
ALTER TABLE midias ADD COLUMN trancada INTEGER NOT NULL DEFAULT 0;

CREATE INDEX idx_midias_favorito ON midias (favorito) WHERE favorito = 1;
CREATE INDEX idx_midias_arquivada ON midias (arquivada) WHERE arquivada = 1;
CREATE INDEX idx_midias_lixeira2 ON midias (na_lixeira_em) WHERE na_lixeira_em IS NOT NULL;
