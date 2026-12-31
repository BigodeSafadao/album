@echo off
setlocal
cd /d "%~dp0"
title Album - instalar Node.js e Svelte

rem Node.js portatil (sem instalador e sem pedir administrador), so para montar a tela.
rem O app em si NAO precisa dele para abrir: a tela ja vem montada em galeria\web.
set "VERSAO=v26.13.1"
set "PASTA=ferramentas\node"

if exist "%PASTA%\node.exe" (
    echo Node.js ja instalado:
    "%PASTA%\node.exe" -v
    goto :montar
)
echo Baixando o Node.js %VERSAO% LTS, versao portatil...
curl -L --fail --progress-bar -o "%TEMP%\node-appfotos.zip" "https://nodejs.org/dist/%VERSAO%/node-%VERSAO%-win-x64.zip" || goto :erro
echo Extraindo...
if exist "ferramentas\node-%VERSAO%-win-x64" rmdir /s /q "ferramentas\node-%VERSAO%-win-x64"
tar -xf "%TEMP%\node-appfotos.zip" -C ferramentas || goto :erro
move "ferramentas\node-%VERSAO%-win-x64" "%PASTA%" >nul || goto :erro
del "%TEMP%\node-appfotos.zip" >nul 2>nul
"%PASTA%\node.exe" -v || goto :erro

:montar
echo.
call montar_tela.bat --sem-pausa || goto :erro
echo.
echo  PRONTO: Node.js e Svelte instalados, e a tela montada no seu PC.
pause
exit /b 0

:erro
echo.
echo  Algo deu errado. Tire um print desta janela e mande no chat.
pause
exit /b 1
