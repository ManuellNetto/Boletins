from datetime import date, timedelta

import pytest

from boletins import banco
from boletins.backup import fazer_backup


def test_copia_tem_os_lancamentos_mesmo_com_o_banco_aberto(tmp_path):
    con = banco.conectar(tmp_path / "b.db")
    banco.gravar_total(con, 2026, 1, 7.0, banco.Autor(1, "Ana"))
    copia = fazer_backup(tmp_path / "b.db", tmp_path / "bk", date(2026, 1, 2))
    con.close()
    assert banco.ler_boletim(banco.conectar(copia), 2026)[0]["valor"] == 7.0


def test_guarda_so_os_mais_recentes(tmp_path):
    banco.conectar(tmp_path / "b.db").close()
    for i in range(5):
        fazer_backup(tmp_path / "b.db", tmp_path / "bk", date(2026, 1, 1) + timedelta(i), manter=3)
    assert sorted(p.name for p in (tmp_path / "bk").iterdir()) == [
        "boletins-2026-01-03.db", "boletins-2026-01-04.db", "boletins-2026-01-05.db"]


def test_sem_banco_avisa_em_vez_de_salvar_copia_vazia(tmp_path):
    with pytest.raises(FileNotFoundError):
        fazer_backup(tmp_path / "nao.db", tmp_path / "bk", date(2026, 1, 1))
