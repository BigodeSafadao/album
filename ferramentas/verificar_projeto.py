"""Confere se os arquivos do app estão inteiros (proteção contra disco com problema).

  python ferramentas/verificar_projeto.py             confere o projeto (MANIFESTO.txt)
  python ferramentas/verificar_projeto.py --ambiente  confere também as bibliotecas da .venv
  python ferramentas/verificar_projeto.py --gerar     refaz o MANIFESTO.txt (só no desenvolvimento)

Nasceu de um caso real: o disco D: corrompeu arquivos depois de gravados.
"""

from __future__ import annotations

import base64
import hashlib
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
MANIFESTO = RAIZ / "MANIFESTO.txt"
IGNORAR_PASTAS = {"python", ".venv", ".git", "__pycache__", ".pytest_cache", "node_modules", "backups-do-banco", "modelos",
                  "instalar"}
IGNORAR_ARQUIVOS = {"MANIFESTO.txt", "versao.json", "desinstalar.exe", "instalacao_python.log", "diagnostico-acesso.txt", "liberar-pasta.txt",
                    "diagnostico-celular.txt", "diagnostico-ia.txt"}


def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def arquivos_do_projeto() -> list[Path]:
    lista = []
    for p in sorted(RAIZ.rglob("*")):
        rel = p.relative_to(RAIZ)
        if not p.is_file() or rel.name in IGNORAR_ARQUIVOS:
            continue
        if any(parte in IGNORAR_PASTAS for parte in rel.parts):
            continue
        if rel.parts[:2] == ("biblioteca-teste", "arquivos"):
            continue  # extraída do zip e conferida pelo próprio teste
        if rel.parts[:2] == ("ferramentas", "node"):
            continue  # Node.js portátil (só para montar a tela)
        if rel.parts[:2] == ("ferramentas", "bin") and len(rel.parts) > 3:
            continue  # ExifTool extraído do zip
        lista.append(p)
    return lista


def gerar() -> None:
    linhas = [f"{sha256(p)}  {p.relative_to(RAIZ).as_posix()}" for p in arquivos_do_projeto()]
    MANIFESTO.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print(f"MANIFESTO.txt com {len(linhas)} arquivos")


def conferir_projeto() -> list[str]:
    if not MANIFESTO.exists():
        return ["MANIFESTO.txt não encontrado"]
    problemas = []
    try:
        texto = MANIFESTO.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return ["MANIFESTO.txt está danificado"]
    for linha in texto.splitlines():
        if not linha.strip():
            continue
        esperado, _, rel = linha.partition("  ")
        p = RAIZ / rel
        if not p.exists():
            problemas.append(f"falta: {rel}")
        elif sha256(p) != esperado:
            problemas.append(f"danificado: {rel}")
    return problemas


def conferir_ambiente() -> list[str]:
    """Confere cada arquivo instalado na .venv contra o RECORD do próprio pacote."""
    from importlib import metadata

    problemas = []
    for dist in metadata.distributions():
        caminho_dist = getattr(dist, "_path", None)
        nome = Path(str(caminho_dist)).name if caminho_dist else "?"
        try:
            arquivos = dist.files or []
        except Exception:  # noqa: BLE001
            problemas.append(f"pacote ilegível: {nome}")
            continue
        for arq in arquivos:
            if not arq.hash or arq.hash.mode != "sha256":
                continue
            caminho = Path(arq.locate())
            try:
                digest = hashlib.sha256(caminho.read_bytes()).digest()
            except OSError:
                problemas.append(f"falta: {nome}: {arq}")
                continue
            if base64.urlsafe_b64encode(digest).rstrip(b"=").decode() != arq.hash.value:
                problemas.append(f"danificado: {nome}: {arq}")
    return problemas


def main() -> int:
    if "--gerar" in sys.argv:
        gerar()
        return 0
    problemas = conferir_projeto()
    if "--ambiente" in sys.argv:
        problemas += conferir_ambiente()
    if problemas:
        print("\n  ARQUIVOS DO APP COM PROBLEMA (provável falha de disco):")
        for p in problemas[:40]:
            print("   -", p)
        if len(problemas) > 40:
            print(f"   ... e mais {len(problemas) - 40}")
        print("\n  Rode o refazer_ambiente.bat. Se continuar, peça os arquivos de novo no chat.\n")
        return 1
    print("Arquivos do app conferidos: tudo inteiro.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
