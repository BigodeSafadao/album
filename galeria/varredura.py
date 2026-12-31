"""Motor de varredura (Etapa 1).

Duas fases, as duas retomáveis:
  1. VARRER: percorre as pastas da biblioteca e registra cada arquivo de mídia
     (só nome, tamanho e data — rápido). Arquivos novos ou alterados ficam
     'pendente'.
  2. PROCESSAR: para cada pendente, calcula o hash (impressão digital), lê os
     metadados com o ExifTool, decide data e origem e liga o arquivo a uma
     mídia. Se o hash já existe, é a MESMA mídia (cópia, ou arquivo movido).

Regras aplicadas aqui:
  1  os arquivos são só lidos, nunca alterados;
  2  mídia identificada pelo hash;
  4  'ausente' só com a unidade conectada e a varredura completa; nunca apaga mídia;
  7  um arquivo com problema vira 'erro' e o resto continua.
"""

from __future__ import annotations

import glob
import hashlib
import json
import re
import logging
import os
import sqlite3
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath

from galeria import caminhos
from galeria.datas import data_do_arquivo, resolver_data
from galeria.metadados import ExifTool, Metadados
from galeria.origem import classificar_origem
from galeria import programas
from galeria.tipos import EXT_RAW, EXT_VIDEOS, MARCAS_IGNORAR, eh_candidato, extensao, pasta_ignorada

log = logging.getLogger(__name__)

LOTE_PROCESSAMENTO = 48
SEM_PERMISSAO = "Sem permissão para ler"
FALHA_LEITURA = "Não consegui ler o arquivo"     # erro do disco/Windows ao abrir (HD externo que "piscou"...)


def erro_passageiro(erro: str | None) -> bool:
    """Erros que podem sumir sozinhos: permissão (liberada depois) e falha de leitura do disco. A próxima varredura
    (ou o botão Atualizar) tenta esses arquivos de novo. Arquivo estragado ou que não é foto não entra aqui."""
    return bool(erro) and (erro.startswith(SEM_PERMISSAO) or erro.startswith(FALHA_LEITURA))


def _ler_com_paciencia(caminho_abs: str, parar=None):
    """stat + resumo do arquivo, tentando de novo se o disco falhar por um instante (HD externo em USB que
    "dorme" ou desconecta e volta: o Windows responde "dispositivo inexistente" ou "argumento inválido")."""
    for tentativa in range(3):
        try:
            return os.stat(caminho_abs)
        except (FileNotFoundError, PermissionError):
            raise
        except OSError:
            if tentativa == 2:
                raise
            time.sleep(1.5 * (tentativa + 1))
VIDEO_LONGO_IGNORADO = "Vídeo longo ignorado pela opção da biblioteca"
PASTA_DE_PROGRAMA = "Pasta de jogo ou programa"      # erro dos arquivos ignorados por estarem numa delas


def _eh_juncao(entrada) -> bool:
    """Junção do Windows (ex.: "Usuário Padrão", "Documents and Settings", "Minhas Músicas" dentro de Documentos
    Públicos): é só um atalho para outra pasta, que o Windows nem deixa abrir. Seguir dava "sem permissão" à toa
    no disco C: e poderia ler a mesma pasta duas vezes (v0.9.2)."""
    try:
        return bool(getattr(entrada, "is_junction", lambda: False)())
    except OSError:
        return False


def _liberadas(con, unidade_id: int) -> list[str]:
    """Pastas que você disse "isso é foto" (o app não ignora nem elas nem as de dentro)."""
    try:
        return [r[0].casefold() for r in con.execute(
            "SELECT caminho_relativo FROM pastas_programa WHERE unidade_id = ? AND liberada = 1", (unidade_id,))]
    except sqlite3.OperationalError:
        return []


def _tipo_de_programa(entradas, rel: str, base_rel: str, liberadas: list[str]) -> str | None:
    """Esta pasta (já listada) é de jogo/programa? Nunca a raiz da biblioteca, pastas típicas de foto ou liberadas."""
    if rel is None or rel.casefold() == (base_rel or "").casefold() or not rel:
        return None
    if programas.protegida(rel.rsplit("/", 1)[-1]) or programas.dentro(rel, liberadas):
        return None
    pastas, arquivos = set(), set()
    for e in entradas:
        try:
            (pastas if e.is_dir(follow_symlinks=False) else arquivos).add(e.name.lower())
        except OSError:
            continue
    return programas.tipo_de_pasta(pastas, arquivos)


