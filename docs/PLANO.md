# Plano de etapas

Cada etapa termina com uma versão que funciona e passa nos testes.

| Etapa | O que entra | Pronta quando | Situação |
|------|-------------|---------------|----------|
| 0 — Fundação | Estrutura, banco com migrações e backup, HDs pelo número de série, API, janela, biblioteca de teste | O app abre, mostra os HDs e o banco é criado | **Feita (v0.0.2)** |
| 1 — Motor de varredura | Bibliotecas, varredura, hash, ExifTool, data inteligente, origem, fila, pasta vigiada, HD conectado/desconectado | A biblioteca de teste bate com o gabarito, e desligar o HD não apaga nada | **Feita (v0.1.1)** |
| 2 — Miniaturas e vídeos | Miniaturas, prévias, conversão de vídeo, Live Photos, RAW+JPG | Tudo da biblioteca de teste aparece com miniatura | **Feita e revisada (v0.2.1)** |
| 3 — Tela principal | Linha do tempo, barra de datas, visualizador, player, informações, seleção, atalhos, tema | Navegar por 50 mil fotos sem travar | **Feita (v0.3.1)** |
| 4.1 — Organização I | Tela em Svelte, favoritos, arquivo, lixeira (Lixeira do Windows), descrições, álbuns, ícones | Organizar sem mexer no HD (só a exceção confirmada da lixeira) | **Feita (v0.4.1)**, revisada no pente fino (v0.4.2) |
| 4.2 — Organização II | **Datas**: tela "Revisar datas" + correção em lote (definir data, ou somar/tirar horas e dias). **Marcadores** (tags). **Pastas**: navegar pelas pastas das bibliotecas. **Bibliotecas**: excluir subpastas e ignorar vídeos longos. Extras pedidos: **vídeos que o navegador não toca** (MKV/HEVC) tocando na hora, **séries de vídeo** em álbuns automáticos, **previsão de término** da leitura, nome provisório **"Álbum"** | Corrigir a data de 100 fotos de uma vez, e elas mudam de lugar na linha do tempo | **Feita (v0.4.4)** |
| 4.3 — Organização III | **Pasta trancada** (senha; esconde também miniatura, visualizador, baixar e busca). **Cópias repetidas** (mesma foto em vários lugares, com "manter só uma"). **Mapa de backup** (fotos que só existem num HD). **Limpeza** de mídias de pastas removidas | Nenhuma foto trancada aparece em lugar nenhum sem a senha | **Feita (v0.4.5)** — Etapa 4 completa |
| ✔ Teste de verdade | Pôr a coleção real no app (iCloud, celular, câmera) e ver desempenho, datas e erros | Milhares de fotos reais lidas sem travar | **Feito** (fotos do iCloud liberadas; Wesley testou e aprovou em 28/11/2026) |
| 5 — Momentos especiais | Eventos, viagens, aniversários e datas especiais, feriados BR, períodos da vida, "Neste dia", retrospectivas, apresentação de slides | O app acha sozinho os dias marcantes, com o nome certo | **Feita (v0.5.0)** |
| 6 — Lugares e mapa | Nome da cidade pelo GPS sem internet (base GeoNames); mapa | — | A fazer (mapa online/offline: decidir no fim) |
| 7 — IA | 7.1 busca por texto ("praia", "bolo") e fotos parecidas · 7.2 rostos e pessoas · 7.3 texto dentro de prints e documentos · 7.4 fotos quase iguais (redimensionadas, do WhatsApp) em Cópias | Achar "bolo de aniversário" sem nenhuma etiqueta | **Em andamento** — 7.1 (v0.7.0), 7.2 (v0.7.2, v0.7.3) e 7.3 (v0.7.5) feitas |
| 7.5 — Ensinar item | Itens seus ("minha moto") com "é / não é", o mesmo em Pessoas, e no Explorar e na busca | O app acha o item sozinho depois de algumas respostas | **Feita (v0.10.0)**; falta medir com a coleção real |
| 8 — Extras Google Fotos | Edição básica (sempre salva uma cópia), colagens, exportar, acesso pelo celular | — | A fazer |
| 9 — Instalador | Instalador, abrir com o Windows, atualização segura | — | A fazer (o backup automático do banco já entrou na v0.4.2) |

## Decisões deixadas para o fim do projeto (combinado com o Wesley em 27/11/2026)

- **Ordem 5 ↔ 6:** decidido — Momentos especiais virou a Etapa 5 e o Mapa a Etapa 6 (nenhuma mídia lida até agora tem
  GPS; aniversários e datas especiais dependem só das datas).
