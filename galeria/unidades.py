"""Descobre os HDs/unidades do PC e identifica cada um pelo número de série (Regra 3).

No Windows usa as funções do próprio sistema (GetVolumeInformationW etc.).
Fora do Windows (só no ambiente de desenvolvimento) devolve uma unidade
simulada, para os testes rodarem.
"""

from __future__ import annotations

import logging
import sqlite3
import sys
from dataclasses import asdict, dataclass
from datetime import datetime

log = logging.getLogger(__name__)

TIPOS_WINDOWS = {2: "removivel", 3: "interno", 4: "rede"}


@dataclass
class UnidadeDetectada:
    letra: str
    serial: str
    guid_volume: str | None
    rotulo: str
    sistema_arquivos: str
    tipo: str
    tamanho_total: int | None
    livre: int | None
    raiz: str = ""

    def __post_init__(self):
        if not self.raiz:
            self.raiz = f"{self.letra}:\\"

    def para_dict(self) -> dict:
        return asdict(self)


def _detectar_windows() -> list[UnidadeDetectada]:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.SetErrorMode(0x0001 | 0x8000)  # não abrir janela de "insira um disco"

    unidades = []
    mascara = k32.GetLogicalDrives()
    for i in range(26):
        if not mascara & (1 << i):
            continue
        letra = chr(ord("A") + i)
        raiz = f"{letra}:\\"
        tipo_cod = k32.GetDriveTypeW(raiz)
        if tipo_cod not in TIPOS_WINDOWS:
            continue

        rotulo = ctypes.create_unicode_buffer(261)
        fs = ctypes.create_unicode_buffer(261)
        serial = wintypes.DWORD()
        ok = k32.GetVolumeInformationW(
            raiz, rotulo, 261, ctypes.byref(serial), None, None, fs, 261
        )
        if not ok:
            log.debug("Unidade %s sem mídia ou inacessível", raiz)
            continue

        guid = ctypes.create_unicode_buffer(64)
        guid_ok = k32.GetVolumeNameForVolumeMountPointW(raiz, guid, 64)

        total = ctypes.c_ulonglong()
        livre = ctypes.c_ulonglong()
        espaco_ok = k32.GetDiskFreeSpaceExW(raiz, None, ctypes.byref(total), ctypes.byref(livre))

        s = serial.value
        unidades.append(
            UnidadeDetectada(
                letra=letra,
                serial=f"{s >> 16:04X}-{s & 0xFFFF:04X}",
                guid_volume=guid.value if guid_ok else None,
                rotulo=rotulo.value,
                sistema_arquivos=fs.value,
                tipo=TIPOS_WINDOWS[tipo_cod],
                tamanho_total=total.value if espaco_ok else None,
                livre=livre.value if espaco_ok else None,
            )
        )
    return unidades


def _detectar_simulado() -> list[UnidadeDetectada]:
    """Fora do Windows: unidades de mentira. APPFOTOS_UNIDADES='[{"serial":..,"raiz":..}]'."""
    import json
    import os

    configuradas = os.environ.get("APPFOTOS_UNIDADES")
    if configuradas:
        return [
            UnidadeDetectada(
                letra=u.get("letra", "D"), serial=u["serial"], guid_volume=None,
                rotulo=u.get("rotulo", "SIMULADO"), sistema_arquivos="NTFS",
                tipo=u.get("tipo", "interno"), tamanho_total=None, livre=None, raiz=u["raiz"],
            )
            for u in json.loads(configuradas)
        ]
    return [
        UnidadeDetectada(
            letra="D",
            serial="0000-TEST",
            guid_volume=None,
            rotulo="SIMULADO",
            sistema_arquivos="NTFS",
            tipo="interno",
            tamanho_total=1_000_000_000_000,
            livre=500_000_000_000,
        )
    ]


def detectar_unidades() -> list[UnidadeDetectada]:
    if sys.platform == "win32":
        return _detectar_windows()
    return _detectar_simulado()


def sincronizar_unidades(con: sqlite3.Connection, detectadas: list[UnidadeDetectada] | None = None) -> list[dict]:
    """Atualiza a tabela de unidades: quem está conectado agora e em qual letra.

    Só ATUALIZA unidades já cadastradas (as que têm biblioteca). Unidades novas
    aparecem na lista para o usuário escolher se quer adicionar.
    """
    if detectadas is None:
        detectadas = detectar_unidades()
    agora = datetime.now().isoformat(timespec="seconds")
    por_serial = {u.serial: u for u in detectadas}

    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute("UPDATE unidades SET conectada = 0")
        for serial, u in por_serial.items():
            con.execute(
                """UPDATE unidades
                   SET conectada = 1, ultima_letra = ?, rotulo = ?, sistema_arquivos = ?,
                       tamanho_total = ?, guid_volume = COALESCE(?, guid_volume), vista_em = ?
                   WHERE serial = ?""",
                (u.letra, u.rotulo, u.sistema_arquivos, u.tamanho_total, u.guid_volume, agora, serial),
            )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise

    cadastradas = {r["serial"]: dict(r) for r in con.execute("SELECT * FROM unidades")}
    resultado = []
    for u in detectadas:
        item = u.para_dict()
        item["cadastrada"] = u.serial in cadastradas
        item["apelido"] = cadastradas.get(u.serial, {}).get("apelido")
        item["conectada"] = True
        resultado.append(item)
    for serial, r in cadastradas.items():
        if serial not in por_serial:
            resultado.append(
                {
                    "letra": None,
                    "serial": serial,
                    "rotulo": r["rotulo"],
                    "apelido": r["apelido"],
                    "tipo": r["tipo"],
                    "tamanho_total": r["tamanho_total"],
                    "cadastrada": True,
                    "conectada": False,
                    "ultima_letra": r["ultima_letra"],
                }
            )
    return resultado


def cadastrar_unidade(con: sqlite3.Connection, u: UnidadeDetectada, apelido: str | None = None) -> int:
    cur = con.execute(
        """INSERT INTO unidades (serial, guid_volume, rotulo, apelido, sistema_arquivos, tipo,
                                 tamanho_total, ultima_letra, conectada, vista_em)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
           ON CONFLICT(serial) DO UPDATE SET apelido = COALESCE(excluded.apelido, unidades.apelido)
           RETURNING id""",
        (
            u.serial, u.guid_volume, u.rotulo, apelido, u.sistema_arquivos, u.tipo,
            u.tamanho_total, u.letra, datetime.now().isoformat(timespec="seconds"),
        ),
    )
    return cur.fetchone()[0]