def ignorar_pastas_de_programa(con, unidade_id: int, achadas: list[tuple[str, str]]) -> int:
    """Grava as pastas de jogo/programa achadas e tira do álbum as imagens que já tinham entrado delas.
    Nada é apagado: o arquivo fica "ignorado" e desligado da foto (a foto, com IA etc., continua no banco e volta
    se a pasta for liberada). O que você marcou à mão (favorito, álbum, descrição) fica."""
    tirados = 0
    for rel, tipo in achadas:
        con.execute("""INSERT INTO pastas_programa (unidade_id, caminho_relativo, tipo) VALUES (?, ?, ?)
                       ON CONFLICT (unidade_id, caminho_relativo) DO UPDATE SET tipo = excluded.tipo""",
                    (unidade_id, rel, tipo))
        cur = con.execute(
            """UPDATE arquivos SET status = 'ignorado', erro = ?, midia_id = NULL
               WHERE unidade_id = ? AND substr(caminho_relativo, 1, ?) = ? AND backup_id IS NULL
                 AND status <> 'ignorado'
                 AND NOT EXISTS (SELECT 1 FROM midias m WHERE m.id = arquivos.midia_id
                                 AND (m.favorito = 1 OR coalesce(m.descricao, '') <> ''
                                      OR EXISTS (SELECT 1 FROM album_midias am WHERE am.midia_id = m.id)))""",
            (f"{PASTA_DE_PROGRAMA} ({tipo}): {rel}", unidade_id, len(rel) + 1, rel + "/"))
        tirados += cur.rowcount
    return tirados
# Sobe quando o app passa a ler um dado novo; mídias antigas são relidas (ver geracao.reler_metadados).
VERSAO_LEITURA = 3
FORMATOS_VALIDAVEIS = {"JPEG", "PNG", "GIF", "WEBP", "BMP", "TIFF"}


class Interrompido(Exception):
    pass


class UnidadeIndisponivel(Exception):
    pass


@dataclass
class Progresso:
    fase: str = "parado"
    biblioteca: str | None = None
    feitos: int = 0
    total: int | None = None
    atual: str | None = None
    novos: int = 0
    alterados: int = 0
    erros: int = 0
    extra: dict = field(default_factory=dict)

    def como_dict(self) -> dict:
        return {
            "fase": self.fase, "biblioteca": self.biblioteca, "feitos": self.feitos,
            "total": self.total, "atual": self.atual, "novos": self.novos,
            "alterados": self.alterados, "erros": self.erros, **self.extra,
        }


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def padrao_da_pasta(rel_na_biblioteca: str) -> str:
    """Pasta que você excluiu da biblioteca -> padrão guardado ("[" e "*" no nome valem como letra)."""
    return glob.escape(rel_na_biblioteca.strip("/")) + "/**"


def pasta_do_padrao(padrao: str) -> str | None:
    if not padrao.endswith("/**"):
        return None
    return re.sub(r"\[([*?\[])\]", r"\1", padrao[:-3])


def _excluido(rel_na_biblioteca: str, padroes: list[str]) -> bool:
    if not padroes:
        return False
    p = PurePosixPath(rel_na_biblioteca.casefold())
    for padrao in padroes:
        try:
            if p.full_match(padrao.casefold()):
                return True
            # "pasta/**" também vale para a própria pasta (assim a varredura nem entra nela)
            if padrao.endswith("/**") and p.full_match(padrao[:-3].casefold()):
                return True
        except (ValueError, AttributeError):
            continue
    return False


def _dentro_de(caminho: str, prefixos: list[str]) -> bool:
    c = caminho.casefold()
    return any(c == p or c.startswith(p + "/") for p in prefixos)


# ======================================================================== VARRER

