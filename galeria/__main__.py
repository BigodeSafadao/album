"""Abre o app: liga o motor e abre a janela.

Uso:  pythonw -m galeria           (o atalho "Álbum": sem janela preta)
      python -m galeria            (com janela preta: o que o motor escreve aparece nela)
      python -m galeria --sem-janela
      pythonw -m galeria --reaberto    (a atualização usa: não abre outra janela; a aberta recarrega)

Sem janela preta (v0.8.0): a tela de carregamento abre na hora do clique, o motor liga por trás e, quando a janela
do app é fechada, o motor percebe (a conexão "/api/vida" cai) e desliga sozinho.
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

from galeria import NOME_APP, NOMES_ANTIGOS, __version__
from galeria.banco import BancoMaisNovoQueOApp
from galeria.config import carregar_config, obter_pastas, salvar_config


class SemRuidoDeConexao(logging.Filter):
    """No Windows, quando a tela cancela um pedido (miniatura que saiu da tela, prévia de vídeo
    interrompida), o asyncio escreve um "erro" ConnectionResetError que não quer dizer nada."""

    def filter(self, registro: logging.LogRecord) -> bool:
        erro = registro.exc_info[1] if registro.exc_info else None
        return not isinstance(erro, (ConnectionResetError, ConnectionAbortedError))


def configurar_registro(pastas) -> None:
    pastas.logs.mkdir(parents=True, exist_ok=True)
    formato = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    arquivo = RotatingFileHandler(
        pastas.logs / "app.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8"
    )
    arquivo.setFormatter(formato)
    raiz = logging.getLogger()
    raiz.setLevel(logging.INFO)
    raiz.handlers[:] = [arquivo]
    if sys.stderr is not None:               # com pythonw (sem janela preta) não há onde escrever
        tela = logging.StreamHandler()
        tela.setFormatter(formato)
        raiz.handlers.append(tela)
    logging.getLogger("asyncio").addFilter(SemRuidoDeConexao())
    vigiar_encerramento(pastas)


def vigiar_encerramento(pastas) -> None:
    """Deixa registrado POR QUE o motor fechou (erro, janela preta fechada, Windows desligando...).
    Antes, quando o motor parava, o registro simplesmente terminava e não dava para saber o motivo."""
    import atexit
    import faulthandler

    log = logging.getLogger(NOME_APP)
    try:  # queda "dura" (dentro de bibliotecas em C): o Python escreve onde estava
        falhas = open(pastas.logs / "falha_grave.log", "a", encoding="utf-8")  # noqa: SIM115 (fica aberto até o fim)
        falhas.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} Álbum {__version__} ---\n")
        falhas.flush()
        faulthandler.enable(file=falhas)
    except OSError:
        pass

    def erro_solto(tipo, valor, tb):
        log.critical("Erro que fechou o motor", exc_info=(tipo, valor, tb))
    sys.excepthook = erro_solto
    threading.excepthook = lambda a: log.error("Erro numa tarefa do motor (%s)", a.thread and a.thread.name,
                                              exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    atexit.register(lambda: log.info("Motor encerrado."))

    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.windll.kernel32
            # Tira o "modo de seleção rápida" da janela preta: com ele, um clique na janela PAUSA o motor
            # (o app fica parado até apertar uma tecla nela).
            h = k32.GetStdHandle(-10)
            modo = wintypes.DWORD()
            if k32.GetConsoleMode(h, ctypes.byref(modo)):
                k32.SetConsoleMode(h, (modo.value & ~0x0040) | 0x0080)  # sem QUICK_EDIT, com EXTENDED_FLAGS
            motivos = {0: "Ctrl+C", 1: "Ctrl+Break", 2: "a janela preta foi fechada", 5: "o Windows saiu da conta",
                       6: "o Windows está desligando"}

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
            def ao_fechar(evento):
                log.warning("Motor fechando: %s.", motivos.get(evento, f"evento {evento}"))
                for h_ in logging.getLogger().handlers:
                    h_.flush()
                return False
            vigiar_encerramento._ao_fechar = ao_fechar  # guarda a referência (senão o Python a descarta)
            k32.SetConsoleCtrlHandler(ao_fechar, True)
        except Exception:  # noqa: BLE001
            log.debug("Sem controle da janela do console", exc_info=True)


def porta_livre(preferida: int) -> int:
    for porta in [preferida, *range(preferida + 1, preferida + 20)]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", porta)) != 0:
                return porta
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def achar_edge() -> str | None:
    candidatos = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        shutil.which("msedge") or "",
    ]
    return next((c for c in candidatos if c and os.path.isfile(c)), None)


def abrir_janela(url: str, pastas) -> None:
    edge = achar_edge() if sys.platform == "win32" else None
    if edge:
        perfil = pastas.raiz / "janela"
        # Cache do navegador do app maior (1 GB): as miniaturas ficam guardadas entre uma abertura e outra.
        subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={perfil}", "--disk-cache-size=1073741824",
                          "--window-size=1400,900", "--start-maximized"], creationflags=0x08000000)
    else:
        webbrowser.open(url)


SEM_CONSOLE = sys.stdout is None or os.path.basename(sys.executable).lower() == "pythonw.exe"
RAIZ_PROJETO = Path(__file__).resolve().parent.parent
ICONE = RAIZ_PROJETO / "icone" / "album.ico"


def mensagem(texto: str, erro: bool = True) -> None:
    """Sem janela preta, um erro na hora de abrir precisa aparecer em algum lugar: caixa de mensagem do Windows."""
    if SEM_CONSOLE and sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, texto, NOME_APP, 0x10 if erro else 0x40)
            return
        except Exception:  # noqa: BLE001
            pass
    print("\n" + texto + "\n")
    if erro and sys.stdin is not None:
        try:
            input("Pressione Enter para fechar...")
        except EOFError:
            pass


def dependencias_mudaram() -> bool:
    """O app foi atualizado com bibliotecas novas? Então quem abre é o iniciar.bat (ele instala)."""
    # (sys.prefix é a pasta .venv ou, no instalador completo, a pasta python que vem junto)
    req, inst = RAIZ_PROJETO / "requirements.txt", Path(sys.prefix) / "req-instalado.txt"
    try:
        return req.read_bytes() != inst.read_bytes()
    except OSError:
        return False


def criar_atalhos(log) -> None:
    """Atalho "Álbum" (com o ícone) na Área de Trabalho e no Menu Iniciar, abrindo sem janela preta.
    Refeito se sumir ou se o app mudar de pasta. Nada fora disso é mexido."""
    if sys.platform != "win32":
        return
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.is_file():
        return
    alvo, icone = str(pythonw), str(ICONE) if ICONE.is_file() else str(pythonw)
    script = f"""
