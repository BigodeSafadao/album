; Instalador do Álbum (v0.9.1). Montado por ferramentas/montar_instalador.sh (NSIS 3).
; - Instala por usuário (sem pedir administrador) em %LOCALAPPDATA%\Programs\Album (dá para trocar).
; - Cria o atalho "Álbum" na Área de Trabalho e no Menu Iniciar e o desinstalador (também em
;   Configurações do Windows → Aplicativos).
; - Instalar por cima de uma versão antiga mantém o ambiente (.venv) e os modelos de IA; os dados do app
;   (%LOCALAPPDATA%\AppFotos) nunca são mexidos pelo instalador.
; - v0.13.0: o Python 3.13 e todas as bibliotecas vêm junto, na pasta "python" do app (não mexe em outro Python do PC
;   e não precisa de internet). Só os modelos da IA são baixados depois, pelo próprio app.

Unicode true
Target amd64-unicode   ; PCs de hoje são 64 bits (o app também)
!include "MUI2.nsh"
!include "FileFunc.nsh"

!ifndef VERSAO
  !define VERSAO "0.0.0"
!endif
!ifndef ORIGEM
  !define ORIGEM "stage"
!endif
!ifndef SAIDA
  !define SAIDA "Instalar-Album.exe"
!endif

!define NOME "Álbum"
!define CHAVE "Software\Microsoft\Windows\CurrentVersion\Uninstall\AlbumFotos"

Name "${NOME}"
Caption "Instalar o ${NOME} ${VERSAO}"
OutFile "${SAIDA}"
InstallDir "$LOCALAPPDATA\Programs\Album"
InstallDirRegKey HKCU "${CHAVE}" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "${NOME} ${VERSAO}"
VIProductVersion "${VERSAO}.0"
VIAddVersionKey /LANG=1046 "ProductName" "${NOME}"
VIAddVersionKey /LANG=1046 "FileDescription" "Instalador do ${NOME}"
VIAddVersionKey /LANG=1046 "FileVersion" "${VERSAO}"
VIAddVersionKey /LANG=1046 "ProductVersion" "${VERSAO}"
VIAddVersionKey /LANG=1046 "LegalCopyright" "Uso pessoal"

!define MUI_ICON "${ORIGEM}\icone\album.ico"
!define MUI_UNICON "${ORIGEM}\icone\album.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Instalar o ${NOME}"
!define MUI_WELCOMEPAGE_TEXT "O ${NOME} organiza as fotos e os vídeos de todos os seus HDs, no estilo do Google Fotos.$\r$\n$\r$\nO app só LÊ as suas fotos: nada é alterado nos HDs.$\r$\n$\r$\nJá vem tudo junto: não precisa instalar mais nada.$\r$\n$\r$\nDepois, as atualizações chegam sozinhas pelo próprio app."
!define MUI_FINISHPAGE_TITLE "Pronto!"
!define MUI_FINISHPAGE_TEXT "O ${NOME} foi instalado. O atalho está na Área de Trabalho e no Menu Iniciar."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Abrir o ${NOME} agora"
!define MUI_FINISHPAGE_RUN_FUNCTION AbrirAgora

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "PortugueseBR"

Function .onVerifyInstDir
  ; Nunca direto na raiz de um disco nem numa pasta de sistema: sempre numa pasta só do app.
  StrLen $0 $INSTDIR
  IntCmp $0 3 0 0 +2
    Abort
FunctionEnd

Function .onInit
  ; Se o usuário escolher uma pasta qualquer (ex.: D:\), o app vai para D:\Album.
  ${GetFileName} "$INSTDIR" $0
  StrCmp $0 "Album" +2
    StrCpy $INSTDIR "$INSTDIR\Album"
FunctionEnd

Function AbrirAgora
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\python\pythonw.exe" -m galeria'
FunctionEnd

; O app aberto (mesmo só com o ícone perto do relógio) segura os arquivos: pede para fechar antes.
!macro EsperarFechar id arquivo
  tentar_${id}:
  IfFileExists "${arquivo}" 0 livre_${id}
    ClearErrors
    FileOpen $9 "${arquivo}" a
    IfErrors 0 fecha_${id}
      MessageBox MB_ICONEXCLAMATION|MB_RETRYCANCEL "O ${NOME} está aberto.$\r$\n$\r$\nClique com o botão direito no ícone dele, perto do relógio, escolha Sair e depois clique em Repetir." /SD IDCANCEL IDRETRY tentar_${id}
      Abort "Feche o ${NOME} e tente de novo."
    fecha_${id}:
    FileClose $9
  livre_${id}:
