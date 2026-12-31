"""v0.9.0: atualização pela internet — procurar, baixar, conferir, trocar, reabrir e voltar se der errado."""

from __future__ import annotations

import hashlib
import http.server
import json
import socket
import subprocess
import sys
import textwrap
import threading
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from galeria import atualizacao, reiniciar
from galeria.servidor import criar_app


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _manifesto(raiz: Path) -> None:
    linhas = [f"{_sha(p)}  {p.relative_to(raiz).as_posix()}" for p in sorted(raiz.rglob("*"))
              if p.is_file() and p.name != "MANIFESTO.txt" and "__pycache__" not in p.parts]
    (raiz / "MANIFESTO.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8")


def _porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


FALSO_MAIN = '''
import http.server, json, pathlib, sys
from galeria import __version__
raiz = pathlib.Path(__file__).resolve().parent.parent
if (raiz / "QUEBRADO").exists():
    sys.exit(3)
porta = int((raiz / "porta.txt").read_text())
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        corpo = json.dumps({"app": "Álbum", "versao": __version__}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(corpo))); self.end_headers()
        self.wfile.write(corpo)
    def log_message(self, *a): pass
srv = http.server.HTTPServer(("127.0.0.1", porta), H)
srv.timeout = 0.5
import time
fim = time.time() + 30
while time.time() < fim and not (raiz / "PARAR").exists():
    srv.handle_request()
'''


def _projeto(raiz: Path, versao: str, extra: dict[str, str] | None = None, porta: int = 0) -> Path:
    """Um "app" de mentira: galeria/__init__.py com a versão e um __main__ que responde /api/saude."""
    (raiz / "galeria").mkdir(parents=True, exist_ok=True)
    (raiz / "galeria" / "__init__.py").write_text(f'NOME_APP = "Álbum"\n__version__ = "{versao}"\n', encoding="utf-8")
    (raiz / "galeria" / "__main__.py").write_text(FALSO_MAIN, encoding="utf-8")
    (raiz / "requirements.txt").write_text("# nada\n", encoding="utf-8")
    for rel, texto in (extra or {}).items():
        (raiz / rel).parent.mkdir(parents=True, exist_ok=True)
        (raiz / rel).write_text(texto, encoding="utf-8")
    _manifesto(raiz)
    (raiz / "porta.txt").write_text(str(porta))           # fora do manifesto (como configurações)
    return raiz


def _zip(origem: Path, destino: Path, topo: str, estragar: str | None = None, intruso: bool = False) -> Path:
    with zipfile.ZipFile(destino, "w") as z:
        for p in sorted(origem.rglob("*")):
            if p.is_file() and p.name != "porta.txt":
                dados = p.read_bytes()
                rel = p.relative_to(origem).as_posix()
                if rel == estragar:
                    dados += b"#estragado"
                z.writestr(f"{topo}/{rel}", dados)
        if intruso:
            z.writestr(f"{topo}/../fora.txt", b"nao")
            z.writestr(f"{topo}/.venv/x.txt", b"nao")
    return destino


class Servidor:
    """Faz o papel do GitHub: versao.json e o .zip da versão."""

    def __init__(self, pasta: Path):
        pasta_ = pasta

        class H(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=str(pasta_), **k)

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def fechar(self):
        self.srv.shutdown()


@pytest.fixture
def github(tmp_path):
    pasta = tmp_path / "github"
    pasta.mkdir()
    s = Servidor(pasta)
    s.pasta = pasta
    yield s
    s.fechar()


def _publicar(github, versao: str, origem: Path, **kw) -> None:
    _zip(origem, github.pasta / f"v{versao}.zip", f"album-{versao}", **kw)
    (github.pasta / "versao.json").write_text(json.dumps({
        "versao": versao, "tag": f"v{versao}", "data": "2027-01-01", "notas": ["Coisa nova", "Correção"],
        "pacote": f"{github.url}/v{versao}.zip"}), encoding="utf-8")


