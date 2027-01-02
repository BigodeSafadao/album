# Histórico de versões

## 0.23.0 — arrumação de 5 minutos

- **Arrumação de 5 minutos** (no Início e em Ferramentas): umas 20 perguntas por vez, de tipos variados: quem é, é ou não é, qual das quase
  iguais fica, isto é íntimo. Vale na hora, dá para voltar uma, e o que você pular só volta em 3 semanas.
- **Conferir a IA** na Pasta trancada: o que ela guardou sozinha, começando pelo que tem menos certeza. "Não é íntimo" devolve para Fotos e
  ensina; "Está certo" tira da lista e mantém guardado. Também com a foto aberta (tecla N).


## 0.22.0 — backup completo, troca de PC e busca rápida

- **Backup com a Pasta trancada**: os itens dela vão com senha (AES-256) e nomes sorteados. Abre com a senha dela ou com o código de recuperação.
  Quem já tinha senha: a chave nasce na próxima vez que abrir a Pasta trancada. Cada cópia é reaberta e conferida depois de gravada.
- **Backup da organização**: nomes, álbuns, pastas e o que a IA leu e aprendeu vão junto (as 3 últimas cópias).
- **Trazer de um backup** (Mapa de backup): em outro PC ou disco, tudo volta. O app reconhece as fotos pelo conteúdo, e a IA não lê de novo.
  Se os originais da Pasta trancada se perderem, as cópias com senha são devolvidas.
- **Código de recuperação novo**, para quem perdeu o antigo (Pasta trancada → ajustes).
- **Mais rápido**: a busca repetida e a lista de itens ensinados não percorrem mais o banco inteiro a cada pedido.


## 0.21.0 — Pasta trancada organizada

- A Pasta trancada abre já separada: por tipo (fotos, vídeos, mangá, desenhos, prints), por pessoa e por pasta do HD. Dá para ver só fotos ou só vídeos.
- **Suas pastas** dentro dela: escreva o que procura e a IA enche sozinha, ou ponha os itens com a mão. "Não é daqui" tira, e a IA não põe de novo.
- **Busca própria**, que olha só o que está lá dentro. O que você procura não fica no endereço nem no histórico.
- **Apagar** funciona lá (um, vários ou a tecla Delete). Ela tem a própria lixeira, que só abre com a senha; a Lixeira comum não mostra nem esvazia esses itens.
- Corrigido: sem uso por 10 minutos, ela agora tranca mesmo. Antes, a própria tela aberta renovava o tempo.

## 0.20.1 — vídeo ocupa a tela toda

- O vídeo sempre aumenta até a borda da janela ou da tela cheia. Antes, o menor que o monitor ficava pequeno, no meio.
- Ao aumentar, a placa de vídeo amplia com uma curva suave e realça a nitidez. Se o PC não der conta, isso se desliga sozinho.
- Vídeo em pé (ou quadrado): no lugar das faixas pretas, um fundo borrado e escuro do próprio vídeo.
- **Preencher a tela** (tecla Z): corta as sobras de vídeos antigos (4:3, por exemplo). Não aparece quando cortaria demais.

## 0.20.0 — vídeos por inteiro e privacidade que guarda sozinha

- **Vídeos**: a IA olha 12 quadros espalhados de cada vídeo (24 acima de 30 minutos), e não mais um só. Busca, legendas, itens e privacidade usam
  todos. Ao passar o mouse, a prévia percorre o vídeo do começo ao fim. Depois de olhado, vídeo comum também pode aparecer no Início.
- **Privacidade**: com a senha da Pasta trancada criada, a IA guarda lá sozinha o que achar íntimo. "Não é" devolve a foto e ensina a IA. O que
  você tirar com a mão ela não guarda de novo, e dá para devolver tudo de uma vez. Nenhum arquivo muda de lugar no HD.
- **Grupos** na Privacidade: por pessoa, mangá, desenhos, vídeos e prints, com resposta para o grupo inteiro.
- **Varinha no player** (tecla Q): nitidez, luz e cor na hora, pela placa de vídeo, sem criar arquivo.
- **Placa de vídeo nas IAs**: clicar no texto da opção não desliga mais, e a mudança avisa na tela com "Desfazer".

## 0.19.2 — legenda dos vídeos

- Vídeo não ganha mais legenda de documento, print ou logotipo por causa do quadro de abertura.

## 0.19.1 — ajustes das legendas e da placa

- Com um jogo em janela e a opção "Continuar", as IAs também usam a placa de vídeo. Só em tela cheia elas voltam para o processador.
- Legendas: frases mais naturais, "Você" também para quem se chama "Eu" em Pessoas, e "Não é íntima" quando a IA desconfia à toa.

## 0.19.0 — legendas, linha do tempo das pessoas e placa de vídeo nas IAs

- **Legenda**: no painel de informações (i), uma frase em português com quem aparece (os nomes que você deu; o seu vira "Você"), o que há na
  foto, onde e em que cidade. Usa a leitura que a IA já fez, sem baixar nada. Dá para guardar como descrição, dizer que está errada ou clicar
  no que a IA viu para achar outras fotos. Foto suspeita de ser íntima não ganha legenda.
- **Linha do tempo** em cada pessoa: o rosto mudando com os anos, a idade (com a data de nascimento), com quem e onde ela apareceu em cada ano, e
  "Assistir ano por ano" em tela cheia. Fotos com data duvidosa ficam de fora, e as íntimas contam, mas não aparecem.
- **Placa de vídeo nas IAs** (DirectML, também a integrada): o app testa cada modelo contra o processador e só usa a placa onde ela é mais
  rápida e dá a mesma resposta. Com jogo aberto, as IAs voltam para o processador. O resultado aparece em Ferramentas → Desempenho.

## 0.18.1 — régua da privacidade

- A IA só pede para conferir a partir de 65%. Entre 50% e 65% a foto fica de fora do Início sem perguntar.

## 0.18.0 — Início, histórias e privacidade

- **Início**: saudação pela hora, lembrança do dia, histórias, datas especiais chegando e fotos dos últimos dias. É a tela que abre. A faixa
  "Neste dia" de Fotos e o aviso ao abrir saíram, porque o Início faz esse papel.
- **Histórias**: "Há 3 anos", últimas semanas, momentos sorteados do dia e o resumo de um ano, em tela cheia, uma atrás da outra, com uma barrinha
  por foto e música. O sorteio muda a cada dia. As apresentações ganharam a própria foto embaçada no lugar das bordas pretas.
- **Privacidade**: a IA dá uma nota de 0 a 100 a cada foto já lida. As suspeitas ficam fora do Início, das histórias, de Neste dia, de Descobrir
  e das capas de momentos e coleções, e continuam em Fotos. Também ficam de fora o que ainda não foi lido, os vídeos e as pastas em que quase
  tudo é íntimo. Em Ferramentas → Privacidade você confere (imagens embaçadas), e as respostas ensinam as parecidas.

## 0.17.1 — com jogo aberto, você escolhe

- **Parar ou continuar** quando há um jogo ou programa pesado aberto, em qualquer modo (também em tela cheia). De fábrica, para.
  Troca pela barra de cima ("Continuar" / "Dar a vez"), em Desempenho ou no ícone perto do relógio, e vale na hora.
- Continuando, o Windows atende o jogo primeiro e o app usa o que sobrar, mesmo em força total.
- A força total agora também obedece a essa escolha (antes só parava com tela cheia).

## 0.17.0 — menu enxuto e animações

- **Menu**: de 17 para 7 itens e o grupo "Mais". Favoritos, Pastas e Marcadores ficam em Álbuns; Arquivo, Lixeira e Pasta trancada, em "Mais";
  Revisar datas, Importar do celular e os HDs, em Ferramentas. A marca azul desliza até o item escolhido.
- **Meus HDs**: junta Bibliotecas e Unidades. Cada disco mostra o espaço usado e as pastas dele; os números técnicos ficam em "Detalhes".
- **Limpeza e cache** e **Cópias e quase iguais** viraram um cartão cada. Ferramentas em três grupos, com textos curtos.
- **Animações**: a foto cresce a partir da miniatura e volta para ela ao fechar; passar de foto desliza; entrar e voltar de uma tela
  desliza para lados opostos. "Menos animações" em Desempenho desliga tudo, e o app respeita a mesma opção do Windows.

## 0.16.2 — a IA não para à toa

