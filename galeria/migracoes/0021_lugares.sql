-- v0.14.0 (Etapa 6): mapa e lugares. As coordenadas de dentro do arquivo continuam em midias; aqui fica o que vale.
CREATE TABLE lugares (
    celula     TEXT PRIMARY KEY,             -- "lat,lon" com 3 casas (quadradinho de ~110 m)
    lat        REAL NOT NULL,
    lon        REAL NOT NULL,
    cidade     TEXT,
    estado     TEXT,
    pais       TEXT,
    detalhe    TEXT,                         -- bairro, rua ou nome do lugar (só com internet)
    km         REAL,                         -- distância até o centro da cidade (quando é a mais próxima)
    online     INTEGER NOT NULL DEFAULT 0,   -- 1 = já conferido na internet (OpenStreetMap)
    tentado_em TEXT
);
CREATE INDEX lugares_cidade ON lugares (cidade, estado, pais);
CREATE TABLE midia_lugar (
    midia_id   INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    lat        REAL,                         -- NULL = você disse que esta foto não tem lugar
    lon        REAL,
    celula     TEXT,
    origem     TEXT NOT NULL                 -- foto (GPS do arquivo), voce (você marcou), perto (tirada perto no tempo)
);
CREATE INDEX midia_lugar_celula ON midia_lugar (celula);