$ErrorActionPreference = 'Stop'
$w = New-Object -ComObject WScript.Shell
$lugares = @([Environment]::GetFolderPath('Desktop'), (Join-Path ([Environment]::GetFolderPath('Programs')) ''))
foreach ($p in $lugares) {{
  $l = Join-Path $p '{NOME_APP}.lnk'
  $ok = $false
  if (Test-Path -LiteralPath $l) {{ $a = $w.CreateShortcut($l); $ok = ($a.TargetPath -eq '{alvo}' -and $a.IconLocation -like '{icone}*') }}
  if (-not $ok) {{
    $a = $w.CreateShortcut($l)
    $a.TargetPath = '{alvo}'
    $a.Arguments = '-m galeria'
    $a.WorkingDirectory = '{RAIZ_PROJETO}'
    $a.IconLocation = '{icone},0'
    $a.Description = 'Álbum: suas fotos e vídeos'
    $a.Save()
    Write-Output "criado: $l"
  }}
}}
"""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                           capture_output=True, timeout=60, creationflags=0x08000000)
        feitos = r.stdout.decode("utf-8", "replace").strip()
        if feitos:
            log.info("Atalhos do app: %s", feitos.replace("\r\n", "; "))
        if r.returncode != 0:
            log.warning("Não consegui criar o atalho do app: %s", r.stderr.decode("utf-8", "replace")[:300])
    except Exception:  # noqa: BLE001
        log.warning("Não consegui criar o atalho do app", exc_info=True)


def app_ja_aberto(porta: int) -> bool:
    """Já tem o app (com o nome novo ou o antigo) rodando nesta porta? (Dois ao mesmo tempo no mesmo banco não é bom.)"""
    import json
    import urllib.request

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/api/saude", timeout=1.5) as r:
            return json.loads(r.read().decode("utf-8")).get("app") in {NOME_APP, *NOMES_ANTIGOS}
    except Exception:  # noqa: BLE001
        return False


def esperar_porta_livre(porta: int, limite: float = 60.0) -> None:
    """Reaberto pela atualização: o motor antigo pode estar terminando de soltar a porta."""
    fim = time.time() + limite
    while time.time() < fim:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", porta)) != 0:
                return
        time.sleep(0.5)


def esperar_servidor(porta: int, limite: float = 20.0) -> bool:
    fim = time.time() + limite
    while time.time() < fim:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", porta)) == 0:
                return True
        time.sleep(0.2)
    return False


def abrir_com_windows(ligar: bool) -> bool:
    """Atalho na pasta Inicializar do Windows: o app liga só com o ícone perto do relógio, sem janela."""
    if sys.platform != "win32":
        return False
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    script = f"""
$ErrorActionPreference = 'Stop'
$l = Join-Path ([Environment]::GetFolderPath('Startup')) '{NOME_APP}.lnk'
"""
    if ligar:
        script += f"""
