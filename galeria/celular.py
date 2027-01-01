"""Importar do celular — iPhone e Android, pelo cabo USB (pedido do Wesley).

Como funciona:
- No Windows, iPhone e Android aparecem como "dispositivos portáteis" (em Este Computador), não como disco.
  O app conversa com eles pelo Shell do Windows (o mesmo do Explorador de Arquivos), com 3 scripts
  PowerShell que só leem e copiam (galeria/celular_ps). NADA é apagado do celular.
- Copia só o que ainda não veio daquele celular (tabela "importados"). Cada arquivo copiado é conferido
  pelo resumo: se a foto já está no álbum (ex.: veio antes pelo backup do iCloud), a cópia é descartada.
- O que é novo vai para "<destino>\\<celular>\\<ano>\\<ano-mês>\\" e entra no álbum na hora.

iPhone: desbloquear e tocar em "Confiar"; o Windows precisa do app "Dispositivos Apple" (ou iTunes).
Android: desbloquear e escolher "Transferência de arquivos" na notificação do USB.

Para testes (e para treinar sem celular): APPFOTOS_CELULAR_FALSO=<pasta> faz cada subpasta dela
virar um "celular" (com armazenamento/DCIM/... dentro).
"""

from __future__ import annotations

import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from galeria.externos import _sem_janela
from galeria.tipos import EXT_MIDIA, extensao

log = logging.getLogger(__name__)

SCRIPTS = Path(__file__).with_name("celular_ps")
RAIZES_IPHONE = ["DCIM"]
RAIZES_ANDROID = ["DCIM", "Pictures", "Movies",
                  "WhatsApp/Media/WhatsApp Images", "WhatsApp/Media/WhatsApp Video",
                  "Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Images",
                  "Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Video"]
PASTA_TEMP = ".appfotos-importando"


class Cancelado(Exception):
    pass


def tipo_de(nome: str) -> str:
    n = nome.lower()
    return "iphone" if ("iphone" in n or "ipad" in n or n.startswith("apple")) else "android"


def raizes_de(tipo: str) -> list[str]:
    return RAIZES_IPHONE if tipo == "iphone" else RAIZES_ANDROID


# ============================================================================ acesso ao celular

class ShellWindows:
    """Acesso de verdade, pelo Shell do Windows (PowerShell)."""

    def _ps(self, script: str, *args: str, timeout: float | None = 600) -> list[dict]:
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
               str(SCRIPTS / script), *args]
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=_sem_janela())
        saida = []
        for linha in r.stdout.decode("utf-8", "replace").splitlines():
            linha = linha.strip().lstrip("\ufeff")
            if linha.startswith("{"):
                try:
                    saida.append(json.loads(linha))
                except ValueError:
                    pass
        return saida

    def aparelhos(self) -> list[dict]:
        return [a for a in self._ps("listar.ps1", timeout=60) if "nome" in a]

    def arquivos(self, aparelho: dict) -> list[dict]:
        linhas = self._ps("arquivos.ps1", "-Aparelho", aparelho["caminho"],
                          "-Raizes", "|".join(raizes_de(aparelho["tipo"])), timeout=1800)
        if any(l.get("erro") == "aparelho" for l in linhas):
            raise OSError("O celular foi desconectado (ou bloqueou). Conecte e desbloqueie de novo.")
        return [l for l in linhas if "c" in l]

    def copiar(self, aparelho: dict, caminhos: list[str], pasta_temp: str, ao_copiar, parar: threading.Event) -> None:
        lista = os.path.join(pasta_temp, "lista.json")
        with open(lista, "w", encoding="utf-8") as f:
            json.dump(caminhos, f, ensure_ascii=False)
        proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
             str(SCRIPTS / "copiar.ps1"), "-Aparelho", aparelho["caminho"], "-Lista", lista, "-Destino", pasta_temp],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_sem_janela())
        fila: queue.Queue = queue.Queue()

        def ler():                       # lê numa thread: assim o "Parar" funciona mesmo no meio de um vídeo grande
            for bruto in proc.stdout:
                fila.put(bruto)
            fila.put(None)
        threading.Thread(target=ler, name="celular-saida", daemon=True).start()
        try:
            while True:
                if parar.is_set():
                    raise Cancelado()
                try:
                    bruto = fila.get(timeout=0.5)
                except queue.Empty:
                    continue
                if bruto is None:
                    break
                linha = bruto.decode("utf-8", "replace").strip().lstrip("\ufeff")
                if not linha.startswith("{"):
                    continue
                r = json.loads(linha)
                if r.get("erro") == "aparelho":
                    raise OSError("O celular foi desconectado (ou bloqueou). Conecte e desbloqueie de novo.")
                ao_copiar(r["i"], r.get("arquivo") if r.get("ok") else None, r.get("erro"))
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=10)


