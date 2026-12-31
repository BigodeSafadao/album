#!/usr/bin/env bash
# Monta instalar/Instalar-Album.exe (instalador único) a partir de uma versão do git. Precisa do NSIS (makensis).
#   bash ferramentas/montar_instalador.sh            → usa o que está no HEAD
#   bash ferramentas/montar_instalador.sh v0.9.1     → usa a tag
# O instalador leva exatamente os arquivos da versão (os mesmos do MANIFESTO), sem a pasta instalar/.
set -euo pipefail
cd "$(dirname "$0")/.."
REF="${1:-HEAD}"
VERSAO=$(git show "$REF:galeria/__init__.py" | sed -n 's/^__version__ = "\(.*\)"/\1/p')
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
git archive --format=tar "$REF" | tar -x -C "$TMP" --exclude='instalar'
mkdir -p "$TMP/stage"
for item in "$TMP"/* "$TMP"/.[!.]*; do
  [ -e "$item" ] || continue
  [ "$(basename "$item")" = "stage" ] && continue
  mv "$item" "$TMP/stage/"
done
(cd "$TMP/stage" && sha256sum -c --quiet MANIFESTO.txt) || { echo "MANIFESTO não confere"; exit 1; }

# Lista do desinstalador: só o que está na raiz da versão
{
  for item in "$TMP"/stage/* "$TMP"/stage/.[!.]*; do
    [ -e "$item" ] || continue
    nome=$(basename "$item")
    if [ -d "$item" ]; then echo "  RMDir /r \"\$INSTDIR\\$nome\""; else echo "  Delete \"\$INSTDIR\\$nome\""; fi
  done
} > "$TMP/desinstalar_lista.nsh"

cp ferramentas/instalador/album.nsi "$TMP/"
mkdir -p instalar
(cd "$TMP" && makensis -V2 -INPUTCHARSET UTF8 -DVERSAO="$VERSAO" -DORIGEM=stage -DSAIDA=Instalar-Album.exe album.nsi)
cp "$TMP/Instalar-Album.exe" instalar/Instalar-Album.exe
echo "instalar/Instalar-Album.exe ($VERSAO, $(du -h instalar/Instalar-Album.exe | cut -f1))"
