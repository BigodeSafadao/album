@echo off
setlocal
cd /d "%~dp0"
title Album - testes

if not exist ".venv\Scripts\python.exe" (
    echo Rode o iniciar.bat uma vez antes de testar.
    pause
    exit /b 1
)

fc /b requirements.txt .venv\req-instalado.txt >nul 2>nul
if errorlevel 1 (
    echo Atualizando dependencias do app...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --only-binary=:all: -r requirements.txt || goto :erro
    copy /y requirements.txt .venv\req-instalado.txt >nul
)

fc /b requirements-dev.txt .venv\req-dev-instalado.txt >nul 2>nul
if errorlevel 1 (
    echo Instalando ferramentas de teste...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --only-binary=:all: -r requirements-dev.txt || goto :erro
    copy /y requirements-dev.txt .venv\req-dev-instalado.txt >nul
)

".venv\Scripts\python.exe" ferramentas\verificar_projeto.py --ambiente || goto :erro
".venv\Scripts\python.exe" -m pytest -v testes
if errorlevel 1 goto :erro
echo.
echo  TODOS OS TESTES PASSARAM.
pause
exit /b 0

:erro
echo.
echo  ALGUM TESTE FALHOU. Copie as linhas vermelhas acima e mande no chat.
pause
exit /b 1
