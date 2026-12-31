@echo off
setlocal
cd /d "%~dp0"
title Album - montar a tela (Svelte)

rem Monta a tela (pasta tela\, em Svelte) para galeria\web, de onde o app a mostra.
rem So e preciso depois de mudar algo na pasta tela\.
if exist "ferramentas\node\node.exe" set "PATH=%~dp0ferramentas\node;%PATH%"
where npm >nul 2>nul || (
    echo  Falta o Node.js. Rode o instalar_node.bat primeiro.
    goto :erro
)
pushd tela
echo Instalando as bibliotecas da tela (Svelte, Vite)...
call npm ci --no-audit --no-fund || (popd & goto :erro)
echo Montando a tela...
rem Monta numa pasta nova e so troca no fim: se der erro, a tela antiga continua funcionando.
if exist "..\galeria\web-nova" rmdir /s /q "..\galeria\web-nova"
call npm run build -- --outDir ../galeria/web-nova --emptyOutDir || (popd & goto :erro)
popd
if not exist "galeria\web-nova\index.html" goto :erro
rmdir /s /q "galeria\web"
move "galeria\web-nova" "galeria\web" >nul || goto :erro
if exist ".venv\Scripts\python.exe" ".venv\Scripts\python.exe" ferramentas\verificar_projeto.py --gerar
echo.
echo  Tela montada em galeria\web.
if /i not "%~1"=="--sem-pausa" pause
exit /b 0

:erro
if /i not "%~1"=="--sem-pausa" pause
exit /b 1