- Corrigido: ao abrir um modelo, o antivírus do Windows trabalha um pouco, e o app achava que era outro programa pedindo o PC.
- Teste feito com o PC ocupado não deixa mais a IA com núcleos de menos.

## 0.16.1 — a varinha usa a placa de vídeo quando ela ganha

- O teste confere se a placa de vídeo (também a integrada ao processador) devolve a mesma imagem e, se for mais rápida, a varinha passa a usá-la.
- Corrigido: com outros programas em uso moderado, a IA parava e não voltava.

## 0.16.0 — desempenho

- **Modos** (Ferramentas → Desempenho): automático (leve enquanto o PC está em uso, força total depois de 3 minutos parado), leve, médio e força total.
- **Ajuste constante**: a cada 2 segundos o app mede quanto os outros programas usam do processador. Com uso alto (jogo em janela, por
  exemplo), a IA para, e volta depois de 30 segundos de folga. Em força total, só a tela cheia faz parar.
- **Teste de 2 minutos**: mede núcleos, tamanho de bloco, 1, 2 e 3 IAs juntas, placa de vídeo e memória. IAs só rodam juntas se
  renderem pelo menos 10% a mais e houver memória. O app avisa quando uma peça do PC mudou.
- **Varinha**: continua com prioridade sobre tudo, e um balão avisa quando a foto é borrada ou pequena demais.
- **Aprimorar sozinho**: agora vem desligado, inclusive para quem já tinha o app.
- Corrigido: com zoom, arrastar a foto pegava a imagem como arquivo em vez de mover.

## 0.15.2 — aprimorar no ritmo do seu processador

- Na primeira vez, o app mede qual tamanho de bloco e quantos núcleos são mais rápidos neste PC, e guarda a medição.

## 0.15.1 — aprimorar mais rápido

- O modelo foi reescrito com operações equivalentes e mais rápidas, e o app mede quantos núcleos dão o melhor tempo em cada PC.
- O motor do app pede ao Windows para ficar fora do "modo de eficiência", que freia programas sem janela.

## 0.15.0 — aprimorar com IA e base para receber do celular

- **Aprimorar com IA**: botão da varinha na foto aberta (atalho Q). Resolução até 4K, menos granulado e serrilhado, luz e contraste
  melhores, com "Segure para comparar" e "Salvar cópia". Modelo Real-ESRGAN (BSD, 4,7 MB), que já vem no app. Usa o processador; se
  houver placa de vídeo, mede os dois e fica com o mais rápido. Nos rostos entra mais da foto original, para não trocar traços.
- **Em segundo plano**: com a janela fechada, o app aprimora as fotos já lidas, por ordem de chegada, começando pelas menores que 4 mil
  pixels. Prints e fotos com texto ficam de fora. Usa até 20 GB (dá para mudar em Ferramentas → Inteligência artificial).
- **Prioridade**: a foto em que você clica para todo o resto. Um minuto depois de terminar, o app volta às outras.
- **Receber pela internet** (Ferramentas), desligado: porta só de envio com uma chave por celular, página para o navegador do celular,
  WebDAV (PhotoSync, FolderSync), API para o Atalho do iPhone, e busca em mini servidor próprio, pasta sincronizada ou Nextcloud.
  A pasta `mini-servidor` tem o servidor pronto para um computador à parte. Detalhes em docs/CELULAR.md.

## 0.14.0 — mapa e lugares, vídeos até 100%, edição e colagem

- **Mapa e lugares**: as fotos no mapa (OpenStreetMap) e a lista das cidades. A cidade sai de uma lista que vem com o app, sem
  internet; com internet, o app completa com o bairro, a rua ou o nome do lugar e guarda. Os pedaços do mapa já vistos também
  ficam guardados. Só as coordenadas são enviadas, nunca as fotos; as da pasta trancada e da lixeira não são consultadas.
- **Lugar deduzido**: foto da câmera sem GPS, tirada até 3 horas de outra com lugar conhecido, fica no mesmo lugar (e diz isso).
- **Dizer onde foi**: selecione as fotos e escolha a cidade, um endereço ou um ponto no mapa. O arquivo não muda.
- O lugar aparece nas informações da foto, em Explorar e na busca.
- **Vídeos**: ao abrir, o vídeo carrega inteiro, com a porcentagem na tela até 100%. Arquivos que o navegador entende são lidos
  do HD para a memória; os outros são preparados em pedaços, na velocidade máxima, e dá para pular na hora. Botões de voltar e
  avançar 10 segundos. Enquanto um vídeo toca, a IA e os outros trabalhos pesados esperam.
- **Editar** (E): Melhorar (luz, cor, granulado e nitidez), ajustes, filtros, cortar, endireitar, girar e espelhar. Salva uma
  cópia em Imagens\Álbum\Edições, com a data e o lugar da original. A original nunca muda.
- **Colagem** de 2 a 20 fotos, sem cortar os rostos quando dá. Salva em Imagens\Álbum\Colagens.

## 0.13.1 — quase iguais mais rigorosas

- **Fotos quase iguais**: duas fotos seguidas (segundos de diferença) não caem mais no mesmo grupo por causa da cópia
  pequena de uma delas. Páginas de documento são comparadas também pelos traços das letras. Ícones ficam de fora.
- "Ficar só com a melhor de todas" só tira as menores (ou de mesmo nome). As do mesmo tamanho ficam para você olhar.
- **Coleções da IA** só aparecem quando a IA reconhece bem o assunto nas suas fotos.
- O modelo grande lê as fotos antes dos detalhes: é o que mais melhora a busca.

## 0.13.0 — IA reforçada, fotos quase iguais, segundo plano e instalador completo

- **IA reforçada**: um segundo modelo, bem maior (SigLIP 2 SO400M, licença Apache 2.0), lê as fotos depois do primeiro, e as
  notas dos dois são somadas na busca e nos itens. Baixa sozinho (~4,6 GB) em PC com 14 GB de memória ou mais. A busca
  responde na hora com o modelo rápido e melhora a lista quando o grande abre. O que já foi lido continua valendo.
- **A IA age sozinha quando tem certeza**: junta pessoas repetidas sem perguntar e anota num diário, com **Desfazer**.
  Também ajusta o quanto um rosto precisa parecer conforme as suas respostas.
- **Coleções da IA** em Explorar (Motos, Praia, Aniversários...), montadas sozinhas.
- **Fotos quase iguais**: aba nova em Cópias, com a mesma foto em tamanhos diferentes (original e WhatsApp). A melhor fica; as
  outras vão para a lixeira do app, e favoritos, álbuns e marcadores passam para a que fica.
- **Segundo plano**: fechar a janela deixa o app trabalhando, com o ícone perto do relógio (abrir, pausar, sair). Dá para
  ligar junto com o Windows em Ferramentas → Segundo plano.
- **Instalador completo**: um arquivo só, com o Python e as bibliotecas dentro. Não precisa instalar mais nada.

## 0.12.0 — a IA olha os detalhes

- **Detalhes**: além da foto inteira, a IA olha cada foto em 5 partes ampliadas. A busca e os seus itens passam a achar
  objetos pequenos ou no canto. Em 1.000 fotos públicas rotuladas, o acerto da busca foi de 0,757 para 0,807, e só nos
  objetos pequenos de 0,337 para 0,407.
- **Rostos de perto**: procura de novo os rostos pequenos, de lado ou meio tapados que passaram na primeira vez. Só
  acrescenta: os rostos já achados e o que você ensinou não mudam.
- **Texto**: lê primeiro as fotos com cara de print, documento ou placa (o app aprende isso com as que já leu). Nenhuma
  fica de fora, só muda a ordem.
- Os trabalhos longos dão a vez: foto nova e o que você ensina em Pessoas entram na hora, sem esperar a fila acabar.
- Nada do que já foi lido é refeito. O andamento de cada etapa aparece em Ferramentas → Inteligência artificial.

## 0.11.0 — ensinar quem é quem, "Não sei" e busca que não trava

- **Pessoas → Juntar**: clique em todas que são a mesma pessoa e junte de uma vez. A IA aprende esses rostos (de lado,
  com o celular na frente), e fotos novas parecidas já entram na pessoa certa.
- **São a mesma?**: o app mostra lado a lado as pessoas que podem ser a mesma. Nunca junta sozinho; dá para voltar atrás.
- **Quem é?** na barra de seleção: diga quem está na foto, mesmo que a IA não tenha achado o rosto. Na tela da pessoa,
  **Não é** e **É outra** corrigem quando ela confundiu.
