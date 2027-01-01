#!/usr/bin/env bash
# Manda o instalador pronto para o ramo "instalador" (um commit só, sempre substituído: o repositório não incha).
set -euo pipefail
cd "$(dirname "$0")/.."
EXE="${1:-/tmp/album-instalador/Instalar-Album.exe}"
BLOB=$(git hash-object -w "$EXE")
LEIA=$(printf 'Instalador do Album para Windows. Codigo: ramo main.\n' | git hash-object -w --stdin)
ARVORE=$(printf '100644 blob %s\tInstalar-Album.exe\n100644 blob %s\tLEIA.txt\n' "$BLOB" "$LEIA" | git mktree)
COMMIT=$(git commit-tree "$ARVORE" -m "Instalador do Album")
git push --force origin "$COMMIT:refs/heads/instalador"
