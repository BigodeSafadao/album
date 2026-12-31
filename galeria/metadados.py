"""Leitura de metadados com o ExifTool (em lotes, rápido e com acentos/caminhos longos)."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass, field

from galeria.externos import _sem_janela

log = logging.getLogger(__name__)

TAGS = [
    "-FileType", "-MIMEType", "-ImageWidth", "-ImageHeight", "-Orientation", "-Rotation",
    "-DateTimeOriginal", "-CreateDate", "-CreationDate", "-OffsetTimeOriginal", "-OffsetTime",
    "-SubSecTimeOriginal", "-DateCreated", "-MediaCreateDate",
    "-Make", "-Model", "-Software", "-GPSLatitude", "-GPSLongitude", "-Duration",
    "-ContentIdentifier", "-Error", "-Warning",
]


@dataclass
class Metadados:
    """Metadados de um arquivo, já agrupados por família (EXIF, QuickTime...)."""

    bruto: dict = field(default_factory=dict)

    def pegar(self, *chaves: str):
        """pegar('EXIF:DateTimeOriginal', 'XMP:DateTimeOriginal') -> primeiro que existir."""
        for chave in chaves:
            valor = self.bruto.get(chave)
            if valor not in (None, ""):
                return valor
        return None

    def qualquer(self, tag: str):
        """Valor de uma tag em qualquer grupo (ex.: 'Make')."""
        for chave, valor in self.bruto.items():
            if chave.split(":")[-1] == tag and valor not in (None, ""):
                return valor
        return None

    @property
    def tipo_arquivo(self) -> str | None:
        return self.pegar("File:FileType")

    @property
    def mime(self) -> str | None:
        return self.pegar("File:MIMEType")

    @property
    def erro(self) -> str | None:
        return self.pegar("ExifTool:Error")

    @property
    def aviso(self) -> str | None:
        return self.pegar("ExifTool:Warning")


def _chave(caminho: str) -> str:
    c = caminho
    if c.startswith("\\\\?\\"):
        c = c[4:]
    return unicodedata.normalize("NFC", c.replace("\\", "/")).casefold()


class ExifTool:
    def __init__(self, executavel: str, tempo_limite: int = 300):
        self.executavel = executavel
        self.tempo_limite = tempo_limite

    def ler(self, caminhos: list[str]) -> dict[str, Metadados]:
        """Lê vários arquivos de uma vez. Devolve {caminho_original: Metadados}."""
        if not caminhos:
            return {}
        resultado = self._ler_lote(caminhos)
        if resultado is None and len(caminhos) > 1:
            # Lote falhou inteiro: lê um por um para isolar o arquivo problemático.
            resultado = {}
            for c in caminhos:
                um = self._ler_lote([c])
                resultado.update(um or {c: Metadados({"ExifTool:Error": "Falha ao ler metadados"})})
        return resultado or {c: Metadados({"ExifTool:Error": "Falha ao ler metadados"}) for c in caminhos}

    def _ler_lote(self, caminhos: list[str]) -> dict[str, Metadados] | None:
        limpos = [c[4:] if c.startswith("\\\\?\\") else c for c in caminhos]
        fd, argfile = tempfile.mkstemp(suffix=".txt", prefix="appfotos-exif-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(limpos) + "\n")
            cmd = [
                self.executavel, "-json", "-n", "-a", "-G0",
                "-charset", "filename=utf8", "-charset", "utf8",
                "-api", "LargeFileSupport=1",
                "-api", "WindowsLongPath=1",
                "-api", "WindowsWideFile=1",
                *TAGS,
                "-@", argfile,
            ]
            try:
                r = subprocess.run(
                    cmd, capture_output=True,
                    timeout=self.tempo_limite + 2 * len(caminhos),
                    creationflags=_sem_janela(),
                )
            except (OSError, subprocess.SubprocessError) as erro:
                log.warning("ExifTool falhou: %s", erro)
                return None
            saida = r.stdout.decode("utf-8", "replace").strip()
            if not saida:
                log.warning("ExifTool sem saída: %s", r.stderr.decode("utf-8", "replace")[:500])
                return None
            try:
                dados = json.loads(saida)
            except json.JSONDecodeError:
                log.warning("Saída do ExifTool ilegível")
                return None
        finally:
            try:
                os.unlink(argfile)
            except OSError:
                pass

        por_chave = {_chave(item.get("SourceFile", "")): item for item in dados}
        resultado = {}
        for i, (original, limpo) in enumerate(zip(caminhos, limpos)):
            item = por_chave.get(_chave(limpo))
            if item is None and len(dados) == len(caminhos):
                item = dados[i]
            if item is None:
                item = {"ExifTool:Error": "Arquivo não lido pelo ExifTool"}
            item = {k: v for k, v in item.items() if k != "SourceFile"}
            resultado[original] = Metadados(item)
        return resultado
