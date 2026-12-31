# Decisões técnicas

| Parte | Escolha | Por quê |
|---|---|---|
| Motor | **Python 3.13 (versão fixa)** + FastAPI | Python já é conhecido; a IA do Immich também é em Python. O 3.15 é novo demais: várias bibliotecas ainda não têm versão pronta para ele |
| Banco | SQLite (modo WAL) com migrações próprias | Um arquivo só, sem servidor; aguenta centenas de milhares de fotos |
| Tela | **Svelte 5.59.2 + Vite 8.4.0** (desde a v0.4.0). Código em `tela/`, montado em `galeria/web/` | O mesmo do Immich. A tela já vai montada: o app abre sem Node.js. Para mexer na tela: `instalar_node.bat` (Node.js 26 LTS portátil em `ferramentas\node`, sem administrador) e `montar_tela.bat` |
| Lixeira do Windows | Send2Trash 2.2.0 | Usado só em “Excluir para sempre”, depois de confirmar (exceção à Regra 1 pedida pelo Wesley) |
| Pasta trancada | Só esconde no app, com senha (Etapa 4.3). A senha não é guardada: só um resumo **scrypt** com sal. Na criação aparece um **código de recuperação** (uma vez só). A pasta tranca ao sair da tela, ao fechar o app ou depois de 10 min sem uso; 5 senhas erradas = 30 s de espera. Sem a senha, as fotos trancadas não existem para a API (nem miniatura, original, baixar, álbum, marcador, pasta) | Escolha do Wesley: o arquivo continua no lugar e visível no Explorador do Windows (Regra 1) |
| Cópias repetidas | Mesma impressão digital (SHA-256) em mais de um lugar. "Manter só uma" → Lixeira do Windows, com confirmação; fica sempre uma por HD na limpeza geral (cópia em outro HD é backup) | Escolha do Wesley (2ª exceção da Regra 1). Fotos "parecidas" (redimensionadas, do WhatsApp) ficam para a Etapa 7 (IA) |
| Linha do tempo | A tela pede os meses aos poucos e só desenha as miniaturas perto da tela ("virtualização"); fileiras justificadas por dia, dias pequenos lado a lado | Com 50 mil fotos a página continua com ~100 miniaturas de cada vez. A API manda cada foto em formato compacto (~60 bytes) |
| Janela | Microsoft Edge em "modo app" (`--app=`) | Já vem no Windows; parece um programa, sem barra de endereço |
| Dados das fotos | ExifTool **13.64**, empacotado em `ferramentas/bin/exiftool-13.64-win.zip` e extraído sozinho na primeira vez | É o mesmo do Immich, o leitor mais completo que existe. Vem junto com o app, sem instalar nada |
| Impressão digital | SHA-256 do arquivo inteiro | Identifica a mídia pelo conteúdo (Regra 2) |
| Vigia de pastas | watchdog 7.1.1 | Usa o aviso do próprio Windows quando um arquivo aparece ou some |
| Fuso horário | tzdata 2026.6, padrão `America/Sao_Paulo` | O Windows não traz a base de fusos que o Python usa |
| Imagens | Pillow + pillow-heif (+ rawpy para RAW) | iPhone e câmeras |
| Vídeos | FFmpeg **9.0.2** (pacote `imageio-ffmpeg` 0.8.1) | Vem pronto pelo pip. Converte com a placa NVIDIA (NVENC) quando dá, senão pelo processador (x264) |
| Miniaturas | WebP: miniatura até 512 px e prévia até 1920 px; cor média para o fundo enquanto carrega | Pequenas e rápidas; o Edge abre WebP nativamente |
| Vídeos para assistir | Cópia MP4 H.264 até 1280 px só quando o navegador não toca o original (HEVC do iPhone, AVI, WMV...). MKV com H.264 só troca de "caixa" (rápido) | O original nunca é alterado |
| Vídeos longos que o navegador não toca | **Preparados na hora** (`/assistir`): o FFmpeg manda um MP4 "em pedaços" a partir do ponto escolhido; H.264 e HEVC (se o Windows tocar) só trocam de caixa, o resto é convertido (NVENC, senão x264). Legendas de texto viram WebVTT (guardadas junto das miniaturas) | Sem cópia de GBs no disco; abre em ~1 s. Barra de tempo própria porque o navegador não sabe a duração de um vídeo que ainda está sendo feito |
| Séries de vídeo | Álbuns automáticos (`albuns.serie`) lendo título + número no nome do arquivo; só vídeos | Pedido do Wesley (animes). Nomes de câmera/celular e datas no nome ficam de fora |
| Nome | **"Álbum"** (provisório) | O definitivo é escolhido no fim. As pastas de dados e do projeto continuam "AppFotos" para nada se perder |
| Modo jogo | Com uma janela em tela cheia, miniaturas e conversões esperam | Não pesar o PC enquanto você joga |
| IA | ONNX Runtime + DirectML (Etapa 7) | Roda no Windows e usa a placa de vídeo |
| Pessoas (rostos) | **InsightFace buffalo_l** (`immich-app/buffalo_l`, ~180 MB): SCRFD acha, ArcFace descreve (512 números). Junta com cosseno ≥ 0,5 e no mínimo 3 rostos, como o Immich | Mesmo par do Immich. Lê a prévia de 1920 px. Rosto corrigido por você (juntar, "não é", "quem é?") fica marcado como manual e o agrupamento automático não mexe mais |
| Busca por texto e parecidas | **SigLIP 2 ViT-B-16** (`immich-app/ViT-B-16-SigLIP2__webli`, ~1,4 GB), vetores de 768 números guardados em float16 no banco | Entende português (o ViT-B-32 do CLIP original só inglês; o NLLB pesa mais de 2 GB). Lê a miniatura de 512 px, então não precisa do HD ligado. Modelos em `D:\AppFotos\modelos` (padrão, dá para mudar) |
| Instalador | PyInstaller + Inno Setup (Etapa 9) | Gera o instalador `.exe` |

## O que NÃO vamos ter (do Immich)

Vários usuários, login, OAuth, compartilhamento com parceiro, links públicos, chaves de API, transmissão para TV, Docker, PostgreSQL e Redis.

## Diferenças de propósito em relação ao Immich

- HD desconectado **não** manda fotos para a lixeira (no Immich, manda).
- Mover ou renomear arquivo **não** perde álbuns nem descrições (no Immich, perde).
- Data lida também do **nome do arquivo** (no Immich, não).
- **Momentos especiais** muito além de "Neste dia" e aniversário.