def varrer_biblioteca(
    con: sqlite3.Connection,
    biblioteca_id: int,
    raiz_unidade: str,
    pastas_excluidas: list[str] | None = None,
    progresso: Progresso | None = None,
    parar: threading.Event | None = None,
) -> dict:
    """Fase 1. Devolve um resumo. Lança UnidadeIndisponivel se a pasta não existir."""
    progresso = progresso or Progresso()
    parar = parar or threading.Event()
    bib = con.execute("SELECT * FROM bibliotecas WHERE id = ?", (biblioteca_id,)).fetchone()
    if bib is None:
        raise ValueError(f"Biblioteca {biblioteca_id} não existe")
    unidade_id = bib["unidade_id"]
    base_rel = bib["caminho_relativo"]
    padroes = json.loads(bib["padroes_exclusao"] or "[]")
    raiz_bib = caminhos.juntar(raiz_unidade, base_rel)

    if not os.path.isdir(raiz_bib):
        raise UnidadeIndisponivel(f"Pasta não encontrada: {raiz_bib}")

    liberadas = _liberadas(con, unidade_id)
    programas_achados: list[tuple[str, str]] = []
    excluidas_rel = []
    for p in pastas_excluidas or []:
        r = caminhos.relativo(raiz_unidade, p)
        if r is not None:
            excluidas_rel.append(r.casefold())

    cur = con.execute(
        "INSERT INTO varreduras (biblioteca_id, iniciada_em) VALUES (?, ?)", (biblioteca_id, _agora())
    )
    varredura_id = cur.lastrowid
    progresso.fase = "varrendo"
    progresso.biblioteca = bib["nome"]
    progresso.feitos = progresso.novos = progresso.alterados = 0
    progresso.total = None

    pastas_sem_acesso: list[str] = []
    pastas_puladas: list[str] = []
    exemplos_sem_acesso: list[str] = []          # com ".nomedia"/".appfotos-ignorar": nada dentro vira "ausente"
    encontrados = novos = alterados = 0
    pilha = [raiz_bib if sys.platform != "win32" else _com_prefixo_longo(raiz_bib)]
    agora = _agora()
    con.execute("BEGIN IMMEDIATE")
    ultimo_commit = time.monotonic()
    try:
        while pilha:
            if parar.is_set():
                raise Interrompido()
            # Solta a vez de gravar a cada segundo: num HD inteiro com muitas pastas e poucas fotos,
            # o resto do app (favoritar, álbuns...) não fica esperando a varredura.
            if time.monotonic() - ultimo_commit > 1.0:
                con.execute("COMMIT")
                con.execute("BEGIN IMMEDIATE")
                ultimo_commit = time.monotonic()
            pasta = pilha.pop()
            try:
                entradas = list(os.scandir(pasta))
            except OSError as erro:
                rel = caminhos.relativo(raiz_unidade, pasta) or pasta
                # Uma linha por pasta inundava a janela preta (ex.: programa copiado de outro PC, com 45
                # subpastas protegidas). Vai para o registro em detalhe; na tela, um resumo no fim.
                log.debug("Sem acesso à pasta %s: %s", rel, erro)
                if len(exemplos_sem_acesso) < 3:
                    exemplos_sem_acesso.append(rel)
                pastas_sem_acesso.append(rel.casefold())
                continue
            if any(e.name.lower() in MARCAS_IGNORAR for e in entradas):
                rel = caminhos.relativo(raiz_unidade, pasta)
                if rel is not None:
                    pastas_puladas.append(rel.casefold())
                continue
            rel_pasta = caminhos.relativo(raiz_unidade, pasta)
            tipo = _tipo_de_programa(entradas, rel_pasta, base_rel, liberadas)
            if tipo:
                programas_achados.append((rel_pasta, tipo))
                pastas_puladas.append(rel_pasta.casefold())
                continue
            for e in entradas:
                try:
                    if e.is_dir(follow_symlinks=False):
                        if pasta_ignorada(e.name) or _eh_juncao(e):
                            continue
                        rel_dir = caminhos.relativo(raiz_unidade, e.path)
                        if rel_dir is None or _dentro_de(rel_dir, excluidas_rel):
                            continue
                        if padroes and _excluido(_rel_na_bib(rel_dir, base_rel) + "/", padroes):
                            continue
                        pilha.append(e.path)
                        continue
                    if not e.is_file(follow_symlinks=False) or not eh_candidato(e.name):
                        continue
                    rel = caminhos.relativo(raiz_unidade, e.path)
                    if rel is None or (padroes and _excluido(_rel_na_bib(rel, base_rel), padroes)):
                        continue
                    st = e.stat(follow_symlinks=False)
                except OSError as erro:
                    log.warning("Não consegui ler %s: %s", e.path, erro)
                    continue

                encontrados += 1
                estado = _registrar_arquivo(con, unidade_id, biblioteca_id, rel, st, varredura_id, agora)
                if estado == "novo":
                    novos += 1
                elif estado == "alterado":
                    alterados += 1
                if encontrados % 500 == 0:
                    con.execute("COMMIT")
                    con.execute("BEGIN IMMEDIATE")
                progresso.feitos = encontrados
                progresso.novos, progresso.alterados = novos, alterados
                progresso.atual = rel
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        con.execute(
            "UPDATE varreduras SET status = 'interrompida', concluida_em = ?, encontrados = ? WHERE id = ?",
            (_agora(), encontrados, varredura_id),
        )
        raise

    if programas_achados:
        con.execute("BEGIN IMMEDIATE")
        try:
            tirados = ignorar_pastas_de_programa(con, unidade_id, programas_achados)
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        log.info("%d pasta(s) de jogo/programa ignoradas (%d arquivo(s) tirados do álbum). Ex.: %s",
                 len(programas_achados), tirados, "; ".join(r for r, _ in programas_achados[:3]))

    # Regra 4: só marca 'ausente' se a pasta ainda existe agora (HD não foi
    # desconectado no meio) e se a varredura não voltou vazia de forma suspeita.
    ausentes = 0
    mensagem = None
    if not os.path.isdir(raiz_bib):
        mensagem = "A pasta sumiu durante a varredura; nada foi marcado como ausente."
    else:
        conhecidos = con.execute(
            "SELECT COUNT(*) FROM arquivos WHERE biblioteca_id = ? AND status != 'ausente'", (biblioteca_id,)
        ).fetchone()[0]
        if encontrados == 0 and conhecidos > 0:
            mensagem = "Nenhum arquivo encontrado, mas a biblioteca tinha arquivos; nada foi marcado como ausente."
        else:
            ausentes = _marcar_ausentes(con, biblioteca_id, varredura_id, pastas_sem_acesso + pastas_puladas)

    con.execute(
        """UPDATE varreduras SET status = 'concluida', concluida_em = ?, encontrados = ?, novos = ?,
               alterados = ?, ausentes = ?, pastas_sem_acesso = ?, mensagem = ? WHERE id = ?""",
        (_agora(), encontrados, novos, alterados, ausentes, len(pastas_sem_acesso), mensagem, varredura_id),
    )
    con.execute("UPDATE bibliotecas SET ultima_varredura = ? WHERE id = ?", (_agora(), biblioteca_id))
    if mensagem:
        log.warning(mensagem)
    if pastas_sem_acesso:
        log.warning("%d pasta(s) sem permissão de leitura foram puladas (ex.: %s). Se tiver fotos nelas, use o "
                    "liberar_pasta.bat.", len(pastas_sem_acesso), "; ".join(exemplos_sem_acesso))
    return {
        "varredura_id": varredura_id, "encontrados": encontrados, "novos": novos,
        "alterados": alterados, "ausentes": ausentes, "pastas_sem_acesso": len(pastas_sem_acesso),
        "mensagem": mensagem, "pastas_de_programa": len(programas_achados),
    }


