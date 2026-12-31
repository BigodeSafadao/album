-- v0.8.1: pastas de jogo ou programa que o app reconheceu (as imagens delas não entram no álbum).
-- liberada = 1: você disse "isso é foto, mostrar de novo" (o app não ignora mais essa pasta nem as de dentro).
CREATE TABLE pastas_programa (
    unidade_id        INTEGER NOT NULL REFERENCES unidades(id) ON DELETE CASCADE,
    caminho_relativo  TEXT NOT NULL,
    tipo              TEXT NOT NULL,
    liberada          INTEGER NOT NULL DEFAULT 0,
    achada_em         TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (unidade_id, caminho_relativo)
);
