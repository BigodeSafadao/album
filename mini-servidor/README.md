# Mini servidor do Álbum

Uma caixa de correio para as fotos do celular, num computador que fica sempre ligado. O celular entrega aqui; o Álbum, no PC, busca quando
abrir; e a cópia daqui é apagada depois que o PC confirma que guardou.

## Ligar (Docker)

Na pasta do projeto:

    docker compose -f mini-servidor/docker-compose.yml up -d --build

Criar as chaves (cada uma aparece uma vez só):

    docker compose -f mini-servidor/docker-compose.yml exec album-caixa python mini-servidor/servir.py aparelho "iPhone"
    docker compose -f mini-servidor/docker-compose.yml exec album-caixa python mini-servidor/servir.py dono

No Álbum: Ferramentas → Receber pela internet → + Mini servidor do Álbum, com o endereço e a chave de dono.

## Endereço

De fábrica ele atende só no próprio computador. Para usar com o Tailscale, troque `127.0.0.1` no `docker-compose.yml` pelo IP dele na rede
Tailscale (100.x.y.z). Com um túnel (Cloudflare Tunnel, `tailscale serve`), deixe como está e aponte o túnel para a porta 8770.
Não use `0.0.0.0` nem abra a porta no roteador.

## Sem Docker

    pip install fastapi uvicorn
    python mini-servidor/servir.py