def motivo_sem_permissao(erro: PermissionError) -> str:
    """O Windows tem dois motivos bem diferentes para não deixar ler um arquivo."""
    if getattr(erro, "winerror", None) in (32, 33):   # outro programa está com o arquivo aberto
        return (f"{SEM_PERMISSAO}: o arquivo está em uso por outro programa (ex.: torrent). "
                "O app tenta de novo na próxima varredura.")
    return (f"{SEM_PERMISSAO}: o Windows negou o acesso (permissões da pasta, comum em backup trazido de "
            "outro PC). Use o liberar_pasta.bat na pasta do app. O app tenta de novo na próxima varredura.")


def _com_prefixo_longo(caminho: str) -> str:
    return caminho if caminho.startswith(caminhos.PREFIXO_LONGO) else caminhos.PREFIXO_LONGO + caminho


def _rel_na_bib(rel_unidade: str, base_rel: str) -> str:
    if not base_rel:
        return rel_unidade
    return rel_unidade[len(base_rel):].lstrip("/")


def _registrar_arquivo(con, unidade_id, biblioteca_id, rel, st, varredura_id, agora) -> str:
    linha = con.execute(
        "SELECT id, tamanho, modificado_em, status, erro FROM arquivos WHERE unidade_id = ? AND caminho_relativo = ?",
        (unidade_id, rel),
    ).fetchone()
    if linha is None:
        con.execute(
            """INSERT INTO arquivos (unidade_id, biblioteca_id, caminho_relativo, tamanho, modificado_em,
                                     status, visto_em, varredura_id)
               VALUES (?, ?, ?, ?, ?, 'pendente', ?, ?)""",
            (unidade_id, biblioteca_id, rel, st.st_size, st.st_mtime, agora, varredura_id),
        )
        return "novo"
    mudou = linha["tamanho"] != st.st_size or abs(linha["modificado_em"] - st.st_mtime) > 0.001
    if mudou:
        con.execute(
            """UPDATE arquivos SET tamanho = ?, modificado_em = ?, status = 'pendente', erro = NULL,
                   visto_em = ?, varredura_id = ?, biblioteca_id = ? WHERE id = ?""",
            (st.st_size, st.st_mtime, agora, varredura_id, biblioteca_id, linha["id"]),
        )
        return "alterado"
    novo_status = "ok" if linha["status"] == "ausente" else linha["status"]
    if linha["status"] == "erro" and erro_passageiro(linha["erro"]):
        novo_status = "pendente"  # erro passageiro (permissão, falha de leitura do disco): tenta de novo
    con.execute(
        "UPDATE arquivos SET status = ?, visto_em = ?, varredura_id = ?, biblioteca_id = ? WHERE id = ?",
        (novo_status, agora, varredura_id, biblioteca_id, linha["id"]),
    )
    return "igual"


def _marcar_ausentes(con, biblioteca_id, varredura_id, pastas_sem_acesso) -> int:
    candidatos = con.execute(
        """SELECT id, caminho_relativo FROM arquivos
           WHERE biblioteca_id = ? AND status != 'ausente' AND (varredura_id IS NULL OR varredura_id != ?)""",
        (biblioteca_id, varredura_id),
    ).fetchall()
    ids = [c["id"] for c in candidatos if not _dentro_de(c["caminho_relativo"], pastas_sem_acesso)]
    con.execute("BEGIN IMMEDIATE")
    try:
        for i in range(0, len(ids), 500):
            lote = ids[i:i + 500]
            con.execute(
                f"UPDATE arquivos SET status = 'ausente' WHERE id IN ({','.join('?' * len(lote))})", lote
            )
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    if ids:
        log.info("%d arquivo(s) não encontrados marcados como ausentes (nenhuma mídia apagada)", len(ids))
    return len(ids)


def _pasta_pulada(raiz_unidade: str, rel: str, cache: dict[str, bool], base_rel: str | None = None,
                  liberadas: list[str] | None = None) -> bool:
    """O vigia segue as mesmas regras da varredura: pastas do sistema/jogos e pastas com a marca
    (".nomedia", ".appfotos-ignorar" — como a do backup organizado) ficam de fora."""
    partes = rel.split("/")[:-1]
    if any(pasta_ignorada(p) for p in partes):
        return True
    for i in range(len(partes), 0, -1):
        pasta = "/".join(partes[:i])
        if pasta not in cache:
            base = caminhos.juntar(raiz_unidade, pasta)
            cache[pasta] = any(os.path.exists(os.path.join(base, m)) for m in MARCAS_IGNORAR)
            dentro_da_bib = base_rel is not None and (
                not base_rel or pasta.casefold().startswith(base_rel.casefold() + "/"))
            if not cache[pasta] and dentro_da_bib:
                # jogo/programa novo (ex.: um jogo baixado agora) também fica de fora, sem esperar a varredura
                try:
                    with os.scandir(base) as it:
                        cache[pasta] = bool(_tipo_de_programa(list(it), pasta, base_rel, liberadas or []))
                except OSError:
                    pass
        if cache[pasta]:
            return True
    return False


