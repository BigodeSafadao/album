"""De onde o app recolhe as fotos. Para um caminho novo, crie uma classe com `tipo`, `nome`, `campos` e os três métodos, e ponha em TIPOS.

Regra: `confirmar` só é chamado depois que o arquivo está guardado e conferido no álbum (ou já estava lá)."""

from __future__ import annotations

import base64
import json
import os
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

from galeria.recepcao.caixa import EXTENSOES, Caixa


class Falhou(Exception):
    """Mensagem para a pessoa."""


@dataclass
class Item:
    chave: str                # identifica o arquivo naquele lugar
    nome: str                 # com pastas, se houver
    tamanho: int
    quando: str | None        # AAAA-MM-DDTHH:MM:SS
    aparelho: str
    sha256: str | None = None


class Conector:
    tipo = ""
    nome = ""
    explica = ""
    campos: list[dict] = []   # {id, nome, dica, segredo?}

    def __init__(self, dados: dict) -> None:
        self.dados = dados

    def conferir(self) -> str:
        """Testa a ligação. Devolve uma frase, ou levanta Falhou."""
        return f"{len(self.listar())} arquivo(s) esperando"

    def listar(self) -> list[Item]:
        raise NotImplementedError

    def baixar(self, item: Item, destino: Path) -> None:
        raise NotImplementedError

    def confirmar(self, item: Item) -> None:
        pass


class DaCaixa(Conector):
    """A entrada do próprio app (não aparece na lista: é fixa)."""
    tipo, nome = "caixa", "Direto neste PC"

    def __init__(self, caixa: Caixa) -> None:
        super().__init__({})
        self.caixa = caixa

    def listar(self):
        return [Item(r["id"], r["caminho"], r["tamanho"], r["quando"], r["aparelho"], r["sha256"]) for r in self.caixa.prontos()]

    def baixar(self, item, destino):
        arq = self.caixa.arquivo(item.chave)
        if arq is None:
            raise Falhou("saiu da caixa")
        shutil.copyfile(arq, destino)

    def confirmar(self, item):
        self.caixa.entregue(item.chave)


