# Fotos do celular pela internet

Situação: a base está pronta e **desligada**. Nenhum servidor está vinculado. Falta escolher o caminho e ligar.

## As peças

| Peça | O que faz | Onde |
|---|---|---|
| Entrada | A única porta que o celular vê. Só recebe | `galeria/recepcao/entrada.py` |
| Caixa | Guarda o que chegou, conferido, até ser recolhido | `galeria/recepcao/caixa.py` |
| Conectores | De onde o app recolhe | `galeria/recepcao/conectores.py` |
| Serviço | Liga, desliga, recolhe e põe no álbum | `galeria/recepcao/servico.py` |
| Mini servidor | Entrada + caixa num computador à parte | `mini-servidor/` |

## Caminhos, do mais simples ao mais trabalhoso

| Caminho | PC desligado? | Precisa de | Observação |
|---|---|---|---|
| Tailscale | Não | O app Tailscale no celular e no PC | Rede privada: nada fica aberto para a internet |
| Pasta sincronizada (OneDrive, iCloud, Google Drive, Dropbox, Syncthing) | Sim | O programa da nuvem no PC | As nuvens têm limite de espaço. O Syncthing é direto, sem nuvem |
| Mini servidor do Álbum | Sim | Um computador sempre ligado | Melhor junto com o Tailscale |
| Nextcloud, ownCloud, NAS (WebDAV) | Sim | Ter um desses | O app copia e não apaga nada de lá |
| Cloudflare Tunnel | Não (sim, se apontar para o mini servidor) | Domínio próprio | https pronto. Pedidos até 100 MB: a página manda em pedaços de 8 MB; apps WebDAV mandam o arquivo inteiro, então vídeo maior que isso não passa |
| Abrir porta no roteador | — | — | **Não fazer.** Sem https, a entrada recusa |

Ainda não há conector para Immich, e-mail ou Telegram. Cada um seria uma classe nova em `conectores.py`.

## Como o celular envia

- **Navegador**: a página da entrada. Escolhe as fotos e manda; continua de onde parou se a internet cair.
- **Apps com WebDAV** (PhotoSync, FolderSync, rclone): endereço `.../dav`, qualquer usuário, a chave como senha.
- **Atalho do iPhone**: POST em `.../v1/foto`, cabeçalhos `Authorization: Bearer CHAVE` e `X-Nome: IMG_0001.HEIC`, corpo "Arquivo".
- **Um app nosso, no futuro**: `POST /v1/conferir`, `POST /v1/envios`, `PUT /v1/envios/{id}?inicio=N`.

## Segurança

- Uma chave por aparelho, guardada só como resumo. Remover o aparelho corta o acesso na hora.
- O celular só envia. Não existe endereço para ver, baixar ou apagar fotos.
- Da internet, só com https. Chave errada 12 vezes: aquele endereço espera 10 minutos.
- Só fotos e vídeos. O nome do arquivo nunca vira caminho no disco.
- A entrada é outro servidor, noutra porta: o resto do app continua acessível só neste PC.
- As senhas dos outros servidores ficam cifradas pelo Windows, na sua conta.
