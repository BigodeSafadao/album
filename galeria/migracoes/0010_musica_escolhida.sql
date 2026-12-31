-- 0010: música escolhida para um momento, álbum, período ou retrospectiva (slides e vídeo exportado).
-- chave: "momento:12", "album:3", "periodo:1", "retrospectiva:2025"...
-- musica: nome do arquivo na pasta de músicas, ou '' = sem música. Sem linha = aleatória.
CREATE TABLE musica_escolhida (
    chave   TEXT PRIMARY KEY,
    musica  TEXT NOT NULL
);