$a = (New-Object -ComObject WScript.Shell).CreateShortcut($l)
$a.TargetPath = '{pythonw}'
$a.Arguments = '-m galeria --segundo-plano'
$a.WorkingDirectory = '{RAIZ_PROJETO}'
$a.IconLocation = '{ICONE},0'
$a.Save()
"""
    else:
        script += "if (Test-Path -LiteralPath $l) { Remove-Item -LiteralPath $l }\n"
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                           capture_output=True, timeout=60, creationflags=0x08000000)
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        logging.getLogger(NOME_APP).warning("Não consegui mudar o início com o Windows", exc_info=True)
        return False


def ligar_bandeja(app, url: str, pastas, encerrar):
    """O ícone perto do relógio. None se não der (aí fechar a janela desliga o app, como antes)."""
    if sys.platform != "win32":
        return None
    from galeria.bandeja import Bandeja, situacao_do_motor
    from galeria.desempenho import DESEMPENHO
    motor = lambda: app.state.estado.motor  # noqa: E731
    b = Bandeja(NOME_APP, ICONE, abrir=lambda: abrir_janela(url, pastas), sair=encerrar,
                situacao=lambda: situacao_do_motor(motor()), pausado=lambda: motor().pausado.is_set(),
                pausar=lambda sim: motor().pausar() if sim else motor().retomar(),
                com_jogo=lambda: DESEMPENHO.continuar, mudar_com_jogo=lambda sim: motor().mudar_com_jogo(sim))
    return b if b.ligar() else None


def velocidade_total() -> bool:
    """O Windows põe programas sem janela no "modo de eficiência" (processador devagar). O motor não tem janela: pede para ficar
    de fora, senão a IA leva várias vezes mais tempo."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class Estado(ctypes.Structure):
            _fields_ = [("versao", wintypes.ULONG), ("controle", wintypes.ULONG), ("estado", wintypes.ULONG)]
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        e = Estado(1, 1, 0)                         # controlar a velocidade de execução (1) → sem freio (0)
        return bool(k.SetProcessInformation(k.GetCurrentProcess(), 4, ctypes.byref(e), ctypes.sizeof(e)))
    except Exception:  # noqa: BLE001 (Windows antigo: segue como antes)
        return False


def vigiar_janela(app, servidor, log, pastas=None) -> None:
    """Sem janela preta, o motor desliga quando a janela do app é fechada: a tela mantém aberta a conexão
    "/api/vida"; sem nenhuma por 45 s seguidos (tempo para recarregar a página ou o PC voltar da suspensão:
    a contagem é em passos de 1 s, que param enquanto o PC dorme), o motor fecha direitinho."""
    def em_segundo_plano() -> bool:
        b = getattr(app.state, "bandeja", None)
        return bool(b and b.viva and pastas is not None and carregar_config(pastas).get("segundo_plano", True) is not False)

    def laco():
        sem_janela = 0
        esperando = 0
        while not servidor.should_exit:
            time.sleep(1)
            vida = getattr(app.state, "vida", None)
            if vida is None:
                continue
            if vida["conexoes"] > 0:
                sem_janela, esperando = 0, 0
                continue
            if not vida["vista"]:
                esperando += 1
                if esperando >= 300 and em_segundo_plano():
                    esperando = 0
                    continue
                if esperando >= 300:          # a janela nunca chegou a abrir (5 min): não fica rodando escondido
                    log.warning("A janela do app não abriu: fechando o motor.")
                    servidor.should_exit = True
                continue
            if vida.get("ocupado") and vida["ocupado"]():
                continue                     # importando do celular, transmitindo...: espera terminar
            sem_janela += 1
            if sem_janela == 4 and em_segundo_plano():
                config = carregar_config(pastas)
                if not config.get("avisou_segundo_plano"):       # só na primeira vez
                    app.state.bandeja.avisar("Continuo aqui, perto do relógio, cuidando das suas fotos. Clique no ícone para "
                                             "abrir; botão direito → Sair para fechar de verdade.")
                    config["avisou_segundo_plano"] = True
                    salvar_config(pastas, config)
            if sem_janela >= 45 and em_segundo_plano():
                sem_janela = 5                   # fica com o ícone; confere de novo daqui a pouco
                continue
            if sem_janela >= 45:
                log.info("Janela do app fechada: desligando o motor.")
                servidor.should_exit = True
    threading.Thread(target=laco, name="vigia-janela", daemon=True).start()


