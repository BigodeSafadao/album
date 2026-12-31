"""Tela de carregamento: aparece NA HORA do clique no ícone, enquanto o motor pesado liga.

O motor (FastAPI, IA, banco) leva alguns segundos para carregar. Este servidorzinho usa só a biblioteca padrão do
Python (liga em milissegundos), na MESMA porta do app: a janela já abre no endereço certo, mostra a tela bonita e,
quando o motor de verdade assume a porta, a própria tela percebe (/api/saude responde) e abre o app.
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PASTA = Path(__file__).parent


class _Tela(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"        # cada pedido fecha a conexão: a porta fica livre logo para o motor
    html = b""
    icone = b""

    def do_GET(self):  # noqa: N802 (nome do http.server)
        if self.path.startswith("/api/saude"):
            corpo, tipo, codigo = b'{"carregando": true}', "application/json", 503
        elif self.path.startswith("/carregando-icone.svg"):
            corpo, tipo, codigo = self.icone, "image/svg+xml", 200
        elif self.path.startswith("/api/") or self.path.startswith("/web/"):
            corpo, tipo, codigo = b"", "text/plain", 503
        else:
            corpo, tipo, codigo = self.html, "text/html; charset=utf-8", 200
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *_args):      # silêncio (sem janela preta não há onde escrever)
        pass


class TelaDeCarregamento:
    def __init__(self, porta: int, versao: str):
        html = (PASTA / "carregando.html").read_text(encoding="utf-8").replace("VERSAO", f"versão {versao}")
        icone = PASTA / "web" / "icone.svg"
        _Tela.html = html.encode("utf-8")
        _Tela.icone = icone.read_bytes() if icone.is_file() else b""
        self.servidor = ThreadingHTTPServer(("127.0.0.1", porta), _Tela)
        self.servidor.daemon_threads = True
        self.fio = threading.Thread(target=self.servidor.serve_forever, kwargs={"poll_interval": 0.1},
                                    name="tela-carregando", daemon=True)
        self.fio.start()

    def fechar(self) -> None:
        """Solta a porta para o motor de verdade."""
        self.servidor.shutdown()
        self.servidor.server_close()
