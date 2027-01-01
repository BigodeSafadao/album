@echo off
setlocal
cd /d "%~dp0"
title Album
set "TENTOU_INSTALAR="

rem Instalador completo: o Python e as bibliotecas ja vem na pasta "python".
if exist "python\python.exe" (
    fc /b requirements.txt python\req-instalado.txt >nul 2>nul
    if errorlevel 1 (
        echo Atualizando dependencias...
        "python\python.exe" -m pip install --disable-pip-version-check -q --only-binary=:all: -r requirements.txt || goto :erro
        copy /y requirements.txt python\req-instalado.txt >nul
    )
    "python\python.exe" ferramentas\verificar_projeto.py
    if errorlevel 1 goto :erro
    if /i "%~1"=="console" (
        "python\python.exe" -m galeria
        if errorlevel 1 goto :erro
        exit /b 0
    )
    start "" "python\pythonw.exe" -m galeria %*
    exit /b 0
)

:inicio

rem O projeto usa SEMPRE o Python 3.13 (ver docs\DECISOES.md).
call :achar_python
if not defined PY goto :sem_python

rem Se o ambiente foi criado com outra versao do Python, refaz.
if exist ".venv\pyvenv.cfg" (
    findstr /b /c:"version = 3.13" ".venv\pyvenv.cfg" >nul 2>nul
    if errorlevel 1 (
        echo O ambiente foi criado com outra versao do Python. Refazendo com o 3.13...
        rmdir /s /q ".venv"
    )
)

if not exist ".venv\Scripts\python.exe" (
    echo Preparando o ambiente do app...
    %PY% -m venv .venv || goto :erro
)

fc /b requirements.txt .venv\req-instalado.txt >nul 2>nul
if errorlevel 1 (
    echo Instalando ou atualizando dependencias...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --only-binary=:all: -r requirements.txt || goto :erro
    copy /y requirements.txt .venv\req-instalado.txt >nul
)

".venv\Scripts\python.exe" ferramentas\verificar_projeto.py
if errorlevel 1 goto :erro
rem Abre o app SEM janela preta (o atalho "Album" na Area de Trabalho faz o mesmo).
rem "iniciar.bat console" abre com a janela preta (para ver o que o motor escreve).
if /i "%~1"=="console" (
    ".venv\Scripts\python.exe" -m galeria
    if errorlevel 1 goto :erro
    exit /b 0
)
start "" ".venv\Scripts\pythonw.exe" -m galeria %*
exit /b 0

:achar_python
set "PY="
py -V:3.13 -c "import sys; assert sys.version_info[:2] == (3, 13)" >nul 2>nul && set "PY=py -V:3.13" && exit /b 0
py -3.13 -c "import sys; assert sys.version_info[:2] == (3, 13)" >nul 2>nul && set "PY=py -3.13" && exit /b 0
python3.13 -c "import sys" >nul 2>nul && set "PY=python3.13" && exit /b 0
rem Instalado agora ha pouco (o PATH desta janela ainda nao sabe dele):
if exist "%LOCALAPPDATA%\Python\pythoncore-3.13-64\python.exe" (
    set PY="%LOCALAPPDATA%\Python\pythoncore-3.13-64\python.exe"
    exit /b 0
)
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
    set PY="%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    exit /b 0
)
exit /b 0

:sem_python
if defined TENTOU_INSTALAR goto :reabrir
echo.
echo  O app precisa do Python 3.13 (o 3.15 e novo demais para algumas bibliotecas).
echo  Ele pode ficar instalado junto com o 3.15, sem problema.
echo.
choice /C SN /M " Quer instalar o Python 3.13 agora"
if errorlevel 2 (
    echo  Tudo bem. Instale o Python 3.13 em https://www.python.org e abra este arquivo de novo.
    pause
    exit /b 1
)
where py >nul 2>nul && (
    py install 3.13
) || (
    winget install -e --id Python.Python.3.13 --scope user
)
set "TENTOU_INSTALAR=1"
echo.
echo  Python instalado. Continuando...
goto :inicio

:reabrir
echo.
echo  Pronto. FECHE esta janela e abra o Album de novo (atalho na Area de Trabalho).
pause
exit /b 0

:erro
echo.
echo  Algo deu errado. Tire um print desta janela e mande no chat.
echo  Registro do app: %%LOCALAPPDATA%%\AppFotos\logs\app.log
pause
exit /b 1
