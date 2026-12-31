@echo off
setlocal
cd /d "%~dp0"
title Album - diagnostico da IA
rem So LE: confere a IA (placa de video, modelos) e mostra as notas de algumas buscas. Nao altera nada.
set "SAIDA=%~dp0diagnostico-ia.txt"
if not exist ".venv\Scripts\python.exe" (
    echo Abra o app uma vez pelo iniciar.bat antes de rodar este diagnostico.
    pause
    exit /b 1
)
echo Conferindo a IA (pode levar um minuto)...
set "PYTHONIOENCODING=utf-8"
".venv\Scripts\python.exe" -m galeria.ia --diagnostico > "%SAIDA%" 2>&1
echo.
echo Pronto. O resultado ficou em:
echo   %SAIDA%
echo Avise no chat que terminou.
echo.
pause
