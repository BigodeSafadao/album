"""A porta do celular. Serve igual dentro do app (ligada por você) ou num mini servidor à parte.

Regras de segurança, sempre valendo:
- todo pedido precisa da chave de um aparelho (só a página vazia abre sem ela);
- o celular só ENVIA: não existe endereço para ver, listar por conteúdo ou baixar fotos, nem do álbum, nem da caixa;
  só o papel "dono" (o app, buscando num mini servidor) recolhe;
- vindo da internet, só com HTTPS. Sem criptografia, só na rede de casa, no próprio PC ou numa rede privada (Tailscale);
- chave errada repetida: aquele endereço espera 10 minutos.
"""

from __future__ import annotations

import base64
import binascii
import ipaddress
import time
from email.utils import formatdate
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from xml.sax.saxutils import escape

import anyio
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from galeria.recepcao.caixa import Caixa, Recusado, limpar_caminho

PROTOCOLO = 1
PAGINA = Path(__file__).with_name("pagina.html")
MAX_ERROS, ESPERA_ERROS = 12, 600
REDE_PRIVADA = [ipaddress.ip_network(x) for x in
                ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10",
                 "::1/128", "fc00::/7", "fe80::/10")]


def rede_privada(ip: str | None) -> bool:
    try:
        x = ipaddress.ip_address((ip or "").split("%")[0])
    except ValueError:
        return ip == "testclient"
    x = getattr(x, "ipv4_mapped", None) or x
    return any(x in r for r in REDE_PRIVADA if r.version == x.version)


