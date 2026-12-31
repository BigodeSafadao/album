-- v0.10.0: "Ensinar item" (minha moto, meu Gol...). Você dá exemplos e responde "é" / "não é"; o app procura os outros.
-- Só as SUAS respostas ensinam: os palpites da IA nunca viram exemplo sozinhos.
CREATE TABLE itens (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    nome       TEXT NOT NULL,
    criado_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE item_respostas (
    item_id    INTEGER NOT NULL REFERENCES itens(id) ON DELETE CASCADE,
    midia_id   INTEGER NOT NULL REFERENCES midias(id) ON DELETE CASCADE,
    sim        INTEGER NOT NULL,             -- 1 = é, 0 = não é
    feito_em   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now', 'localtime')),
    PRIMARY KEY (item_id, midia_id)
);
CREATE INDEX item_respostas_midia ON item_respostas (midia_id);
-- Pessoas: "não é a Ana" para este rosto. O agrupamento automático não põe mais esse rosto nessa pessoa.
CREATE TABLE rostos_negados (
    rosto_id   INTEGER NOT NULL REFERENCES rostos(id) ON DELETE CASCADE,
    pessoa_id  INTEGER NOT NULL REFERENCES pessoas(id) ON DELETE CASCADE,
    PRIMARY KEY (rosto_id, pessoa_id)
);
CREATE INDEX rostos_negados_pessoa ON rostos_negados (pessoa_id);