- **Nome definitivo do app:** por enquanto "Álbum" (provisório). A pasta dos dados continua `%LOCALAPPDATA%\AppFotos`
  e a do projeto `D:\AppFotos`, para nada se perder.
- **Mapa online ou offline:** online (OpenStreetMap, precisa de internet, leve) ou offline do Brasil (arquivo de alguns GB no D:).
- **Acesso pelo celular (Etapa 8):** exige senha de acesso (hoje o app só aceita o próprio PC). Opções: só na rede de casa, ou
  pelo Tailscale.
- **IA (Etapa 7):** os modelos ocupam 1–2 GB e rodam na placa de vídeo. Por enquanto ficam em `D:\AppFotos\modelos`
  (dá para mudar na tela da IA); decidir o lugar definitivo junto com o instalador.

## v0.7.5 — Etapa 7.3: texto dentro das fotos

- A IA lê o texto escrito nas fotos (prints, documentos, boletos, placas) com o PP-OCRv5 do PaddleOCR (o mesmo do
  Immich): um modelo acha as linhas, outro lê (versão "latin", com acentos). ~13 MB, no processador, pela prévia.
- Busca: as fotos com a palavra escrita vêm primeiro (sem acento, por começo de palavra; funciona mesmo sem o modelo
  da busca), depois as que a IA acha parecidas. Foto aberta: "Texto na foto" com Copiar. Explorar → "Prints e
  documentos". Interruptor próprio na tela da IA.
- Próximo: 7.4 (fotos quase iguais em Cópias). Depois: melhorias de IA, Explorar, Pessoas e localização.

## v0.7.2 — Etapa 7.2: pessoas

- A IA acha os rostos (SCRFD) e os descreve (ArcFace), pela prévia; junta os parecidos em pessoas (mínimo 3 rostos,
  limite 0,5 como o Immich). Tela **Pessoas** (dar nome, esconder, juntar duas), página de cada pessoa (assistir,
  criar vídeo), quem está na foto no visualizador (com "não é" e "quem é?"), pessoas no Explorar e na busca pelo nome.
- Bateria: fuzz de todas as rotas com a IA ligada (17 mil chamadas), 32 mil rostos sintéticos (300 pessoas, nenhuma
  misturada), 40 mil fotos, agrupamento rodando junto com as correções da tela, cliques em todas as telas.

## v0.7.0 — Etapa 7.1: busca por texto e fotos parecidas

- **IA opcional** (Ferramentas → Inteligência artificial): liga/desliga, baixa o modelo (~1,4 GB, confere o SHA-256,
  continua se a internet cair), roda na placa de vídeo (DirectML) ou no processador. Nenhuma foto sai do PC.
- **Busca** na barra de cima e **Explorar** com sugestões; resultados "mais parecidas primeiro" ou por data; dá para
  assistir e criar vídeo da busca. **Fotos parecidas** pelo botão no visualizador.
- **Lixeira "sai primeiro"** (v0.5.6 → pedido do Wesley): agrupada pelo dia em que entrou, com "Sai em X dias".

## v0.5.5 — antes da Etapa 7

- **Importar do celular** (iPhone e Android, pelo cabo USB): só o que é novo, sem duplicar o que já está no álbum,
  organizado por celular/ano/mês; nada é apagado do celular. **Backup automático** ao ligar o disco e **Verificar
  cópias** (acha arquivo estragado no disco de backup). **Escolher e ordenar as fotos do vídeo.** **Dar nome às
  músicas.** **Datas pelo nome da pasta** ("Natal 2019").

## v0.5.3 e v0.5.4 — teste de estresse e opcionais da Etapa 5

- **v0.5.3:** teste de estresse (fuzz de todas as rotas, 50 mil fotos, 20 usuários simultâneos, banco real, todos os
  botões). Corrigidos: "database is locked", lentidão em Momentos e Limpeza, entradas absurdas, backup interrompido.
- **v0.5.4:** **Criar vídeo** (MP4 com música, de um momento, álbum, período, retrospectiva ou seleção — pronto para
  o WhatsApp), **Música de cada momento** (escolhida, aleatória ou sem música; vale nos slides e no vídeo) e **aviso ao
  abrir** ("Neste dia" e aniversários chegando, uma vez por dia).

## v0.5.1 e v0.5.2 — pedidos do Wesley depois da Etapa 5

