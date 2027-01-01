#!/usr/bin/env bash
# Prepara a pasta "python" que vai dentro do instalador: Python 3.13 para Windows com todas as bibliotecas do app.
# (Python de https://github.com/astral-sh/python-build-standalone, conferido pelo SHA-256; bibliotecas do PyPI.)
#   bash ferramentas/montar_python.sh <pasta de saída>
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
SAIDA="$1"
ETIQUETA=20261215
ARQUIVO="cpython-3.13.18+${ETIQUETA}-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
SHA=8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932
CACHE="${ALBUM_CACHE:-/tmp/album-cache}"
mkdir -p "$CACHE" "$SAIDA"
[ -f "$CACHE/$ARQUIVO" ] || curl -fsSL -o "$CACHE/$ARQUIVO" \
  "https://github.com/astral-sh/python-build-standalone/releases/download/${ETIQUETA}/${ARQUIVO/+/%2B}"
echo "$SHA  $CACHE/$ARQUIVO" | sha256sum -c --quiet
rm -rf "$SAIDA/python"
tar -xzf "$CACHE/$ARQUIVO" -C "$SAIDA"
P="$SAIDA/python"
# O que o app não usa (janelas do Tk, testes, arquivos de quem programa em C).
rm -rf "$P/tcl" "$P/include" "$P/libs" "$P/Lib/test" "$P/Lib/idlelib" "$P/Lib/tkinter" "$P/Lib/turtledemo" "$P/Lib/ensurepip" \
       "$P"/DLLs/tcl*.dll "$P"/DLLs/tk*.dll "$P"/DLLs/_tkinter.pyd
# As bibliotecas do Windows (o pip daqui escolhe pelo sistema daqui: as marcas "sys_platform" são resolvidas à mão).
grep -v 'sys_platform != "win32"' "$RAIZ/requirements.txt" | sed 's/; *sys_platform == "win32"//' > "$CACHE/req-win.txt"
"${PIP_PYTHON:-python3}" -m pip install -q --disable-pip-version-check --no-compile --target "$P/Lib/site-packages" \
  --platform win_amd64 --python-version 3.13 --implementation cp --only-binary=:all: --upgrade -r "$CACHE/req-win.txt" colorama msvc-runtime
# As DLLs do Visual C++ (o motor da IA precisa; nem todo Windows tem) ficam ao lado do python.exe.
S="$P/Lib/site-packages"
for d in msvcp140.dll msvcp140_1.dll msvcp140_2.dll msvcp140_atomic_wait.dll vcruntime140_1.dll concrt140.dll; do
  [ -f "$P/$d" ] || { achada=$(find "$S" -name "$d" | head -1); [ -n "$achada" ] && cp "$achada" "$P/"; }
done
find "$S" -maxdepth 1 -iname "*140*.dll" -delete
# Dependências que as bibliotecas pedem mas o app nunca usa (contas simbólicas e download do Hugging Face).
rm -rf "$S/bin" "$S/Scripts" "$P/Scripts" "$S"/sympy* "$S"/mpmath* "$S"/hf_xet* "$S"/isympy.py "$S"/msvc_runtime* "$P/share"
find "$P" -name "__pycache__" -type d -prune -exec rm -rf {} +
cp "$RAIZ/requirements.txt" "$P/req-instalado.txt"
du -sh "$P"
