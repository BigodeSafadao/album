import shutil

import pytest

from galeria.banco import (
    PASTA_MIGRACOES,
    BancoMaisNovoQueOApp,
    abrir_banco,
    conectar,
    listar_migracoes,
    migrar,
    versao_atual,
)


def test_banco_novo_recebe_todas_as_migracoes(pastas):
    con = abrir_banco(pastas)
    assert versao_atual(con) == listar_migracoes()[-1].versao
    tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"unidades", "bibliotecas", "midias", "arquivos", "tarefas", "configuracoes"} <= tabelas
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_abrir_de_novo_nao_reaplica_nada(pastas):
    abrir_banco(pastas).close()
    con = conectar(pastas.arquivo_banco)
    assert migrar(con, pastas) == []
    assert list(pastas.backups.iterdir()) == []


def test_migracao_nova_faz_backup_antes_e_preserva_dados(pastas, tmp_path):
    con = abrir_banco(pastas)
    con.execute("INSERT INTO configuracoes (chave, valor) VALUES ('teste', 'ainda aqui')")
    con.close()

    pasta = tmp_path / "migracoes"
    shutil.copytree(PASTA_MIGRACOES, pasta)
    proxima = listar_migracoes()[-1].versao + 1
    (pasta / f"{proxima:04d}_teste.sql").write_text(
        "CREATE TABLE tabela_de_teste (id INTEGER PRIMARY KEY, nome TEXT NOT NULL);", encoding="utf-8"
    )

    con = conectar(pastas.arquivo_banco)
    assert migrar(con, pastas, pasta) == [proxima]
    backups = list(pastas.backups.glob("galeria-*.db"))
    assert len(backups) == 1 and f"antes-v{proxima:04d}" in backups[0].name

    copia = conectar(backups[0])
    assert copia.execute("SELECT valor FROM configuracoes WHERE chave='teste'").fetchone()[0] == "ainda aqui"
    assert con.execute("SELECT valor FROM configuracoes WHERE chave='teste'").fetchone()[0] == "ainda aqui"


def test_migracao_com_erro_nao_estraga_o_banco(pastas, tmp_path):
    abrir_banco(pastas).close()
    pasta = tmp_path / "migracoes"
    shutil.copytree(PASTA_MIGRACOES, pasta)
    proxima = listar_migracoes()[-1].versao + 1
    (pasta / f"{proxima:04d}_quebrada.sql").write_text(
        "CREATE TABLE boa (id INTEGER);\nISSO NAO E SQL;", encoding="utf-8"
    )
    con = conectar(pastas.arquivo_banco)
    versao_antes = versao_atual(con)
    with pytest.raises(Exception):
        migrar(con, pastas, pasta)
    assert versao_atual(con) == versao_antes
    assert con.execute("SELECT 1 FROM sqlite_master WHERE name='boa'").fetchone() is None


def test_app_antigo_se_recusa_a_abrir_banco_mais_novo(pastas):
    con = abrir_banco(pastas)
    con.execute("INSERT INTO migracoes_aplicadas VALUES (999, 'do_futuro', '2030-01-01')")
    with pytest.raises(BancoMaisNovoQueOApp):
        migrar(con, pastas)


def test_backups_antigos_sao_limpos(pastas):
    from galeria.banco import fazer_backup
    from galeria.config import salvar_config

    salvar_config(pastas, {"backups_para_manter": 3})
    con = abrir_banco(pastas)
    for _ in range(6):
        fazer_backup(con, pastas, "manual")
    assert len(list(pastas.backups.glob("galeria-*.db"))) == 3


def test_regra_mesma_midia_em_dois_hds(pastas):
    con = abrir_banco(pastas)
    con.execute("INSERT INTO unidades (id, serial) VALUES (1, 'AAAA-1111'), (2, 'BBBB-2222')")
    con.execute("INSERT INTO midias (id, hash, tipo, tamanho) VALUES (1, 'abc', 'foto', 10)")
    con.execute(
        "INSERT INTO arquivos (midia_id, unidade_id, caminho_relativo, tamanho, modificado_em, status) "
        "VALUES (1, 1, 'Fotos/a.jpg', 10, 0, 'ok'), (1, 2, 'Backup/a.jpg', 10, 0, 'ok')"
    )
    copias = con.execute("SELECT COUNT(*) FROM arquivos WHERE midia_id = 1").fetchone()[0]
    assert copias == 2
    with pytest.raises(Exception):
        con.execute("INSERT INTO midias (hash, tipo, tamanho) VALUES ('abc', 'foto', 10)")


def test_backup_diario_com_copia_em_outro_hd(pastas, tmp_path):
    import os
    import time

    from galeria.banco import backup_diario

    con = abrir_banco(pastas)
    extra = tmp_path / "outro HD" / "backups-do-banco"
    primeiro = backup_diario(con, pastas, extra)
    assert primeiro and primeiro.exists() and (extra / primeiro.name).exists()
    assert backup_diario(con, pastas, extra) is None            # já tem um de hoje
    antigo = time.time() - 25 * 3600
    os.utime(primeiro, (antigo, antigo))
    assert backup_diario(con, pastas, extra) is not None        # passou um dia: faz outro
    for i in range(10):                                         # na outra pasta ficam só os 7 mais novos
        backup_diario(con, pastas, extra, horas=0)
    assert len(list(extra.glob("galeria-*-diario*.db"))) == 7
