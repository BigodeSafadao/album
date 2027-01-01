"""v0.15.0 — Recepção: receber fotos do celular sem cabo, de casa ou pela internet. Vem DESLIGADA.

Três peças, cada uma trocável sem mexer nas outras:

  celular ──► **entrada** (entrada.py): a única porta que o celular vê. Só recebe; não mostra nem entrega nenhuma foto.
                 │   aceita: página no navegador, Atalho do iPhone, WebDAV (PhotoSync, FolderSync...) e a API em pedaços
                 ▼
              **caixa** (caixa.py): guarda o que chegou, conferido, até ser recolhido. Uma pasta e um banquinho, mais nada.
                 │
                 ▼
  álbum   ◄── **conectores** (conectores.py): de onde o app recolhe — a caixa do próprio PC, um mini servidor à parte (o mesmo
              código da entrada, rodando noutro lugar), uma pasta sincronizada (Syncthing, OneDrive, iCloud...) ou WebDAV/Nextcloud.

Um caminho novo (Immich, um site, um bot) é uma classe nova em conectores.py, ou qualquer programa que fale com a entrada.
"""