def atualizar_caminhos(con, unidade_id: int, raiz_unidade: str, caminhos_abs: list[str]) -> int:
    """Atualiza arquivos específicos (usado quando o Windows avisa de uma mudança)."""
    afetados = 0
    agora = _agora()
    marcadas: dict[str, bool] = {}
    liberadas = _liberadas(con, unidade_id)
    bibliotecas = con.execute(
        "SELECT id, caminho_relativo, padroes_exclusao FROM bibliotecas WHERE unidade_id = ? AND ativa = 1",
        (unidade_id,),
    ).fetchall()
    for c in caminhos_abs:
        rel = caminhos.relativo(raiz_unidade, c)
        if rel is None or not eh_candidato(rel.rsplit("/", 1)[-1]):
            continue
        bib = None
        for b in bibliotecas:
            base = b["caminho_relativo"]
            if not base or rel == base or rel.startswith(base + "/"):
                bib = b
                break
        if bib is None or _pasta_pulada(raiz_unidade, rel, marcadas, bib["caminho_relativo"], liberadas):
            continue
        padroes = json.loads(bib["padroes_exclusao"] or "[]")
        if padroes and _excluido(_rel_na_bib(rel, bib["caminho_relativo"]), padroes):
            continue
        try:
            st = os.stat(c)
        except FileNotFoundError:
            # Sumiu. Só marca ausente se a pasta-mãe ainda existe (HD conectado).
            if os.path.isdir(os.path.dirname(c)):
                cur = con.execute(
                    "UPDATE arquivos SET status = 'ausente' WHERE unidade_id = ? AND caminho_relativo = ? "
                    "AND status != 'ausente'",
                    (unidade_id, rel),
                )
                afetados += cur.rowcount
            continue
        except OSError:
            continue
        if _registrar_arquivo(con, unidade_id, bib["id"], rel, st, None, agora) != "igual":
            afetados += 1
    return afetados


# ======================================================================== PROCESSAR

_ERROS_EXIFTOOL = {
    "file format error": "Não é uma foto/vídeo de verdade: o conteúdo não bate com o nome (arquivo danificado, "
                         "recuperado de forma incompleta ou de outro programa, como jogo)",
    "entire file is binary zeros": "Arquivo danificado: está todo em branco (só zeros)",
    "file is empty": "Arquivo vazio (0 bytes)",
}


def _erro_exiftool(erro: str) -> str:
    """Erro do ExifTool em português claro (o original fica entre parênteses para quem quiser pesquisar)."""
    for chave, texto in _ERROS_EXIFTOOL.items():
        if chave in (erro or "").lower():
            return f"{texto} (ExifTool: {erro})"
    return f"ExifTool: {erro}"


def calcular_hash(caminho: str, parar: threading.Event | None = None) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        while True:
            if parar is not None and parar.is_set():
                raise Interrompido()
            bloco = f.read(4 * 1024 * 1024)
            if not bloco:
                break
            h.update(bloco)
    return h.hexdigest()


def _validar_imagem(caminho: str) -> str | None:
    """Confere se uma imagem suspeita abre de verdade. Devolve o erro ou None."""
    try:
        from PIL import Image

        Image.MAX_IMAGE_PIXELS = 1_000_000_000  # fotos de 200 MP e panorâmicas são legítimas

        with Image.open(caminho) as img:
            img.draft("RGB", (2048, 2048))  # JPEG enorme: lê tudo, mas em escala menor (menos memória)
            img.load()
        return None
    except Exception as erro:  # noqa: BLE001
        return f"Imagem corrompida ou ilegível ({type(erro).__name__})"


def _numero(valor) -> float | None:
    if isinstance(valor, (int, float)):
        return float(valor)
    if isinstance(valor, str):
        texto = valor.strip()
        if ":" in texto:
            try:
                partes = [float(p) for p in texto.split(":")]
            except ValueError:
                return None
            total = 0.0
            for p in partes:
                total = total * 60 + p
            return total
        try:
            return float(texto.split()[0])
        except (ValueError, IndexError):
            return None
    return None


@dataclass
class Analise:
    tipo: str | None = None          # foto | video | None (= não é mídia)
    erro: str | None = None
    campos: dict = field(default_factory=dict)