!macroend

Section "Álbum" SecApp
  SectionIn RO
  !insertmacro EsperarFechar e1 "$INSTDIR\python\pythonw.exe"
  !insertmacro EsperarFechar e2 "$INSTDIR\.venv\Scripts\pythonw.exe"
  ; A versão antiga usava o Python instalado no PC (.venv); agora ele vem junto. Modelos e dados ficam como estão.
  RMDir /r "$INSTDIR\.venv"
  RMDir /r "$INSTDIR\python"
  SetOutPath "$INSTDIR"
  ; Restos de .pyc de uma versão anterior não atrapalham, mas saem para não ocupar espaço.
  RMDir /r "$INSTDIR\galeria\__pycache__"
  File /r "${ORIGEM}\*.*"

  WriteUninstaller "$INSTDIR\desinstalar.exe"

  ; Atalhos: direto no app, sem janela preta. (Abrem na pasta do app por causa do SetOutPath acima.)
  CreateShortCut "$DESKTOP\${NOME}.lnk" "$INSTDIR\python\pythonw.exe" "-m galeria" "$INSTDIR\icone\album.ico" 0 SW_SHOWNORMAL "" "${NOME}: suas fotos e vídeos"
  CreateShortCut "$SMPROGRAMS\${NOME}.lnk" "$INSTDIR\python\pythonw.exe" "-m galeria" "$INSTDIR\icone\album.ico" 0 SW_SHOWNORMAL "" "${NOME}: suas fotos e vídeos"

  WriteRegStr HKCU "${CHAVE}" "DisplayName" "${NOME}"
  WriteRegStr HKCU "${CHAVE}" "DisplayVersion" "${VERSAO}"
  WriteRegStr HKCU "${CHAVE}" "Publisher" "BigodeSafadao"
  WriteRegStr HKCU "${CHAVE}" "URLInfoAbout" "https://github.com/BigodeSafadao/album"
  WriteRegStr HKCU "${CHAVE}" "DisplayIcon" "$INSTDIR\icone\album.ico"
  WriteRegStr HKCU "${CHAVE}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${CHAVE}" "UninstallString" '"$INSTDIR\desinstalar.exe"'
  WriteRegDWORD HKCU "${CHAVE}" "NoModify" 1
  WriteRegDWORD HKCU "${CHAVE}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${CHAVE}" "EstimatedSize" $0
SectionEnd

Section "Uninstall"
  MessageBox MB_ICONINFORMATION|MB_OK "Feche o ${NOME} antes de continuar (botão direito no ícone perto do relógio, Sair).$\r$\n$\r$\nSuas fotos NÃO são apagadas: elas continuam nos HDs." /SD IDOK

  ; Só o que o instalador e o app puseram aqui (nunca a pasta inteira às cegas).
  !include "desinstalar_lista.nsh"
  !insertmacro EsperarFechar e3 "$INSTDIR\python\pythonw.exe"
  RMDir /r "$INSTDIR\.venv"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\modelos"
  RMDir /r "$INSTDIR\biblioteca-teste"
  RMDir /r "$INSTDIR\ferramentas"
  Delete "$INSTDIR\instalacao_python.log"
  Delete "$INSTDIR\desinstalar.exe"
  RMDir "$INSTDIR"

  Delete "$DESKTOP\${NOME}.lnk"
  Delete "$SMSTARTUP\${NOME}.lnk"
  Delete "$SMPROGRAMS\${NOME}.lnk"
  DeleteRegKey HKCU "${CHAVE}"

  MessageBox MB_ICONQUESTION|MB_YESNO|MB_DEFBUTTON2 "Apagar também o que o ${NOME} guardou?$\r$\n$\r$\n(banco com favoritos, álbuns, pessoas e datas corrigidas, miniaturas e configurações, em %LOCALAPPDATA%\AppFotos)$\r$\n$\r$\nSe for reinstalar, escolha NÃO para não perder nada. Suas fotos nunca são apagadas." /SD IDNO IDNO fim
    RMDir /r "$LOCALAPPDATA\AppFotos"
  fim:
SectionEnd
