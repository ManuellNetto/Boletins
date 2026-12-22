import pytest

from boletins import banco


@pytest.fixture
def con(tmp_path):
    con = banco.conectar(tmp_path / "teste.db")
    yield con
    con.close()
