"""Atualização pela internet (v0.9.0): o app avisa sozinho quando sai uma versão nova no GitHub e,
com um clique, baixa, confere, instala e reabre já na versão nova.

Como funciona:
  1. De tempos em tempos (30 s depois de abrir e depois a cada 6 h) o app lê o `versao.json` do repositório
     (github.com/BigodeSafadao/album). Se a versão de lá for maior que a instalada, a tela mostra o aviso.
  2. "Atualizar agora": baixa o pacote da versão (o .zip da tag), confere CADA arquivo contra o MANIFESTO.txt
     que vem dentro dele (arquivo estragado no download = nada é instalado) e faz uma cópia do banco.
  3. O motor fecha e um ajudante separado (`reiniciar.py`, copiado para a pasta de dados) troca os arquivos,
     instala bibliotecas novas se precisar e abre o app de novo. A janela que já estava aberta recarrega sozinha.
  4. Se a versão nova não abrir, o ajudante devolve os arquivos antigos e reabre a versão de antes (com aviso).

Nada disso mexe nas fotos, no banco, nas configurações, na .venv nem nos modelos de IA: só nos arquivos do app
listados no MANIFESTO (Regra 1 continua valendo).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from galeria import NOME_APP, __version__

log = logging.getLogger(__name__)

REPO_PADRAO = "BigodeSafadao/album"
RAMO = "main"
PRIMEIRA_OLHADA_S = 30
INTERVALO_S = 6 * 3600
HOSTS_PERMITIDOS = {"codeload.github.com", "github.com", "raw.githubusercontent.com", "objects.githubusercontent.com"}
RAIZ_PROJETO = Path(__file__).resolve().parent.parent
# Nunca são tocados pela atualização, mesmo que apareçam num pacote.
PROTEGIDOS = {".venv", "python", ".git", "modelos", "backups-do-banco", "node_modules"}


def versao_tupla(v: str) -> tuple[int, ...]:
    partes = []
    for p in str(v).strip().lstrip("vV").split("."):
        digitos = "".join(c for c in p if c.isdigit())
        partes.append(int(digitos) if digitos else 0)
    return tuple(partes) or (0,)


def mais_nova(a: str, b: str) -> bool:
    """a é mais nova que b?"""
    return versao_tupla(a) > versao_tupla(b)


def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def ler_manifesto(arquivo: Path) -> dict[str, str]:
    """MANIFESTO.txt → {caminho: sha256}."""
    itens: dict[str, str] = {}
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        if not linha.strip():
            continue
        h, _, rel = linha.partition("  ")
        if len(h) == 64 and rel:
            itens[rel.strip()] = h
    return itens


def caminho_seguro(rel: str) -> bool:
    p = Path(rel)
    return bool(rel) and not p.is_absolute() and ".." not in p.parts and ":" not in rel \
        and not rel.startswith(("/", "\\")) and p.parts[0] not in PROTEGIDOS


class FalhaAtualizacao(Exception):
    pass


class Atualizador:
    def __init__(self, pastas, config: dict, projeto: Path | None = None, versao: str = __version__,
                 encerrar=None, ocupado=None, backup_banco=None):
        self.pastas = pastas
        self.projeto = Path(projeto or RAIZ_PROJETO)
        self.versao = versao
        self.repo = config.get("atualizacao_repo") or REPO_PADRAO
        # Só para testes/desenvolvimento: outro endereço no lugar do GitHub (aceita http://127.0.0.1).
        self.fonte = config.get("atualizacao_fonte") or ""
        self.automatico = bool(config.get("atualizacao_automatica", True))
        self.encerrar = encerrar          # fecha o motor (o __main__ põe o do uvicorn)
        self.ocupado = ocupado            # () -> motivo para não reiniciar agora (ex.: importando do celular)
        self.backup_banco = backup_banco  # () -> faz uma cópia do banco antes de trocar a versão
        self.pasta = pastas.raiz / "atualizacao"
        self.trava = threading.Lock()
        self.estado = {"estado": "parado", "progresso": None, "nova": None, "erro": None,
                       "ultima_verificacao": None, "resultado": None}
        self._parar = threading.Event()

    # ------------------------------------------------------------------ consulta

    def url_versao(self) -> str:
        if self.fonte:
            return self.fonte.rstrip("/") + "/versao.json"
        return f"https://raw.githubusercontent.com/{self.repo}/{RAMO}/versao.json"

    def _abrir(self, url: str, timeout: float = 20):
        host = urllib.parse.urlparse(url).hostname or ""
        local = self.fonte and host in {"127.0.0.1", "localhost"}
        if not (host in HOSTS_PERMITIDOS or local):
            raise FalhaAtualizacao(f"Endereço de atualização não permitido: {host}")
        pedido = urllib.request.Request(url, headers={"User-Agent": f"{NOME_APP}/{self.versao}",
                                                      "Cache-Control": "no-cache"})
        return urllib.request.urlopen(pedido, timeout=timeout)

    def procurar(self) -> dict:
        """Lê o versao.json do repositório. Sem internet não é erro grave: tenta de novo mais tarde."""
        with self.trava:
            if self.estado["estado"] not in {"parado", "erro"}:
                return self.publico()
            self.estado["estado"] = "procurando"
        try:
            url = self.url_versao() + f"?t={int(time.time())}"      # sem cache do GitHub
            with self._abrir(url, timeout=15) as r:
                info = json.loads(r.read(200_000).decode("utf-8"))
            versao = str(info.get("versao", "")).strip()
            if not versao:
                raise FalhaAtualizacao("versao.json sem a versão")
            nova = None
            if mais_nova(versao, self.versao):
                notas = info.get("notas") or []
                if isinstance(notas, str):
                    notas = [notas]
                nova = {"versao": versao, "tag": info.get("tag") or f"v{versao}", "data": info.get("data"),
                        "notas": [str(n) for n in notas][:12], "pacote": info.get("pacote"),
                        "pagina": info.get("pagina") or f"https://github.com/{self.repo}/releases"}
            with self.trava:
                self.estado.update(estado="parado", nova=nova, erro=None, ultima_verificacao=time.time())
            if nova:
                log.info("Atualização disponível: %s (instalada %s)", versao, self.versao)
        except Exception as erro:  # noqa: BLE001
            log.info("Não consegui procurar atualização: %s", erro)
            with self.trava:
                self.estado.update(estado="parado", ultima_verificacao=time.time(),
                                   erro=f"Não consegui falar com o GitHub ({erro.__class__.__name__}).")
        return self.publico()

    def publico(self) -> dict:
        self._recarregar_resultado()
        with self.trava:
            e = dict(self.estado)
        e["atual"] = self.versao
        e["automatico"] = self.automatico
        e["repositorio"] = f"https://github.com/{self.repo}"
        return e

    def iniciar_vigia(self) -> None:
        def laco():
            if self._parar.wait(PRIMEIRA_OLHADA_S):
                return
            while not self._parar.is_set():
                if self.automatico:
                    self.procurar()
                if self._parar.wait(INTERVALO_S):
                    return
        threading.Thread(target=laco, name="atualizacao", daemon=True).start()

    def parar(self) -> None:
        self._parar.set()

    # ------------------------------------------------------------------ resultado da última atualização

    @property
    def arquivo_resultado(self) -> Path:
        return self.pasta / "resultado.json"

    def _recarregar_resultado(self) -> None:
        """O ajudante grava o resultado DEPOIS que a versão nova já abriu: lê de novo quando o arquivo muda."""
        try:
            quando = self.arquivo_resultado.stat().st_mtime_ns
        except OSError:
            return
        if quando != getattr(self, "_resultado_mtime", None):
            self._resultado_mtime = quando
            r = self._ler_resultado()
            with self.trava:
                self.estado["resultado"] = r

    def _ler_resultado(self):
        try:
            r = json.loads(self.arquivo_resultado.read_text(encoding="utf-8"))
            return r if isinstance(r, dict) and not r.get("visto") else None
        except (OSError, ValueError):
            return None

    def resultado_visto(self) -> None:
        with self.trava:
            r = self.estado.get("resultado")
            self.estado["resultado"] = None
        if r:
            r["visto"] = True
            try:
                self.arquivo_resultado.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
                self._resultado_mtime = self.arquivo_resultado.stat().st_mtime_ns
            except OSError:
                pass

    # ------------------------------------------------------------------ instalar

    def instalar(self) -> dict:
        with self.trava:
            nova = self.estado["nova"]
            if not nova:
                raise FalhaAtualizacao("Não há versão nova para instalar.")
            if self.estado["estado"] not in {"parado", "erro"}:
                raise FalhaAtualizacao("A atualização já está em andamento.")
            motivo = self.ocupado() if self.ocupado else None
            if motivo:
                raise FalhaAtualizacao(motivo)
            if self.encerrar is None:
                raise FalhaAtualizacao("Este jeito de abrir o app não deixa reiniciar sozinho. Feche e abra pelo atalho.")
            self.estado.update(estado="baixando", progresso=0.0, erro=None)
        threading.Thread(target=self._instalar, args=(nova,), name="atualizar", daemon=True).start()
        return self.publico()

    def _fase(self, estado: str, progresso=None) -> None:
        with self.trava:
            self.estado.update(estado=estado, progresso=progresso)

    def _instalar(self, nova: dict) -> None:
        try:
            plano = self.preparar(nova)
            self._fase("reiniciando")
            self.reiniciar(plano)
        except Exception as erro:  # noqa: BLE001
            log.exception("Atualização para %s falhou", nova.get("versao"))
            with self.trava:
                self.estado.update(estado="erro", progresso=None,
                                   erro=str(erro) if isinstance(erro, FalhaAtualizacao) else
                                   f"A atualização não deu certo ({erro}). Nada foi trocado.")

    def url_pacote(self, nova: dict) -> str:
        if nova.get("pacote"):
            return nova["pacote"]
        return f"https://codeload.github.com/{self.repo}/zip/refs/tags/{nova['tag']}"

    def baixar(self, url: str, destino: Path) -> None:
        temp = destino.with_suffix(".parcial")
        with self._abrir(url, timeout=60) as r, open(temp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            feito = 0
            while True:
                bloco = r.read(256 * 1024)
                if not bloco:
                    break
                f.write(bloco)
                feito += len(bloco)
                if feito > 2_000_000_000:
                    raise FalhaAtualizacao("Pacote grande demais.")
                self._fase("baixando", round(feito / total, 3) if total else None)
        os.replace(temp, destino)

    def preparar(self, nova: dict) -> dict:
        """Baixa, extrai e confere a versão nova. Devolve o plano para o ajudante (ainda sem trocar nada)."""
        versao = nova["versao"]
        if self.pasta.exists():
            for velho in self.pasta.iterdir():                  # sobras de uma tentativa anterior
                if velho.name.startswith(("novo-", "pacote-")):
                    shutil.rmtree(velho, ignore_errors=True) if velho.is_dir() else velho.unlink(missing_ok=True)
        self.pasta.mkdir(parents=True, exist_ok=True)
        pacote = self.pasta / f"pacote-{versao}.zip"
        self.baixar(self.url_pacote(nova), pacote)

        self._fase("conferindo")
        novo = self.pasta / f"novo-{versao}"
        with zipfile.ZipFile(pacote) as z:
            nomes = [n for n in z.namelist() if not n.endswith("/")]
            topos = {n.split("/", 1)[0] for n in z.namelist()}
            prefixo = (topos.pop() + "/") if len(topos) == 1 and all("/" in n for n in nomes) else ""
            for n in nomes:
                rel = n[len(prefixo):] if prefixo else n
                if not caminho_seguro(rel):
                    continue
                alvo = novo / rel
                alvo.parent.mkdir(parents=True, exist_ok=True)
                with z.open(n) as origem, open(alvo, "wb") as saida:
                    shutil.copyfileobj(origem, saida)
        pacote.unlink(missing_ok=True)

        manifesto = novo / "MANIFESTO.txt"
        if not manifesto.is_file():
            raise FalhaAtualizacao("O pacote baixado não tem o MANIFESTO.txt. Nada foi trocado.")
        itens = ler_manifesto(manifesto)
        if "galeria/__init__.py" not in itens or "galeria/__main__.py" not in itens:
            raise FalhaAtualizacao("O pacote baixado não parece ser do Álbum. Nada foi trocado.")
        ruins = [rel for rel, h in itens.items()
                 if not caminho_seguro(rel) or not (novo / rel).is_file() or sha256(novo / rel) != h]
        if ruins:
            raise FalhaAtualizacao(f"{len(ruins)} arquivo(s) chegaram estragados no download "
                                   f"(ex.: {ruins[0]}). Nada foi trocado; tente de novo mais tarde.")
        texto_init = (novo / "galeria" / "__init__.py").read_text(encoding="utf-8")
        if f'__version__ = "{versao}"' not in texto_init:
            raise FalhaAtualizacao("A versão dentro do pacote não confere. Nada foi trocado.")

        # O que sai: o que era do app (MANIFESTO atual) e não existe mais na versão nova.
        antigo = self.projeto / "MANIFESTO.txt"
        antigos = ler_manifesto(antigo) if antigo.is_file() else {}
        apagar = sorted(rel for rel in antigos if rel not in itens and caminho_seguro(rel))
        # Só o que mudou (o resto já está igual no PC): menos coisa para trocar e para voltar se der errado.
        copiar = sorted([rel for rel, h in itens.items()
                         if not (self.projeto / rel).is_file() or antigos.get(rel) != h
                         or sha256(self.projeto / rel) != h] + ["MANIFESTO.txt"])

        if self.backup_banco:
            self._fase("conferindo")
            try:
                self.backup_banco()
            except Exception:  # noqa: BLE001
                log.warning("Cópia do banco antes da atualização falhou", exc_info=True)

        return {"de": self.versao, "para": versao, "projeto": str(self.projeto), "novo": str(novo),
                "anterior": str(self.pasta / "anterior"), "copiar": copiar, "apagar": apagar,
                "resultado": str(self.arquivo_resultado), "log": str(self.pastas.logs / "atualizacao.log"),
                "notas": nova.get("notas") or []}

    def reiniciar(self, plano: dict) -> None:
        """Entrega o plano ao ajudante (cópia do reiniciar.py DESTA versão, que já foi testada) e fecha o motor."""
        ajudante = self.pasta / "reiniciar.py"
        shutil.copyfile(Path(__file__).with_name("reiniciar.py"), ajudante)
        plano["pid"] = os.getpid()
        plano["python"] = str(pythonw())
        plano["porta"] = getattr(self, "porta", None)
        arquivo = self.pasta / "plano.json"
        arquivo.write_text(json.dumps(plano, ensure_ascii=False, indent=1), encoding="utf-8")
        flags = 0
        if sys.platform == "win32":
            flags = 0x00000008 | 0x00000200 | 0x08000000    # DETACHED | NEW_PROCESS_GROUP | NO_WINDOW
        subprocess.Popen([plano["python"], "-I", str(ajudante), str(arquivo)], cwd=str(self.pasta),
                         creationflags=flags, close_fds=True,
                         start_new_session=sys.platform != "win32",
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log.info("Atualizando de %s para %s: o motor vai fechar e reabrir.", plano["de"], plano["para"])
        time.sleep(1.0)                    # deixa a tela receber o "reiniciando"
        self.encerrar()


def pythonw() -> Path:
    exe = Path(sys.executable)
    if sys.platform == "win32":
        w = exe.with_name("pythonw.exe")
        if w.is_file():
            return w
    return exe
