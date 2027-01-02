# Álbum

App pessoal para organizar fotos e vídeos de todos os HDs, no estilo Google Fotos, usando o Immich como referência.
"Álbum" é um nome provisório (antes "AppFotos"; a pasta do projeto e a dos dados continuam com o nome antigo).

**Versão atual:** 0.23.0 — arrumação de 5 minutos, backup completo e troca de PC, Pasta trancada organizada, IA vê o vídeo inteiro, privacidade que guarda sozinha, Legendas da IA, linha do tempo das pessoas, placa de vídeo nas IAs, Início, histórias e privacidade, menu enxuto, telas juntadas e animações, modos de desempenho e teste do PC, aprimorar fotos com IA, base para receber do celular pela internet, mapa e lugares, edição e colagem, vídeos que carregam até 100%, instalador completo (não precisa instalar o Python), atualização pela internet, segundo plano com ícone perto do relógio, e IA no próprio PC: busca por texto, pessoas, itens ensinados, coleções, texto dentro das fotos e fotos quase iguais. Próximo: escolher e ligar o caminho do celular ([docs/CELULAR.md](docs/CELULAR.md)). Veja o [plano](docs/PLANO.md), as [regras](docs/REGRAS.md) e as [decisões](docs/DECISOES.md).

## Como abrir

1. Use o atalho **Álbum** na Área de Trabalho (ou o `iniciar.bat` na pasta do app).
2. Em **Bibliotecas → + Adicionar pasta**, escolha a pasta com suas fotos. O app só lê: nada é alterado no HD.
3. Fechar a janela no × deixa o app trabalhando, com o ícone perto do relógio. Para fechar de verdade: botão direito no
   ícone → **Sair**. (Dá para mudar em Ferramentas → Segundo plano.)

## Instalar

1. Baixe o instalador: **[Instalar-Album.exe](https://github.com/BigodeSafadao/album/raw/instalador/Instalar-Album.exe)**
   (link fixo; já vem com tudo, inclusive o Python).
2. Abra o arquivo. Se o Windows mostrar "O Windows protegeu o computador", clique em **Mais informações →
   Executar assim mesmo** (o instalador não tem assinatura digital paga).
3. Avançar → Instalar → **Abrir o Álbum agora**. Não precisa instalar mais nada. Os modelos da IA
   (opcional) são baixados depois, pelo próprio app.

Para desinstalar: Configurações do Windows → Aplicativos → Álbum (ou `desinstalar.exe` na pasta do app).
Suas fotos nunca são apagadas.

## Atualizações

Com o app aberto, ele procura sozinho uma versão nova neste repositório (30 s depois de abrir e a cada 6 horas)
e mostra o aviso **"Saiu a versão X"** no canto de cima. **Atualizar agora** baixa a versão, confere cada arquivo
contra o `MANIFESTO.txt`, faz uma cópia do banco, troca os arquivos e reabre o app já na versão nova.
Se a versão nova não abrir, volta sozinho para a anterior e avisa. Fotos, banco, configurações e modelos de IA
não são mexidos. Em **Ferramentas → Atualizações** dá para procurar na hora ou desligar a busca automática.

Para publicar uma versão (desenvolvimento): subir o número em `galeria/__init__.py`, regenerar o `MANIFESTO.txt`
(`python ferramentas/verificar_projeto.py --gerar`), criar a tag `vX.Y.Z` e atualizar o `versao.json` no `main` (é ele que dispara o aviso). O instalador
(`montar_instalador.sh` e `publicar_instalador.sh`) só precisa ser refeito de vez em quando: depois de instalado, o app
se atualiza sozinho.

## Se algo der errado

Dê dois cliques em **`refazer_ambiente.bat`**. Ele apaga e recria o ambiente do zero e roda os testes. Suas fotos e o que você organizou não são tocados.

## Para mexer na tela (Svelte)

A tela fica em `tela/` (Svelte) e já vai montada em `galeria/web/`, então o app **não precisa** de Node.js para abrir.
Para mudar a tela: rode **`instalar_node.bat`** uma vez (baixa o Node.js portátil e instala o Svelte) e, depois de cada mudança, **`montar_tela.bat`**.

## Se aparecer "o Windows negou o acesso"

Acontece com backup trazido de outro PC. Dê dois cliques em **`liberar_pasta.bat`**, cole o caminho da pasta e confirme:
ele só libera a **leitura** para o seu usuário (não altera nenhum arquivo). Depois, em Bibliotecas, "Procurar de novo".

Para o app **não** olhar uma pasta (ex.: episódios de anime, texturas de um jogo), crie dentro dela um arquivo vazio
chamado `.appfotos-ignorar`.

## Como testar

Dê dois cliques em **`testar.bat`**. Ele precisa terminar com **"TODOS OS TESTES PASSARAM"**.

## Onde ficam as coisas

| O quê | Onde |
|---|---|
| Código do app | esta pasta (`D:\AppFotos`) |
| Banco, backups, logs e configurações | `%LOCALAPPDATA%\AppFotos` |
| Miniaturas | `%LOCALAPPDATA%\AppFotos\miniaturas` (configurável) |
| Biblioteca de teste | `biblioteca-teste\arquivos.zip` (extraído sozinho em `biblioteca-teste\arquivos` pelo `testar.bat`) + gabarito `esperado.json` |

## Estrutura

```
galeria/            motor do app (Python)
  migracoes/        mudanças do banco, numeradas (nunca editar as antigas)
  web/              tela
testes/             testes automáticos
tela/               código da tela (Svelte); montada em galeria/web
ferramentas/        utilitários (ex.: gerar a biblioteca de teste)
biblioteca-teste/   arquivos difíceis + gabarito
docs/               plano, regras, decisões
```

## Git (Regra 11)

O código fica em **github.com/BigodeSafadao/album** (cada versão tem a sua tag `vX.Y.Z`).
