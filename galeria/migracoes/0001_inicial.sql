-- 0001: estrutura inicial do banco.
-- NUNCA edite esta migração depois que ela foi aplicada no PC.
-- Qualquer mudança vira uma migração nova (0002_..., 0003_...).

CREATE TABLE migracoes_aplicadas (
    versao      INTEGER PRIMARY KEY,
    nome        TEXT NOT NULL,
    aplicada_em TEXT NOT NULL
);

-- Regra 3: cada HD/unidade é identificado pelo número de série do volume,
-- não pela letra (D:, E:...). A letra é só "onde ele estava da última vez".
CREATE TABLE unidades (
    id                INTEGER PRIMARY KEY,
    serial            TEXT NOT NULL UNIQUE,
    guid_volume       TEXT,
    rotulo            TEXT,
    apelido           TEXT,
    sistema_arquivos  TEXT,
    tipo              TEXT NOT NULL DEFAULT 'desconhecido'
                      CHECK (tipo IN ('interno', 'removivel', 'rede', 'desconhecido')),
    tamanho_total     INTEGER,
    ultima_letra      TEXT,
    conectada         INTEGER NOT NULL DEFAULT 0,
    vista_em          TEXT,
    criada_em         TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Uma biblioteca é uma pasta (ou a raiz) de uma unidade que o app vigia.
CREATE TABLE bibliotecas (
    id                INTEGER PRIMARY KEY,
    unidade_id        INTEGER NOT NULL REFERENCES unidades(id),
    caminho_relativo  TEXT NOT NULL,
    nome              TEXT NOT NULL,
    ativa             INTEGER NOT NULL DEFAULT 1,
    padroes_exclusao  TEXT NOT NULL DEFAULT '[]',
    ultima_varredura  TEXT,
    criada_em         TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (unidade_id, caminho_relativo)
);

-- Regra 2: a mídia é identificada pelo CONTEÚDO (hash), não pelo caminho.
-- Tudo o que você organiza (favorito, descrição, data corrigida...) fica aqui,
-- então mover/renomear/copiar o arquivo não perde nada.
CREATE TABLE midias (
    id              INTEGER PRIMARY KEY,
    hash            TEXT NOT NULL UNIQUE,
    tipo            TEXT NOT NULL CHECK (tipo IN ('foto', 'video')),
    mime            TEXT,
    tamanho         INTEGER NOT NULL,
    largura         INTEGER,
    altura          INTEGER,
    duracao_ms      INTEGER,
    -- Regra 9: data + de onde ela veio + o quanto confiamos nela.
    data_local      TEXT,
    data_utc        TEXT,
    fuso            TEXT,
    origem_data     TEXT NOT NULL DEFAULT 'desconhecida'
                    CHECK (origem_data IN ('exif', 'video', 'nome_arquivo', 'arquivo', 'manual', 'desconhecida')),
    confianca_data  INTEGER NOT NULL DEFAULT 0 CHECK (confianca_data BETWEEN 0 AND 100),
    origem          TEXT NOT NULL DEFAULT 'desconhecida'
                    CHECK (origem IN ('camera', 'whatsapp', 'print', 'internet', 'editada', 'desconhecida')),
    latitude        REAL,
    longitude       REAL,
    camera_marca    TEXT,
    camera_modelo   TEXT,
    favorito        INTEGER NOT NULL DEFAULT 0,
    arquivada       INTEGER NOT NULL DEFAULT 0,
    descricao       TEXT,
    na_lixeira_em   TEXT,
    criada_em       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    atualizada_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX idx_midias_data ON midias (data_local);
CREATE INDEX idx_midias_lixeira ON midias (na_lixeira_em);

-- Cada cópia física de uma mídia. A mesma foto em 2 HDs = 1 mídia, 2 arquivos.
-- É isso que permite o "mapa de backup" (fotos que só existem em 1 lugar).
-- Regra 4: 'ausente' só é marcado com a unidade CONECTADA; com a unidade
-- desconectada o arquivo continua 'ok' e a mídia nunca vai para a lixeira.
CREATE TABLE arquivos (
    id                INTEGER PRIMARY KEY,
    midia_id          INTEGER REFERENCES midias(id),
    unidade_id        INTEGER NOT NULL REFERENCES unidades(id),
    biblioteca_id     INTEGER REFERENCES bibliotecas(id),
    caminho_relativo  TEXT NOT NULL,
    tamanho           INTEGER NOT NULL,
    modificado_em     REAL NOT NULL,
    status            TEXT NOT NULL DEFAULT 'pendente'
                      CHECK (status IN ('pendente', 'ok', 'ausente', 'erro', 'ignorado')),
    erro              TEXT,
    visto_em          TEXT,
    UNIQUE (unidade_id, caminho_relativo)
);
CREATE INDEX idx_arquivos_midia ON arquivos (midia_id);
CREATE INDEX idx_arquivos_status ON arquivos (status);

-- Regra 7: fila de tarefas salva no banco. Se o PC desligar no meio de uma
-- varredura, o app continua de onde parou.
CREATE TABLE tarefas (
    id            INTEGER PRIMARY KEY,
    tipo          TEXT NOT NULL,
    dados         TEXT NOT NULL DEFAULT '{}',
    status        TEXT NOT NULL DEFAULT 'pendente'
                  CHECK (status IN ('pendente', 'rodando', 'concluida', 'falhou')),
    prioridade    INTEGER NOT NULL DEFAULT 0,
    tentativas    INTEGER NOT NULL DEFAULT 0,
    erro          TEXT,
    criada_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    iniciada_em   TEXT,
    concluida_em  TEXT
);
CREATE INDEX idx_tarefas_fila ON tarefas (status, prioridade DESC, id);

CREATE TABLE configuracoes (
    chave  TEXT PRIMARY KEY,
    valor  TEXT NOT NULL
);
