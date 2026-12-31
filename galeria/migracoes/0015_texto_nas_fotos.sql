-- Etapa 7.3 (IA): texto dentro das fotos (prints, documentos, placas). Lido pela prévia, no PC; nada vai para as fotos.
-- texto: tudo o que foi lido, uma linha por linha da foto. linhas: [[x, y, w, h, "texto", nota], ...] com a caixa
-- de cada linha em frações da foto (0 a 1), para destacar na foto aberta.
CREATE TABLE textos (
    midia_id  INTEGER PRIMARY KEY REFERENCES midias(id) ON DELETE CASCADE,
    modelo    TEXT NOT NULL,
    texto     TEXT NOT NULL DEFAULT '',
    linhas    TEXT,
    erro      TEXT,
    feito_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Índice de palavras para a busca (sem acento: "boleto" acha "BOLETO", "promocao" acha "Promoção").
CREATE VIRTUAL TABLE textos_busca USING fts5(
    texto, content = 'textos', content_rowid = 'midia_id', tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TRIGGER textos_busca_novo AFTER INSERT ON textos BEGIN
    INSERT INTO textos_busca (rowid, texto) VALUES (NEW.midia_id, NEW.texto);
END;

CREATE TRIGGER textos_busca_apagado AFTER DELETE ON textos BEGIN
    INSERT INTO textos_busca (textos_busca, rowid, texto) VALUES ('delete', OLD.midia_id, OLD.texto);
END;

CREATE TRIGGER textos_busca_mudou AFTER UPDATE OF texto ON textos BEGIN
    INSERT INTO textos_busca (textos_busca, rowid, texto) VALUES ('delete', OLD.midia_id, OLD.texto);
    INSERT INTO textos_busca (rowid, texto) VALUES (NEW.midia_id, NEW.texto);
END;