- **Não sei (?)** em Revisar, para pessoas e itens: guarda em **Em dúvida**, onde a foto aparece grande, com zoom, ao
  lado de outros rostos da pessoa e das fotos da mesma hora. Só o que você decide ensina a IA.
- **Busca**: a tela de resultados roubava o cursor da caixa, e o que você digitava não chegava nela. Corrigido. Agora a
  busca acompanha a escrita, e apagar tudo volta para o Explorar.
- **Busca mais rápida**: cada busca já feita fica guardada, as sugestões do Explorar ficam prontas, e a leitura das fotos
  dá passagem enquanto você procura.
- O que a IA já leu continua guardado nas atualizações (banco v18): nada é lido de novo.

## 0.10.1 — fotos primeiro, vídeos por último

- A fila agora termina **todas as fotos** (leitura, miniaturas, IA, rostos e texto) e só então passa para os vídeos,
  **do mais leve para o mais pesado**. Antes, um vídeo de vários GB segurava a IA por horas.
- Foto nova passa na frente dos vídeos que faltam.

## 0.10.0 — ensinar item ("é" / "não é")

- **Ensinar item**: selecione de 5 a 10 fotos da sua moto, dê um nome, e o app procura as outras. Em **Revisar**, ele
  mostra uma foto por vez e você responde **É** (S) ou **Não é** (N); cada resposta melhora as próximas.
- Só as suas respostas ensinam: os palpites do app nunca viram exemplo sozinhos. Com menos de 3 exemplos ele só
  pergunta, não classifica.
- Fotos novas entram no item sozinhas quando o app tem certeza; as duvidosas vão para a revisão.
- **Pessoas**: o mesmo Revisar, para os rostos em que a IA ficou na dúvida. Um "não é" vale para sempre.
- **Explorar** mostra "Seus itens", e a busca pelo nome ("minha moto") abre o item.
- Usa a leitura que a IA já fez de cada foto: não baixa nada novo e não precisa de placa de vídeo.

## 0.9.5 — volume do vídeo com número

- No player de vídeo, a barra de volume ficou mais comprida e ganhou um número discreto ao lado (0 a 100, ou
  "mudo"), que acompanha o volume de verdade (barra, tecla M ou botão do alto-falante).

## 0.9.4 — "Atualizar agora" que não fazia nada

- Com duas janelas do Álbum abertas (ou uma que ficou aberta durante a atualização), o aviso velho continuava
  com o botão **Atualizar agora**, que não fazia nada. Agora:
  - a janela que ficou na versão antiga **recarrega sozinha** quando o app já foi atualizado;
  - ao **voltar para a janela**, o aviso é conferido na hora;
  - se a atualização já começou em outra janela, esta **acompanha** e mostra "Atualizando o Álbum…";
  - o botão vira **"Preparando…"** no clique, e se o app já estiver na versão mais nova, ele diz isso.
- O botão ↻ do topo procura **fotos novas** nos HDs (não atualiza o app). Agora a dica dele diz isso, e, se houver
  versão nova do app, ele traz o aviso de atualizar de volta.

## 0.9.3 — ajustes do primeiro teste no PC novo

- O cartão **"Atualizado para a versão X"** aparece logo que o app reabre (antes demorava ~1 minuto): a tela
  confere a cada 3 s nos primeiros 2 minutos, e o ajudante da atualização confere só a porta do app (no Windows,
  cada porta fechada custava ~2 s).
- **PerfLogs, Config.Msi, inetpub e OneDriveTemp** (pastas de sistema do C:) são puladas: some o último aviso de
  "pastas sem permissão" no disco do Windows.

## 0.9.2 — disco C: sem aviso falso de "sem permissão"

- No disco do Windows, as **junções** ("Usuário Padrão", "Documents and Settings", "Minhas Músicas" e
  "Minhas Imagens" dos Documentos Públicos...) são só atalhos para outras pastas e o Windows não deixa abri-las.
  O app tentava entrar nelas e avisava "34 pastas sem permissão" à toa. Agora são puladas sem aviso (e a mesma
  pasta não é lida duas vezes).
- Primeira atualização feita pelo próprio app no PC novo (teste do "Atualizar agora").

## 0.9.1 — instalador de um arquivo só

- **Instalar-Album.exe**: baixa um arquivo, clica e instala (sem extrair pasta nenhuma). Link fixo, sempre da
  versão mais nova: github.com/BigodeSafadao/album/raw/main/instalar/Instalar-Album.exe
- Instala só para o seu usuário (não pede administrador) em `%LOCALAPPDATA%\Programs\Album` (dá para escolher
  outra pasta), cria o atalho **Álbum** na Área de Trabalho e no Menu Iniciar e já abre o app no final.
- **Desinstalar** pelo Menu Iniciar/Configurações do Windows → Aplicativos, ou pelo `desinstalar.exe` da pasta.
  Pergunta se apaga também o banco e as miniaturas (padrão: não). As fotos nunca são apagadas.
- Sem o Python 3.13 no PC, o app instala e **continua sozinho** (antes pedia para fechar e abrir de novo).

## 0.9.0 — no GitHub e atualização pela internet

- O código agora fica no **GitHub** (github.com/BigodeSafadao/album), com uma tag para cada versão.
- **O app avisa sozinho quando sai uma versão nova**: procura 30 s depois de abrir e a cada 6 horas e mostra
  "Saiu a versão X" no canto de cima, com o que mudou. **Atualizar agora** baixa, confere cada arquivo contra o
  MANIFESTO (download estragado = nada é trocado), faz uma cópia do banco, troca os arquivos e **reabre já na
  versão nova** — a janela que estava aberta recarrega sozinha. Bibliotecas novas são instaladas sem janela preta.
- **Se a versão nova não abrir**, o app volta sozinho para a versão anterior e avisa o motivo. A cópia dos
  arquivos de antes fica em `%LOCALAPPDATA%\AppFotos\atualizacao\anterior`; o registro, em `logs\atualizacao.log`.
- Fotos, banco, configurações, `.venv` e modelos de IA não são mexidos pela atualização.
- **Ferramentas → Atualizações**: versão instalada, "Procurar agora", "Ver no GitHub" e liga/desliga a busca automática.
- Importação do celular em andamento segura a atualização até terminar.

## 0.8.1 — pastas de jogo ou programa ficam fora do álbum

