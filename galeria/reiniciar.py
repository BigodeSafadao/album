"""Ajudante da atualização (v0.9.0). Roda SOZINHO, fora do app, só com a biblioteca padrão do Python:

  pythonw -I reiniciar.py plano.json

1. Espera o motor antigo fechar.
2. Guarda uma cópia dos arquivos que vão mudar (pasta "anterior") e troca pelos da versão nova.
3. Se a versão nova pede bibliotecas novas, instala (sem janela preta).
4. Abre o app de novo (--reaberto: sem abrir outra janela; a que estava aberta recarrega sozinha).
5. Se a versão nova não ligar em até 10 minutos, devolve os arquivos antigos e reabre a versão de antes.

O app copia este arquivo para a pasta de dados antes de usar: quem troca os arquivos é sempre o ajudante da
versão que já estava instalada (e testada), nunca o que acabou de chegar.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

WINDOWS = sys.platform == "win32"
SEM_JANELA = 0x08000000 if WINDOWS else 0
ESPERA_FECHAR_S = 120
ESPERA_ABRIR_S = 600
ESPERA_PIP_S = 1800


class Registro:
    def __init__(self, arquivo: str | None):
        self.arquivo = arquivo

    def __call__(self, texto: str) -> None:
        linha = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {texto}\n"
        try:
            Path(self.arquivo).parent.mkdir(parents=True, exist_ok=True)
            with open(self.arquivo, "a", encoding="utf-8") as f:
                f.write(linha)
        except (OSError, TypeError):
            pass


def processo_vivo(pid: int) -> bool:
    if not pid:
        return False
    if WINDOWS:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x00100000 | 0x1000, False, pid)        # SYNCHRONIZE | QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            return k32.WaitForSingleObject(h, 0) == 0x102              # WAIT_TIMEOUT: ainda rodando
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                                              # processo zumbi (Linux) já terminou
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return True


def matar(pid: int) -> None:
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, creationflags=SEM_JANELA)
        else:
            os.kill(pid, 9)
    except Exception:  # noqa: BLE001
        pass


def esperar_fechar(pid: int, registro) -> None:
    fim = time.time() + ESPERA_FECHAR_S
    while processo_vivo(pid):
        if time.time() > fim:
            registro(f"O motor antigo (pid {pid}) não fechou em {ESPERA_FECHAR_S} s: fechando à força.")
            matar(pid)
            time.sleep(3)
            return
        time.sleep(0.5)


def copiar(origem: Path, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    temp = destino.with_name(destino.name + ".novo-tmp")
    shutil.copyfile(origem, temp)
    for tentativa in range(10):                       # antivírus/indexador às vezes seguram o arquivo um instante
        try:
            os.replace(temp, destino)
            return
        except PermissionError:
            time.sleep(0.5 * (tentativa + 1))
    os.replace(temp, destino)


def remover(caminho: Path) -> None:
    for tentativa in range(10):
        try:
            caminho.unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.5 * (tentativa + 1))
    caminho.unlink(missing_ok=True)


def guardar_anteriores(plano: dict) -> list[str]:
    """Cópia do que vai mudar. Devolve quais arquivos existiam antes (os outros são novos)."""
    projeto, anterior = Path(plano["projeto"]), Path(plano["anterior"])
    shutil.rmtree(anterior, ignore_errors=True)
    existiam = []
    for rel in sorted(set(plano["copiar"]) | set(plano["apagar"])):
        atual = projeto / rel
        if atual.is_file():
            alvo = anterior / rel
            alvo.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(atual, alvo)
            existiam.append(rel)
    (anterior / "_lista.json").write_text(json.dumps({"versao": plano["de"], "existiam": existiam,
                                                      "mexidos": sorted(set(plano["copiar"]) | set(plano["apagar"]))}),
                                          encoding="utf-8")
    return existiam


def aplicar(plano: dict) -> None:
    projeto, novo = Path(plano["projeto"]), Path(plano["novo"])
    for rel in plano["copiar"]:
        copiar(novo / rel, projeto / rel)
    for rel in plano["apagar"]:
        remover(projeto / rel)
    limpar_pycache(projeto)


def voltar(plano: dict, existiam: list[str]) -> None:
    projeto, anterior = Path(plano["projeto"]), Path(plano["anterior"])
    existiam_set = set(existiam)
    for rel in sorted(set(plano["copiar"]) | set(plano["apagar"])):
        if rel in existiam_set:
            copiar(anterior / rel, projeto / rel)
        else:
            remover(projeto / rel)
    limpar_pycache(projeto)


def limpar_pycache(projeto: Path) -> None:
    for pasta in (projeto / "galeria").rglob("__pycache__"):
        shutil.rmtree(pasta, ignore_errors=True)


def python_console(plano: dict) -> str:
    exe = Path(plano["python"])
    if WINDOWS and exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").is_file():
        return str(exe.with_name("python.exe"))
    return str(exe)


def registro_das_bibliotecas(projeto: Path, python: str | None = None) -> Path:
    """Onde está anotado o que foi instalado: na .venv ou, no instalador completo, na pasta python que vem junto."""
    if python and Path(python).resolve().parent == (projeto / "python").resolve():
        return projeto / "python" / "req-instalado.txt"
    return projeto / ".venv" / "req-instalado.txt"


def bibliotecas_mudaram(projeto: Path, python: str | None = None) -> bool:
    req, inst = projeto / "requirements.txt", registro_das_bibliotecas(projeto, python)
    try:
        return req.read_bytes() != inst.read_bytes()
    except OSError:
        return inst.parent.is_dir()            # .venv existe mas sem o registro: instala para garantir


def instalar_bibliotecas(plano: dict, registro) -> bool:
    projeto = Path(plano["projeto"])
    registro("Instalando as bibliotecas novas da versão...")
    try:
        r = subprocess.run([python_console(plano), "-m", "pip", "install", "--disable-pip-version-check", "-q",
                            "--only-binary=:all:", "-r", str(projeto / "requirements.txt")],
                           cwd=str(projeto), capture_output=True, timeout=ESPERA_PIP_S, creationflags=SEM_JANELA)
    except Exception as erro:  # noqa: BLE001
        registro(f"pip não rodou: {erro}")
        return False
    if r.returncode != 0:
        registro("pip falhou: " + r.stderr.decode("utf-8", "replace")[-1500:])
        return False
    shutil.copyfile(projeto / "requirements.txt", registro_das_bibliotecas(projeto, plano["python"]))
    return True


def abrir_app(plano: dict) -> subprocess.Popen:
    flags = (0x00000008 | 0x00000200) if WINDOWS else 0               # DETACHED | NEW_PROCESS_GROUP
    return subprocess.Popen([plano["python"], "-m", "galeria", "--reaberto"], cwd=plano["projeto"],
                            creationflags=flags, start_new_session=not WINDOWS, close_fds=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def versao_rodando(porta) -> str | None:
    # No Windows, bater numa porta fechada leva ~2 s: com a porta conhecida, só ela (v0.9.3 — antes a conferência
    # passava pelas 21 portas e o "Atualizado para…" demorava ~30 s para aparecer).
    for p in ([int(porta)] if porta else list(range(8765, 8786))):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{p}/api/saude", timeout=1.5) as r:
                dados = json.loads(r.read().decode("utf-8"))
                if dados.get("versao"):
                    return dados["versao"]
        except Exception:  # noqa: BLE001
            continue
    return None


def esperar_abrir(plano: dict, processo: subprocess.Popen, versao: str) -> str | None:
    """None se abriu na versão esperada; senão, o motivo."""
    fim = time.time() + ESPERA_ABRIR_S
    while time.time() < fim:
        if versao_rodando(plano.get("porta")) == versao:
            return None
        codigo = processo.poll()
        if codigo is not None:
            time.sleep(2)
            if versao_rodando(plano.get("porta")) == versao:
                return None
            return f"a versão {versao} fechou ao abrir (código {codigo})"
        time.sleep(1)
    matar(processo.pid)
    return f"a versão {versao} não terminou de abrir em {ESPERA_ABRIR_S // 60} minutos"


def gravar_resultado(plano: dict, **dados) -> None:
    dados.update(de=plano["de"], para=plano["para"], quando=time.strftime("%Y-%m-%d %H:%M:%S"))
    arquivo = Path(plano["resultado"])
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    temp = arquivo.with_suffix(".tmp")
    temp.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, arquivo)


def main(caminho_plano: str) -> int:
    plano = json.loads(Path(caminho_plano).read_text(encoding="utf-8"))
    registro = Registro(plano.get("log"))
    registro(f"Atualização {plano['de']} → {plano['para']}: esperando o motor fechar.")
    esperar_fechar(int(plano.get("pid") or 0), registro)

    existiam: list[str] = []
    try:
        existiam = guardar_anteriores(plano)
        aplicar(plano)
        registro(f"{len(plano['copiar'])} arquivos trocados, {len(plano['apagar'])} removidos.")
    except Exception as erro:  # noqa: BLE001
        registro(f"Falha ao trocar os arquivos ({erro}): voltando a versão {plano['de']}.")
        try:
            voltar(plano, existiam)
        except Exception as erro2:  # noqa: BLE001
            registro(f"FALHA ao voltar os arquivos: {erro2}. Cópia em {plano['anterior']}.")
        gravar_resultado(plano, ok=False, motivo=f"não consegui trocar os arquivos ({erro})")
        abrir_app(plano)
        return 1

    instalou = False
    motivo = None
    if bibliotecas_mudaram(Path(plano["projeto"]), plano["python"]):
        instalou = True
        if not instalar_bibliotecas(plano, registro):
            motivo = "não consegui instalar as bibliotecas novas (sem internet?)"

    if motivo is None:
        registro(f"Abrindo a versão {plano['para']}...")
        motivo = esperar_abrir(plano, abrir_app(plano), plano["para"])

    if motivo is None:
        registro(f"Pronto: rodando a versão {plano['para']}.")
        gravar_resultado(plano, ok=True, notas=plano.get("notas") or [])
        shutil.rmtree(plano["novo"], ignore_errors=True)
        return 0

    registro(f"Deu errado ({motivo}): voltando a versão {plano['de']}.")
    voltar(plano, existiam)
    if instalou:
        instalar_bibliotecas(plano, registro)
    gravar_resultado(plano, ok=False, motivo=motivo)
    abrir_app(plano)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