def analisar(meta: Metadados, caminho_abs: str, rel: str, tamanho: int, st, fuso_padrao: str) -> Analise:
    nome = rel.rsplit("/", 1)[-1]
    if tamanho == 0:
        return Analise(erro="Arquivo vazio (0 bytes)")
    if meta.erro:
        return Analise(erro=_erro_exiftool(meta.erro))

    mime = meta.mime or ""
    formato = (meta.tipo_arquivo or "").upper()
    if mime.startswith("image/") or formato in {"HEIC", "HEIF", "AVIF", "JXL", "DNG"}:
        tipo = "foto"
    elif mime.startswith("video/") or formato in {"MP4", "MOV", "M4V", "MKV", "AVI", "WMV", "M2TS", "MTS", "3GP"}:
        tipo = "video"
    elif extensao(nome) in EXT_RAW and formato:
        tipo = "foto"
    else:
        return Analise(tipo=None, erro=f"Não é foto nem vídeo (conteúdo: {formato or 'desconhecido'})")

    largura = _numero(meta.pegar("File:ImageWidth", "EXIF:ImageWidth", "QuickTime:ImageWidth",
                                 "Matroska:ImageWidth", "RIFF:ImageWidth", "PNG:ImageWidth", "GIF:ImageWidth",
                                 "RIFF:ImageWidth", "QuickTime:SourceImageWidth") or meta.qualquer("ImageWidth"))
    altura = _numero(meta.pegar("File:ImageHeight", "EXIF:ImageHeight", "QuickTime:ImageHeight",
                                "Matroska:ImageHeight", "RIFF:ImageHeight", "PNG:ImageHeight", "GIF:ImageHeight")
                     or meta.qualquer("ImageHeight"))
    aviso = (meta.aviso or "").lower()
    if tipo == "foto" and formato in FORMATOS_VALIDAVEIS and (
        not largura or not altura or "format error" in aviso or "corrupt" in aviso or "truncated" in aviso
    ):
        problema = _validar_imagem(caminho_abs)
        if problema:
            return Analise(erro=problema)

    orientacao = meta.qualquer("Orientation")
    orientacao = int(orientacao) if isinstance(orientacao, (int, float)) else None
    if orientacao in (5, 6, 7, 8) and largura and altura:
        largura, altura = altura, largura
    if tipo == "video" and largura and altura:
        # Vídeo de celular gravado em pé vem "deitado" com uma marca de rotação de 90°/270°.
        rotacao = meta.pegar("Composite:Rotation", "QuickTime:Rotation", "Matroska:Rotation")
        if isinstance(rotacao, (int, float)) and int(rotacao) % 180 == 90:
            largura, altura = altura, largura

    duracao = _numero(meta.pegar("QuickTime:Duration", "Matroska:Duration", "RIFF:Duration", "ASF:Duration",
                                 "M2TS:Duration", "Composite:Duration") or meta.qualquer("Duration"))
    data = resolver_data(meta, nome, data_do_arquivo(st, fuso_padrao), fuso_padrao, eh_video=(tipo == "video"))

    lat = meta.pegar("Composite:GPSLatitude", "EXIF:GPSLatitude", "XMP:GPSLatitude", "QuickTime:GPSLatitude")
    lon = meta.pegar("Composite:GPSLongitude", "EXIF:GPSLongitude", "XMP:GPSLongitude", "QuickTime:GPSLongitude")
    lat = float(lat) if isinstance(lat, (int, float)) else None
    lon = float(lon) if isinstance(lon, (int, float)) else None
    if lat is not None and lon is not None and (abs(lat) > 90 or abs(lon) > 180 or (lat == 0 and lon == 0)):
        lat = lon = None

    marca = meta.qualquer("Make")
    modelo = meta.qualquer("Model")
    software = meta.qualquer("Software")
    id_conteudo = meta.pegar("MakerNotes:ContentIdentifier", "QuickTime:ContentIdentifier") or meta.qualquer(
        "ContentIdentifier")
    return Analise(
        tipo=tipo,
        campos={
            "tipo": tipo,
            "mime": mime or None,
            "formato": formato or None,
            "tamanho": tamanho,
            "largura": int(largura) if largura else None,
            "altura": int(altura) if altura else None,
            "orientacao": orientacao,
            "duracao_ms": int(duracao * 1000) if duracao and tipo == "video" else None,
            "data_local": data.local_iso(),
            "data_utc": data.utc_iso(),
            "fuso": data.fuso,
            "origem_data": data.origem,
            "confianca_data": data.confianca,
            "precisao_data": data.precisao,
            "origem": classificar_origem(meta, nome, rel),
            "latitude": lat,
            "longitude": lon,
            "camera_marca": str(marca).strip() if marca else None,
            "camera_modelo": str(modelo).strip() if modelo else None,
            "software": str(software).strip()[:200] if software else None,
            "nome_original": nome,
            "id_conteudo": str(id_conteudo) if id_conteudo else None,
            "versao_leitura": VERSAO_LEITURA,
            "video_status": "pendente" if tipo == "video" else "nao_se_aplica",
        },
    )


_CAMPOS_TECNICOS = ("tipo", "mime", "formato", "tamanho", "largura", "altura", "orientacao", "duracao_ms",
                    "latitude", "longitude", "camera_marca", "camera_modelo", "software", "id_conteudo",
                    "versao_leitura")
