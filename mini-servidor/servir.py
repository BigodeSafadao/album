"""Mini servidor do Álbum: a caixa de correio das fotos, para deixar num computador sempre ligado.

    python servir.py                       liga (porta 8770)
    python servir.py aparelho "iPhone"     cria a chave de um celular
    python servir.py dono                  cria a chave que o app no PC usa para buscar as fotos
    python servir.py aparelhos             lista · python servir.py remover 3   corta o acesso

Não guarda a coleção: cada foto sai daqui depois que o PC confirma que guardou."""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from galeria.recepcao.caixa import Caixa, Recusado  # noqa: E402


def main(args: list[str]) -> int:
    caixa = Caixa(Path(os.environ.get("ALBUM_CAIXA") or Path(__file__).with_name("caixa")))
    try:
        if args[:1] == ["aparelho"] and len(args) == 2 or args == ["dono"]:
            a = caixa.criar_aparelho(args[1]) if len(args) == 2 else caixa.criar_aparelho("PC " + time.strftime("%Y-%m-%d %H%M%S"), "dono")
            print(f"\n{a['nome']}\nChave (aparece só agora): {a['chave']}\n")
            return 0
        if args == ["aparelhos"]:
            for a in caixa.aparelhos():
                print(a["id"], a["papel"], a["nome"], f"{a['enviados']} enviados", sep=" · ")
            return 0
        if args[:1] == ["remover"] and len(args) == 2 and args[1].isdigit():
            caixa.remover_aparelho(int(args[1]))
            return 0
        if args:
            print(__doc__)
            return 2
    except Recusado as e:
        print(e)
        return 1
    import uvicorn

    from galeria.recepcao.entrada import criar_entrada
    caixa.limpar_velhos()
    uvicorn.run(criar_entrada(caixa), host=os.environ.get("ALBUM_ENDERECO", "127.0.0.1"), port=int(os.environ.get("ALBUM_PORTA", "8770")),
                proxy_headers=False, server_header=False)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
