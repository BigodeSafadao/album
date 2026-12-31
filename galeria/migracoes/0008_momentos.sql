-- Etapa 5: momentos especiais.

-- Momentos que o app encontra sozinho (um dia ou passeio com muitas fotos, feriados, datas especiais).
-- As fotos de cada momento são as do intervalo [inicio, fim] (não há lista guardada): se você corrigir uma
-- data, a foto muda de momento sozinha.
CREATE TABLE momentos (
    id               INTEGER PRIMARY KEY,
    tipo             TEXT NOT NULL,              -- evento | passeio | feriado | especial
    titulo           TEXT NOT NULL,
    titulo_editado   INTEGER NOT NULL DEFAULT 0, -- você mudou o nome: o app não troca mais
    inicio           TEXT NOT NULL,              -- data_local da 1ª foto
    fim              TEXT NOT NULL,              -- data_local da última foto
    quantidade       INTEGER NOT NULL DEFAULT 0,
    capa_midia_id    INTEGER REFERENCES midias(id) ON DELETE SET NULL,
    oculto           INTEGER NOT NULL DEFAULT 0, -- você escondeu
    referencia       TEXT,                       -- feriado ou data especial que deu o nome
    criado_em        TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    atualizado_em    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX idx_momentos_inicio ON momentos (inicio);

-- Aniversários e outras datas que se repetem todo ano (você cadastra).
CREATE TABLE datas_especiais (
    id         INTEGER PRIMARY KEY,
    nome       TEXT NOT NULL,                    -- "Aniversário da Mãe", "Casamento dos meus pais"
    tipo       TEXT NOT NULL DEFAULT 'aniversario',   -- aniversario | casamento | outro
    dia        INTEGER NOT NULL CHECK (dia BETWEEN 1 AND 31),
    mes        INTEGER NOT NULL CHECK (mes BETWEEN 1 AND 12),
    ano        INTEGER,                          -- ano em que começou (para "30 anos"); opcional
    criado_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Períodos da vida ("Faculdade", "Morando em Campinas"): capítulos com início e fim.
CREATE TABLE periodos (
    id         INTEGER PRIMARY KEY,
    nome       TEXT NOT NULL,
    inicio     TEXT NOT NULL,                    -- AAAA-MM-DD
    fim        TEXT,                             -- vazio = até hoje
    criado_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