def criar_entrada(caixa: Caixa, nome: str = "Álbum") -> FastAPI:
    app = FastAPI(title="Recepção", docs_url=None, redoc_url=None, openapi_url=None)
    erros: dict[str, list[float]] = {}

    @app.exception_handler(Recusado)
    async def recusado(pedido: Request, e: Recusado):
        cab = {"WWW-Authenticate": 'Basic realm="Album", charset="UTF-8"'} if e.codigo == 401 else {}
        return JSONResponse({"erro": str(e)}, e.codigo, headers=cab)

    def veio_de(pedido: Request) -> tuple[str, bool]:
        """(quem está do outro lado, se o caminho é seguro). Atrás de um túnel, quem fala conosco é o túnel: ele diz quem é."""
        direto = pedido.client.host if pedido.client else ""
        privada = rede_privada(direto)
        repassado = pedido.headers.get("cf-connecting-ip") or (pedido.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if privada and (repassado or pedido.headers.get("x-forwarded-proto")):
            https = pedido.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"
            return repassado or direto, https or (bool(repassado) and rede_privada(repassado))
        return direto, privada or pedido.url.scheme == "https"

    async def quem(pedido: Request, papel: str = "celular") -> dict:
        ip, seguro = veio_de(pedido)
        if not seguro:
            raise Recusado(403, "Pela internet, só com HTTPS (use um túnel ou uma rede privada).")
        agora = time.time()
        falhas = [t for t in erros.get(ip, []) if agora - t < ESPERA_ERROS]
        if len(falhas) >= MAX_ERROS:
            raise Recusado(429, "Muitas chaves erradas. Espere 10 minutos.")
        cab, chave = pedido.headers.get("authorization", ""), None
        if cab.lower().startswith("bearer "):
            chave = cab[7:].strip()
        elif cab.lower().startswith("basic "):
            try:
                chave = base64.b64decode(cab[6:]).decode("utf-8", "replace").partition(":")[2]
            except (binascii.Error, ValueError):
                chave = None
        a = await anyio.to_thread.run_sync(caixa.entrar, chave)
        if a is None or a["papel"] != papel:
            if chave:
                if len(erros) > 5000:
                    erros.clear()
                erros[ip] = falhas + [agora]
            raise Recusado(401, "Chave inválida." if chave else "Falta a chave do aparelho.")
        erros.pop(ip, None)
        return a

    async def receber(pedido: Request, aparelho: dict, i: str, inicio: int) -> dict:
        p = await anyio.to_thread.run_sync(caixa.abrir_pedaco, aparelho["id"], i, inicio)
        fechado = False
        try:
            async for b in pedido.stream():
                if b:
                    await anyio.to_thread.run_sync(p.gravar, b)
            fechado = True
            return await anyio.to_thread.run_sync(p.fechar)
        finally:
            if not fechado:                     # a internet caiu: o que chegou fica, e continua dali
                p.f.close()
                caixa.escrevendo.discard(i)

    def tamanho_do(pedido: Request) -> int:
        try:
            return int(pedido.headers.get("content-length") or pedido.headers.get("x-expected-entity-length") or 0)
        except ValueError:
            return 0

    # ------------------------------------------------------------------ página para o navegador do celular

    @app.get("/")
    async def pagina():
        return HTMLResponse(PAGINA.read_text("utf-8").replace("{{nome}}", escape(nome)), headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:"})

    # ------------------------------------------------------------------ API (página, Atalho do iPhone, um app nosso no futuro)

    @app.get("/v1/ola")
    async def ola(pedido: Request):
        a = await quem(pedido)
        return {"protocolo": PROTOCOLO, "servidor": nome, "aparelho": a["nome"]}

    @app.post("/v1/conferir")
    async def conferir(pedido: Request):
        """[{nome, tamanho}] -> os índices que ainda faltam mandar."""
        a = await quem(pedido)
        lista = (await pedido.json()).get("arquivos") or []
        if not isinstance(lista, list) or len(lista) > 5000:
            raise Recusado(400, "No máximo 5.000 por vez.")
        try:
            faltam = [n for n, x in enumerate(lista) if not caixa.ja_tem(a["id"], str(x["nome"]), int(x["tamanho"]))]
        except (KeyError, TypeError, ValueError):
            raise Recusado(400, "Mande nome e tamanho de cada arquivo.") from None
        return {"faltam": faltam}

    @app.post("/v1/envios")
    async def abrir_envio(pedido: Request):
        """Arquivo grande em pedaços: abre aqui, manda com PUT, e se a internet cair continua de `recebido`."""
        a = await quem(pedido)
        d = await pedido.json()
        try:
            nome_, tamanho = str(d["nome"]), int(d["tamanho"])
        except (KeyError, TypeError, ValueError):
            raise Recusado(400, "Mande nome e tamanho.") from None
        if caixa.ja_tem(a["id"], nome_, tamanho):
            return {"id": None, "recebido": tamanho, "pronto": True, "ja_tinha": True}
        return {**await anyio.to_thread.run_sync(caixa.comecar, a["id"], nome_, tamanho, d.get("sha256"), d.get("quando")), "pronto": False}

    @app.put("/v1/envios/{i}")
    async def mandar_pedaco(pedido: Request, i: str, inicio: int = 0):
        return await receber(pedido, await quem(pedido), i, inicio)

    @app.post("/v1/foto")
    async def foto_inteira(pedido: Request, nome: str | None = None):
        """Um arquivo de uma vez, no corpo do pedido. É o que o Atalho do iPhone sabe fazer."""
        a = await quem(pedido)
        nome_ = unquote(nome or pedido.headers.get("x-nome") or "")
        if "." not in nome_:
            tipo = (pedido.headers.get("content-type") or "").split(";")[0].strip().lower()
            ext = {"image/jpeg": "jpg", "image/png": "png", "image/heic": "heic", "image/heif": "heic", "video/quicktime": "mov",
                   "video/mp4": "mp4", "image/webp": "webp", "image/gif": "gif"}.get(tipo)
            if not ext:
                raise Recusado(400, "Mande o nome do arquivo com a extensão (cabeçalho X-Nome).")
            nome_ = f"{nome_ or 'foto ' + time.strftime('%Y-%m-%d %H%M%S')}.{ext}"
        tamanho = tamanho_do(pedido)
        if not tamanho:
            raise Recusado(411, "Faltou o tamanho do arquivo.")
        if caixa.ja_tem(a["id"], nome_, tamanho):
            return {"pronto": True, "ja_tinha": True}
        e = await anyio.to_thread.run_sync(caixa.comecar, a["id"], nome_, tamanho, None, None)
        if e["recebido"]:                        # este jeito não continua do meio: começa de novo
            await anyio.to_thread.run_sync(caixa.descartar, e["id"])
            e = await anyio.to_thread.run_sync(caixa.comecar, a["id"], nome_, tamanho, None, None)
        return await receber(pedido, a, e["id"], 0)

    # ------------------------------------------------------------------ recolher (só o dono: o app buscando no mini servidor)

    @app.get("/v1/caixa")
    async def ver_caixa(pedido: Request):
        await quem(pedido, "dono")
        return {"protocolo": PROTOCOLO, **caixa.resumo(), "arquivos": caixa.prontos()}

    @app.get("/v1/caixa/{i}")
    async def pegar(pedido: Request, i: str):
        await quem(pedido, "dono")
        arq = caixa.arquivo(i)
        if arq is None:
            raise Recusado(404, "Não está na caixa.")
        return FileResponse(arq, media_type="application/octet-stream")

    @app.post("/v1/caixa/{i}/entregue")
    async def marcar_entregue(pedido: Request, i: str):
        await quem(pedido, "dono")
        await anyio.to_thread.run_sync(caixa.entregue, i)
        return {"ok": True}

    # ------------------------------------------------------------------ WebDAV (PhotoSync, FolderSync, rclone...)

    def item_xml(href: str, pasta: bool, tamanho: int = 0, quando: float = 0) -> str:
        tipo = "<D:resourcetype><D:collection/></D:resourcetype>" if pasta else \
            f"<D:resourcetype/><D:getcontentlength>{tamanho}</D:getcontentlength><D:getcontenttype>application/octet-stream</D:getcontenttype>"
        return (f"<D:response><D:href>{escape(quote(href))}</D:href><D:propstat><D:prop>{tipo}"
                f"<D:displayname>{escape(href.rstrip('/').rpartition('/')[2])}</D:displayname>"
                f"<D:getlastmodified>{formatdate(quando or time.time(), usegmt=True)}</D:getlastmodified>"
                "</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>")

    pastas: dict[int, set[str]] = {}            # pastas que o app do celular criou (só de faz de conta)

    @app.api_route("/dav", methods=["OPTIONS", "PROPFIND"])
    @app.api_route("/dav/{caminho:path}", methods=["OPTIONS", "PROPFIND", "PROPPATCH", "MKCOL", "PUT", "GET", "HEAD", "MOVE", "DELETE", "LOCK", "UNLOCK"])
    async def dav(pedido: Request, caminho: str = ""):
        metodo = pedido.method
        if metodo == "OPTIONS":
            return Response(status_code=200, headers={"DAV": "1", "MS-Author-Via": "DAV", "Allow": "OPTIONS, PROPFIND, MKCOL, PUT, HEAD, MOVE"})
        a = await quem(pedido)
        meu, suas = limpar_caminho(caminho), pastas.setdefault(a["id"], set())
        linhas = caixa._q("SELECT caminho, tamanho, criado FROM arquivos WHERE aparelho_id = ? AND estado IN ('pronto', 'entregue')", (a["id"],)) \
            if metodo in ("PROPFIND", "HEAD", "MKCOL") else []
        dirs = {""} | suas | {"/".join(x["caminho"].split("/")[:n]) for x in linhas for n in range(1, x["caminho"].count("/") + 1)}
        arq = next((x for x in linhas if x["caminho"] == meu), None)
        if metodo == "PROPFIND":
            if arq:
                itens = [item_xml("/dav/" + meu, False, arq["tamanho"], arq["criado"])]
            elif meu in dirs:
                itens = [item_xml("/dav/" + (meu + "/" if meu else ""), True)]
                if pedido.headers.get("depth", "1") != "0":
                    pre = meu + "/" if meu else ""
                    itens += [item_xml(f"/dav/{d}/", True) for d in sorted(dirs) if d.startswith(pre) and d != meu and d and "/" not in d[len(pre):]]
                    itens += [item_xml("/dav/" + x["caminho"], False, x["tamanho"], x["criado"]) for x in linhas
                              if x["caminho"].startswith(pre) and "/" not in x["caminho"][len(pre):]]
            else:
                raise Recusado(404, "Não existe.")
            return Response('<?xml version="1.0" encoding="utf-8"?><D:multistatus xmlns:D="DAV:">' + "".join(itens) + "</D:multistatus>", 207,
                            media_type="application/xml; charset=utf-8")
        if metodo == "MKCOL":
            if meu in dirs:
                return Response(status_code=405)
            if len(suas) < 2000:
                suas.add(meu)
            return Response(status_code=201)
        if metodo == "HEAD":
            return Response(status_code=200, headers={"X-Tamanho": str(arq["tamanho"])}) if arq else Response(status_code=200 if meu in dirs else 404)
        if metodo == "PUT":
            tamanho = tamanho_do(pedido)
            if meu.rpartition(".")[2].lower() in ("aae", "xmp", "json", "txt") or not tamanho:
                async for _ in pedido.stream():          # arquivos de apoio do app do celular: aceita e não guarda
                    pass
                return Response(status_code=201)
            if caixa.ja_tem(a["id"], meu, tamanho):
                async for _ in pedido.stream():
                    pass
                return Response(status_code=204)
            e = await anyio.to_thread.run_sync(caixa.comecar, a["id"], meu, tamanho, None, None)
            if e["recebido"]:
                await anyio.to_thread.run_sync(caixa.descartar, e["id"])
                e = await anyio.to_thread.run_sync(caixa.comecar, a["id"], meu, tamanho, None, None)
            r = await receber(pedido, a, e["id"], 0)
            return Response(status_code=201 if r["pronto"] else 400)
        if metodo == "MOVE":
            para = unquote(urlsplit(pedido.headers.get("destination", "")).path)
            para = para.split("/dav/", 1)[1] if "/dav/" in para else ""
            return Response(status_code=201 if para and caixa.renomear(a["id"], meu, para) else 404)
        # GET, DELETE, LOCK...: o celular não vê nem apaga o que já mandou.
        return Response(status_code=403)

    return app
