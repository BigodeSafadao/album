@echo off
setlocal
cd /d "%~dp0"
title Album - diagnostico do celular
rem So LE o celular (lista e copia 1 foto para uma pasta temporaria). Nada e apagado do celular.
set "SAIDA=%~dp0diagnostico-celular.txt"
if not exist ".venv\Scripts\python.exe" (
    echo Abra o app uma vez pelo iniciar.bat antes de rodar este diagnostico.
    pause
    exit /b 1
)
echo Conecte o celular pelo cabo e desbloqueie a tela.
echo   iPhone: toque em "Confiar".  Android: escolha "Transferencia de arquivos".
echo.
echo Procurando o celular (pode levar um ou dois minutos)...
set "PYTHONIOENCODING=utf-8"
".venv\Scripts\python.exe" -m galeria.celular --diagnostico > "%SAIDA%" 2>&1
echo.
echo Pronto. O resultado ficou em:
echo   %SAIDA%
echo Avise no chat que terminou.
echo.
pause
