"""Junta as peças dentro do app: liga e desliga a entrada, guarda os conectores e recolhe o que chegou. Tudo começa desligado."""

from __future__ import annotations

import json
import logging
import os
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from galeria import celular
from galeria.recepcao import conectores
from galeria.recepcao.caixa import Caixa

log = logging.getLogger(__name__)

PORTA = 8770
INTERVALO = 60
PADRAO = {"ligada": False, "porta": PORTA, "alcance": "pc", "conectores": [], "proximo": 1}
# pc: só este computador (para um túnel, como o Cloudflare Tunnel ou o "tailscale serve", que entrega aqui dentro)
# rede: a rede de casa e redes privadas como o Tailscale
ALCANCES = {"pc": "127.0.0.1", "rede": "0.0.0.0"}


# ============================================================================ segredos (senhas dos servidores)

def proteger(texto: str) -> str:
    """No Windows, cifra com a sua conta (DPAPI): o arquivo copiado para outro PC não serve."""
    if sys.platform != "win32":
        return "t:" + texto
    return "w:" + _dpapi(texto.encode("utf-8"), True).hex()


def revelar(guardado: str) -> str:
    if guardado.startswith("w:"):
        return _dpapi(bytes.fromhex(guardado[2:]), False).decode("utf-8")
    return guardado[2:] if guardado.startswith("t:") else ""