- **Apresentação:** setas nas laterais e embaixo; clique no lado da foto troca. **Música de fundo** bem baixinha
  (as 10 músicas do Wesley, separadas do áudio que ele mandou e com volume igualado; sem músicas, o app compõe uma).
  Ordem aleatória sem repetir as últimas, cada apresentação começa num ponto diferente, uma música emenda na outra.
  **Vídeo:** o som dele sobe devagar enquanto a música desce; na próxima foto a música volta. Volume na barra.
- **Vários HDs:** "Adicionar o disco inteiro" (junta as pastas dele que já estavam, sem ler de novo) e "Tirar do
  álbum" (só aquele disco sai; nada é apagado; os outros não mudam).
- **Lixeira automática:** depois de 30 dias (ou 7/15/60/90/nunca), vai para a Lixeira do Windows.
- **Backup organizado:** escolhe o disco (recomenda um sem as suas fotos), pasta "Backup Álbum" com Fotos, Vídeos,
  Capturas de tela, WhatsApp, Da internet e Séries, cada uma por ano. Copia só o que é novo, confere cada cópia
  (SHA-256), nunca apaga nada, e não copia para o mesmo disco do original. As cópias contam no mapa de backup.

## Etapa 5 (v0.5.0) — o que entrou

- **Momentos** (menu): o app olha só as fotos de câmera/celular com data confiável (prints e imagens baixadas não
  contam) e encontra:
  - **eventos**: um dia com 8 fotos ou mais (fotos separadas por mais de 5 h viram momentos diferentes);
  - **passeios**: fotos à noite e de novo na manhã seguinte, dias seguidos (15+ fotos) — "Fim de semana" quando cai
    no sábado/domingo;
  - **feriados e datas populares do Brasil** (Ano Novo, Carnaval, Páscoa, Dia das Mães/Pais, Natal...): 3 fotos já bastam;
  - **datas especiais suas** (aniversários, casamento...), cadastradas na tela Momentos, com a idade ("30 anos");
    "Chegando" mostra as próximas.
  - Os momentos se refazem sozinhos depois de cada leitura e de cada data corrigida. Nome que você muda fica;
    "Esconder" tira da lista; "Salvar como álbum" vira um álbum seu.
- **Neste dia**: faixa no alto de Fotos (e na tela Momentos) com as fotos do mesmo dia em anos anteriores (ou da mesma
  semana, se o dia estiver vazio). Dá para esconder por hoje.
- **Retrospectivas**: "Seu 2025" com números do ano e ~40 fotos escolhidas (favoritas, um pouco de cada momento e de
  cada mês, sem rajadas repetidas).
- **Períodos da vida**: capítulos com começo e fim ("Faculdade"), com a linha do tempo de cada um.
- **Apresentação de slides**: de um momento, álbum, período, retrospectiva, "Neste dia" ou da seleção — transição
  suave, zoom lento, vídeos curtos sem som, 3/5/8/12 s por foto, tela cheia.

## Etapa 4.3 (v0.4.5) — o que entrou

- **Pasta trancada** (menu): senha (pelo menos 4 caracteres) + código de recuperação mostrado uma vez. Mover pela barra de
  seleção (cadeado) ou pelo menu ⋮ da foto aberta. Sem a senha, a foto some de tudo: linha do tempo, álbuns (e capa),
  pastas, marcadores, séries, baixar, miniatura e original. Tranca ao sair da tela, ao fechar o app ou após 10 min.
- **Ferramentas** (menu) com:
  - **Cópias repetidas**: abas "No mesmo HD" (desperdício) e "Em HDs diferentes" (backup). Sugere qual manter (a que não
    tem "(1)", "- Cópia"...). "Apagar as marcadas" e "Limpar todas no mesmo HD" → Lixeira do Windows, com confirmação;
    nunca a última cópia (2ª exceção da Regra 1, decidida pelo Wesley).
  - **Mapa de backup**: % com cópia em outro HD, o que cada HD tem sozinho (por pasta) e "Ver as que só estão aqui".
  - **Limpeza**: fotos de pastas removidas do app, arquivos que sumiram do HD e miniaturas que sobraram. Guarda as que
    têm algo seu (favorito, álbum, descrição, marcador, data corrigida), a não ser que você marque. Nada no HD é apagado.

## Etapa 4.2 (v0.4.4) — o que entrou

