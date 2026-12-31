"""Data inteligente (Regra 9): data + de onde veio + confiança + precisão.

Ordem de preferência:
  1. Data gravada dentro da foto (EXIF/XMP)                  confiança 95
  2. Data gravada dentro do vídeo (QuickTime/Matroska/RIFF)   confiança 85-90
  3. Data no nome do arquivo (WhatsApp, prints, Android...)   confiança 55-70
  4. Data do arquivo no disco (criação/modificação)           confiança 20
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from galeria.metadados import Metadados

ANO_MINIMO = 1900


@dataclass
class DataResolvida:
    local: datetime | None          # horário "de parede" de quando foi tirada
    utc: datetime | None
    fuso: str | None                # ex.: "-03:00" quando conhecido
    origem: str                     # exif | video | nome_arquivo | arquivo | desconhecida
    confianca: int
    precisao: str = "segundo"       # segundo | dia | mes | ano

    def local_iso(self) -> str | None:
        return self.local.replace(tzinfo=None).isoformat(timespec="seconds") if self.local else None

    def utc_iso(self) -> str | None:
        return self.utc.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z") if self.utc else None


_RE_EXIF = re.compile(
    r"^(\d{4})[:\-](\d{2})[:\-](\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(Z|[+\-]\d{2}:?\d{2})?"
)


def _fuso_de_texto(texto: str | None) -> timezone | None:
    if not texto:
        return None
    texto = texto.strip()
    if texto == "Z":
        return timezone.utc
    m = re.match(r"^([+\-])(\d{2}):?(\d{2})$", texto)
    if not m:
        return None
    sinal = 1 if m.group(1) == "+" else -1
    return timezone(sinal * timedelta(hours=int(m.group(2)), minutes=int(m.group(3))))


def _plausivel(d: datetime, agora: datetime) -> bool:
    if d.year < ANO_MINIMO:
        return False
    if d.replace(tzinfo=None) > agora.replace(tzinfo=None) + timedelta(days=2):
        return False
    if (d.year, d.month, d.day, d.hour, d.minute, d.second) == (1970, 1, 1, 0, 0, 0):
        return False
    return True


def ler_data_exif(valor, agora: datetime) -> tuple[datetime, timezone | None] | None:
    """'2023:05:14 15:30:12-03:00' -> (datetime local, fuso ou None)."""
    if not isinstance(valor, str):
        return None
    m = _RE_EXIF.match(valor.strip())
    if not m:
        return None
    try:
        d = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                     int(m.group(4)), int(m.group(5)), int(m.group(6) or 0))
    except ValueError:
        return None
    if not _plausivel(d, agora):
        return None
    return d, _fuso_de_texto(m.group(7))


def _formatar_fuso(tz: timezone) -> str:
    total = int(tz.utcoffset(None).total_seconds() // 60)
    sinal = "+" if total >= 0 else "-"
    total = abs(total)
    return f"{sinal}{total // 60:02d}:{total % 60:02d}"


def _montar(local: datetime, tz: timezone | None, fuso_padrao: ZoneInfo, origem: str,
            confianca: int, precisao: str = "segundo") -> DataResolvida:
    if tz is not None:
        utc = local.replace(tzinfo=tz).astimezone(timezone.utc)
        fuso = _formatar_fuso(tz)
    else:
        utc = local.replace(tzinfo=fuso_padrao).astimezone(timezone.utc)
        fuso = None
    return DataResolvida(local, utc, fuso, origem, confianca, precisao)


def _de_utc(utc_ingenuo: datetime, fuso_padrao: ZoneInfo, origem: str, confianca: int) -> DataResolvida:
    utc = utc_ingenuo.replace(tzinfo=timezone.utc)
    local = utc.astimezone(fuso_padrao)
    fuso = _formatar_fuso(timezone(local.utcoffset()))
    return DataResolvida(local.replace(tzinfo=None), utc, fuso, origem, confianca)


# ---------------------------------------------------------------- nome do arquivo

_SEP = r"[-_. ]?"
_RE_NOME_COMPLETO = re.compile(
    r"(?<!\d)((?:19|20)\d{2})" + _SEP + r"(\d{2})" + _SEP + r"(\d{2})"
    r"(?:[ _\-T.]*(?:at|às|as|a las|um)?[ _\-.]*)"
    r"(\d{2})[-_.h:]?(\d{2})[-_.m:]?(\d{2})(\d{1,3})?(?!\d)",
    re.IGNORECASE,
)
_RE_NOME_DIA = re.compile(r"(?<!\d)((?:19|20)\d{2})" + _SEP + r"(\d{2})" + _SEP + r"(\d{2})(?!\d)")
_RE_UNIX_MS = re.compile(r"(?:^|[_\-])(1[2-9]\d{11})(?!\d)")  # FB_IMG_1600000000000, received_...


def data_do_nome(nome: str, agora: datetime) -> tuple[datetime, str] | None:
    """Tenta achar uma data no nome. Devolve (datetime, 'segundo'|'dia')."""
    base = nome.rsplit(".", 1)[0]
    m = _RE_NOME_COMPLETO.search(base)
    if m:
        try:
            d = datetime(*(int(m.group(i)) for i in range(1, 7)))
            if _plausivel(d, agora):
                return d, "segundo"
        except ValueError:
            pass
    m = _RE_NOME_DIA.search(base)
    if m:
        try:
            d = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if _plausivel(d.replace(hour=12), agora):
                return d, "dia"
        except ValueError:
            pass
    m = _RE_UNIX_MS.search(base)
    if m:
        d = datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).replace(tzinfo=None)
        if _plausivel(d, agora):
            return d, "utc"
    return None


# ---------------------------------------------------------------- resolução

def resolver_data(meta: Metadados, nome: str, data_arquivo: datetime | None, fuso_padrao: str,
                  eh_video: bool, agora: datetime | None = None) -> DataResolvida:
    """Escolhe a melhor data disponível para uma mídia.

    data_arquivo: data do arquivo no disco, já em horário local.
    """
    tz_padrao = ZoneInfo(fuso_padrao)
    agora = agora or datetime.now()

    # 1. EXIF / XMP (horário local de quem tirou a foto)
    deslocamento = _fuso_de_texto(meta.pegar("EXIF:OffsetTimeOriginal", "EXIF:OffsetTime"))
    for chave in ("EXIF:DateTimeOriginal", "XMP:DateTimeOriginal", "EXIF:CreateDate",
                  "XMP:CreateDate", "XMP:DateCreated", "RIFF:DateTimeOriginal"):
        lido = ler_data_exif(meta.pegar(chave), agora)
        if lido:
            local, tz = lido
            return _montar(local, tz or deslocamento, tz_padrao, "exif", 95)

    # 2. Vídeo
    lido = ler_data_exif(meta.pegar("QuickTime:CreationDate"), agora)  # Apple: local + fuso
    if lido and lido[1] is not None:
        return _montar(lido[0], lido[1], tz_padrao, "video", 90)
    for chave in ("QuickTime:CreateDate", "QuickTime:MediaCreateDate", "Matroska:DateTimeOriginal"):
        lido = ler_data_exif(meta.pegar(chave), agora)  # gravado em UTC pelo padrão
        if lido:
            local, tz = lido
            if tz is not None:
                return _montar(local, tz, tz_padrao, "video", 85)
            return _de_utc(local, tz_padrao, "video", 85)

    # 3. Nome do arquivo
    pelo_nome = data_do_nome(nome, agora)
    if pelo_nome:
        d, precisao = pelo_nome
        if precisao == "utc":
            return _de_utc(d, tz_padrao, "nome_arquivo", 65)
        if precisao == "segundo":
            return _montar(d, None, tz_padrao, "nome_arquivo", 70)
        # Só o dia: se o arquivo no disco é do mesmo dia, aproveita a hora dele.
        if data_arquivo and data_arquivo.date() == d.date():
            return _montar(data_arquivo, None, tz_padrao, "nome_arquivo", 65)
        return _montar(d.replace(hour=12), None, tz_padrao, "nome_arquivo", 55, "dia")

    # 4. Data do arquivo no disco
    if data_arquivo and _plausivel(data_arquivo, agora):
        return _montar(data_arquivo, None, tz_padrao, "arquivo", 20)

    return DataResolvida(None, None, None, "desconhecida", 0)


def data_do_arquivo(stat_result, fuso_padrao: str) -> datetime | None:
    """A mais antiga entre criação e modificação, em horário local."""
    marcas = [stat_result.st_mtime]
    nascimento = getattr(stat_result, "st_birthtime", None)
    if nascimento:
        marcas.append(nascimento)
    try:
        return datetime.fromtimestamp(min(marcas), tz=ZoneInfo(fuso_padrao)).replace(tzinfo=None)
    except (OverflowError, OSError, ValueError):
        return None

