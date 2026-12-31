@echo off
setlocal
cd /d "%~dp0"
title Album - instalando Python 3.13
echo Instalando o Python 3.13 (pode demorar alguns minutos)...
(echo y) | py install 3.13 > instalacao_python.log 2>&1
echo. >> instalacao_python.log
echo ==== Verificacao ==== >> instalacao_python.log
py -V:3.13 -c "import sys; print('OK', sys.version)" >> instalacao_python.log 2>&1
py list >> instalacao_python.log 2>&1
echo FIM >> instalacao_python.log
type instalacao_python.log
timeout /t 15