class Pasta(Conector):
    tipo = "pasta"
    nome = "Pasta sincronizada"
    explica = "Uma pasta do PC que outro programa enche: Syncthing, OneDrive, iCloud, Google Drive, Dropbox. O app copia e não apaga nada dela."
    campos = [{"id": "pasta", "nome": "Pasta", "dica": "C:\\Users\\...\\OneDrive\\Imagens\\Imagens da Câmera"},
              {"id": "aparelho", "nome": "Nome do celular", "dica": "iPhone"}]

    def listar(self):
        raiz = Path((self.dados.get("pasta") or "").strip().strip('"'))
        if not self.dados.get("pasta") or not raiz.is_absolute() or not raiz.is_dir():
            raise Falhou("Esta pasta não existe neste PC.")
        saida, agora = [], time.time()
        for base, dirs, arqs in os.walk(raiz):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for n in arqs:
                if n.startswith((".", "~")) or n.rpartition(".")[2].lower() not in EXTENSOES:
                    continue
                p = Path(base) / n
                try:
                    st = p.stat()
                except OSError:
                    continue
                # Ainda chegando (mexido há menos de 1 min), vazio, ou só "na nuvem" (ler faria o OneDrive baixar tudo).
                if agora - st.st_mtime < 60 or not st.st_size or getattr(st, "st_file_attributes", 0) & 0x401000:
                    continue
                saida.append(Item(str(p), p.relative_to(raiz).as_posix(), st.st_size,
                                  datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"), self.dados.get("aparelho") or "Celular"))
        return saida

    def baixar(self, item, destino):
        shutil.copyfile(item.chave, destino)


class _Web(Conector):
    def _endereco(self) -> str:
        u = (self.dados.get("endereco") or "").strip().rstrip("/")
        p = urllib.parse.urlsplit(u)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise Falhou("Escreva o endereço completo (https://...).")
        if p.scheme == "http":
            from galeria.recepcao.entrada import rede_privada
            if not rede_privada(p.hostname) and p.hostname != "localhost" and "." in p.hostname and not p.hostname.endswith((".ts.net", ".local", ".lan")):
                raise Falhou("Pela internet, só com https://.")
        return u

    def _pedir(self, url: str, metodo: str = "GET", corpo: bytes | None = None, cab: dict | None = None, tempo: float = 30):
        class SemDesvio(urllib.request.HTTPRedirectHandler):      # a chave nunca segue para outro endereço
            def redirect_request(self, *a, **k):
                return None
        req = urllib.request.Request(url, data=corpo, method=metodo, headers={**self._cabecalho(), **(cab or {})})
        try:
            return urllib.request.build_opener(SemDesvio).open(req, timeout=tempo)
        except urllib.error.HTTPError as e:
            raise Falhou({401: "A chave ou a senha não foi aceita.", 403: "O servidor recusou o acesso.", 404: "Não encontrado nesse endereço."}
                         .get(e.code, f"O servidor respondeu erro {e.code}.")) from e
        except (OSError, ValueError) as e:
            raise Falhou("Não consegui falar com o servidor. Ele está ligado e com internet?") from e

    def _cabecalho(self) -> dict:
        return {}

    def _baixar(self, url: str, destino: Path) -> None:
        with self._pedir(url, tempo=120) as r, open(destino, "wb") as f:
            try:
                shutil.copyfileobj(r, f, 1 << 20)
            except OSError as e:
                raise Falhou("A conexão caiu no meio.") from e


class MiniServidor(_Web):
    tipo = "mini_servidor"
    nome = "Mini servidor do Álbum"
    explica = "Um computadorzinho sempre ligado recebe as fotos, mesmo com este PC desligado. O app busca quando abrir, e o servidor apaga a cópia dele."
    campos = [{"id": "endereco", "nome": "Endereço", "dica": "http://servidor:8770"}, {"id": "chave", "nome": "Chave de dono", "segredo": True}]

    def _cabecalho(self):
        return {"Authorization": "Bearer " + (self.dados.get("chave") or "")}

    def listar(self):
        with self._pedir(self._endereco() + "/v1/caixa") as r:
            try:
                d = json.load(r)
            except ValueError as e:
                raise Falhou("Nesse endereço não há um mini servidor do Álbum.") from e
        return [Item(x["id"], x["caminho"], x["tamanho"], x["quando"], x["aparelho"], x["sha256"]) for x in d.get("arquivos", [])]

    def baixar(self, item, destino):
        self._baixar(f"{self._endereco()}/v1/caixa/{urllib.parse.quote(item.chave)}", destino)

    def confirmar(self, item):
        self._pedir(f"{self._endereco()}/v1/caixa/{urllib.parse.quote(item.chave)}/entregue", "POST", b"").close()


class WebDAV(_Web):
    tipo = "webdav"
    nome = "Nextcloud ou outro WebDAV"
    explica = "Uma pasta num servidor WebDAV (Nextcloud, ownCloud, NAS). O app copia e não apaga nada de lá."
    campos = [{"id": "endereco", "nome": "Endereço da pasta", "dica": "https://nuvem.exemplo.com/remote.php/dav/files/voce/Fotos"},
              {"id": "usuario", "nome": "Usuário"}, {"id": "senha", "nome": "Senha de aplicativo", "segredo": True},
              {"id": "aparelho", "nome": "Nome do celular", "dica": "iPhone"}]
    MAX_PASTAS = 3000

    def _cabecalho(self):
        par = f"{self.dados.get('usuario') or ''}:{self.dados.get('senha') or ''}".encode()
        return {"Authorization": "Basic " + base64.b64encode(par).decode()}

    def listar(self):
        base = self._endereco()
        p = urllib.parse.urlsplit(base)
        origem, raiz = f"{p.scheme}://{p.netloc}", urllib.parse.unquote(p.path).rstrip("/") + "/"
        fila, vistas, saida = [raiz], {raiz}, []
        while fila and len(vistas) < self.MAX_PASTAS:
            atual = fila.pop()
            with self._pedir(origem + urllib.parse.quote(atual), "PROPFIND", cab={"Depth": "1"}) as r:
                texto = r.read(50 << 20)
            if b"<!DOCTYPE" in texto[:2000].upper() or b"<!ENTITY" in texto:
                raise Falhou("Nesse endereço não há um servidor WebDAV.")
            try:
                xml = ET.fromstring(texto)
            except ET.ParseError as e:
                raise Falhou("Nesse endereço não há um servidor WebDAV.") from e
            for x in xml.iter("{DAV:}response"):
                href = urllib.parse.unquote(urllib.parse.urlsplit(x.findtext("{DAV:}href") or "").path)
                if not href.startswith(raiz):
                    continue
                if x.find(".//{DAV:}collection") is not None:
                    href = href.rstrip("/") + "/"
                    if href not in vistas:
                        vistas.add(href)
                        fila.append(href)
                elif href.rpartition(".")[2].lower() in EXTENSOES:
                    try:
                        quando = parsedate_to_datetime(x.findtext(".//{DAV:}getlastmodified") or "").astimezone().strftime("%Y-%m-%dT%H:%M:%S")
                    except (ValueError, TypeError):
                        quando = None
                    saida.append(Item(origem + urllib.parse.quote(href), href[len(raiz):], int(x.findtext(".//{DAV:}getcontentlength") or 0),
                                      quando, self.dados.get("aparelho") or "Celular"))
        return saida

    def baixar(self, item, destino):
        self._baixar(item.chave, destino)


TIPOS: dict[str, type[Conector]] = {c.tipo: c for c in (MiniServidor, Pasta, WebDAV)}
