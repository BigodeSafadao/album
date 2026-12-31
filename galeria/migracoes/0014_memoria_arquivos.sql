-- Memória dos HDs ("cache singelo"): quando uma pasta ou um HD sai do álbum, o app lembra, de cada arquivo,
-- o caminho, o tamanho, a data e qual foto ele era (ou que não era foto). Se a pasta/HD voltar e o arquivo estiver
-- igual, o app liga direto na foto que já conhecia: não lê o arquivo de novo, e miniaturas, IA e rostos já estão
-- prontos. Só o banco do app; nada no HD. Apagar a foto do app apaga a lembrança.
-- (Arquivos com erro não são lembrados: o erro pode ter sido passageiro, como falta de permissão.)
CREATE TABLE memoria_arquivos (
    serial            TEXT NOT NULL,
    caminho_relativo  TEXT NOT NULL,
    tamanho           INTEGER NOT NULL,
    modificado_em     REAL NOT NULL,
    midia_id          INTEGER REFERENCES midias(id) ON DELETE CASCADE,
    status            TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'ignorado')),
    erro              TEXT,
    lembrado_em       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (serial, caminho_relativo)
);
CREATE INDEX memoria_arquivos_midia ON memoria_arquivos (midia_id);

CREATE TRIGGER arquivos_lembrar AFTER DELETE ON arquivos
WHEN OLD.backup_id IS NULL AND ((OLD.status = 'ok' AND OLD.midia_id IS NOT NULL) OR OLD.status = 'ignorado')
BEGIN
    INSERT OR REPLACE INTO memoria_arquivos (serial, caminho_relativo, tamanho, modificado_em, midia_id, status, erro)
    SELECT u.serial, OLD.caminho_relativo, OLD.tamanho, OLD.modificado_em,
           CASE WHEN OLD.status = 'ok' THEN OLD.midia_id END, OLD.status, OLD.erro
    FROM unidades u WHERE u.id = OLD.unidade_id
      AND (OLD.status = 'ignorado' OR EXISTS (SELECT 1 FROM midias m WHERE m.id = OLD.midia_id));
END;
