"""Onde o app guarda as coisas dele (Regra 6).

Tudo o que é do app fica numa pasta só:
    %LOCALAPPDATA%\\AppFotos\\
        banco\\galeria.db      -> o banco de dados (álbuns, datas, rostos...)
        backups\\              -> cópias automáticas do banco
        logs\\                 -> registro do que aconteceu
        configuracoes.json

As miniaturas ficam numa pasta separada (por padrão dentro da mesma pasta,
mas podem ir para outro HD). Elas podem ser apagadas a qualquer momento:
o app refaz tudo a partir dos originais.

Para testes, a variável de ambiente APPFOTOS_DADOS troca a pasta inteira.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from galeria import PASTA_DADOS


def _pasta_padrao() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / PASTA_DADOS
    return Path.home() / ".local" / "share" / PASTA_DADOS


@dataclass(frozen=True)
class Pastas:
    raiz: Path

    @property
    def banco(self) -> Path:
        return self.raiz / "banco"

    @property
    def arquivo_banco(self) -> Path:
        return self.banco / "galeria.db"

    @property
    def backups(self) -> Path:
        return self.raiz / "backups"

    @property
    def logs(self) -> Path:
        return self.raiz / "logs"

    @property
    def arquivo_config(self) -> Path:
        return self.raiz / "configuracoes.json"

    @property
    def musicas(self) -> Path:
        """Músicas próprias para as apresentações (opcional: vazia = música suave gerada pelo app)."""
        return self.raiz / "musicas"

    @property
    def miniaturas(self) -> Path:
        destino = carregar_config(self).get("pasta_miniaturas")
        return Path(destino) if destino else self.raiz / "miniaturas"

    def criar(self) -> None:
        for p in (self.raiz, self.banco, self.backups, self.logs, self.miniaturas, self.musicas):
            p.mkdir(parents=True, exist_ok=True)


def obter_pastas() -> Pastas:
    personalizada = os.environ.get("APPFOTOS_DADOS")
    return Pastas(Path(personalizada) if personalizada else _pasta_padrao())


CONFIG_PADRAO: dict = {
    "porta": 8765,
    "pasta_miniaturas": None,
    "backups_para_manter": 15,
    "fuso_padrao": "America/Sao_Paulo",
    # Miniaturas e conversão de vídeo esperam enquanto houver jogo/vídeo em tela cheia.
    "pausar_em_tela_cheia": True,
    # Quantas miniaturas gerar ao mesmo tempo (None = metade dos núcleos, até 4).
    "trabalhadores_miniaturas": None,
    # Vídeos que o navegador não toca só ganham cópia automática até este tamanho
    # (evita encher o disco com cópias de filmes e episódios).
    "converter_videos_ate_minutos": 10,
    # Lixeira do app: depois de N dias, o arquivo vai sozinho para a Lixeira do Windows (0 = nunca).
    "lixeira_dias": 30,
    # Etapa 7 (Regra 13): a IA começa desligada. Modelos em D:\AppFotos\modelos (ou na pasta escolhida).
    "ia_ligada": False,
    "pasta_modelos": "",
    "ia_placa": True,
    "ia_rostos": True,        # Etapa 7.2: achar os rostos e juntar por pessoa
    "ia_reforco": None,       # v0.13.0: modelo grande da busca (None = liga sozinho em PC com 14 GB de memória ou mais)
    "ia_sozinha": True,       # v0.13.0: a IA junta sozinha as pessoas repetidas de que tem certeza (e anota)
    "segundo_plano": True,    # v0.13.0: fechar a janela deixa o app rodando, com o ícone perto do relógio
    "abrir_com_windows": False,
    "aprimorar_auto": False,    # v0.16.0: com a janela fechada, aprimorar as fotos aos poucos (desligado de fábrica)
    "privacidade": True,        # v0.18.0: separar as fotos íntimas do que o app mostra sozinho
    "com_jogo": "parar",        # v0.17.1: jogo ou programa pesado aberto: "parar" ou "continuar" trabalhando
    "desempenho": "auto",       # v0.16.0: auto, leve, medio ou forca
    "aprimorar_gb": 20,         # quanto espaço elas podem ocupar
    "ia_texto": True,         # Etapa 7.3: ler o texto dentro das fotos (prints, documentos)
}


def carregar_config(pastas: Pastas) -> dict:
    config = dict(CONFIG_PADRAO)
    try:
        with open(pastas.arquivo_config, encoding="utf-8") as f:
            config.update(json.load(f))
    except FileNotFoundError:
        pass
    except (json.JSONDecodeError, OSError):
        # Arquivo de configuração estragado não pode impedir o app de abrir.
        pass
    return config


def salvar_config(pastas: Pastas, config: dict) -> None:
    pastas.raiz.mkdir(parents=True, exist_ok=True)
    temporario = pastas.arquivo_config.with_suffix(".tmp")
    with open(temporario, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
    os.replace(temporario, pastas.arquivo_config)
