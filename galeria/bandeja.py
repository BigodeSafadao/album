"""v0.13.0 — O ícone do Álbum perto do relógio do Windows.

Fechar a janela (×) não fecha mais o app: o motor continua lendo as fotos e o ícone fica ali. Clicar nele abre a janela
de novo; com o botão direito dá para pausar ou sair de verdade. Usa a biblioteca pystray; se ela faltar, o app volta a
se comportar como antes (fechar a janela desliga o motor).
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

log = logging.getLogger(__name__)


class Bandeja:
    def __init__(self, nome: str, icone: Path, abrir, sair, situacao=None, pausado=None, pausar=None, com_jogo=None, mudar_com_jogo=None):
        """abrir/sair: funções sem argumento. situacao(): texto curto. pausado(): bool. pausar(bool)."""
        self.nome, self.icone, self.abrir, self.sair = nome, icone, abrir, sair
        self.situacao = situacao or (lambda: "")
        self.pausado = pausado or (lambda: False)
        self.pausar = pausar or (lambda _sim: None)
        self.com_jogo, self.mudar_com_jogo = com_jogo or (lambda: False), mudar_com_jogo
        self.icon = None
        self.viva = False

    def ligar(self) -> bool:
        """True se o ícone apareceu."""
        try:
            import pystray
            from PIL import Image
            with Image.open(self.icone) as img:
                figura = img.convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
            seguro = self._seguro
            menu = pystray.Menu(
                pystray.MenuItem(f"Abrir o {self.nome}", seguro(self.abrir), default=True),
                pystray.MenuItem(lambda _i: self._texto(), None, enabled=False),
                pystray.MenuItem(lambda _i: "Continuar o trabalho" if self.pausado() else "Pausar o trabalho",
                                 seguro(lambda: self.pausar(not self.pausado()))),
                *([pystray.MenuItem("Trabalhar mesmo com jogo aberto", seguro(lambda: self.mudar_com_jogo(not self.com_jogo())),
                                    checked=lambda _i: bool(self.com_jogo()))] if self.mudar_com_jogo else []),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Sair (fechar de verdade)", seguro(self.sair)))
            self.icon = pystray.Icon("album", figura, self.nome, menu)
            apareceu = threading.Event()

            def pronto(icon):
                icon.visible = True
                self.viva = True
                apareceu.set()

            def rodar():
                try:
                    self.icon.run(setup=pronto)
                except Exception:  # noqa: BLE001
                    log.warning("O ícone perto do relógio parou", exc_info=True)
                finally:
                    self.viva = False
                    apareceu.set()
            threading.Thread(target=rodar, name="bandeja", daemon=True).start()
            apareceu.wait(10)
            if self.viva:
                threading.Thread(target=self._atualizar, name="bandeja-texto", daemon=True).start()
            return self.viva
        except Exception:  # noqa: BLE001 (sem pystray, sem área de trabalho...)
            log.warning("Sem ícone perto do relógio: fechar a janela vai desligar o app", exc_info=True)
            return False

    @staticmethod
    def _seguro(funcao):
        def chamar(*_args):
            # Fora da linha do menu, para o ícone nunca travar.
            def fazer():
                try:
                    funcao()
                except Exception:  # noqa: BLE001
                    log.exception("Falha no menu do ícone")
            threading.Thread(target=fazer, daemon=True).start()
        return chamar

    def _texto(self) -> str:
        try:
            return self.situacao() or "Tudo em dia"
        except Exception:  # noqa: BLE001
            return self.nome

    def _atualizar(self) -> None:
        """O texto que aparece ao passar o mouse acompanha o que o app está fazendo."""
        import time
        antes = None
        while self.viva:
            agora = f"{self.nome} — {self._texto()}"[:120]
            if agora != antes:
                try:
                    self.icon.title = agora
                    self.icon.update_menu()
                    antes = agora
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(5)

    def avisar(self, texto: str) -> None:
        if self.viva:
            try:
                self.icon.notify(texto, self.nome)
            except Exception:  # noqa: BLE001
                log.debug("aviso do ícone falhou", exc_info=True)

    def desligar(self) -> None:
        if self.icon is not None and self.viva:
            self.viva = False
            try:
                self.icon.stop()
            except Exception:  # noqa: BLE001
                pass


FASES = {"varrendo": "Procurando arquivos", "processando": "Lendo fotos e vídeos", "miniaturas": "Gerando miniaturas",
         "videos": "Preparando vídeos", "relendo": "Relendo informações", "aguardando": "Dando a vez a outro programa",
         "ia": "IA entendendo as fotos", "reforco": "IA reforçada lendo as fotos", "rostos": "IA procurando rostos",
         "texto": "IA lendo textos", "detalhes": "IA olhando os detalhes", "de_perto": "IA procurando rostos de perto",
         "iguais": "Procurando fotos quase iguais", "pausado": "Pausado"}


def situacao_do_motor(motor) -> str:
    p = motor.progresso
    if motor.pausado.is_set():
        return "Pausado"
    texto = FASES.get(p.fase, "")
    if texto and p.total and p.feitos:
        texto += f": {min(100, int(p.feitos / p.total * 100))}%"
    return texto
