-- Etapa 4.2: séries de vídeos em álbuns automáticos, ordem dentro do álbum e opções das bibliotecas.

-- Álbum automático de uma série de vídeos (ex.: episódios 1 a 12). NULL = álbum feito por você.
ALTER TABLE albuns ADD COLUMN serie TEXT;
-- Você apagou o álbum automático: ele não é criado de novo.
ALTER TABLE albuns ADD COLUMN oculto INTEGER NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX idx_albuns_serie ON albuns (serie) WHERE serie IS NOT NULL;

-- Posição (número do episódio) e o nome que aparece embaixo de cada vídeo da série.
ALTER TABLE album_midias ADD COLUMN posicao REAL;
ALTER TABLE album_midias ADD COLUMN rotulo TEXT;

-- Biblioteca: não ler vídeos mais longos que N minutos (NULL = lê todos).
ALTER TABLE bibliotecas ADD COLUMN ignorar_videos_min REAL;

-- Datas para revisar (confiança baixa e não corrigida por você).
CREATE INDEX idx_midias_confianca ON midias (confianca_data) WHERE confianca_data < 40;
