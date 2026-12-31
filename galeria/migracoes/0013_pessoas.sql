-- Etapa 7.2 (IA): pessoas e rostos. Nada disso vai para as fotos: só o app sabe (e você pode corrigir).
CREATE TABLE pessoas (
    id             INTEGER PRIMARY KEY,
    nome           TEXT,
    oculta         INTEGER NOT NULL DEFAULT 0,
    capa_rosto_id  INTEGER,
    criada_em      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Caixa do rosto em frações da foto (0 a 1), para valer em qualquer tamanho. manual = 1: você escolheu a pessoa
-- (ou disse "não é essa pessoa"); o agrupamento automático não mexe mais nesse rosto.
CREATE TABLE rostos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,   -- nunca reaproveita um número (o recorte guardado é por id)
    midia_id   INTEGER NOT NULL REFERENCES midias(id) ON DELETE CASCADE,
    x          REAL NOT NULL,
    y          REAL NOT NULL,
    w          REAL NOT NULL,
    h          REAL NOT NULL,
    nota       REAL,
    vetor      BLOB NOT NULL,
    modelo     TEXT NOT NULL,
    pessoa_id  INTEGER REFERENCES pessoas(id) ON DELETE SET NULL,
    manual     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX rostos_midia ON rostos (midia_id);
CREATE INDEX rostos_pessoa ON rostos (pessoa_id);

-- Fotos em que a IA já procurou rostos (mesmo as que não têm nenhum).
CREATE TABLE ia_rostos_lidos (
    midia_id  INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    modelo    TEXT NOT NULL,
    quantos   INTEGER NOT NULL DEFAULT 0,
    erro      TEXT,
    feito_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