def test_comparar_versoes():
    assert atualizacao.mais_nova("0.10.0", "0.9.9")
    assert atualizacao.mais_nova("v1.0", "0.99.1")
    assert not atualizacao.mais_nova("0.9.0", "0.9.0")
    assert not atualizacao.mais_nova("0.8.9", "0.9.0")
    assert atualizacao.mais_nova("0.9.1", "0.9.0")


def test_caminhos_perigosos_nao_entram():
    for rel in ["../x", "/etc/passwd", "C:/Windows/x", ".venv/lib.py", "modelos/a.onnx", ".git/config", ""]:
        assert not atualizacao.caminho_seguro(rel), rel
    assert atualizacao.caminho_seguro("galeria/servidor.py")


def test_procurar_avisa_so_quando_e_mais_nova(pastas, github, tmp_path):
    nova = _projeto(tmp_path / "nova", "0.9.1")
    _publicar(github, "0.9.1", nova)
    at = atualizacao.Atualizador(pastas, {"atualizacao_fonte": github.url}, versao="0.9.0")
    e = at.procurar()
    assert e["nova"]["versao"] == "0.9.1" and e["nova"]["notas"] == ["Coisa nova", "Correção"]
    assert at.procurar()["erro"] is None
    mesma = atualizacao.Atualizador(pastas, {"atualizacao_fonte": github.url}, versao="0.9.1")
    assert mesma.procurar()["nova"] is None
    mais_nova = atualizacao.Atualizador(pastas, {"atualizacao_fonte": github.url}, versao="1.0.0")
    assert mais_nova.procurar()["nova"] is None


def test_sem_internet_nao_e_erro_grave(pastas):
    at = atualizacao.Atualizador(pastas, {"atualizacao_fonte": f"http://127.0.0.1:{_porta_livre()}"}, versao="0.9.0")
    e = at.procurar()
    assert e["nova"] is None and e["estado"] == "parado" and "GitHub" in e["erro"]


def test_endereco_estranho_e_recusado(pastas):
    at = atualizacao.Atualizador(pastas, {}, versao="0.9.0")
    with pytest.raises(atualizacao.FalhaAtualizacao):
        at._abrir("https://exemplo-malicioso.com/x.zip")
    with pytest.raises(atualizacao.FalhaAtualizacao):          # 127.0.0.1 só com a fonte de teste configurada
        at._abrir("http://127.0.0.1:1/x.zip")


def test_preparar_confere_cada_arquivo(pastas, github, tmp_path):
    atual = _projeto(tmp_path / "instalado", "0.9.0", {"galeria/velho.py": "x = 1\n", "docs/a.md": "a\n"})
    nova = _projeto(tmp_path / "nova", "0.9.1", {"galeria/novo.py": "y = 2\n", "docs/a.md": "b\n"})
    _publicar(github, "0.9.1", nova, intruso=True)
    at = atualizacao.Atualizador(pastas, {"atualizacao_fonte": github.url}, projeto=atual, versao="0.9.0")
    plano = at.preparar(at.procurar()["nova"])
    assert "galeria/novo.py" in plano["copiar"] and "MANIFESTO.txt" in plano["copiar"]
    assert "docs/a.md" in plano["copiar"] and "galeria/__main__.py" not in plano["copiar"]   # igual: não troca
    assert plano["apagar"] == ["galeria/velho.py"]
    novo = Path(plano["novo"])
    assert not (novo / ".venv").exists() and not (novo.parent / "fora.txt").exists()   # o intruso ficou de fora
    # Nada foi trocado ainda no app instalado
    assert (atual / "galeria" / "velho.py").exists() and "0.9.0" in (atual / "galeria" / "__init__.py").read_text()


