@echo off
setlocal
cd /d "%~dp0"
title Album - refazendo o ambiente do zero

echo.
echo  Refazendo o ambiente do app do zero.
echo  (Suas fotos e o que voce organizou NAO sao tocados.)
echo.

echo [1/5] Apagando o ambiente antigo...
if exist ".venv" rmdir /s /q ".venv"
if exist ".pytest_cache" rmdir /s /q ".pytest_cache"
if exist "ferramentas\bin\exiftool-13.64" rmdir /s /q "ferramentas\bin\exiftool-13.64"
if exist "biblioteca-teste\arquivos" rmdir /s /q "biblioteca-teste\arquivos"
for /d /r %%d in (__pycache__) do if exist "%%d" rmdir /s /q "%%d"
if exist ".venv" (
    echo  Nao consegui apagar a pasta .venv. Feche o app e tente de novo.
    goto :erro
)

echo [2/5] Conferindo os arquivos do app...
set "PY="
py -V:3.13 -c "import sys; assert sys.version_info[:2] == (3, 13)" >nul 2>nul && set "PY=py -V:3.13"
if not defined PY py -3.13 -c "import sys" >nul 2>nul && set "PY=py -3.13"
if not defined PY (
    echo  Python 3.13 nao encontrado. Rode o instalar_python313.bat antes.
    goto :erro
)
%PY% ferramentas\verificar_projeto.py || goto :erro

echo [3/5] Criando o ambiente novo com Python 3.13...
%PY% -m venv .venv || goto :erro

echo [4/5] Baixando e instalando as bibliotecas (sem usar cache)...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-cache-dir -q --only-binary=:all: -r requirements-dev.txt || goto :erro
copy /y requirements.txt .venv\req-instalado.txt >nul
copy /y requirements-dev.txt .venv\req-dev-instalado.txt >nul
".venv\Scripts\python.exe" ferramentas\verificar_projeto.py --ambiente || goto :erro

echo [5/5] Rodando os testes...
".venv\Scripts\python.exe" -m pytest -q testes || goto :erro

echo.
echo  TUDO PRONTO: ambiente refeito e TODOS OS TESTES PASSARAM.
echo  Agora e so abrir o iniciar.bat.
pause
exit /b 0

:erro
echo.
echo  ALGO DEU ERRADO. Tire um print desta janela e mande no chat.
pause
exit /b 1