class PastaFalsa:
    """Celulares simulados: cada subpasta de `base` é um celular (para testes e treino)."""

    def __init__(self, base: str):
        self.base = Path(base)

    def aparelhos(self) -> list[dict]:
        if not self.base.is_dir():
            return []
        return [{"nome": d.name, "caminho": str(d), "armazenamentos": sorted(x.name for x in d.iterdir() if x.is_dir())}
                for d in sorted(self.base.iterdir()) if d.is_dir()]

    def arquivos(self, aparelho: dict) -> list[dict]:
        raiz = Path(aparelho["caminho"])
        if not raiz.is_dir():
            raise OSError("O celular foi desconectado (ou bloqueou). Conecte e desbloqueie de novo.")
        pular = {".thumbnails", "thumbnails", "sent", "private", "cache", ".trashed", ".trash", "statuses"}
        saida = []
        for arm in sorted(p for p in raiz.iterdir() if p.is_dir()):
            for r in raizes_de(aparelho["tipo"]):
                base = arm / r
                if not base.is_dir():
                    continue
                for p in sorted(base.rglob("*")):
                    rel_partes = p.relative_to(base).parts[:-1]
                    if not p.is_file() or any(x.startswith(".") or x.lower() in pular for x in rel_partes):
                        continue
                    st = p.stat()
                    saida.append({"c": p.relative_to(raiz).as_posix(), "t": st.st_size,
                                  "m": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")})
        return saida

    def copiar(self, aparelho: dict, caminhos: list[str], pasta_temp: str, ao_copiar, parar: threading.Event) -> None:
        raiz = Path(aparelho["caminho"])
        for i, c in enumerate(caminhos):
            if parar.is_set():
                raise Cancelado()
            if not raiz.is_dir():
                raise OSError("O celular foi desconectado (ou bloqueou). Conecte e desbloqueie de novo.")
            origem = raiz / c
            if not origem.is_file():
                ao_copiar(i, None, "não encontrado no celular")
                continue
            alvo = Path(pasta_temp) / f"{i:06d}"
            alvo.mkdir(parents=True, exist_ok=True)
            destino = alvo / origem.name
            shutil.copy2(origem, destino)
            ao_copiar(i, str(destino), None)


def acesso():
    falso = os.environ.get("APPFOTOS_CELULAR_FALSO")
    if falso:
        return PastaFalsa(falso)
    if sys.platform == "win32":
        return ShellWindows()
    return PastaFalsa("/nao-existe")


# ============================================================================ plano e importação

@dataclass
class Progresso:
    rodando: bool = False
    fase: str = "parado"       # parado | listando | copiando | pronto | cancelado | erro
    aparelho: str = ""
    feitos: int = 0
    total: int = 0
    bytes_feitos: int = 0
    bytes_total: int = 0
    novos: int = 0
    ja_tinha: int = 0
    erros: list = field(default_factory=list)
    atual: str = ""
    destino: str = ""
    inicio: float = 0.0
    fim: float = 0.0
    mensagem: str = ""

    def como_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "erros"}
        d["erros"] = self.erros[-20:]
        d["quantos_erros"] = len(self.erros)
        decorrido = (self.fim or time.time()) - self.inicio if self.inicio else 0
        d["restante"] = (round(decorrido / self.bytes_feitos * (self.bytes_total - self.bytes_feitos))
                         if self.rodando and self.bytes_feitos > 0 and decorrido > 3 else None)
        return d


def novos(con, aparelho: dict, arquivos: list[dict]) -> list[dict]:
    """Fotos/vídeos do celular que ainda não vieram para o app."""
    feitos = {(r[0], r[1]) for r in con.execute("SELECT caminho, tamanho FROM importados WHERE aparelho = ?",
                                                (aparelho["nome"],))}
    return [a for a in arquivos if extensao(a["c"]) in EXT_MIDIA and (a["c"], a.get("t")) not in feitos]


def resumo(lista: list[dict]) -> dict:
    from galeria.tipos import EXT_VIDEOS
    videos = sum(1 for a in lista if extensao(a["c"]) in EXT_VIDEOS)
    return {"arquivos": len(lista), "fotos": len(lista) - videos, "videos": videos,
            "bytes": sum(int(a.get("t") or 0) for a in lista)}


def _nome_livre(pasta: Path, nome: str) -> Path:
    base, ext = os.path.splitext(nome)
    p, n = pasta / nome, 1
    while p.exists():
        n += 1
        p = pasta / f"{base} ({n}){ext}"
    return p


def importar(con, acesso_celular, aparelho: dict, lista: list[dict], destino_base: str, progresso: Progresso,
             parar: threading.Event, hash_conhecido, pasta_temp: str = PASTA_TEMP) -> list[str]:
    """Copia, confere e organiza. hash_conhecido(h) -> True se a foto já está no álbum.
    Devolve os caminhos dos arquivos novos (para o app ler na hora)."""
    from galeria.backup import limpar_nome
    from galeria.varredura import calcular_hash
    pasta_celular = Path(destino_base) / limpar_nome(aparelho["nome"], 60)
    temp = Path(destino_base) / pasta_temp
    if temp.exists():
        shutil.rmtree(temp, ignore_errors=True)          # sobras de uma importação interrompida
    temp.mkdir(parents=True, exist_ok=True)
    (temp / ".appfotos-ignorar").write_text("Pasta temporária da importação do celular.\n", encoding="utf-8")
    progresso.fase, progresso.total = "copiando", len(lista)
    progresso.bytes_total = sum(int(a.get("t") or 0) for a in lista)
    criados: list[str] = []

    def ao_copiar(i: int, arquivo: str | None, erro: str | None):
        item = lista[i]
        progresso.atual = item["c"].rsplit("/", 1)[-1]
        progresso.feitos += 1
        progresso.bytes_feitos += int(item.get("t") or 0)
        if not arquivo:
            progresso.erros.append({"arquivo": item["c"], "erro": erro or "não copiou"})
            return
        try:
            h = calcular_hash(arquivo)
            if hash_conhecido(h):
                os.remove(arquivo)
                resultado, final = "ja_tinha", None
                progresso.ja_tinha += 1
            else:
                quando = None
                try:
                    quando = datetime.fromisoformat(item["m"]) if item.get("m") else None
                except ValueError:
                    pass
                quando = quando or datetime.now()
                pasta = pasta_celular / f"{quando.year}" / f"{quando.year}-{quando.month:02d}"
                pasta.mkdir(parents=True, exist_ok=True)
                final = _nome_livre(pasta, limpar_nome(Path(arquivo).name))
                shutil.move(arquivo, final)
                try:
                    ts = quando.timestamp()
                    os.utime(final, (ts, ts))
                except (OSError, ValueError, OverflowError):
                    pass
                criados.append(str(final))
                resultado = "novo"
                progresso.novos += 1
            con.execute("""INSERT INTO importados (aparelho, caminho, tamanho, modificado, resultado, destino)
                           VALUES (?, ?, ?, ?, ?, ?)
                           ON CONFLICT (aparelho, caminho, tamanho) DO NOTHING""",
                        (aparelho["nome"], item["c"], item.get("t"), item.get("m"), resultado,
                         str(final) if final else None))
        except OSError as e:
            progresso.erros.append({"arquivo": item["c"], "erro": str(e)})
        finally:
            try:
                Path(arquivo).parent.rmdir()
            except OSError:
                pass

    try:
        acesso_celular.copiar(aparelho, [a["c"] for a in lista], str(temp), ao_copiar, parar)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return criados


# ============================================================================ diagnóstico (diagnosticar_celular.bat)

def diagnostico() -> str:
    linhas = [f"Diagnóstico do celular — {datetime.now():%d/%m/%Y %H:%M}", ""]
    a = acesso()
    try:
        aparelhos = a.aparelhos()
    except Exception as e:  # noqa: BLE001
        return "\n".join(linhas + [f"ERRO ao procurar celulares: {e}"])
    if not aparelhos:
        linhas += ["Nenhum celular encontrado.",
                   "- iPhone: desbloqueie, toque em 'Confiar' e tenha o app 'Dispositivos Apple' (ou iTunes).",
                   "- Android: desbloqueie e escolha 'Transferência de arquivos' na notificação do USB."]
    for ap in aparelhos:
        ap["tipo"] = tipo_de(ap["nome"])
        linhas.append(f"Celular: {ap['nome']} ({ap['tipo']}) | armazenamentos: {', '.join(ap['armazenamentos']) or '(nenhum: desbloqueie o celular)'}")
        try:
            t0 = time.time()
            arqs = a.arquivos(ap)
            midia = [x for x in arqs if extensao(x["c"]) in EXT_MIDIA]
            r = resumo(midia)
            linhas.append(f"  {len(arqs)} arquivos, {r['fotos']} fotos e {r['videos']} vídeos "
                          f"({r['bytes'] / 1e9:.1f} GB) — listados em {time.time() - t0:.0f} s")
            for x in midia[:15]:
                linhas.append(f"    {x['c']}  {x.get('t')} bytes  {x.get('m')}")
            if midia:
                with tempfile.TemporaryDirectory() as tmp:
                    ok = []
                    a.copiar(ap, [midia[0]["c"]], tmp, lambda i, arq, erro: ok.append((arq, erro)),
                             threading.Event())
                    arq, erro = ok[0] if ok else (None, "sem resposta")
                    linhas.append(f"  Teste de cópia de 1 arquivo: {'OK, ' + str(os.path.getsize(arq)) + ' bytes' if arq else 'FALHOU: ' + str(erro)}")
        except Exception as e:  # noqa: BLE001
            linhas.append(f"  ERRO: {e}")
    return "\n".join(linhas)


if __name__ == "__main__":
    if "--diagnostico" in sys.argv:
        print(diagnostico())