def _dpapi(dados: bytes, cifrar: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(dados, len(dados))
    entra, sai = Blob(len(dados), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    f = ctypes.windll.crypt32.CryptProtectData if cifrar else ctypes.windll.crypt32.CryptUnprotectData
    if not f(ctypes.byref(entra), None, None, None, None, 1, ctypes.byref(sai)):
        raise OSError("O Windows não liberou a senha guardada. Digite-a de novo.")
    try:
        return ctypes.string_at(sai.p, sai.n)
    finally:
        ctypes.windll.kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        ctypes.windll.kernel32.LocalFree(ctypes.cast(sai.p, ctypes.c_void_p))


def enderecos() -> list[str]:
    """IPs deste PC na rede de casa e no Tailscale (100.x)."""
    from galeria.recepcao.entrada import rede_privada
    achados = set()
    try:
        achados.update(x[4][0] for x in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.168.0.1", 9))            # não manda nada: só descobre por qual placa sairia
            achados.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(x for x in achados if rede_privada(x) and not x.startswith(("127.", "169.254.")))


class _Copiador:
    """Faz um conector parecer um celular no cabo: a importação de sempre confere, separa por mês e evita repetidas."""

    def __init__(self, conector, itens: dict[str, conectores.Item]) -> None:
        self.conector, self.itens = conector, itens

    def copiar(self, aparelho, caminhos, pasta_temp, ao_copiar, parar) -> None:
        for n, c in enumerate(caminhos):
            if parar.is_set():
                raise celular.Cancelado()
            item = self.itens[c]
            alvo = Path(pasta_temp) / f"{n:06d}"
            alvo.mkdir(parents=True, exist_ok=True)
            from galeria.backup import limpar_nome
            destino = alvo / limpar_nome(item.nome.rpartition("/")[2])
            try:
                self.conector.baixar(item, destino)
                if item.tamanho and destino.stat().st_size != item.tamanho:
                    raise conectores.Falhou("veio pela metade")
                if item.sha256:
                    from galeria.varredura import calcular_hash
                    if calcular_hash(str(destino)) != item.sha256:
                        raise conectores.Falhou("chegou diferente do original")
            except (conectores.Falhou, OSError) as e:
                destino.unlink(missing_ok=True)
                ao_copiar(n, None, str(e))
                continue
            ao_copiar(n, str(destino), None)


class Recepcao:
    def __init__(self, raiz: Path, abrir_con, destino, conhecido, registrar) -> None:
        self.pasta = raiz / "recepcao"
        self.arquivo = self.pasta / "recepcao.json"
        self.abrir_con, self.destino, self.conhecido, self.registrar = abrir_con, destino, conhecido, registrar
        self.trava = threading.RLock()
        self.recolhendo = threading.Lock()
        self.parar = threading.Event()
        self.acordar = threading.Event()
        self._caixa: Caixa | None = None
        self.servidor = None
        self.erro = ""
        self.ultimas: dict[str, dict] = {}        # o que aconteceu em cada conector na última vez
        self.fio: threading.Thread | None = None

    # ------------------------------------------------------------------ configuração

    def ler(self) -> dict:
        try:
            return {**PADRAO, **json.loads(self.arquivo.read_text("utf-8"))}
        except (OSError, ValueError):
            return {**PADRAO, "conectores": []}

    def _gravar(self, c: dict) -> None:
        self.pasta.mkdir(parents=True, exist_ok=True)
        tmp = self.arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(c, ensure_ascii=False, indent=2), "utf-8")
        os.replace(tmp, self.arquivo)

    @property
    def caixa(self) -> Caixa:
        with self.trava:
            if self._caixa is None:
                self._caixa = Caixa(self.pasta / "caixa")
                self._caixa.limpar_velhos()
                self._caixa.ao_chegar = self.acordar.set
            return self._caixa

    def publico(self) -> dict:
        c = self.ler()
        existe = (self.pasta / "caixa" / "caixa.db").exists()
        return {"ligada": bool(c["ligada"]), "no_ar": self.servidor is not None, "porta": c["porta"], "alcance": c["alcance"], "erro": self.erro,
                "enderecos": enderecos(), "aparelhos": self.caixa.aparelhos() if existe else [], "caixa": self.caixa.resumo() if existe else None,
                "destino": self.destino(),
                "tipos": [{"tipo": t.tipo, "nome": t.nome, "explica": t.explica, "campos": t.campos} for t in conectores.TIPOS.values()],
                "conectores": [{"id": x["id"], "tipo": x["tipo"], "ligado": x["ligado"], "nome": conectores.TIPOS[x["tipo"]].nome,
                                "dados": {k: v for k, v in x["dados"].items() if k not in self._secretos(x["tipo"])},
                                "ultima": self.ultimas.get(str(x["id"]))} for x in c["conectores"] if x["tipo"] in conectores.TIPOS]}

    def mudar(self, ligada: bool | None, porta: int | None, alcance: str | None) -> None:
        with self.trava:
            c = self.ler()
            if porta is not None:
                if not 1024 <= porta <= 65535 or porta == 8765:
                    raise conectores.Falhou("Escolha uma porta de 1024 a 65535, diferente de 8765.")
                c["porta"] = porta
            if alcance is not None:
                if alcance not in ALCANCES:
                    raise conectores.Falhou("Alcance inválido.")
                c["alcance"] = alcance
            if ligada is not None:
                c["ligada"] = ligada
            self._gravar(c)
            self._desligar_entrada()
            if c["ligada"]:
                self._ligar_entrada(c)
        self.iniciar()

    @staticmethod
    def _secretos(tipo: str) -> set[str]:
        return {f["id"] for f in conectores.TIPOS[tipo].campos if f.get("segredo")}

    def _montar(self, x: dict):
        seg = self._secretos(x["tipo"])
        return conectores.TIPOS[x["tipo"]]({k: revelar(v) if k in seg and v else v for k, v in x["dados"].items()})

    def guardar_conector(self, tipo: str, dados: dict, ligado: bool, conector_id: int | None = None) -> int:
        if tipo not in conectores.TIPOS:
            raise conectores.Falhou("Tipo desconhecido.")
        seg = self._secretos(tipo)
        with self.trava:
            c = self.ler()
            velho = next((x for x in c["conectores"] if x["id"] == conector_id and x["tipo"] == tipo), None)
            limpos = {}
            for f in conectores.TIPOS[tipo].campos:
                v = str(dados.get(f["id"]) or "").strip()[:1000]
                if f["id"] in seg:                     # em branco = continua a senha que já estava
                    limpos[f["id"]] = proteger(v) if v else (velho or {"dados": {}})["dados"].get(f["id"], "")
                else:
                    limpos[f["id"]] = v
            novo = {"id": velho["id"] if velho else c["proximo"], "tipo": tipo, "dados": limpos, "ligado": ligado}
            if ligado:
                self._montar(novo).conferir()          # não liga o que não funciona
            if velho:
                c["conectores"][c["conectores"].index(velho)] = novo
            else:
                c["conectores"].append(novo)
                c["proximo"] += 1
            self._gravar(c)
        self.iniciar()
        self.acordar.set()
        return novo["id"]

    def testar(self, conector_id: int) -> str:
        x = next((x for x in self.ler()["conectores"] if x["id"] == conector_id), None)
        if x is None:
            raise conectores.Falhou("Este caminho não existe mais.")
        return self._montar(x).conferir()

    def remover_conector(self, conector_id: int) -> None:
        with self.trava:
            c = self.ler()
            c["conectores"] = [x for x in c["conectores"] if x["id"] != conector_id]
            self._gravar(c)

    # ------------------------------------------------------------------ entrada

    def _ligar_entrada(self, c: dict) -> None:
        import uvicorn

        from galeria.recepcao.entrada import criar_entrada
        self.erro = ""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind((ALCANCES[c["alcance"]], int(c["porta"])))
            s.listen(64)
        except OSError:
            s.close()
            self.erro = f"A porta {c['porta']} já está em uso por outro programa. Escolha outra."
            return
        srv = uvicorn.Server(uvicorn.Config(criar_entrada(self.caixa), log_config=None, log_level="warning", proxy_headers=False,
                                            server_header=False, lifespan="off", timeout_graceful_shutdown=3))
        srv.install_signal_handlers = lambda: None
        fio = threading.Thread(target=srv.run, kwargs={"sockets": [s]}, name="recepcao-entrada", daemon=True)
        fio.start()
        self.servidor = (srv, fio, s)
        log.info("Recepção ligada na porta %s (%s)", c["porta"], c["alcance"])

    def _desligar_entrada(self) -> None:
        if self.servidor is not None:
            srv, fio, s = self.servidor
            srv.should_exit = True
            fio.join(timeout=8)
            s.close()
            self.servidor = None

    # ------------------------------------------------------------------ recolher

    def iniciar(self) -> None:
        """Só existe trabalho de fundo se algo estiver ligado."""
        c = self.ler()
        with self.trava:
            if c["ligada"] and self.servidor is None and not self.erro:
                self._ligar_entrada(c)
            if (c["ligada"] or any(x["ligado"] for x in c["conectores"])) and (self.fio is None or not self.fio.is_alive()):
                self.fio = threading.Thread(target=self._laco, name="recepcao", daemon=True)
                self.fio.start()

    def _laco(self) -> None:
        while not self.parar.is_set():
            c = self.ler()
            if not c["ligada"] and not any(x["ligado"] for x in c["conectores"]):
                return
            self.recolher()
            self.acordar.wait(INTERVALO)
            self.acordar.clear()

    def recolher(self) -> dict:
        """Uma passada por todos os caminhos ligados. Um com problema não atrapalha os outros."""
        total = {"novos": 0, "ja_tinha": 0, "erros": 0}
        if not self.recolhendo.acquire(blocking=False):
            return total
        try:
            c = self.ler()
            lista = [("caixa", lambda: conectores.DaCaixa(self.caixa))] if (self.pasta / "caixa" / "caixa.db").exists() else []
            lista += [(str(x["id"]), lambda x=x: self._montar(x)) for x in c["conectores"] if x["ligado"] and x["tipo"] in conectores.TIPOS]
            for chave, montar in lista:
                try:
                    r = self._de(chave, montar())
                    for k in total:
                        total[k] += r[k]
                    if any(r.values()) or not self.ultimas.get(chave, {}).get("novos"):
                        self.ultimas[chave] = {**r, "quando": datetime.now().isoformat(timespec="seconds"), "erro": r.pop("motivo", "")}
                except Exception as e:  # noqa: BLE001
                    if not isinstance(e, (conectores.Falhou, OSError, celular.Cancelado)):
                        log.exception("Recepção: falha em %s", chave)
                    self.ultimas[chave] = {"novos": 0, "ja_tinha": 0, "erros": 1, "quando": datetime.now().isoformat(timespec="seconds"), "erro": str(e)}
        finally:
            self.recolhendo.release()
        return total

    def _de(self, chave: str, conector) -> dict:
        itens = conector.listar()
        r = {"novos": 0, "ja_tinha": 0, "erros": 0}
        if not itens:
            return r
        con = self.abrir_con()
        try:
            por_aparelho: dict[str, dict[str, conectores.Item]] = {}
            for i in itens:
                # Na caixa, cada envio tem número próprio; nos outros lugares, o caminho do arquivo é a identidade.
                c = f"{chave}/{i.chave}/{i.nome.rpartition('/')[2]}" if conector.tipo in ("caixa", "mini_servidor") else f"{chave}/{i.nome}"
                por_aparelho.setdefault(i.aparelho or "Celular", {})[c] = i
            for nome, mapa in por_aparelho.items():
                ap = {"nome": nome}
                feitos = {x[0] for x in con.execute("SELECT caminho FROM importados WHERE aparelho = ?", (nome,))}
                for c in [c for c in mapa if c in feitos and conector.tipo in ("caixa", "mini_servidor")]:
                    conector.confirmar(mapa[c])              # guardada antes, mas a confirmação não chegou
                lista = celular.novos(con, ap, [{"c": c, "t": i.tamanho, "m": i.quando} for c, i in mapa.items()])
                if not lista:
                    continue
                prog, destino = celular.Progresso(), self.destino()
                criados = celular.importar(con, _Copiador(conector, mapa), ap, lista, destino, prog, self.parar,
                                           lambda h: self.conhecido(con, h), pasta_temp=".appfotos-recebendo")
                self.registrar(criados, destino)
                prontos = {x[0] for x in con.execute("SELECT caminho FROM importados WHERE aparelho = ?", (nome,))}
                for a in lista:
                    if a["c"] in prontos:
                        conector.confirmar(mapa[a["c"]])
                r["novos"] += prog.novos
                r["ja_tinha"] += prog.ja_tinha
                r["erros"] += len(prog.erros)
                if prog.erros:
                    r["motivo"] = prog.erros[0]["erro"]
        finally:
            con.close()
        if r["novos"]:
            log.info("Recepção (%s): %s", chave, r)
        return r

    def encerrar(self) -> None:
        self.parar.set()
        self.acordar.set()
        with self.trava:
            self._desligar_entrada()
        if self.fio is not None:
            self.fio.join(timeout=8)
        if self._caixa is not None:
            self._caixa.fechar()