def main() -> int:
    parser = argparse.ArgumentParser(prog=NOME_APP)
    parser.add_argument("--sem-janela", action="store_true", help="só liga o motor, sem abrir a janela")
    parser.add_argument("--reaberto", action="store_true",
                        help="reaberto pela atualização: a janela que já estava aberta recarrega sozinha")
    parser.add_argument("--segundo-plano", action="store_true",
                        help="liga sem abrir a janela, com o ícone perto do relógio (início com o Windows)")
    args = parser.parse_args()
    discreto = args.sem_janela or args.segundo_plano

    if SEM_CONSOLE and dependencias_mudaram():
        # Versão nova com bibliotecas novas: o iniciar.bat instala e abre o app.
        subprocess.Popen(["cmd", "/c", str(RAIZ_PROJETO / "iniciar.bat")], cwd=str(RAIZ_PROJETO))
        return 0

    pastas = obter_pastas()
    pastas.criar()
    configurar_registro(pastas)
    log = logging.getLogger(NOME_APP)
    log.info("Iniciando %s %s (Python %s)%s", NOME_APP, __version__, sys.version.split()[0],
             " sem janela preta" if SEM_CONSOLE else "")

    preferida = int(carregar_config(pastas)["porta"])
    if args.reaberto:
        esperar_porta_livre(preferida)
    if app_ja_aberto(preferida):
        log.info("O app já está aberto: só abrindo a janela.")
        if not discreto:
            abrir_janela(f"http://127.0.0.1:{preferida}/", pastas)
        return 0
    velocidade_total()
    porta = porta_livre(preferida)
    url = f"http://127.0.0.1:{porta}/"

    # A tela de carregamento aparece já, enquanto o motor pesado (IA, banco...) carrega.
    tela = None
    if not discreto:
        try:
            from galeria.carregando import TelaDeCarregamento
            tela = TelaDeCarregamento(porta, __version__)
        except OSError:
            log.warning("Tela de carregamento não abriu", exc_info=True)
        if tela and not args.reaberto:
            abrir_janela(url, pastas)
    threading.Thread(target=criar_atalhos, args=(log,), name="atalhos", daemon=True).start()

    try:
        import uvicorn

        from galeria.banco import abrir_banco
        from galeria.servidor import criar_app
        abrir_banco(pastas).close()
        # Cópia diária do banco também fora do HD do Windows: na pasta do próprio app (D:\AppFotos).
        extra = carregar_config(pastas).get("pasta_backup_extra")
        pasta_extra = Path(extra) if extra else RAIZ_PROJETO / "backups-do-banco"
        app = criar_app(pastas, pasta_backup_extra=pasta_extra)
    except BancoMaisNovoQueOApp as erro:
        log.error(str(erro))
        if tela:
            tela.fechar()
        mensagem(str(erro))
        return 2
    except Exception as erro:  # noqa: BLE001
        log.exception("O app não conseguiu ligar")
        if tela:
            tela.fechar()
        mensagem(f"O {NOME_APP} não conseguiu ligar:\n\n{erro}\n\nAbra o iniciar.bat (pasta do app) para ver os detalhes.")
        return 1

    if tela:
        tela.fechar()                       # solta a porta: o motor de verdade assume e a tela abre o app
    elif not discreto and not args.reaberto:
        def abrir_quando_pronto():
            if esperar_servidor(porta):
                abrir_janela(url, pastas)
        threading.Thread(target=abrir_quando_pronto, daemon=True).start()

    print(f"\n  {NOME_APP} rodando em {url}\n  Para fechar, feche a janela do app.\n")
    config = uvicorn.Config(app, host="127.0.0.1", port=porta, log_level="warning",
                            log_config=None,  # erros do servidor também vão para o app.log
                            timeout_graceful_shutdown=8)  # conexões abertas (vídeo, /api/vida) não seguram o fechar
    servidor = uvicorn.Server(config)
    def encerrar():                                   # usado pela atualização (v0.9.0)
        app.state.saindo = True                        # a conexão /api/vida solta na hora
        servidor.should_exit = True
    app.state.encerrar = encerrar
    app.state.abrir_com_windows = abrir_com_windows
    if not args.sem_janela:
        def icone_quando_pronto():
            if esperar_servidor(porta, 120):
                app.state.bandeja = ligar_bandeja(app, url, pastas, encerrar)
        threading.Thread(target=icone_quando_pronto, name="bandeja-ligar", daemon=True).start()
        vigiar_janela(app, servidor, log, pastas)
    servidor.run()
    if getattr(app.state, "bandeja", None):
        app.state.bandeja.desligar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
