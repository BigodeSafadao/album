@echo off
setlocal
title Album - diagnostico de acesso
rem So LE informacoes sobre a pasta (permissoes, criptografia). Nao altera nada.
set "PASTA=%~1"
if not defined PASTA set "PASTA=D:\BACKUP\2\Celular\Fotos do iCloud"
set "SAIDA=%~dp0diagnostico-acesso.txt"
echo Verificando "%PASTA%" ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0ferramentas\diagnosticar_acesso.ps1" -Pasta "%PASTA%" -Saida "%SAIDA%"
echo.
echo Pronto. O resultado ficou em:
echo   %SAIDA%
echo Avise no chat que terminou.
echo.
pause