_CAMPOS_DATA = ("data_local", "data_utc", "fuso", "origem_data", "confianca_data", "precisao_data")


def _gravar_midia(con, hash_: str, campos: dict) -> int:
    existente = con.execute("SELECT id, origem_data FROM midias WHERE hash = ?", (hash_,)).fetchone()
    if existente is None:
        colunas = ["hash", *campos.keys()]
        cur = con.execute(
            f"INSERT INTO midias ({', '.join(colunas)}) VALUES ({', '.join('?' * len(colunas))})",
            [hash_, *campos.values()],
        )
        return cur.lastrowid
    # Mídia já conhecida (cópia ou arquivo movido): mantém tudo o que o usuário
    # organizou. Só atualiza dados técnicos, e a data apenas se não foi corrigida à mão.
    atualizar = {k: campos[k] for k in _CAMPOS_TECNICOS if k in campos}
    if existente["origem_data"] != "manual":
        atual = con.execute("SELECT confianca_data FROM midias WHERE id = ?", (existente["id"],)).fetchone()
        if campos.get("confianca_data", 0) > (atual["confianca_data"] or 0):
            atualizar.update({k: campos[k] for k in _CAMPOS_DATA})
    if atualizar:
        sets = ", ".join(f"{k} = ?" for k in atualizar)
        con.execute(
            f"UPDATE midias SET {sets}, atualizada_em = datetime('now','localtime') WHERE id = ?",
            [*atualizar.values(), existente["id"]],
        )
    return existente["id"]


def processar_pendentes(
    con: sqlite3.Connection,
    exiftool: ExifTool,
    raizes_conectadas: dict[int, str],
    fuso_padrao: str = "America/Sao_Paulo",
    progresso: Progresso | None = None,
    parar: threading.Event | None = None,
    limite: int | None = None,
    quais: str = "tudo",
) -> dict:
    """Fase 2 (v0.10.1): fotos antes dos vídeos, e sempre do arquivo mais leve para o mais pesado.
    quais: "tudo", "fotos" ou "videos". raizes_conectadas: {unidade_id: raiz} das unidades ligadas agora."""
    progresso = progresso or Progresso()
    parar = parar or threading.Event()
    if not raizes_conectadas:
        return {"processados": 0, "erros": 0}

    marcas = ",".join("?" * len(raizes_conectadas))
    ordem = sorted((extensao(r[1]) in EXT_VIDEOS, r[2] or 0, r[0]) for r in con.execute(
        f"SELECT id, caminho_relativo, tamanho FROM arquivos WHERE status = 'pendente' AND unidade_id IN ({marcas})",
        list(raizes_conectadas)))
    if quais != "tudo":
        ordem = [o for o in ordem if o[0] == (quais == "videos")]
    total, feitos_ate = len(ordem), 0
    limites_video = {r["id"]: r["ignorar_videos_min"] for r in con.execute(
        "SELECT id, ignorar_videos_min FROM bibliotecas WHERE ignorar_videos_min > 0")}
    seriais = {r[0]: r[1] for r in con.execute("SELECT id, serial FROM unidades")}
    progresso.fase = "processando"
    progresso.total = total
    progresso.feitos = 0
    progresso.erros = 0
    processados = erros = lembrados = 0

    while not parar.is_set():
        if limite is not None and processados >= limite:
            break
        if feitos_ate >= total:
            break
        # Vídeos em lotes pequenos: parar no meio não perde horas de leitura.
        tamanho_lote = 4 if ordem[feitos_ate][0] else LOTE_PROCESSAMENTO
        ids = [o[2] for o in ordem[feitos_ate:feitos_ate + tamanho_lote]]
        feitos_ate += len(ids)
        achados = {r["id"]: r for r in con.execute(
            f"""SELECT id, unidade_id, biblioteca_id, caminho_relativo, tamanho FROM arquivos
                WHERE status = 'pendente' AND id IN ({",".join("?" * len(ids))})""", ids)}
        lote = [achados[i] for i in ids if i in achados]
        if not lote:
            continue

        preparados = []
        for a in lote:
            caminho_abs = caminhos.juntar(raizes_conectadas[a["unidade_id"]], a["caminho_relativo"])
            progresso.atual = a["caminho_relativo"]
            try:
                st = _ler_com_paciencia(caminho_abs)
                # Memória dos HDs: este arquivo já passou pelo app (mesmo caminho, tamanho e data) e a foto
                # continua guardada -> não precisa ler tudo de novo (resumo, metadados, miniaturas, IA).
                antes = _lembrar(con, seriais, a, st)
                if antes is not None:
                    preparados.append((a, caminho_abs, st, None, ("lembrado", antes)))
                    lembrados += 1
                    continue
                h = None
                for tentativa in range(3):
                    try:
                        h = calcular_hash(caminho_abs, parar) if st.st_size > 0 else None
                        break
                    except (Interrompido, FileNotFoundError, PermissionError):
                        raise
                    except OSError:
                        if tentativa == 2:
                            raise
                        time.sleep(1.5 * (tentativa + 1))
                preparados.append((a, caminho_abs, st, h, None))
            except Interrompido:
                raise
            except FileNotFoundError:
                preparados.append((a, caminho_abs, None, None, "sumiu"))
            except PermissionError as erro:
                preparados.append((a, caminho_abs, None, None, motivo_sem_permissao(erro)))
            except OSError as erro:
                preparados.append((a, caminho_abs, None, None, f"{FALHA_LEITURA}: {erro}"))

        para_ler = [p[1] for p in preparados if p[3] is not None and not isinstance(p[4], tuple)]
        metas = exiftool.ler(para_ler) if para_ler else {}

        con.execute("BEGIN IMMEDIATE")
        try:
            for a, caminho_abs, st, h, problema in preparados:
                if isinstance(problema, tuple):          # lembrado: liga direto na mídia que já existe
                    midia_id, status, motivo = problema[1]
                    con.execute("""UPDATE arquivos SET midia_id = ?, status = ?, erro = ?, tamanho = ?,
                                   modificado_em = ? WHERE id = ?""",
                                (midia_id, status, motivo, st.st_size, st.st_mtime, a["id"]))
                    con.execute("DELETE FROM memoria_arquivos WHERE serial = ? AND caminho_relativo = ?",
                                (seriais.get(a["unidade_id"]), a["caminho_relativo"]))
                    if status == "ok":
                        processados += 1
                    continue
                if problema == "sumiu":
                    con.execute("UPDATE arquivos SET status = 'ausente' WHERE id = ?", (a["id"],))
                    continue
                if problema:
                    _marcar_erro(con, a["id"], problema)
                    erros += 1
                    continue
                if h is None:
                    _marcar_erro(con, a["id"], "Arquivo vazio (0 bytes)")
                    erros += 1
                    continue
                analise = analisar(metas.get(caminho_abs, Metadados()), caminho_abs, a["caminho_relativo"],
                                   st.st_size, st, fuso_padrao)
                if analise.erro and analise.tipo is None and not analise.erro.startswith("Não é foto"):
                    _marcar_erro(con, a["id"], analise.erro)
                    erros += 1
                    continue
                if analise.tipo is None:
                    con.execute("UPDATE arquivos SET status = 'ignorado', erro = ? WHERE id = ?",
                                (analise.erro, a["id"]))
                    continue
                limite_min = limites_video.get(a["biblioteca_id"])
                if (limite_min and analise.tipo == "video"
                        and (analise.campos.get("duracao_ms") or 0) > limite_min * 60_000):
                    con.execute("UPDATE arquivos SET status = 'ignorado', erro = ?, midia_id = NULL WHERE id = ?",
                                (f"{VIDEO_LONGO_IGNORADO} (mais de {limite_min:g} min)", a["id"]))
                    continue
                midia_id = _gravar_midia(con, h, analise.campos)
                con.execute(
                    """UPDATE arquivos SET midia_id = ?, status = 'ok', erro = NULL, tamanho = ?, modificado_em = ?
                       WHERE id = ?""",
                    (midia_id, st.st_size, st.st_mtime, a["id"]),
                )
                processados += 1
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        progresso.feitos = processados + erros
        progresso.erros = erros

    resolvidos = limpar_movidos(con)
    r = {"processados": processados, "erros": erros, "movidos_resolvidos": resolvidos}
    if lembrados:
        r["lembrados"] = lembrados          # vieram da memória dos HDs, sem ler o arquivo de novo
    return r


