from fastapi.testclient import TestClient

from galeria.servidor import criar_app


def test_saude_e_unidades(pastas):
    with TestClient(criar_app(pastas, iniciar_motor=False)) as cliente:
        saude = cliente.get("/api/saude").json()
        assert saude["versao_banco"] >= 1
        assert saude["pasta_dados"] == str(pastas.raiz)

        unidades = cliente.get("/api/unidades").json()
        assert unidades and unidades[0]["cadastrada"] is False

        serial = unidades[0]["serial"]
        assert cliente.post(f"/api/unidades/{serial}/cadastrar", json={"apelido": "HD 1TB novo"}).status_code == 200
        depois = cliente.get("/api/unidades").json()
        assert depois[0]["cadastrada"] is True and depois[0]["apelido"] == "HD 1TB novo"

        assert cliente.get("/").status_code == 200
        assert cliente.post("/api/banco/backup").status_code == 200


def test_hd_desconectado_continua_cadastrado(pastas):
    from galeria.banco import abrir_banco
    from galeria.unidades import _detectar_simulado, cadastrar_unidade, sincronizar_unidades

    con = abrir_banco(pastas)
    hd = _detectar_simulado()[0]
    cadastrar_unidade(con, hd, "HD externo")
    lista = sincronizar_unidades(con, detectadas=[])
    assert lista == [lista[0]] and lista[0]["conectada"] is False and lista[0]["apelido"] == "HD externo"

    hd.letra = "F"
    lista = sincronizar_unidades(con, detectadas=[hd])
    assert lista[0]["conectada"] is True and lista[0]["letra"] == "F" and lista[0]["cadastrada"] is True


def test_ruido_de_conexao_cancelada_nao_vira_erro_no_registro():
    import logging
    import sys

    from galeria.__main__ import SemRuidoDeConexao

    filtro = SemRuidoDeConexao()

    def registro(erro):
        try:
            raise erro
        except Exception:  # noqa: BLE001
            return logging.LogRecord("asyncio", logging.ERROR, "", 0, "falhou", None, sys.exc_info())

    assert not filtro.filter(registro(ConnectionResetError(10054, "cancelado pelo host remoto")))
    assert filtro.filter(registro(ValueError("erro de verdade")))
