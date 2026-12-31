-- Etapa 3: linha do tempo.
-- Achar o vídeo de uma Live Photo sem varrer a tabela inteira.
CREATE INDEX idx_midias_live ON midias (live_de);