def _lembrar(con, seriais: dict, a, st):
    """O que o app já sabia deste arquivo (pasta ou HD que saiu do álbum e voltou), se nada mudou nele:
    (midia_id, 'ok', None) ou (None, 'ignorado', motivo). None = não lembra (lê normalmente)."""
    try:
        r = con.execute(
            """SELECT ma.midia_id, ma.status, ma.erro FROM memoria_arquivos ma
               WHERE ma.serial = ? AND ma.caminho_relativo = ? AND ma.tamanho = ? AND abs(ma.modificado_em - ?) < 0.001
                 AND (ma.status = 'ignorado' OR EXISTS (SELECT 1 FROM midias m WHERE m.id = ma.midia_id))""",
            (seriais.get(a["unidade_id"]), a["caminho_relativo"], st.st_size, st.st_mtime)).fetchone()
    except sqlite3.OperationalError:         # banco antigo, sem a tabela
        return None
    return tuple(r) if r else None


def _marcar_erro(con, arquivo_id: int, mensagem: str) -> None:
    con.execute("UPDATE arquivos SET status = 'erro', erro = ? WHERE id = ?", (mensagem[:500], arquivo_id))


def limpar_movidos(con: sqlite3.Connection) -> int:
    """Arquivo 'ausente' cuja mídia continua existindo em outro caminho = foi movido/renomeado.
    Remove só o REGISTRO antigo do caminho (nada no disco e nada da mídia)."""
    cur = con.execute(
        """DELETE FROM arquivos
           WHERE status = 'ausente' AND midia_id IS NOT NULL
             AND EXISTS (SELECT 1 FROM arquivos a2 WHERE a2.midia_id = arquivos.midia_id
                         AND a2.status = 'ok' AND a2.id != arquivos.id)"""
    )
    return cur.rowcount