- O app reconhece pastas de **jogo ou programa** pela "assinatura" delas e não mostra as imagens que estão dentro
  (personagens, fundos, botões, ícones): jogos de história (Ren'Py), Unity, RPG Maker, Godot, programas
  (Electron como o TikTok LIVE Studio, .exe com .dll), pacotes de site/dados de jogo (como os dados da Riot do
  App LoL) e projetos de programação. No C: do Wesley eram ~60 mil dos 64 mil itens.
- O que já tinha entrado sai do álbum (nada é apagado do HD nem do banco); **favoritos, fotos em álbum e com
  descrição ficam**. Jogo baixado depois também fica de fora, sem esperar a próxima varredura.
- Proteções: pastas típicas de foto (DCIM, Câmera, WhatsApp Images, Imagens, Downloads, Área de Trabalho, Backup...)
  e a pasta escolhida como biblioteca nunca são ignoradas inteiras; um instalador .exe solto não basta.
- Tela **Bibliotecas → Pastas de jogo ou programa**: a lista do que foi reconhecido, com **Isso é foto, mostrar de
  novo** (o app lembra) e **Ignorar de novo**.
- Corrigido (achado na bateria de testes): um pedido com número absurdo podia deixar o banco preso numa gravação
  pela metade, e o botão Atualizar ficava esperando. Agora qualquer erro desfaz a gravação na hora.
- Banco versão 16.

## 0.8.0 — ícone, sem janela preta e tela de carregamento

- **Ícone do app** (original: uma foto com sol e montanhas e outra atrás, sobre degradê roxo-azul-ciano), no
  atalho, na janela, na barra de tarefas e na barra de cima do app (no lugar dos quadradinhos coloridos).
- **Atalho "Álbum"** na Área de Trabalho e no Menu Iniciar, criado sozinho na primeira abertura. Abre **sem a
  janela preta** (o motor roda escondido, pelo `pythonw`).
- **Tela de carregamento** na hora do clique (ícone, nome, frases do que está ligando, barra animada); quando o
  motor fica pronto, ela abre o app sozinha. Se demorar demais, explica o que fazer.
- **Fechar a janela do app desliga o motor** (45 s depois, para dar tempo de recarregar a página ou o PC voltar
  da suspensão). Importação do celular em andamento segura o desligamento até terminar.
- Erro na hora de abrir aparece numa **caixa de mensagem** do Windows (sem janela preta não haveria onde ver).
- O `iniciar.bat` continua conferindo e instalando o que precisa e abre o app sem janela preta;
  `iniciar.bat console` abre com a janela preta (para diagnóstico).

## 0.7.8 — botão Atualizar e HD externo que "pisca"

- **Botão Atualizar** (barra de cima, ↻): procura HDs novos, varre de novo todas as pastas e HDs do álbum que estão
  conectados e tenta outra vez os arquivos que deram erro passageiro.
- **HD externo que "pisca"**: no HD externo 01 (E:), 159 de 160 arquivos deram "dispositivo inexistente" /
  "argumento inválido" — o Windows perde o HD por um instante (USB, cabo, energia, HD dormindo). Agora o app espera
  e tenta de novo na hora (até 3 vezes), e erro de leitura do disco é tentado de novo em toda varredura (antes só
  erro de permissão era).
- **Pastas sem permissão** (HD que veio de outro PC): a tela Bibliotecas agora avisa quantas são e explica o
  `liberar_pasta.bat`.

## 0.7.7 — busca traduzida e calibrada nas fotos de verdade

- Calibrado nas 1.711 fotos do Wesley com a página de diagnóstico: o modelo entende **muito melhor inglês** (as fotos
  certas se destacam ~35% mais). "praia" não achava nenhuma das fotos de praia; "beach" achou 42, todas certas.
- A busca agora é **traduzida para o inglês dentro do app** (dicionário próprio de ~500 palavras e frases de foto,
  sem internet): "espelho" e "frente do espelho" → selfie no espelho; "praia" → beach; "biquíni" → bikini;
  "vestido vermelho" → red dress. Nome ou palavra que o dicionário não conhece fica em português, junto.
- Corte calibrado em duas réguas: quando a coisa claramente está nas fotos (melhor nota ≥ 0,11), vai mais longe
  (z ≥ 2, até 0,032 da melhor — "moto": 139 fotos, todas da moto); quando nada se destaca (ex.: "girafa"), fica
  rigoroso (z ≥ 3). Resultado nas fotos do Wesley: espelho 257 → 27, praia 256 → 36 (antes nenhuma era de praia).

## 0.7.6 — busca mais certeira

- **A busca mostrava quase a biblioteca inteira** ("espelho", "praia", "biquíni": ~260 resultados, a maioria sem
  nada a ver). O corte antigo deixava tudo até 0,10 abaixo da melhor nota — no SigLIP isso é quase tudo. Agora o
  corte olha a biblioteca inteira e só fica o que **se destaca** para aquela busca. Uma palavra solta também vira
  "uma foto de …", o que ajuda a IA a entender.
- O corte é calibrado com as fotos de verdade e pode ser ajustado em `configuracoes.json` → `"ia_busca"`.
- Página de diagnóstico (só no PC): `http://127.0.0.1:8765/api/ia/diagnostico-busca?q=espelho` mostra as fotos com a
  nota da IA e onde o corte cai.

## 0.7.5 — Etapa 7.3: texto dentro das fotos

- **A IA lê o texto escrito nas fotos**: prints, documentos, boletos, comprovantes de Pix, cardápios, placas. Usa os
  modelos PP-OCRv5 do PaddleOCR, os mesmos do Immich (um acha as linhas de texto, o outro lê — versão "latin", que
  conhece os acentos do português). ~13 MB, baixados e conferidos como os outros, na tela da IA. Roda no
  processador, pela prévia, em segundo plano. **Nada é escrito nas fotos.**
- **Busca**: escrever "boleto", "pix maria" ou "CPF" traz primeiro as fotos com essas palavras escritas (sem
  precisar de acento: "promocao" acha "Promoção"; pedaço do começo da palavra também vale), depois as que a IA acha
  parecidas. Funciona até antes de baixar o modelo grande da busca.
- **Foto aberta** (Informações): "Texto na foto", com o botão **Copiar** (ótimo para copiar um código de barras,
  endereço ou número de um print).
- **Explorar → Prints e documentos**: todas as fotos com bastante texto.
- **Ferramentas → Inteligência artificial**: interruptor "Ler o texto dentro das fotos" e o andamento da leitura.
- **Bateria de testes**: modelos de verdade num documento de 40 linhas (todas lidas, acentos certos), print escuro de
  celular (5 de 5 linhas), fotos sem texto (nenhum texto inventado); busca em 50 mil fotos com texto em ~10 ms;
  fuzz de todas as rotas (17 mil chamadas, 0 erros); concorrência com o motor lendo (banco íntegro).
- Banco versão 15. 6 testes novos (o caminho todo com modelos de mentira que "leem" blocos coloridos).

## 0.7.4 — quando o motor fecha

- **"Failed to fetch" ao abrir foto ou favoritar / rolagem sem carregar**: era o motor do app (a janela preta)
  que tinha sido fechado; com a prévia nova a tela continuava parecendo funcionar. Agora aparece um aviso claro
  ("O motor do app está fechado — abra o Álbum de novo") e a tela volta sozinha quando ele ligar.
- Clicar na janela preta não pausa mais o motor (o Windows congelava o programa no "modo de seleção").
- O registro agora diz **por que** o motor fechou (janela fechada, Windows desligando, erro) e quedas graves vão
  para `logs\falha_grave.log`. Erros do servidor também entram no `app.log`.

## 0.7.3 — cache do app, Descobrir e pessoas removidas

- **Corrigido: a busca por texto falhava no PC com placa de vídeo** (erro do DirectML em português, que nem dava
  para ler). O modelo de texto agora roda no processador (é rápido: só uma frase), e todos os modelos de IA
  (fotos e rostos) passam sozinhos para o processador se a placa der erro.
- **Cache do app** (Ferramentas → Cache do app): mostra quanto o app guarda (miniaturas, prévias, rostos, a prévia da
  tela) e tem **Limpar o cache** para quando o app ficar lento ou com miniatura errada — nenhuma foto, álbum, nome ou
  leitura da IA se perde; dá para pedir também para refazer as miniaturas ou os vídeos convertidos.
- **Abre mais rápido**: a tela de Fotos, Explorar, Pessoas e Momentos aparece na hora com o que estava da última vez
  (prévia guardada no app) e se atualiza sozinha em seguida. O navegador do app guarda até 1 GB de miniaturas.
- **Memória dos HDs**: se uma pasta ou HD sai do álbum e depois volta (ou você troca de HD e volta para o antigo), o
  app reconhece os arquivos que não mudaram e não lê tudo de novo: álbuns, favoritos, miniaturas, IA e pessoas voltam
  na hora. Só fica no banco do app; nada é escrito no HD.
- **Explorar → Descobrir**: fotos e vídeos ao acaso, em miniaturas menores, rolando sem fim; clique abre a foto;
  **Misturar** sorteia de novo.
- **Fileira de pessoas** no Explorar com setas e rolagem pela rodinha do mouse; **barras de rolagem escuras** no app
  todo (combinando com o tema escuro e o claro).
- **× na pessoa** (Pessoas e Explorar) para tirar quem você não conhece. Ela não volta quando a IA roda de novo
  (rostos novos parecidos caem nela, escondidos); "Desfazer" logo depois e "Mostrar as removidas" para trazer de volta.
- Banco versão 14. 6 testes novos (171 no total); fuzz 16 mil chamadas sem erro.

## 0.7.2 — Etapa 7.2: pessoas (rostos)

- **Pessoas** (novo item no menu): a IA acha os rostos nas fotos e junta os da mesma pessoa (precisa aparecer em
  pelo menos 3 fotos). Usa o mesmo par de modelos do Immich (InsightFace buffalo_l, ~180 MB, baixado na tela da IA e
  conferido). Roda no PC, pela prévia de cada foto, em segundo plano. **Nada é escrito nas fotos.**
- **Dar nome**: clique na pessoa e escreva. Se já existir alguém com o mesmo nome, o app pergunta se são a mesma
  pessoa e junta.
- **Juntar duas** (quando a IA separou a mesma pessoa em duas), **esconder** quem não interessa (com "Mostrar as
  escondidas"), **Assistir** e **Criar vídeo** de uma pessoa.
- **Na foto aberta** (Informações): quem aparece nela; clique para ver as fotos da pessoa; **×** = "não é essa
  pessoa"; rosto sem pessoa tem "Quem é?" para escolher alguém ou criar uma pessoa nova. Correções suas nunca são
  desfeitas pelo agrupamento automático.
- **Explorar** mostra as pessoas; **buscar o nome** ("Ana") abre as fotos dela — funciona até com a IA da busca
  desligada.
- Fotos na lixeira ou na pasta trancada não contam nas pessoas, e o rosto delas não aparece sem a senha.
- `diagnosticar_ia.bat` agora confere também os modelos de rostos e mostra o quanto os rostos da mesma pessoa se
  parecem (para ajustar o limite com as suas fotos).
- **Bateria de testes:** fuzz de todas as rotas com a IA ligada (17.463 chamadas, 0 erros); 32 mil rostos de 300
  pessoas sintéticas (agrupou as 300, nenhuma misturada, 10 s; rostos novos caem na pessoa certa 50/50); busca em 50
  mil fotos em 43 ms; agrupamento rodando junto com junções e correções (0 erros, banco íntegro); 445 cliques em
  todas as telas. **Achado e corrigido:** com 40 mil fotos, abrir uma pessoa levava 2 s e a lista de pessoas 1,1 s;
  agora 5 ms e 0,2 s. Também: nome da busca ficava na barra ao trocar de tela; busca vazia agora abre o Explorar.
- Banco versão 13. 7 testes novos (o caminho todo com modelos de mentira que "veem" quadrados coloridos).

## 0.7.0 — Etapa 7 começou: busca por texto e fotos parecidas (IA no próprio PC)

- **Inteligência artificial** (Ferramentas → Inteligência artificial). Começa **desligada** (Regra 13): o app
  funciona igual sem ela. Ligando, baixa uma vez o modelo **SigLIP 2** (o mesmo do Immich, que entende português;
  ~1,4 GB) para `D:\AppFotos\modelos` (dá para escolher outra pasta). O download confere cada arquivo pelo SHA-256 e,
  se a internet cair, continua de onde parou. Depois a IA "lê" cada foto e vídeo em segundo plano (pela miniatura,
  então não precisa do HD ligado), na **placa de vídeo** (DirectML) ou no processador, e espera se houver jogo em
  tela cheia. **Nenhuma foto sai do computador.**
- **Busca por texto**: a barra "Pesquisar" lá em cima agora funciona. Escreva do jeito que falaria ("praia", "bolo
  de aniversário", "cachorro na neve", "captura de tela"). Resultados "mais parecidas primeiro" ou "por data", com
  Assistir e Criar vídeo. Lixeira e pasta trancada nunca aparecem.
- **Explorar** (menu): sugestões prontas para clicar. Pessoas e texto dentro das fotos entram aqui nas próximas partes.
- **Fotos parecidas**: novo botão na foto aberta mostra as parecidas com ela.
- **Lixeira — "Sai primeiro"** (agora o padrão): agrupada pelo dia em que cada item entrou, com "Sai amanhã",
  "Sai em 12 dias"... Dá para voltar para "Data da foto" no seletor ao lado de "Esvaziar lixeira".
- `diagnosticar_ia.bat`: confere a placa de vídeo e os modelos e mostra as notas de algumas buscas (serve para
  ajustar o corte da busca com as suas fotos).
- Banco versão 12. 10 testes novos (o caminho todo, com um modelo de mentira que entende três cores).

## 0.5.6 — Dias na lixeira, mouse em cima mais caprichado e relevo no topo

- **Lixeira: contador de dias em cada item.** Um anel no canto mostra há quantos dias o item está lá, contando do
  1 (entrou hoje) até o prazo (30 dias, ou o que estiver escolhido). A cor vai do **branco** (dia 1), passando pelo
  amarelo e laranja, até o **vermelho** no último dia; o anel vai se fechando junto. Nos 3 últimos dias ele pulsa.
  Mouse em cima: "29 de 30 dias" e, parado, a data em que entrou e quantos dias faltam para ir para a Lixeira do
  Windows. Vira o dia sozinho, com a tela aberta.
- **Mouse em cima de uma foto ou vídeo:** cresce mais (9%), com um movimento de mola suave, contorno claro, sombra
  mais funda e um pouco mais de brilho; as outras escurecem levemente para a escolhida se destacar. A da beirada
  cresce para dentro (não fica cortada).
- **Relevo entre o topo e as fotos:** a faixa "Neste dia / Nesta semana" virou uma prateleira em relevo, com sombra
  por cima das fotos. Ao rolar, em qualquer tela de fotos (momentos, álbuns, lixeira...), as fotos passam "por baixo"
  do topo, com uma sombra e uma linha de luz, em vez de sumirem numa tarja reta.
- 1 teste novo.

## 0.5.5 — Importar do celular, backup automático e mais (antes da Etapa 7)

- **Importar do celular** (novo item no menu): conecte o **iPhone ou o Android** pelo cabo USB, desbloqueie
  (iPhone: "Confiar"; Android: "Transferência de arquivos"). O app mostra quantas fotos e vídeos são novos, copia só
  esses, confere cada um e guarda em **D:\Fotos do celular\<celular>\<ano>\<ano-mês>** (dá para escolher outra
  pasta). Entram no álbum na hora. Foto que já está no álbum (ex.: veio pelo backup do iCloud) ou que você excluiu
  não volta duplicada. Da próxima vez traz só o que for novo. **Nada é apagado do celular.** iPhone: câmera (DCIM).
  Android: câmera, imagens, capturas de tela, filmes e o que chegou pelo WhatsApp. Parar e continuar depois funciona.
  Se o celular não aparecer: `diagnosticar_celular.bat`.
- **Backup automático:** com o disco de backup ligado, o app copia sozinho o que for novo (15 s depois de conectar e
  a cada 6 horas) e confere um pouco das cópias antigas por vez. Liga/desliga por disco no Mapa de backup.
- **Verificar cópias:** relê todas as cópias do backup e compara com o original. Cópia estragada vira
  `.estragado` (não é apagada) e o próximo backup refaz; cópia que sumiu também é refeita.
- **Criar vídeo → Escolher as fotos:** marque quais entram (até 150) e arraste para mudar a ordem.
- **Dar nome às músicas** (Ferramentas e janela de música): ouça um trecho e escreva o nome; os momentos que usavam
  a música continuam com ela.
- **Datas pelo nome da pasta:** em Revisar datas, pastas como "Natal 2019", "Viagem julho 2017" ou "Carnaval 2020"
  viram sugestão ("25 de dezembro de 2019"). Aplicar muda só o dia no app (a hora de cada foto continua), dá para
  desfazer, e "Não é isso" esconde a sugestão. Nas suas pastas de hoje não há nomes com data, então nada aparece.
- Banco versão 11. 8 testes novos.

## 0.5.4 — Vídeo do momento, música de cada momento e aviso ao abrir

- **Criar vídeo** (botão em Momento, Álbum, Período, Retrospectiva e na barra de seleção): vira um MP4 com abertura
  (título sobre a primeira foto), fotos com zoom lento, fotos em pé inteiras sobre fundo desfocado, vídeos curtos com
  o próprio som (a música abaixa enquanto eles falam), transições suaves e a sua música entrando e saindo devagar.
  WhatsApp (720p, menor) ou Alta (1080p); 2 a 5 s por foto. Momento grande: entram as favoritas e o resto espalhado
  (até 50 itens e 10 vídeos de 6 s, ~1,5–2 min). Mostra antes a duração e o tamanho; barra de progresso com tempo
  restante; dá para fechar a janela (o app avisa quando fica pronto) ou cancelar. Salva em **Vídeos\Álbum**, nunca
  sobrescreve, e o vídeo toca ali mesmo. Usa a placa de vídeo se houver (se falhar, faz pelo processador).
- **Música de cada momento** (ícone de nota): aleatória (padrão), sem música ou uma das suas — com "ouvir um trecho".
  A escolhida toca primeiro, desde o começo, nos slides e no vídeo.
- **Aviso ao abrir o app** (uma vez por dia): "Neste dia" (com "Assistir") e aniversários/datas de hoje ou dos próximos
  7 dias. "Não mostrar mais" desliga; religa pelo ícone de relógio na tela Momentos.
- Cabeçalhos das telas não quebram mais em duas linhas em janela estreita (a data encurta e os botões viram ícones).
- **Achado no reteste:** dois cliques ao mesmo tempo em "Fazer backup agora" podiam começar dois backups na mesma
  pasta (um atrapalhava o outro; nenhuma cópia saía errada). Agora só um começa. O mesmo para "Criar vídeo".
- Banco versão 10. 6 testes novos: 140 testes.

## 0.5.3 — Teste de estresse

Bateria pedida pelo Wesley: fuzz de todas as 98 rotas (12.792 chamadas com entradas ruins), 50 mil fotos,
20 usuários simultâneos com o motor trabalhando (17 mil ações), uma cópia do banco real, 305 cliques em todas as
telas e cenários de falha no meio do backup. O que foi achado e corrigido:

- **"database is locked" com muita coisa ao mesmo tempo:** favoritar, marcar, mudar data ou limpar cópias
  enquanto o motor lia as fotos às vezes falhava (26 em 15 mil). Agora cada gravação espera a sua vez
  (BEGIN IMMEDIATE) e a varredura solta a vez a cada segundo, mesmo num HD inteiro com muitas pastas.
  Depois: 0 erros em 17 mil ações.
- **Momentos 5 vezes mais rápido** com muitas fotos (2,3 s → 0,45 s com 50 mil): a retrospectiva procurava as
  fotos de cada momento varrendo o ano inteiro. Mesmo resultado, por busca binária.
- **Limpeza 2 vezes mais rápida:** a pasta de miniaturas era percorrida duas vezes.
- **Números absurdos e fotos que não existem** (id gigante, capa de álbum apagada, marcar fotos inexistentes,
  caractere nulo num caminho) davam erro interno; agora respondem "inválido".
- **Backup:** se o disco de backup encher ou for desconectado no meio, para na hora com um aviso claro (antes
  tentaria arquivo por arquivo). Cópia pela metade de quando o app foi fechado no meio é limpa na próxima vez.
- **Momentos:** um título que você editava enquanto o app recalculava os momentos podia ser sobrescrito.
- Mensagens mais claras para arquivos que não são fotos de verdade ("File format error" do ExifTool: no seu HD
  são arquivos de jogo com nome .jpeg e fotos danificadas/recuperadas pela metade).
- Retrospectiva de um ano sem fotos agora diz isso, em vez de mostrar tudo zerado.
- 6 testes novos (cenários difíceis): 134 testes.

## 0.5.2 — Suas músicas, vários HDs, lixeira automática e backup organizado

- **Suas músicas nos momentos:** o áudio de 2h42 enviado era a mesma playlist de ~32 min repetida 5 vezes; dela
  saíram **10 músicas** (cortadas nas pausas e mudanças de ritmo, com volume igualado em −20 LUFS), instaladas na
  pasta de músicas do app. Tocam como som ambiente (bem abaixo do volume normal), em ordem aleatória sem repetir as
  últimas, começando num ponto diferente a cada apresentação, uma emendando na outra.
- **Vídeo nos momentos:** entra com som; o som do vídeo sobe devagar enquanto a música desce até quase sumir; na
  próxima foto o vídeo sai e a música volta devagar. Volume da música na barra da apresentação e em Ferramentas.
- **Vários HDs:** em Unidades e HDs, "Adicionar o disco inteiro" (pastas desse disco que já estavam no álbum são
  juntadas, sem ler de novo) e "Tirar do álbum" (mostra antes quantas fotos deixam de aparecer; nada é apagado e os
  outros discos não mudam).
- **Lixeira automática:** o que fica 30 dias na lixeira do app vai sozinho para a Lixeira do Windows (7, 15, 30, 60,
  90 dias ou nunca, na tela da Lixeira). Se uma cópia estiver em HD desligado, sai quando o HD voltar.
- **Backup organizado** (Ferramentas → Mapa de backup): escolha o disco (o app recomenda um sem as suas fotos) e o
  app cria "Backup Álbum" com Fotos, Vídeos, Capturas de tela, WhatsApp, Da internet e Séries, separados por ano.
  Copia só o que é novo, confere cada cópia byte a byte, nunca apaga nem substitui, pula a lixeira e a pasta trancada
  e não copia para o mesmo disco do original. Barra de progresso com tempo restante; dá para pausar e continuar.
  As cópias contam no mapa de backup e abrem a foto se o HD original faltar.
- Corrigido: o vigia de pastas (mudanças em tempo real) não respeitava as pastas marcadas para ignorar.
- Banco versão 9. 6 testes novos: 128 testes.

## 0.5.1 — Apresentação melhor e com música

- **Música nas apresentações:** uma música instrumental calma (piano suave, fundo de cordas e baixo), composta
  na hora pelo próprio app — sem arquivos e sem direitos autorais, um pouco diferente a cada vez. Toca baixinho,
  some junto quando a apresentação pausa e abaixa sozinha enquanto um vídeo toca com som.
  Botão de nota musical (ou tecla **M**) liga/desliga, e a escolha fica guardada.
- **Suas músicas:** em Ferramentas → Música das apresentações → "Abrir pasta de músicas". Arquivos MP3, M4A,
  OGG, WAV ou FLAC colocados lá tocam no lugar da música do app, em ordem aleatória.
- **Navegar com o mouse:** clicar no lado esquerdo da foto volta, no lado direito avança, no meio pausa.
  Setas grandes nas laterais e setas na barra de baixo; no toque, arrastar para o lado também troca.
  Os controles ficam visíveis por mais tempo depois de mexer o mouse.
- Corrigido: a seta "anterior" do visualizador de fotos tinha mudado de desenho na 0.5.0.
- 1 teste novo: 122 testes.

## 0.5.0 — Etapa 5: momentos especiais
- **Momentos** (novo menu): eventos, passeios e fins de semana, feriados do Brasil e as suas **datas especiais**
  (aniversários, casamento), achados sozinhos a partir das fotos de câmera/celular. Renomear, esconder e
  "Salvar como álbum".
- **Neste dia** no alto de Fotos: as fotos do mesmo dia em anos anteriores.
- **Retrospectivas** de cada ano ("Seu 2025") e **períodos da vida** ("Faculdade").
- **Apresentação de slides** em momentos, álbuns, períodos, retrospectivas, "Neste dia" e na seleção.
- Banco versão 8. 9 testes novos: 121 testes.

## 0.4.6 — Janela preta mais limpa e diagnóstico de acesso
- A janela preta (o motor) não lista mais pasta por pasta sem permissão: mostra um resumo no fim da varredura.
  Também avisa quando a janela do app abriu e o endereço, caso ela não apareça.
- Novo `diagnosticar_acesso.bat`: só lê e anota por que o Windows nega acesso às fotos do iCloud (permissões ou
  criptografia da conta antiga), para escolher a correção certa.
- `liberar_pasta.bat` refeito: o diagnóstico mostrou que as fotos do iCloud não estão criptografadas, mas têm
  permissões do PC antigo que nem deixam ler as permissões. Agora ele toma posse de cada arquivo (takeown), volta as
  permissões ao normal do HD (icacls /reset), confere quantas abrem e anota tudo em liberar-pasta.txt.

## 0.4.5 — Etapa 4.3: pasta trancada, cópias repetidas, mapa de backup e limpeza (Etapa 4 completa)
- **Pasta trancada**: senha + código de recuperação; esconde a foto de todo o app (inclusive miniatura, original e baixar)
  até você digitar a senha. O arquivo continua no mesmo lugar do HD. Tranca sozinha ao sair da tela ou após 10 min.
- **Ferramentas** (novo menu):
  - **Cópias repetidas**: a mesma foto em vários lugares; sugere qual manter; "Apagar as marcadas" e "Limpar todas no
    mesmo HD" mandam para a **Lixeira do Windows**, com confirmação, e nunca apagam a última cópia.
  - **Mapa de backup**: quanto da coleção tem cópia em outro HD e o que só existe em cada HD.
  - **Limpeza**: tira do app fotos de pastas removidas e arquivos que sumiram do HD, e apaga miniaturas que sobraram.
- Banco versão 7. 6 testes novos: 112 testes.

## 0.4.4 — Etapa 4.2: datas, marcadores, pastas, vídeos MKV e séries · o app agora se chama "Álbum"
- **Nome provisório "Álbum"** (o definitivo fica para o fim). Pastas e dados continuam onde estavam.
- **Revisar datas** (menu, com contador): correção em lote — mudar para uma data mantendo a ordem, adiantar/atrasar,
  ou confirmar que está certa. Com "Desfazer". Também no visualizador (lápis ao lado da data, ou menu ⋮).
- **Marcadores**: etiquetar várias fotos de uma vez, ou uma no painel de informações; tela Marcadores.
- **Pastas**: navegar pelas pastas das bibliotecas, com capa e quantidade; "Ver tudo" e "Não mostrar no app".
- **Opções da biblioteca**: renomear, escolher pastas que o app não lê e ignorar vídeos longos.
- **Vídeos que não tocavam agora tocam** (MKV, HEVC, AVI...): preparados na hora, sem cópia no disco, com barra de tempo,
  troca do idioma do áudio, legendas embutidas, tela cheia e "continuar de onde parou". Atalhos J/L (±10 s), C, M, Enter.
- **Séries de vídeo viram álbuns automáticos** em ordem crescente (ex.: Black Lagoon 1 a 12), com "Assistir/Continuar",
  marca de "Assistido" e o próximo episódio começando sozinho.
- **Leitura com previsão de término**: etapas, porcentagem, ritmo e "termina por volta de HH:MM"; a pílula do topo também mostra.
- Plano: Momentos especiais virou a Etapa 5 e o Mapa a Etapa 6; decisões de mapa, celular e IA ficaram para o fim.
- Banco versão 6. 30 testes novos: 106 testes.
- Corrigido (no mesmo dia): a lista de álbuns dava erro no SQLite do Python do Windows (mais antigo que o dos testes daqui).

## 0.4.3 — Pente fino (2): D: inteiro como biblioteca
- A varredura pula sozinha a pasta do próprio AppFotos (imagens de teste e da tela não viram "fotos"), pastas de jogos
  (Genshin, Riot, Epic, Xbox...), `found.000`…`found.009` do chkdsk, `Recovery` e `msdownld.tmp`.
- Pasta com um arquivo `.appfotos-ignorar` (ou `.nomedia`, o padrão do Android) dentro é pulada com tudo o que tem nela.
  Nada que já estava no app vira "ausente" por isso.
- O erro "Sem permissão para ler" agora diz o motivo certo: arquivo em uso por outro programa **ou** acesso negado pelo
  Windows (comum em backup trazido de outro PC).
- Novo `liberar_pasta.bat`: dá ao seu usuário permissão de **leitura** numa pasta, sem alterar nenhum arquivo, e avisa
  se houver arquivos criptografados pela conta do PC antigo.
- 4 testes novos: 76 testes.

## 0.4.2 — Pente fino (revisão geral antes da Etapa 4.2)
- **Backup automático diário do banco** (antes só existia antes de cada mudança de versão): um por dia em `%LOCALAPPDATA%\AppFotos\backups` e uma cópia em `D:\AppFotos\backups-do-banco` (ficam os 7 mais recentes). Álbuns, favoritos e descrições não dependem mais só do HD do Windows.
- Corrigido: com mais de ~32 mil fotos selecionadas (Ctrl+A), favoritar, arquivar ou mandar para a lixeira dava erro.
- "Excluir para sempre" agora mostra de que pasta sai cada arquivo e avisa quando inclui cópias guardadas em outras pastas.
- Segurança: só o próprio PC conversa com o app (bloqueia sites maliciosos que tentam se passar por ele).
- Corrigido: ao voltar para Fotos depois de abrir outra tela, a rolagem voltava para outro lugar.
- Plano revisado (`docs/PLANO.md`): 4.2 começa pelas datas, "teste de verdade" com a coleção real antes da Etapa 5, e decisões pendentes listadas.
- 4 testes novos: 72 testes.

## 0.4.1 — Ícones caprichados
- Todos os ícones viraram desenhos de verdade, no estilo do Google Fotos (Material Design), no lugar dos emojis e símbolos: estrela (fica amarela e "pula" ao favoritar), adicionar a álbum, arquivar (caixa com seta), lixeira, mostrar na pasta, baixar (seta para a bandeja), restaurar, excluir para sempre, informações, zoom, setas e o menu lateral inteiro.
- Menu ⋮ do visualizador com ícone em cada opção e o atalho do teclado ao lado.
- Dicas dos botões (o texto ao parar o mouse em cima) num balão no estilo do Google, mais rápido que a caixinha do Windows.

## 0.4.0 — Etapa 4.1: Svelte, favoritos, arquivo, lixeira e álbuns
- **A tela agora é feita em Svelte** (o mesmo do Immich), na pasta `tela/`. Tudo o que já existia continua igual: linha do tempo rápida, barra de datas, seleção, visualizador, prévia de vídeo, tema. Ela já vai montada; o `instalar_node.bat` instala o Node.js portátil (sem administrador) e o Svelte, para quando quisermos mudar a tela.
- **Favoritos** (★): na foto aberta (tecla **F**) ou em várias selecionadas. Tela própria de Favoritos.
- **Arquivo** (🗄, **Shift+A**): tira da tela Fotos sem apagar nada; continua nos álbuns e favoritos. Tela própria de Arquivo.
- **Lixeira do app** (🗑, tecla **Delete**): a foto sai de todas as telas e fica na Lixeira até você restaurar. Sempre com **“Desfazer”** no aviso.
- **Excluir para sempre / Esvaziar lixeira**: pede confirmação, mostra quantos arquivos (contando cópias, vídeo da Live Photo e RAW) e manda para a **Lixeira do Windows**, de onde ainda dá para recuperar. Cópias em HD desconectado não são apagadas: o item fica na lixeira do app até o HD voltar. Tudo fica registrado.
- **Álbuns**: criar, renomear (clique no nome), escolher a capa, apagar o álbum (as fotos ficam), **adicionar fotos** escolhendo na linha do tempo ou pela seleção (＋), remover do álbum. Tela de Álbuns com capas e período.
- **Descrição** em cada foto (painel de informações, tecla I). O painel também mostra em quais álbuns a foto está.
- No visualizador: ★, lixeira, “Adicionar a um álbum” e “Arquivar” no menu ⋮. Ao mandar para a lixeira ou arquivar, já mostra a próxima foto.
- Banco versão 5 (álbuns, marcadores, registro de exclusões e pasta trancada prontos para as próximas partes).
- 5 testes novos (organização, Lixeira do Windows, HD desconectado): 68 testes.

## 0.3.1 — Pedidos do Wesley na tela principal
- **Mouse em cima de uma foto ou vídeo**: a miniatura cresce um pouco, com sombra, para mostrar qual item está apontado.
- **Vídeos tocam uma prévia** dos primeiros 4 segundos (sem som) quando o mouse para em cima. A prévia é feita na primeira vez e guardada (pequena, ~200 KB), então das próximas vezes é na hora, mesmo com o HD desconectado.
- **Clicar na parte preta** em volta da foto ou do vídeo aberto fecha e volta para a linha do tempo, no mesmo lugar. Clicar em cima do vídeo continua pausando/tocando.
- A janela preta não enche mais de "ConnectionResetError": era só o Windows avisando que a tela cancelou o carregamento de uma miniatura que saiu da tela (inofensivo). Agora esse aviso é ignorado.
- Abrir o `iniciar.bat` com o app já aberto não liga um segundo app no mesmo banco: só abre a janela do que já está rodando.
- Os testes não dependem mais do que está na tela do PC: com um jogo ou vídeo em tela cheia (até no outro monitor), o teste do motor esperava à toa e falhava.
- 2 testes novos (prévia de vídeo e aviso inofensivo): 63 testes.

## 0.3.0 — Etapa 3: Tela principal
- **Linha do tempo no estilo Google Fotos**: fotos e vídeos por data, mais novos primeiro, agrupados por mês e por dia ("Hoje", "Ontem", "ter., 24 de nov."). As fileiras enchem a largura toda e os dias com poucas fotos ficam lado a lado.
- **Aguenta 50 mil fotos sem travar**: a tela só carrega os meses perto de onde você está e só desenha as miniaturas visíveis. Testado com 50 mil fotos.
- **Barra de datas** à direita, com os anos: passe o mouse para ver o mês e arraste (ou clique) para pular direto. Ao rolar, um balão mostra o mês atual.
- **Tamanho das fotos** ajustável em 5 níveis (botões − e +, Ctrl + rodinha ou Ctrl +/−). A tela não perde o lugar.
- **Seleção**: ✓ em cada foto, ✓ no dia para selecionar o dia todo, Shift + clique para selecionar um intervalo, Ctrl + A para tudo. Barra de seleção com **Baixar** (uma foto baixa o original; várias viram um ZIP feito na hora, sem ocupar espaço no disco) e **Mostrar na pasta** (abre o Explorador com o arquivo marcado).
- **Visualizador novo**: abre rápido com a miniatura e troca pela prévia em alta. **Zoom** com a rodinha, duplo clique (tamanho real) ou +/−, e arrastar para andar pela foto; ao aproximar muito, carrega o original. Setas para anterior/próxima, Esc ou o botão Voltar do mouse para sair, e a linha do tempo volta mostrando a foto vista.
- **Player de vídeo** com a cópia compatível quando precisa, e aviso claro quando o vídeo não toca. **Live Photo**: botão LIVE ou Espaço.
- **Painel de informações** (tecla I): data por extenso e de onde ela veio, nome, megapixels, tamanho, câmera, vídeo, GPS (com link para o mapa), origem, RAW+JPG e **onde está cada cópia** (avisa HD desconectado ou arquivo sumido).
- A janela do app abre maximizada. Títulos de dias com uma foto só não se encavalam mais em janelas estreitas.
- **Tema claro e escuro** (botão no topo; segue o Windows na primeira vez).
- **Atalhos do teclado**: tecla ? mostra todos.
- Fotos novas aparecem sozinhas enquanto o app lê, **sem a tela pular**.
- A tela agora fica em arquivos separados (`galeria/web/`). O navegador sempre confere se há versão nova (nada de tela velha presa no cache).
- 6 testes novos da API da linha do tempo, incluindo 50 mil fotos: 61 testes.

## 0.2.1 — Revisão da Etapa 2
- Revisão completa no PC: banco íntegro, nenhuma tarefa com falha, toda miniatura marcada como pronta existe no disco. Os 10 arquivos com erro da pasta DOWNLOADS foram conferidos um a um: estão mesmo danificados (não é falha do app).
- **Vídeo de celular gravado em pé** agora é guardado em pé (largura × altura certas). Importante para a grade da Etapa 3 não deixar esses vídeos achatados.
- **Capa embutida** em clipes (comum em vídeos baixados) nunca é confundida com o vídeo: miniatura, análise e cópia usam sempre o vídeo de verdade.
- **Fotos de 200 megapixels** e panorâmicas gigantes não são mais barradas pelo limite de segurança do Pillow.
- Foto **CMYK com perfil de cor** (gráfica, scanner) é convertida pelo perfil.
- Miniatura pedida pela tela enquanto o motor gera a mesma não dá mais erro (arquivo temporário com nome único).
- Mídias já lidas são relidas sozinhas uma vez (versão de leitura 3) para corrigir a medida dos vídeos em pé.
- 6 testes novos com arquivos difíceis (vídeo em pé, capa embutida, CMYK, PNG 16 bits, transparente, foto de 108 MP, gravação simultânea): 55 testes.

## 0.2.0 — Etapa 2: Miniaturas e vídeos
- **Miniatura (até 512 px) e prévia (até 1920 px)** em WebP para toda foto e vídeo, guardadas pela impressão digital (cópias da mesma foto não geram duas vezes). Funcionam com o HD desconectado.
- Formatos: JPG, PNG, GIF, WebP, HEIC/HEIF (iPhone), AVIF, TIFF, PSD, BMP e **RAW** (usa a prévia embutida). Foto girada sai na posição certa; cores convertidas para sRGB.
- **Vídeos**: miniatura a partir de um quadro; vídeos que o navegador não toca (HEVC do iPhone, AVI, WMV...) ganham uma cópia MP4 só para assistir. MKV com H.264 só troca a "caixa" (rápido). Usa a placa NVIDIA quando possível.
- **Vídeos longos** (mais de 10 min, como filmes e episódios) num formato que o navegador não toca não ganham cópia automática, para não encher o disco.
- Arquivo travado por outro programa (ex.: torrent) ou protegido pelo Windows: mensagem clara e nova tentativa na próxima varredura.
- "Arquivos com problema" agora mostra também mídias que foram lidas mas não abrem (vídeo ou imagem danificados).
- **Live Photos**: foto + vídeo curto viram uma coisa só (etiqueta LIVE e botão "Ver Live").
- **RAW + JPG** da mesma foto ficam empilhados: aparece só o JPG.
- **Releitura de metadados**: mídias lidas por versões antigas são relidas sozinhas, sem recalcular nada pesado.
- **Modo jogo**: com jogo ou vídeo em tela cheia, o trabalho pesado espera.
- Tela **Fotos (prévia)**: grade por mês com visualizador de foto e vídeo (setas, Esc, informações, abrir original).
- 46 testes (biblioteca de teste com 31 arquivos: + foto girada, Live Photo, RAW+JPG e vídeo HEVC).

## 0.1.1 — Proteção contra disco com problema
- O disco D: corrompeu arquivos do app depois de gravados (sistema de arquivos danificado; o Windows reparou).
- Novo `MANIFESTO.txt` com a impressão digital de cada arquivo do app. O `iniciar.bat` confere tudo antes de abrir; o `testar.bat` confere também as bibliotecas da `.venv`.
- Novo `refazer_ambiente.bat`: apaga e recria o ambiente do zero, baixando as bibliotecas sem cache, e roda os testes.

## 0.1.0 — Etapa 1: Motor de varredura
- **Bibliotecas**: escolher pastas pela tela (sem digitar caminho). Pastas dentro de outras são recusadas.
- **Varredura em 2 fases**: (1) achar arquivos, rápido; (2) ler cada um: impressão digital (SHA-256), metadados (ExifTool 13.64), data e origem.
- **Data inteligente**: dentro da foto → dentro do vídeo (UTC convertido para o horário de Brasília) → nome do arquivo (WhatsApp, prints de Android/Windows/Mac, Pixel, Samsung, Facebook) → data do arquivo. Guarda de onde veio, confiança e precisão ("só o dia").
- **Origem**: câmera, WhatsApp, print, internet, editada.
- **Tipo pelo conteúdo**, não pela extensão. Arquivos vazios ou corrompidos viram "erro" sem travar o resto.
- **Mover/renomear** não perde nada: a mídia é reconhecida pelo conteúdo.
- **HD desconectado** nunca marca nada como apagado; pasta sem acesso ou vazia de repente também não.
- **Motor em segundo plano** com fila salva no banco, pausa/retomada, monitor de HDs (HD que volta é varrido) e vigia de pastas (foto nova aparece sozinha).
- Ignora pastas de sistema, lixeira e bibliotecas de jogos (Steam); ignora as pastas do próprio app.
- Tela "Bibliotecas": progresso, resumo, últimas mídias lidas e arquivos com problema.
- 38 testes automáticos (gabarito completo da biblioteca de teste).

## 0.0.2
- Python fixado na versão 3.13. O 3.15 não tinha versão pronta do pydantic-core e tentava compilar do zero.
- Dependências instaladas só como pacotes prontos (`--only-binary`): se faltar algum, o erro aparece claro em vez de tentar compilar.
- O `iniciar.bat` refaz o ambiente sozinho se ele tiver sido criado com outra versão do Python.

## 0.0.1 — Etapa 0: Fundação
- Estrutura do projeto e pasta de dados do app em `%LOCALAPPDATA%\AppFotos`.
- Banco SQLite com migrações versionadas, backup automático antes de migrar e proteção contra banco mais novo que o app.
- Estrutura inicial: unidades, bibliotecas, mídias (por hash), arquivos (cópias físicas), fila de tarefas.
- Detecção dos HDs do Windows pelo número de série do volume, com lembrança de HDs desconectados.
- Caminhos relativos ao HD, com tratamento de caminho longo, acentos e maiúsculas/minúsculas.
- API mínima e tela "Unidades e HDs".
- Biblioteca de teste com 25 arquivos difíceis e gabarito, guardada em zip (preserva os bytes exatos).
- 16 testes automáticos.
