"""v0.14.0 — Endereços da tela para: mapa e lugares, vídeos que carregam inteiros, edição e colagem."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.responses import FileResponse, Response
from PIL import Image, ImageOps
from pydantic import BaseModel

from galeria import carregar, edicao, lugares, organizacao
from galeria.config import carregar_config, salvar_config
from galeria.filme import nome_livre
from galeria.miniaturas import FORMATOS_RAW, _para_srgb, abrir_imagem, caminho_miniatura
from galeria.videos import pode_copiar

log = logging.getLogger(__name__)
VISIVEL = f"{organizacao.BASE} AND {organizacao.SEM_LIXEIRA}"


class PedidoLugar(BaseModel):
    ids: list[int]
    lat: float | None = None
    lon: float | None = None
    modo: str = "definir"              # definir | sem (não tem lugar) | automatico (volta ao que o arquivo diz)


class PedidoMapaOnline(BaseModel):
    ligado: bool


class PedidoCarregar(BaseModel):
    modo: str = "direto"               # direto | copiar | converter
    audio: int | None = None
    t: float = 0


class PedidoEdicao(BaseModel):
    ajustes: dict = {}
    previa: bool = True
    cortar: bool = True


class PedidoColagem(BaseModel):
    ids: list[int]
    modelo: str = "mosaico"
    formato: str = "quadrado"
    borda: float = 1.2
    cantos: float = 0
    fundo: str = "#ffffff"
    previa: bool = True


def registrar(app, s: SimpleNamespace) -> None:
    """`s`: as funções do servidor que estas rotas usam (estado, consultar, buscar_midia...)."""
    estado, consultar = s.estado, s.consultar

    # ======================================================================== lugares

    def mapa_online() -> bool:
        return carregar_config(estado().pastas).get("mapa_online", True) is not False

    def _lugar(l: dict) -> dict:
        return {"nome": lugares.nome_curto(l), "cidade": l["cidade"], "estado": l["estado"], "pais": l["pais"],
                "detalhe": l["detalhe"], "online": bool(l["online"])}

    def lugar_da_midia(midia_id: int) -> dict | None:
        r = consultar("""SELECT l.lat, l.lon, l.origem, l.celula, g.cidade, g.estado, g.pais, g.detalhe, g.online, g.km
                         FROM midia_lugar l LEFT JOIN lugares g ON g.celula = l.celula WHERE l.midia_id = ?""", (midia_id,))
        if not r:
            return None
        r = r[0]
        if r["lat"] is None:
            return {"origem": "voce", "sem": True}
        return {"lat": r["lat"], "lon": r["lon"], "origem": r["origem"], "sem": False, **_lugar(r)}
    s.lugar_da_midia = lugar_da_midia

    def cidades(texto: str | None = None, n: int = 500) -> list[dict]:
        linhas = consultar(f"""SELECT g.cidade, g.estado, g.pais, COUNT(*) AS fotos, AVG(l.lat) AS lat, AVG(l.lon) AS lon,
                                      SUM(l.origem = 'perto') AS deduzidas, MAX(m.data_local) AS ultima, m.id AS capa
                               FROM midia_lugar l JOIN midias m ON m.id = l.midia_id JOIN lugares g ON g.celula = l.celula
                               WHERE {VISIVEL} GROUP BY g.cidade, g.estado, g.pais ORDER BY fotos DESC, ultima DESC""")
        for r in linhas:
            r["fonte"] = "lugar:" + "|".join((r[k] or "") for k in ("cidade", "estado", "pais"))
            r["nome"] = r["cidade"] or r["pais"] or "Lugar sem nome"
        if texto is not None:
            alvo = lugares.sem_acento(texto)
            linhas = [r for r in linhas if len(alvo) >= 3 and (alvo in lugares.sem_acento(r["cidade"]) or alvo in
                      (lugares.sem_acento(r["estado"]), lugares.sem_acento(r["pais"])))]
        return linhas[:n]
    s.cidades = cidades

    @app.get("/api/lugares")
    def listar_lugares():
        """As cidades das fotos, os pontos do mapa e quantas ainda não têm lugar."""
        pontos = consultar(f"""SELECT m.id, l.lat, l.lon, l.origem FROM midia_lugar l JOIN midias m ON m.id = l.midia_id
                               WHERE {VISIVEL} AND l.lat IS NOT NULL ORDER BY m.data_local DESC""")
        total = consultar(f"SELECT COUNT(*) AS n FROM midias m WHERE {VISIVEL}")[0]["n"]
        falta = consultar("SELECT COUNT(*) AS n FROM lugares WHERE online = 0")[0]["n"]
        origens = {k: sum(p["origem"] == k for p in pontos) for k in ("foto", "voce", "perto")}
        return {"cidades": cidades(), "pontos": [[p["id"], round(p["lat"], 5), round(p["lon"], 5)] for p in pontos],
                "total": total, "origens": origens, "sem_detalhe": falta, "online": mapa_online(),
                "internet": estado().motor.lugares_internet}

    @app.get("/api/lugares/procurar")
    def procurar_lugar(q: str, internet: bool = False):
        """Cidade pelo nome (sem internet) ou qualquer endereço (com internet)."""
        q = q.strip()[:150]
        if len(q) < 2:
            return {"lugares": []}
        if not internet:
            return {"lugares": lugares.procurar_cidade(q)}
        if not mapa_online():
            raise HTTPException(409, "O mapa pela internet está desligado.")
        try:
            return {"lugares": lugares.procurar_na_internet(q)}
        except Exception:  # noqa: BLE001
            raise HTTPException(409, "Sem internet agora: escolha a cidade na lista ou clique no mapa.")

    @app.post("/api/midias/lugar")
    def mudar_lugar(pedido: PedidoLugar):
        """Você diz onde foi (só no app: o arquivo no HD não muda)."""
        ids = s.visiveis(pedido.ids)
        if not ids:
            raise HTTPException(400, "Nenhuma foto escolhida.")
        if pedido.modo == "automatico":
            s.escrever(lugares.desfazer_marca, ids)
        elif pedido.modo == "sem":
            s.escrever(lugares.marcar, ids, None, None)
        elif pedido.modo == "definir":
            if not lugares.valida(pedido.lat, pedido.lon):
                raise HTTPException(400, "Escolha o lugar no mapa ou na lista.")
            s.escrever(lugares.marcar, ids, pedido.lat, pedido.lon)
            estado().motor.acordar_lugares.set()
        else:
            raise HTTPException(400, "modo inválido")
        return {"alteradas": len(ids), "lugar": lugar_da_midia(ids[0])}

    @app.post("/api/lugares/online")
    def ligar_mapa(pedido: PedidoMapaOnline):
        config = carregar_config(estado().pastas)
        config["mapa_online"] = pedido.ligado
        salvar_config(estado().pastas, config)
        if pedido.ligado:
            estado().motor.acordar_lugares.set()
        return {"online": pedido.ligado}

    @app.get("/api/mapa/{z}/{x}/{y}.png")
    def quadro_do_mapa(z: int, x: int, y: int):
        if not (0 <= z <= 19 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
            raise HTTPException(404, "Fora do mapa.")
        dados, _ = lugares.quadro(estado().pastas.raiz / "mapa", z, x, y, mapa_online())
        if dados is None:
            raise HTTPException(404, "Sem internet, e este pedaço do mapa ainda não foi visto.")
        return Response(dados, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})

    # ======================================================================== vídeos que carregam inteiros

    video = {"carregador": None}
    trava_video = threading.Lock()

    def carregador() -> carregar.Carregador:
        with trava_video:
            if video["carregador"] is None:
                video["carregador"] = carregar.Carregador(estado().pastas.raiz / "video-temporario")
            return video["carregador"]

    def fechar() -> None:
        if video["carregador"] is not None:
            video["carregador"].encerrar()
            video["carregador"] = None
    s.fechar_videos = fechar

    def direto(m: dict, conteiner: str, dados: dict) -> str | None:
        """Endereço que o navegador toca sem preparo nenhum (ou None). O HEVC depende do PC: a tela confere."""
        if m["video_status"] in ("compativel", "ok"):
            return f"/api/midias/{m['id']}/video"
        audios = {a["codec"] for a in dados["audios"][:1]}
        if set(conteiner.split(",")) & {"mov", "mp4"} and pode_copiar(dados["video"]) and audios <= {"aac", "mp3"}:
            return f"/api/midias/{m['id']}/original"
        return None
    s.direto = direto

    @app.post("/api/midias/{midia_id}/carregar")
    def carregar_video(midia_id: int, pedido: PedidoCarregar):
        """Começa a carregar o vídeo inteiro (ou devolve o que já está carregado no ponto pedido)."""
        estado().motor.assistindo()
        if pedido.modo == "direto":
            m = s.buscar_midia(midia_id)
            arquivo = s.arquivo_do_video(m)
            try:
                return carregador().ler(midia_id, arquivo)
            except OSError as erro:
                raise HTTPException(409, f"Não consegui ler o vídeo: {erro}")
        if pedido.modo not in ("copiar", "converter"):
            raise HTTPException(400, "modo inválido")
        m, caminho, dados = s.faixas_de(midia_id)
        audio = pedido.audio if pedido.audio is not None else dados["audio_padrao"]
        if audio is not None and not 0 <= audio < len(dados["audios"]):
            raise HTTPException(400, "Faixa de áudio inexistente.")
        motor = estado().motor
        duracao = dados["duracao"] or (m["duracao_ms"] or 0) / 1000
        try:
            return carregador().preparar(midia_id, caminho, pedido.modo, audio, dados["video"], duracao, pedido.t,
                                         motor.ffmpeg, motor.codificadores)
        except carregar.SemEspaco as erro:
            raise HTTPException(507, str(erro))
        except (RuntimeError, OSError, subprocess.SubprocessError) as erro:
            raise HTTPException(500, f"Não consegui preparar este vídeo ({erro}).")

    def dono(chave: str):
        c = carregador().achar(chave)
        if c is None:
            raise HTTPException(404, "Este vídeo já foi fechado.")
        s.buscar_midia(c.midia_id)             # da pasta trancada: só com a senha
        return c

    @app.get("/api/assistir/{chave}/estado")
    def estado_do_video(chave: str, tocando: bool = True):
        if tocando:
            estado().motor.assistindo()
        return dono(chave).estado()

    @app.get("/api/assistir/{chave}/{trecho}/{nome}")
    def pedaco_do_video(chave: str, trecho: int, nome: str):
        dono(chave)
        arq = carregador().arquivo(chave, trecho, nome)
        if arq is None:
            raise HTTPException(404, "Pedaço ainda não preparado.")
        if nome.endswith("m3u8"):
            # Enquanto carrega, a tela pergunta de segundo em segundo se a lista cresceu (e não a cada 5 s).
            lista = arq.read_bytes()
            if b"#EXT-X-ENDLIST" not in lista:
                lista = re.sub(rb"(#EXT-X-TARGETDURATION:)\d+", rb"\g<1>1", lista)
            return Response(lista, media_type="application/vnd.apple.mpegurl", headers={"Cache-Control": "no-store"})
        return FileResponse(arq, media_type="video/mp4", headers={"Cache-Control": "no-store"})

    def parar_video() -> None:
        estado().motor.assistindo(False)
        c = video["carregador"]
        if c is None:
            return
        ids = {p.midia_id for p in c.preparos}
        presas = [r["id"] for r in consultar("SELECT id FROM midias WHERE trancada = 1 AND id IN (SELECT value FROM json_each(?))",
                                             (json.dumps(list(ids)),))] if ids else []
        for i in presas or [None]:
            c.parar(esquecer=i)
    s.parar_video = parar_video

    # ======================================================================== edição

    abertas: OrderedDict[tuple, tuple[Image.Image, dict]] = OrderedDict()
    trava_edicao = threading.Lock()

    def foto_editavel(midia_id: int) -> dict:
        m = s.buscar_midia(midia_id)
        if m["tipo"] != "foto":
            raise HTTPException(400, "Só dá para editar fotos.")
        if m["trancada"]:
            raise HTTPException(409, "Foto da pasta trancada: a cópia editada ficaria fora dela. Tire da pasta trancada antes.")
        return m

    def previa_de(m: dict) -> tuple[Image.Image, dict]:
        chave = (m["id"], m["hash"])
        with trava_edicao:
            if chave in abertas:
                abertas.move_to_end(chave)
                return abertas[chave]
        arq = caminho_miniatura(estado().pastas.miniaturas, m["hash"], "p")
        if arq.exists():
            img = Image.open(arq)
            img.load()
        else:
            img = inteira(m)[0]
        img = img.convert("RGB")
        img.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
        with trava_edicao:
            abertas[chave] = (img, edicao.medir(img))
            while len(abertas) > 24:
                abertas.popitem(last=False)
            return abertas[chave]

    def inteira(m: dict) -> tuple[Image.Image, Image.Exif | None]:
        """A foto original, no tamanho todo (só leitura)."""
        caminho = s.original_ou_erro(m["id"])
        try:
            if (m["formato"] or "").upper() in FORMATOS_RAW:
                return _para_srgb(abrir_imagem(caminho, m["formato"], m["orientacao"], estado().motor.exiftool_caminho)), None
            with Image.open(caminho) as img:
                exif = img.getexif()
                img.load()
                return _para_srgb(ImageOps.exif_transpose(img)), exif
        except HTTPException:
            raise
        except Exception as erro:  # noqa: BLE001
            raise HTTPException(409, f"Não consegui abrir a foto: {erro}")

    def guardar(img: Image.Image, pasta: str, nome: str, exif, data_local: str | None) -> dict:
        config = carregar_config(estado().pastas)
        raiz = Path(config.get("pasta_criacoes") or edicao.pasta_padrao())
        destino_pasta = raiz / pasta
        try:
            destino_pasta.mkdir(parents=True, exist_ok=True)
            destino = nome_livre(destino_pasta, nome)
            edicao.salvar(img, destino, exif, data_local)
        except OSError as erro:
            raise HTTPException(409, f"Não consegui salvar em {destino_pasta}: {erro}")
        no_app = s.garantir_biblioteca(str(raiz), "Criações do Álbum")
        return {"arquivo": str(destino), "nome": destino.name, "pasta": str(destino_pasta), "no_app": no_app}

    s.guardar = guardar

    @app.post("/api/midias/{midia_id}/editar")
    def editar(midia_id: int, pedido: PedidoEdicao):
        """Prévia (JPEG) ou a cópia editada, no tamanho original. A foto original não é tocada."""
        m = foto_editavel(midia_id)
        pequena, medida = previa_de(m)
        if pedido.previa:
            return Response(edicao.em_jpeg(edicao.aplicar(pequena, pedido.ajustes, pedido.cortar, medida)), media_type="image/jpeg",
                            headers={"Cache-Control": "no-store"})
        img, exif = inteira(m)
        pronta = edicao.aplicar(img, pedido.ajustes, True, medida)
        base = os.path.splitext(m["nome_original"] or f"foto {midia_id}")[0]
        r = guardar(pronta, "Edições", f"{base} (editada).jpg", exif, m["data_local"])
        lugar = lugar_da_midia(midia_id)
        return {**r, "largura": pronta.width, "altura": pronta.height, "lugar": bool(lugar and not lugar["sem"])}

    @app.post("/api/colagem")
    def fazer_colagem(pedido: PedidoColagem):
        ids = s.visiveis(pedido.ids)[:edicao.MAX_COLAGEM]
        linhas = {r["id"]: r for r in consultar(
            "SELECT * FROM midias WHERE tipo = 'foto' AND trancada = 0 AND id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))}
        fotos_ = [linhas[i] for i in ids if i in linhas]
        if len(fotos_) < 2:
            raise HTTPException(400, "Escolha pelo menos 2 fotos (vídeos não entram na colagem).")
        rostos: dict[int, list] = {}
        for r in consultar("SELECT midia_id, x, y, w, h FROM rostos WHERE midia_id IN (SELECT value FROM json_each(?))",
                           (json.dumps([m["id"] for m in fotos_]),)):
            rostos.setdefault(r["midia_id"], []).append((r["x"], r["y"], r["w"], r["h"]))
        pecas = []
        for m in fotos_:
            if pedido.previa or len(fotos_) > 6:             # com muitas, cada uma sai pequena: a prévia de 1920 px basta
                arq = caminho_miniatura(estado().pastas.miniaturas, m["hash"], "p")
                img = Image.open(arq).convert("RGB") if arq.exists() and not pedido.previa else previa_de(m)[0]
            else:
                try:
                    img = inteira(m)[0]
                except HTTPException:                        # HD desconectado
                    img = previa_de(m)[0]
            pecas.append((img, edicao.foco_dos_rostos(rostos.get(m["id"], []), img.width, img.height, 0, 0)))
        pronta = edicao.colagem(pecas, pedido.modelo, pedido.formato, pedido.borda, pedido.cantos, pedido.fundo, 1000 if pedido.previa else 3600)
        if pedido.previa:
            return Response(edicao.em_jpeg(pronta), media_type="image/jpeg",
                            headers={"Cache-Control": "no-store", "X-Fotos": ",".join(str(m["id"]) for m in fotos_)})
        quando = time.strftime("%Y-%m-%dT%H:%M:%S")
        return guardar(pronta, "Colagens", f"Colagem {time.strftime('%Y-%m-%d %H%M%S')}.jpg", None, quando)

    @app.post("/api/criacoes/mostrar")
    def abrir_criacoes():
        raiz = Path(carregar_config(estado().pastas).get("pasta_criacoes") or edicao.pasta_padrao())
        raiz.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", os.path.normpath(str(raiz))])
        return {"pasta": str(raiz)}