def test_arquivo_estragado_no_download_nao_instala(pastas, github, tmp_path):
    atual = _projeto(tmp_path / "instalado", "0.9.0")
    nova = _projeto(tmp_path / "nova", "0.9.1", {"galeria/novo.py": "y = 2\n"})
    _publicar(github, "0.9.1", nova, estragar="galeria/novo.py")
    at = atualizacao.Atualizador(pastas, {"atualizacao_fonte": github.url}, projeto=atual, versao="0.9.0")
    with pytest.raises(atualizacao.FalhaAtualizacao, match="estragados"):
        at.preparar(at.procurar()["nova"])


def test_versao_do_pacote_tem_que_bater(pastas, github, tmp_path):
    atual = _projeto(tmp_path / "instalado", "0.9.0")
    nova = _projeto(tmp_path / "nova", "0.9.0")                  # o versao.json diz 0.9.1, mas o pacote é 0.9.0
    _publicar(github, "0.9.1", nova)
    at = atualizacao.Atualizador(pastas, {"atualizacao_fonte": github.url}, projeto=atual, versao="0.9.0")
    with pytest.raises(atualizacao.FalhaAtualizacao, match="não confere"):
        at.preparar(at.procurar()["nova"])


def _rodar_ajudante(pastas, github, tmp_path, quebrar: bool):
    porta = _porta_livre()
    atual = _projeto(tmp_path / "instalado", "0.9.0", {"galeria/velho.py": "x = 1\n"}, porta=porta)
    nova = _projeto(tmp_path / "nova", "0.9.1", {"galeria/novo.py": "y = 2\n"}, porta=porta)
    _publicar(github, "0.9.1", nova)
    at = atualizacao.Atualizador(pastas, {"atualizacao_fonte": github.url}, projeto=atual, versao="0.9.0")
    plano = at.preparar(at.procurar()["nova"])
    morto = subprocess.Popen([sys.executable, "-c", "pass"])
    morto.wait()
    plano.update(pid=morto.pid, python=sys.executable, porta=porta)
    if quebrar:                                                   # a versão nova não liga
        init = Path(plano["novo"]) / "galeria" / "__init__.py"
        init.write_text(init.read_text(encoding="utf-8") + "raise SystemExit(3)\n", encoding="utf-8")
    arquivo = tmp_path / "plano.json"
    arquivo.write_text(json.dumps(plano), encoding="utf-8")
    codigo = reiniciar.main(str(arquivo))
    rodando = reiniciar.versao_rodando(porta)
    return atual, plano, codigo, rodando


def test_ajudante_troca_e_reabre_na_versao_nova(pastas, github, tmp_path, monkeypatch):
    monkeypatch.setattr(reiniciar, "ESPERA_ABRIR_S", 25)
    atual, plano, codigo, rodando = _rodar_ajudante(pastas, github, tmp_path, quebrar=False)
    (atual / "PARAR").write_text("")
    assert codigo == 0 and rodando == "0.9.1"
    assert '"0.9.1"' in (atual / "galeria" / "__init__.py").read_text()
    assert (atual / "galeria" / "novo.py").exists() and not (atual / "galeria" / "velho.py").exists()
    assert (atual / "porta.txt").exists()                          # o que não é do app fica
    r = json.loads(Path(plano["resultado"]).read_text(encoding="utf-8"))
    assert r["ok"] and r["de"] == "0.9.0" and r["para"] == "0.9.1" and r["notas"] == ["Coisa nova", "Correção"]
    assert (Path(plano["anterior"]) / "galeria" / "velho.py").exists()    # cópia da versão de antes guardada
    # O app mostra o resultado uma vez
    at = atualizacao.Atualizador(pastas, {}, versao="0.9.1")
    assert at.publico()["resultado"]["ok"]
    at.resultado_visto()
    assert atualizacao.Atualizador(pastas, {}, versao="0.9.1").publico()["resultado"] is None


