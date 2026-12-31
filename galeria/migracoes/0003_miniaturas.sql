-- 0003: miniaturas, vídeos, Live Photos e pilhas (Etapa 2).

ALTER TABLE midias ADD COLUMN miniatura_status TEXT NOT NULL DEFAULT 'pendente'
    CHECK (miniatura_status IN ('pendente', 'ok', 'erro'));
ALTER TABLE midias ADD COLUMN miniatura_erro TEXT;
ALTER TABLE midias ADD COLUMN cor_media TEXT;

-- Vídeos: 'compativel' = toca direto no navegador; 'ok' = convertido (cópia
-- só para assistir no app, guardada junto das miniaturas); 'pendente' = falta analisar;
-- 'longo' = não toca no navegador e é longo demais para converter sozinho (filme, episódio).
ALTER TABLE midias ADD COLUMN video_status TEXT NOT NULL DEFAULT 'nao_se_aplica'
    CHECK (video_status IN ('nao_se_aplica', 'pendente', 'compativel', 'ok', 'longo', 'erro'));
ALTER TABLE midias ADD COLUMN video_erro TEXT;
ALTER TABLE midias ADD COLUMN video_codec TEXT;
ALTER TABLE midias ADD COLUMN audio_codec TEXT;

-- Releitura de metadados: quando o app passa a ler um dado novo (ex.: o
-- identificador de Live Photo do iPhone), as mídias antigas são relidas
-- sem recalcular o hash. 2 = versão da Etapa 2.
ALTER TABLE midias ADD COLUMN versao_leitura INTEGER NOT NULL DEFAULT 1;
ALTER TABLE midias ADD COLUMN id_conteudo TEXT;

-- Live Photo: o vídeo curto aponta para a foto dele e some da linha do tempo.
ALTER TABLE midias ADD COLUMN live_de INTEGER REFERENCES midias(id);
-- Pilha (RAW + JPG): todas apontam para a principal; só ela aparece.
ALTER TABLE midias ADD COLUMN pilha_id INTEGER;
ALTER TABLE midias ADD COLUMN pilha_principal INTEGER NOT NULL DEFAULT 1;

CREATE INDEX idx_midias_miniatura ON midias (miniatura_status);
CREATE INDEX idx_midias_video ON midias (video_status);
CREATE INDEX idx_midias_id_conteudo ON midias (id_conteudo);
CREATE INDEX idx_midias_pilha ON midias (pilha_id);

UPDATE midias SET video_status = 'pendente' WHERE tipo = 'video';
