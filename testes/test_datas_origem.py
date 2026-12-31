from datetime import datetime

from galeria.datas import data_do_nome, ler_data_exif, resolver_data
from galeria.metadados import Metadados
from galeria.origem import classificar_origem

AGORA = datetime(2026, 11, 24, 12, 0, 0)


def test_datas_no_nome():
    casos = {
        "IMG_20230514_153012.jpg": (datetime(2023, 5, 14, 15, 30, 12), "segundo"),
        "IMG-20240102-WA0003.jpg": (datetime(2024, 1, 2), "dia"),
        "WhatsApp Image 2022-08-15 at 19.42.10.jpeg": (datetime(2022, 8, 15, 19, 42, 10), "segundo"),
        "Screenshot_20231105-142233_WhatsApp.png": (datetime(2023, 11, 5, 14, 22, 33), "segundo"),
        "Captura de tela 2024-03-01 101500.png": (datetime(2024, 3, 1, 10, 15), "segundo"),
        "Captura de Tela 2025-02-10 às 08.05.33.png": (datetime(2025, 2, 10, 8, 5, 33), "segundo"),
        "PXL_20250101_000512345.jpg": (datetime(2025, 1, 1, 0, 5, 12), "segundo"),
        "20190312_101010.jpg": (datetime(2019, 3, 12, 10, 10, 10), "segundo"),
    }
    for nome, esperado in casos.items():
        assert data_do_nome(nome, AGORA) == esperado, nome
    for nome in ["IMG_0042.HEIC", "download (1).jpg", "Foto 2019.jpg", "IMG_20231399_000000.jpg", "IMG_20991231_101010.jpg"]:
        assert data_do_nome(nome, AGORA) is None, nome


def test_datas_absurdas_sao_ignoradas():
    assert ler_data_exif("0000:00:00 00:00:00", AGORA) is None
    assert ler_data_exif("1970:01:01 00:00:00", AGORA) is None
    assert ler_data_exif("2099:01:01 10:00:00", AGORA) is None
    assert ler_data_exif("2023:05:14 15:30:12-03:00", AGORA)[0] == datetime(2023, 5, 14, 15, 30, 12)


def test_exif_vence_o_nome_e_video_utc_vira_horario_local():
    meta = Metadados({"EXIF:DateTimeOriginal": "2019:12:31 23:59:00"})
    d = resolver_data(meta, "IMG_20200101_000000.jpg", None, "America/Sao_Paulo", False, AGORA)
    assert (d.origem, d.local_iso()) == ("exif", "2019-12-31T23:59:00")

    meta = Metadados({"QuickTime:CreateDate": "2021:06:10 21:15:00"})
    d = resolver_data(meta, "VID_20210610_181500.mp4", None, "America/Sao_Paulo", True, AGORA)
    assert (d.origem, d.local_iso(), d.utc_iso()) == ("video", "2021-06-10T18:15:00", "2021-06-10T21:15:00Z")

    meta = Metadados({"QuickTime:CreateDate": "0000:00:00 00:00:00"})
    d = resolver_data(meta, "VID-20220815-WA0001.mp4", None, "America/Sao_Paulo", True, AGORA)
    assert (d.origem, d.precisao, d.local_iso()[:10]) == ("nome_arquivo", "dia", "2022-08-15")


def test_whatsapp_aproveita_hora_do_arquivo_no_mesmo_dia():
    d = resolver_data(Metadados(), "IMG-20240102-WA0003.jpg", datetime(2024, 1, 2, 21, 7, 3),
                      "America/Sao_Paulo", False, AGORA)
    assert (d.local_iso(), d.precisao, d.confianca) == ("2024-01-02T21:07:03", "segundo", 65)


def test_sem_nada_usa_data_do_arquivo_com_confianca_baixa():
    d = resolver_data(Metadados(), "download (1).jpg", datetime(2020, 5, 5, 10, 0), "America/Sao_Paulo", False, AGORA)
    assert (d.origem, d.confianca) == ("arquivo", 20)


def test_origem():
    vazio = Metadados()
    camera = Metadados({"EXIF:Make": "samsung"})
    editada = Metadados({"EXIF:Make": "Apple", "EXIF:Software": "Adobe Photoshop Lightroom"})
    webp = Metadados({"File:FileType": "WEBP"})
    assert classificar_origem(vazio, "IMG-20240102-WA0003.jpg", "x/IMG-20240102-WA0003.jpg") == "whatsapp"
    assert classificar_origem(vazio, "foto.jpg", "WhatsApp/Media/WhatsApp Images/foto.jpg") == "whatsapp"
    assert classificar_origem(vazio, "Screenshot_1.png", "Screenshot_1.png") == "print"
    assert classificar_origem(vazio, "qualquer.png", "Pictures/Screenshots/qualquer.png") == "print"
    assert classificar_origem(camera, "foto.jpg", "foto.jpg") == "camera"
    assert classificar_origem(vazio, "PXL_20250101_000512345.jpg", "PXL_20250101_000512345.jpg") == "camera"
    assert classificar_origem(editada, "foto.jpg", "foto.jpg") == "editada"
    assert classificar_origem(webp, "meme.webp", "meme.webp") == "internet"
    assert classificar_origem(vazio, "download (1).jpg", "download (1).jpg") == "internet"
    assert classificar_origem(vazio, "clipe.mkv", "videos/clipe.mkv") == "desconhecida"