def test_versao_nova_que_nao_liga_volta_a_antiga(pastas, github, tmp_path, monkeypatch):
    monkeypatch.setattr(reiniciar, "ESPERA_ABRIR_S", 25)
    atual, plano, codigo, rodando = _rodar_ajudante(pastas, github, tmp_path, quebrar=True)
    assert codigo == 1
    assert '"0.9.0"' in (atual / "galeria" / "__init__.py").read_text()
    assert (atual / "galeria" / "velho.py").exists() and not (atual / "galeria" / "novo.py").exists()
    assert atualizacao.ler_manifesto(atual / "MANIFESTO.txt") == {
        rel: _sha(atual / rel) for rel in atualizacao.ler_manifesto(atual / "MANIFESTO.txt")}
    r = json.loads(Path(plano["resultado"]).read_text(encoding="utf-8"))
    assert not r["ok"] and "fechou ao abrir" in r["motivo"]
    for _ in range(20):                                             # a versão antiga foi reaberta
        if reiniciar.versao_rodando(plano["porta"]) == "0.9.0":
            break
        time.sleep(0.3)
    assert reiniciar.versao_rodando(plano["porta"]) == "0.9.0"
    (atual / "PARAR").write_text("")


def test_api_da_atualizacao(pastas, unidade_teste, github, tmp_path):
    nova = _projeto(tmp_path / "nova", "99.0.0")
    _publicar(github, "99.0.0", nova)
    pastas.arquivo_config.write_text(json.dumps({"atualizacao_fonte": github.url}), encoding="utf-8")
    app = criar_app(pastas, detector=unidade_teste, iniciar_motor=False)
    with TestClient(app) as c:
        e = c.get("/api/atualizacao").json()
        assert e["nova"] is None and e["automatico"] is True and e["repositorio"].startswith("https://github.com/")
        assert c.post("/api/atualizacao/instalar").status_code == 409          # ainda não procurou
        assert c.post("/api/atualizacao/procurar").json()["nova"]["versao"] == "99.0.0"
        r = c.post("/api/atualizacao/instalar")                                  # sem o motor de verdade: não reinicia
        assert r.status_code == 409 and "atalho" in r.json()["detail"]
        assert c.post("/api/atualizacao/automatica", json={"ligado": False}).json()["automatico"] is False
        assert json.loads(pastas.arquivo_config.read_text(encoding="utf-8"))["atualizacao_automatica"] is False
        assert c.post("/api/atualizacao/resultado-visto").json() == {"ok": True}


def test_ajudante_so_usa_a_biblioteca_padrao():
    """O ajudante roda fora do app (pythonw -I): não pode importar nada do app nem de fora."""
    codigo = Path(reiniciar.__file__).read_text(encoding="utf-8")
    assert "from galeria" not in codigo and "import galeria" not in codigo
    r = subprocess.run([sys.executable, "-I", "-c", textwrap.dedent(f"""
        import runpy; runpy.run_path({str(reiniciar.__file__)!r}, run_name="teste")""")], capture_output=True)
    assert r.returncode == 0, r.stderr


def test_ajudante_confere_so_a_porta_conhecida(monkeypatch):
    """v0.9.3: no Windows cada porta fechada custa ~2 s; com a porta conhecida, só ela é consultada."""
    vistas = []

    def falso(url, timeout=0):
        vistas.append(url)
        raise OSError("fechada")
    monkeypatch.setattr(reiniciar.urllib.request, "urlopen", falso)
    assert reiniciar.versao_rodando(8765) is None
    assert len(vistas) == 1
    vistas.clear()
    reiniciar.versao_rodando(None)
    assert len(vistas) == 21


def test_pastas_de_sistema_do_c_sao_puladas():
    from galeria.tipos import pasta_ignorada
    for nome in ["PerfLogs", "Config.Msi", "inetpub", "OneDriveTemp"]:
        assert pasta_ignorada(nome), nome
    assert not pasta_ignorada("Fotos 2024")
