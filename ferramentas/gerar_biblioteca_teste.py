"""Gera a biblioteca de teste (Regra 12): arquivos "difíceis" + gabarito.

Cada arquivo tem no gabarito (esperado.json) o que o app DEVE descobrir sobre
ele. A partir da Etapa 1, um teste automático compara o resultado do app com
esse gabarito. Uma etapa só é aprovada se passar.

Uso:  python ferramentas/gerar_biblioteca_teste.py [pasta_destino]
Precisa de: Pillow, piexif, pillow-heif e ffmpeg (para os vídeos).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import piexif
from PIL import Image, ImageDraw

RAIZ = Path(__file__).resolve().parent.parent
DESTINO_PADRAO = RAIZ / "biblioteca-teste" / "arquivos"
GABARITO = RAIZ / "biblioteca-teste" / "esperado.json"

CORES = [(66, 133, 244), (219, 68, 55), (244, 180, 0), (15, 157, 88), (171, 71, 188), (0, 172, 193)]


def imagem(texto: str, tamanho=(1200, 900), cor_idx=0) -> Image.Image:
    img = Image.new("RGB", tamanho, CORES[cor_idx % len(CORES)])
    d = ImageDraw.Draw(img)
    for i in range(0, tamanho[0], 80):
        d.line([(i, 0), (i, tamanho[1])], fill=(255, 255, 255), width=1)
    d.rectangle([40, 40, tamanho[0] - 40, 160], fill=(0, 0, 0))
    d.text((60, 80), texto, fill=(255, 255, 255))
    return img


def _graus(valor: float):
    valor = abs(valor)
    g = int(valor)
    m = int((valor - g) * 60)
    s = round(((valor - g) * 60 - m) * 60 * 100)
    return ((g, 1), (m, 1), (s, 100))


def exif(data: str | None = None, marca=None, modelo=None, gps=None) -> bytes:
    zeroth, exif_ifd, gps_ifd = {}, {}, {}
    if marca:
        zeroth[piexif.ImageIFD.Make] = marca.encode()
    if modelo:
        zeroth[piexif.ImageIFD.Model] = modelo.encode()
    if data:
        exif_ifd[piexif.ExifIFD.DateTimeOriginal] = data.encode()
        exif_ifd[piexif.ExifIFD.DateTimeDigitized] = data.encode()
        exif_ifd[piexif.ExifIFD.OffsetTimeOriginal] = b"-03:00"
    if gps:
        lat, lon = gps
        gps_ifd = {
            piexif.GPSIFD.GPSLatitudeRef: b"S" if lat < 0 else b"N",
            piexif.GPSIFD.GPSLatitude: _graus(lat),
            piexif.GPSIFD.GPSLongitudeRef: b"W" if lon < 0 else b"E",
            piexif.GPSIFD.GPSLongitude: _graus(lon),
        }
    return piexif.dump({"0th": zeroth, "Exif": exif_ifd, "GPS": gps_ifd})


def video(destino: Path, segundos: int, codec: list[str], metadados: dict | None = None) -> None:
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc=size=640x360:rate=24:duration={segundos}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={segundos}",
        *codec,
    ]
    for chave, valor in (metadados or {}).items():
        cmd += ["-metadata", f"{chave}={valor}"]
    cmd.append(str(destino))
    subprocess.run(cmd, check=True)


def gerar(destino: Path) -> list[dict]:
    if destino.exists():
        shutil.rmtree(destino)
    destino.mkdir(parents=True)
    itens: list[dict] = []

    def registrar(rel: str, **esperado):
        itens.append({"arquivo": rel, **esperado})

    def caminho(rel: str) -> Path:
        p = destino / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    # ---- Câmera, com data e GPS dentro da foto
    rel = "camera/IMG_20230514_153012.jpg"
    imagem("Camera - 14/05/2023 15:30 - com GPS", cor_idx=0).save(
        caminho(rel), quality=88,
        exif=exif("2023:05:14 15:30:12", "samsung", "Galaxy S21", gps=(-22.4846, -47.1528)),
    )
    registrar(rel, tipo="foto", data="2023-05-14T15:30:12", origem_data="exif", confianca_min=90,
              origem="camera", gps=True, camera="samsung Galaxy S21")

    rel = "camera/natal na casa da vó.jpg"
    imagem("Natal 25/12/2019 20:00 - nome livre, data so no EXIF", cor_idx=1).save(
        caminho(rel), quality=88, exif=exif("2019:12:25 20:00:00", "Apple", "iPhone 8"),
    )
    registrar(rel, tipo="foto", data="2019-12-25T20:00:00", origem_data="exif", confianca_min=90,
              origem="camera", gps=False)

    # ---- Câmera com data no EXIF DIFERENTE da data do nome: EXIF vence
    rel = "camera/IMG_20200101_000000.jpg"
    imagem("Nome diz 01/01/2020 mas EXIF diz 31/12/2019 23:59", cor_idx=2).save(
        caminho(rel), quality=88, exif=exif("2019:12:31 23:59:00", "motorola", "moto g"),
    )
    registrar(rel, tipo="foto", data="2019-12-31T23:59:00", origem_data="exif", confianca_min=90,
              origem="camera", observacao="EXIF tem prioridade sobre o nome")

    # ---- WhatsApp: sem EXIF, data só no nome
    rel = "whatsapp/IMG-20240102-WA0003.jpg"
    imagem("WhatsApp - sem EXIF - data so no nome 02/01/2024", (1080, 1350), 3).save(caminho(rel), quality=80)
    registrar(rel, tipo="foto", data="2024-01-02", origem_data="nome_arquivo", confianca_min=50,
              origem="whatsapp", observacao="Só o dia é conhecido, não a hora")

    rel = "whatsapp/WhatsApp Image 2022-08-15 at 19.42.10.jpeg"
    imagem("WhatsApp Web/Desktop - 15/08/2022 19:42", (1080, 1080), 4).save(caminho(rel), quality=80)
    registrar(rel, tipo="foto", data="2022-08-15T19:42:10", origem_data="nome_arquivo", confianca_min=60,
              origem="whatsapp")

    rel = "whatsapp/VID-20220815-WA0001.mp4"
    video(caminho(rel), 3, ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"])
    registrar(rel, tipo="video", data="2022-08-15", origem_data="nome_arquivo", confianca_min=50,
              origem="whatsapp", duracao_s=3, video="compativel")

    # ---- Prints
    rel = "prints/Screenshot_20231105-142233_WhatsApp.png"
    imagem("Print Android 05/11/2023 14:22:33", (1080, 2400), 5).save(caminho(rel))
    registrar(rel, tipo="foto", data="2023-11-05T14:22:33", origem_data="nome_arquivo", confianca_min=60,
              origem="print")

    rel = "prints/Captura de tela 2024-03-01 101500.png"
    imagem("Print Windows (Ferramenta de Captura) 01/03/2024 10:15", (1920, 1080), 0).save(caminho(rel))
    registrar(rel, tipo="foto", data="2024-03-01T10:15:00", origem_data="nome_arquivo", confianca_min=60,
              origem="print")

    rel = "prints/Captura de Tela 2025-02-10 às 08.05.33.png"
    imagem("Print Mac 10/02/2025 08:05:33", (1440, 900), 1).save(caminho(rel))
    registrar(rel, tipo="foto", data="2025-02-10T08:05:33", origem_data="nome_arquivo", confianca_min=60,
              origem="print")

    # ---- Android Pixel e iPhone
    rel = "celular/PXL_20250101_000512345.jpg"
    imagem("Pixel - 01/01/2025 00:05:12 - sem EXIF", cor_idx=2).save(caminho(rel), quality=85)
    registrar(rel, tipo="foto", data="2025-01-01T00:05:12", origem_data="nome_arquivo", confianca_min=60,
              origem="camera")

    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
        rel = "celular/IMG_0042.HEIC"
        imagem("iPhone HEIC - 20/07/2025 17:45", (1512, 2016), 3).save(
            caminho(rel), format="HEIF", quality=80, exif=exif("2025:07:20 17:45:00", "Apple", "iPhone 13"),
        )
        registrar(rel, tipo="foto", data="2025-07-20T17:45:00", origem_data="exif", confianca_min=90,
                  origem="camera", camera="Apple iPhone 13")
    except Exception as erro:  # pragma: no cover
        print("Aviso: HEIC não gerado:", erro)

    # ---- Internet: nada de data, só a do arquivo
    rel = "internet/download (1).jpg"
    imagem("Baixada da internet - sem EXIF, nome sem data", (800, 600), 4).save(caminho(rel), quality=75)
    registrar(rel, tipo="foto", data=None, origem_data="arquivo", confianca_max=30, origem="internet",
              observacao="Data vem do arquivo: confiança baixa, deve ficar marcada para revisão")

    rel = "internet/meme.webp"
    imagem("WEBP da internet", (600, 600), 5).save(caminho(rel), format="WEBP")
    registrar(rel, tipo="foto", data=None, origem_data="arquivo", confianca_max=30, origem="internet")

    rel = "internet/animacao.gif"
    quadros = [imagem(f"GIF quadro {i}", (320, 240), i) for i in range(4)]
    quadros[0].save(caminho(rel), save_all=True, append_images=quadros[1:], duration=300, loop=0)
    registrar(rel, tipo="foto", data=None, origem_data="arquivo", confianca_max=30, origem="internet",
              observacao="GIF animado conta como foto")

    # ---- Vídeos
    rel = "videos/VID_20210610_181500.mp4"
    video(caminho(rel), 4, ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"],
          {"creation_time": "2021-06-10T21:15:00Z"})
    registrar(rel, tipo="video", data="2021-06-10T18:15:00", origem_data="video", confianca_min=80,
              origem="camera", duracao_s=4, video="compativel",
              observacao="creation_time em UTC; 18:15 no horário de Brasília")

    rel = "videos/filmagem antiga.avi"
    video(caminho(rel), 3, ["-c:v", "mpeg4", "-q:v", "5", "-c:a", "mp3", "-shortest"])
    registrar(rel, tipo="video", data=None, origem_data="arquivo", confianca_max=30, origem="desconhecida",
              duracao_s=3, video="converter", observacao="AVI não toca no navegador: precisa ser convertido para a prévia")

    rel = "videos/clipe.mkv"
    video(caminho(rel), 2, ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"])
    registrar(rel, tipo="video", data=None, origem_data="arquivo", confianca_max=30, origem="desconhecida",
              duracao_s=2, video="remux", observacao="H.264 dentro de MKV: só troca a caixa para MP4 (rápido)")

    # ---- Etapa 2: foto girada (gravada deitada, com a etiqueta "girar 90°")
    rel = "camera/IMG_20240610_090000.jpg"
    ex = piexif.load(exif("2024:06:10 09:00:00", "samsung", "Galaxy A54"))
    ex["0th"][piexif.ImageIFD.Orientation] = 6
    imagem("GIRADA: gravada 1200x900, deve aparecer em pe (900x1200)", (1200, 900), 2).save(
        caminho(rel), quality=88, exif=piexif.dump(ex))
    registrar(rel, tipo="foto", data="2024-06-10T09:00:00", origem_data="exif", origem="camera",
              largura=900, altura=1200, observacao="Orientação 6: a miniatura tem que sair em pé")

    # ---- Etapa 2: Live Photo do iPhone (foto + vídeo curto com o mesmo nome)
    rel_foto = "celular/IMG_0050.HEIC"
    import pillow_heif

    pillow_heif.register_heif_opener()
    imagem("Live Photo - foto", (1512, 2016), 4).save(
        caminho(rel_foto), format="HEIF", quality=80, exif=exif("2025:07:20 17:45:30", "Apple", "iPhone 13"))
    registrar(rel_foto, tipo="foto", data="2025-07-20T17:45:30", origem_data="exif", origem="camera")
    rel = "celular/IMG_0050.MOV"
    video(caminho(rel), 2, ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "-f", "mov"],
          {"creation_time": "2025-07-20T20:45:30Z"})
    registrar(rel, tipo="video", data="2025-07-20T17:45:30", origem_data="video", origem="camera",
              live_de=rel_foto, video="compativel", observacao="Parte em movimento da Live Photo: some da linha do tempo")

    # ---- Etapa 2: RAW + JPG da mesma foto (pilha)
    rel_jpg = "camera/DSC_0001.JPG"
    imagem("Par RAW+JPG - JPG", (1600, 1200), 5).save(
        caminho(rel_jpg), quality=90, exif=exif("2022:03:05 14:00:00", "NIKON", "D3500"))
    registrar(rel_jpg, tipo="foto", data="2022-03-05T14:00:00", origem_data="exif", origem="camera")
    rel = "camera/DSC_0001.DNG"
    imagem("Par RAW+JPG - RAW (DNG)", (1600, 1200), 5).save(caminho(rel), format="TIFF", compression="tiff_deflate")
    subprocess.run(["exiftool", "-q", "-overwrite_original", "-DNGVersion=1.4.0.0", "-Make=NIKON", "-Model=D3500",
                    "-DateTimeOriginal=2022:03:05 14:00:00", str(caminho(rel))], check=True)
    registrar(rel, tipo="foto", data="2022-03-05T14:00:00", origem_data="exif", origem="camera",
              pilha_de=rel_jpg, observacao="RAW fica escondido atrás do JPG")

    # ---- Etapa 2: vídeo HEVC de iPhone (o navegador não toca: precisa converter)
    rel = "videos/iphone_hevc.mov"
    video(caminho(rel), 2, ["-c:v", "libx265", "-tag:v", "hvc1", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                            "-f", "mov"], {"creation_time": "2025-12-24T23:30:00Z"})
    registrar(rel, tipo="video", data="2025-12-24T20:30:00", origem_data="video", origem="desconhecida",
              duracao_s=2, video="converter", observacao="HEVC: o app gera uma cópia H.264 só para assistir")

    # ---- Nomes com acento, emoji e espaços
    rel = "nomes difíceis/Férias em São João — praia 🏖️ (2).jpg"
    imagem("Nome com acento e emoji - 07/01/2024", cor_idx=0).save(
        caminho(rel), quality=85, exif=exif("2024:01:07 11:20:00", "Xiaomi", "Redmi Note 12"),
    )
    registrar(rel, tipo="foto", data="2024-01-07T11:20:00", origem_data="exif", confianca_min=90, origem="camera")

    # ---- Duplicata exata (mesmo conteúdo, outro nome e pasta)
    rel = "duplicatas/IMG_20230514_153012 - Copia.jpg"
    shutil.copyfile(destino / "camera/IMG_20230514_153012.jpg", caminho(rel))
    registrar(rel, tipo="foto", duplicata_de="camera/IMG_20230514_153012.jpg",
              observacao="Mesma mídia, 2 arquivos: não pode aparecer 2 vezes na linha do tempo")

    # ---- Problemas: o app não pode travar com nenhum destes
    rel = "problemas/vazio.jpg"
    caminho(rel).write_bytes(b"")
    registrar(rel, deve="registrar_erro", observacao="Arquivo de 0 bytes")

    rel = "problemas/corrompido.jpg"
    caminho(rel).write_bytes(b"\xff\xd8\xff\xe0" + os.urandom(4000))
    registrar(rel, deve="registrar_erro", observacao="Começa como JPG mas o resto é lixo")

    rel = "problemas/na verdade é png.jpg"
    imagem("PNG com extensao .jpg", (640, 480), 1).save(caminho(rel), format="PNG")
    registrar(rel, tipo="foto", mime="image/png", origem="desconhecida",
              observacao="O tipo real deve vir do conteúdo, não da extensão")

    rel = "problemas/leia-me.txt"
    caminho(rel).write_text("Não sou foto nem vídeo.", encoding="utf-8")
    registrar(rel, deve="ignorar")

    rel = "problemas/desktop.ini"
    caminho(rel).write_text("[.ShellClassInfo]\n", encoding="utf-8")
    registrar(rel, deve="ignorar")

    rel = "problemas/Thumbs.db"
    caminho(rel).write_bytes(os.urandom(256))
    registrar(rel, deve="ignorar")

    for item in itens:
        p = destino / item["arquivo"]
        item["bytes"] = p.stat().st_size
        item["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    return itens


def main() -> None:
    destino = Path(sys.argv[1]) if len(sys.argv) > 1 else DESTINO_PADRAO
    itens = gerar(destino)
    gabarito = {
        "descricao": "O que o app deve descobrir sobre cada arquivo da biblioteca de teste.",
        "fuso_padrao": "America/Sao_Paulo",
        "pendentes_gerar_no_pc": [
            "Caminho com mais de 260 caracteres (criado pelo teste da Etapa 1 direto no Windows)",
            "Fotos RAW de câmera (usar arquivos reais)",
            "Vídeo grande (> 4 GB) para testar desempenho",
            "Arquivo do OneDrive que só existe na nuvem",
            "Pasta sem permissão de leitura",
        ],
        "arquivos": itens,
    }
    GABARITO.parent.mkdir(parents=True, exist_ok=True)
    GABARITO.write_text(json.dumps(gabarito, ensure_ascii=False, indent=2), encoding="utf-8")

    # O zip guarda os bytes exatos (cópias soltas de imagem podem ganhar
    # metadados no caminho, como selos C2PA, e mudar o hash).
    import zipfile

    with zipfile.ZipFile(GABARITO.parent / "arquivos.zip", "w", zipfile.ZIP_STORED) as z:
        for item in sorted(itens, key=lambda i: i["arquivo"]):
            info = zipfile.ZipInfo(item["arquivo"], date_time=(2026, 1, 1, 0, 0, 0))
            z.writestr(info, (destino / item["arquivo"]).read_bytes())
    print(f"{len(itens)} arquivos gerados em {destino} (+ arquivos.zip)")


if __name__ == "__main__":
    main()