- **Revisar datas**: tela com as fotos cuja data veio só da "data do arquivo". Selecione (ou Ctrl+A numa pasta) e use
  **Corrigir a data**: mudar para um dia/hora (mantendo a ordem e a diferença entre elas, ou todas iguais), adiantar/atrasar
  dias e horas, ou "já está certa". Tem "Desfazer". O arquivo no HD não muda; a data corrigida nunca é sobrescrita por uma releitura.
- **Marcadores**: etiquetas suas (Praia, Família...), pela barra de seleção ou no painel de informações. Tela própria.
- **Pastas**: as pastas das bibliotecas com capa e quantidade; "Ver tudo" mostra a linha do tempo da pasta;
  "Não mostrar no app" tira uma subpasta (nada é apagado).
- **Opções da biblioteca**: nome, pastas que o app não lê (escolhendo na lista) e "não ler vídeos com mais de N minutos".
- **Vídeos que o navegador não toca** (ex.: os MKV com HEVC do Black Lagoon): o app prepara o vídeo **na hora**, só o trecho
  que você está vendo (sem cópia no disco). Usa a placa de vídeo (NVENC) se houver; se o Windows souber tocar HEVC, nem
  reconverte. Barra de tempo própria, **idioma do áudio**, **legendas** de dentro do arquivo, tela cheia, volume e
  "continuar de onde parou".
- **Séries de vídeo**: vídeos com o mesmo nome e um número (1, 2, 3... / S01E05 / Episódio 7) viram um **álbum automático**,
  em ordem crescente, na seção "Séries e vídeos em sequência" de Álbuns. No fim de cada episódio o próximo começa sozinho
  (5 s, dá para cancelar). Nomes de câmera/celular (IMG_1234, VID_2023...) e clipes avulsos não viram série.
  Apagar um álbum automático faz ele não voltar.
- **Previsão de término**: na tela Bibliotecas, as 4 etapas da leitura, a porcentagem, o ritmo e "Termina em ~X min · por
  volta de HH:MM" (também na pílula do topo). O app aprende o ritmo do seu PC e guarda para a próxima vez.
- **Nome provisório: "Álbum"**.

## Pente fino de 27/11/2026 (antes da Etapa 4.2)

Conferido no PC: banco íntegro (versão 5), nenhuma tarefa travada, registro sem erros reais, e os 94 arquivos do app no D:
batem com o manifesto.

Corrigido na v0.4.2:
- Selecionar mais de ~32 mil fotos (Ctrl+A) e favoritar, arquivar ou mandar para a lixeira dava erro no banco: agora vai em lotes.
- "Excluir para sempre" mostra de que pasta sai cada arquivo e avisa quando inclui cópias guardadas em outras pastas.
- Só o próprio PC conversa com o app (proteção contra o truque "DNS rebinding" de sites maliciosos).
- Voltar para Fotos depois de ir em outra tela perdia o lugar da rolagem: agora volta ao mesmo ponto.
- **Backup automático diário do banco** (antecipado da Etapa 9): um por dia em `%LOCALAPPDATA%\AppFotos\backups` e uma cópia
  em `D:\AppFotos\backups-do-banco` (os 7 mais recentes), para o que você organiza não depender só do HD do Windows.

Pontos de atenção (não são erros):
- 82% das datas lidas até agora vieram da data do arquivo (baixa confiança). Por isso a correção de datas abre a 4.2.
- O app não lê fotos dentro de arquivos `.zip` (ex.: `D:\Fotos do iCloud.zip`): é preciso extrair para uma pasta.
- As pastas `D:\found.000` a `found.009` foram criadas pela reparação do disco e podem ter pedaços de arquivos recuperados.

Achado depois, com o **D: inteiro** adicionado como biblioteca (corrigido na v0.4.3):
- A varredura ia entrar na pasta do próprio app (imagens de teste, `node_modules`), em jogos (texturas) e nas `found.NNN`.
  Agora são puladas sozinhas. Qualquer pasta com um arquivo `.appfotos-ignorar` (ou `.nomedia`) dentro também é pulada.
- **650 fotos em `D:\BACKUP\2\Celular\Fotos do iCloud` não abrem: o Windows nega a leitura** (permissões vindas do PC
  antigo; não é "arquivo em uso"). O `liberar_pasta.bat` dá permissão de leitura ao seu usuário sem mexer nos arquivos e
  avisa se forem arquivos criptografados (EFS) da conta antiga, que só abrem lá.
- 497 mídias são de pastas removidas do app (ficam guardadas de propósito); a limpeza delas entra na 4.3.
- Os testes automáticos da tela (navegador) rodam no ambiente do Claude antes de cada entrega; no PC rodam os testes do motor e da API.
