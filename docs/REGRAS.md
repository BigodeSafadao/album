# Regras de ouro do AppFotos

Estas regras valem para o projeto inteiro. Qualquer mudança no código precisa respeitar todas elas.
A coluna "Onde está" mostra em que parte do código cada regra já foi aplicada.

| # | Regra | Onde está |
|---|-------|-----------|
| 1 | **Os originais nunca são alterados.** O app só lê os HDs. Tudo o que você organiza (favoritos, álbuns, lixeira do app, descrições...) fica no banco do app. **Três exceções**, decididas pelo Wesley, sempre mandando para a **Lixeira do Windows** (dá para recuperar): (1) “Excluir para sempre” na Lixeira do app, depois de confirmar; (2) “Apagar as marcadas / Limpar todas no mesmo HD” em **Cópias repetidas**, depois de confirmar, que nunca apaga a última cópia de uma foto e só apaga quando a cópia que fica está acessível; (3) a **lixeira automática** (v0.5.2): o que está há mais de 30 dias na lixeira do app (prazo escolhido na tela da Lixeira; "nunca" desliga) vai sozinho para a Lixeira do Windows, do mesmo jeito que a exceção 1. O **backup organizado** só cria arquivos novos dentro da pasta de backup escolhida (nunca apaga nem substitui nada, nem lá). A **pasta trancada** não mexe no arquivo: só esconde no app. | Nenhuma parte do código escreve nas bibliotecas. Testes `test_regra1_originais_nao_sao_alterados` e `test_favoritar_arquivar_lixeira_e_restaurar` conferem os bytes antes e depois. As exceções ficam em `organizacao.excluir_para_sempre` (teste `test_excluir_para_sempre_manda_para_a_lixeira_do_windows`), `ferramentas.apagar_copias` (teste `test_copias_repetidas_e_manter_so_uma`) e `Motor._lixeira_automatica` (teste `test_lixeira_automatica_depois_de_30_dias`), com registro na tabela `exclusoes` (coluna `motivo`). |
| 2 | **Cada foto é identificada pelo conteúdo (hash), não pelo caminho.** Mover, renomear ou trocar de HD não perde nada. | Tabela `midias` com `hash` (SHA-256) único; `arquivos` guarda as cópias. Mover/renomear: `limpar_movidos`. Teste `test_regra2_mover_e_renomear_nao_perde_nada`. |
| 3 | **Cada HD é identificado pelo número de série**, e os caminhos são guardados em relação ao HD, sem a letra. | `unidades.py` (série do volume no Windows), `caminhos.py` (`para_relativo` / `para_absoluto`). |
| 4 | **HD desconectado não significa arquivo apagado.** Só marca "ausente" com o HD conectado, e mesmo assim pergunta antes. | `varredura.py`: só marca 'ausente' com a pasta presente e a varredura completa; recusa marcar quando a pasta volta vazia; ignora pastas sem acesso; nunca apaga mídia. Testes `test_regra4_*`, `test_pasta_sem_acesso_nao_marca_ausentes`, `test_hd_que_volta_e_varrido_de_novo`. |
| 5 | **O banco é versionado.** Toda mudança vira uma migração numerada, e há backup automático antes de cada uma. | `banco.py` (`migrar`, `fazer_backup`). Testes em `test_banco.py`. |
| 6 | **Tudo do app fica numa pasta só** (`%LOCALAPPDATA%\AppFotos`). Miniaturas ficam à parte e podem ser apagadas. | `config.py` (`Pastas`). Miniaturas e cópias de vídeo ficam em `miniaturas\`, nomeadas pela impressão digital: podem ser apagadas e o app refaz. |
| 7 | **A varredura é retomável.** As tarefas ficam numa fila salva no banco, e um arquivo com erro não trava o resto. | Tabela `tarefas` + `motor.py`: tarefa 'rodando' volta para a fila ao abrir o app; arquivo com erro vira 'erro' e o resto continua. Testes `test_tarefa_interrompida_volta_para_a_fila`, gabarito. |
| 8 | **Armadilhas do Windows:** caminhos com mais de 260 caracteres, acentos e emoji, maiúsculas e minúsculas, pastas sem permissão, OneDrive. | `caminhos.py` (prefixo `\\?\`, Unicode NFC, `mesmo_caminho`). Testes em `test_caminhos.py`. |
| 9 | **Datas salvas com a origem e o grau de confiança.** | Colunas `origem_data` e `confianca_data` em `midias`. |
| 10 | **A tela só fala com o motor pela API**, que tem versão. | `servidor.py` (`VERSAO_API`), `web/index.html` usa apenas `fetch("/api/...")`. |
| 11 | **Git desde o primeiro dia.** Cada etapa concluída vira uma versão salva. | `README.md`, seção Git. |
| 12 | **Biblioteca de teste antes do HD real.** Cada etapa só é aprovada depois de passar no gabarito. | `biblioteca-teste/` + `ferramentas/gerar_biblioteca_teste.py` + `test_biblioteca_teste.py`. |
| 13 | **IA é opcional**, ligada por chave. O app funciona completo sem ela. | A partir da Etapa 7. |
| 14 | **O código do Immich é só referência** (licença AGPL). Usamos as ideias e os mesmos modelos de IA, não o código. | Política do projeto. |

## Regras do dia a dia

- **Nunca editar uma migração já aplicada.** Uma mudança no banco sempre vira um arquivo novo, `000N_nome.sql`.
- **Testes antes de fechar uma etapa:** `testar.bat` precisa terminar com "TODOS OS TESTES PASSARAM".
- **Versões de dependências são fixas** no `requirements.txt`. Atualizar uma é uma decisão nossa, nunca automática.
- **Commit no Git ao fim de cada etapa**, com a versão (`v0.1`, `v0.2`, ...).
