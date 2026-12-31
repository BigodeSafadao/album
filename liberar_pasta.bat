@echo off
setlocal EnableExtensions
title Album - liberar leitura de uma pasta
rem Faz o seu usuario do Windows ser dono dos arquivos de uma pasta e da a ele permissao de ler.
rem NAO muda o conteudo, NAO move e NAO apaga nenhum arquivo. Serve para backup trazido de outro PC,
rem quando o app mostra "o Windows negou o acesso". O resultado fica em liberar-pasta.txt (pasta do app).

net session >nul 2>nul
if errorlevel 1 (
    echo Pedindo permissao de administrador...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

set "LOG=%~dp0liberar-pasta.txt"
echo.
echo Cole o caminho da pasta e aperte Enter.
echo (so Enter = D:\BACKUP\2\Celular)
set "PASTA="
set /p "PASTA=> "
if not defined PASTA set "PASTA=D:\BACKUP\2\Celular"
set "PASTA=%PASTA:"=%"
if not exist "%PASTA%\" (
    echo Nao achei a pasta "%PASTA%".
    goto :fim
)

echo.
echo Vou fazer o usuario "%USERNAME%" dono dos arquivos de:
echo   %PASTA%
echo e deixar as permissoes iguais as do resto do HD (herdadas da pasta de cima).
echo Nenhum arquivo sera alterado, movido ou apagado.
set "OK="
set /p "OK=Continuar? (S/N) "
if /i not "%OK%"=="S" goto :fim

echo Liberando em %DATE% %TIME% > "%LOG%"
echo Pasta: %PASTA% >> "%LOG%"
echo.
echo 1/3 Tomando posse das pastas e arquivos (pode demorar um pouco)...
takeown /f "%PASTA%" >> "%LOG%" 2>&1
for /r "%PASTA%" %%D in (.) do takeown /f "%%~fD" >nul 2>> "%LOG%"
for /r "%PASTA%" %%F in (*) do takeown /f "%%F" >nul 2>> "%LOG%"
echo 2/3 Voltando as permissoes ao normal...
icacls "%PASTA%" /reset /t /c /q >> "%LOG%" 2>&1
icacls "%PASTA%" /grant "%USERNAME%:(OI)(CI)RX" /t /c /q >> "%LOG%" 2>&1
echo 3/3 Conferindo se agora abre...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$a=@(Get-ChildItem -LiteralPath $env:PASTA -File -Recurse -Force -ErrorAction SilentlyContinue); $ok=0; foreach($x in $a){ try{ $f=[IO.File]::OpenRead($x.FullName); $f.Close(); $ok++ } catch {} }; $t='Abriram para leitura: '+$ok+' de '+$a.Count; Write-Host $t; Add-Content -LiteralPath $env:LOG -Value $t"
echo.
echo Pronto. No app, abra Bibliotecas e clique em "Procurar de novo".
echo (O detalhe ficou em %LOG%)

:fim
echo.
pause
