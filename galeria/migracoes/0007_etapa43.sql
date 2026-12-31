-- Etapa 4.3: senha da pasta trancada, motivo de cada exclusão e índices das ferramentas.

-- Senha da pasta trancada (só o "resumo" scrypt, nunca a senha) e o código de recuperação.
CREATE TABLE segredos (
    chave          TEXT PRIMARY KEY,
    valor          TEXT NOT NULL,
    atualizado_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Por que o arquivo foi para a Lixeira do Windows: 'lixeira' (Excluir para sempre) ou 'copia' (cópia repetida).
ALTER TABLE exclusoes ADD COLUMN motivo TEXT NOT NULL DEFAULT 'lixeira';

CREATE INDEX idx_midias_trancada ON midias (trancada) WHERE trancada = 1;
CREATE INDEX idx_arquivos_midia_status ON arquivos (midia_id, status);
