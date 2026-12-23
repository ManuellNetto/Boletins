import openpyxl
import pytest

from boletins import banco
from boletins.importar import importar


@pytest.fixture
def planilhas(tmp_path):
    b = openpyxl.Workbook()
    b.active.append(["MÊS", "VALOR", "META"])
    b.active.append(["Janeiro", 10.5, 20])
    b.active.append(["Março", None, 30])
    b.active.append(["Total", "=SUM(B2:B3)", "=SUM(C2:C3)"])
    b.save(tmp_path / "b.xlsx")
    c = openpyxl.Workbook()
    c.active.append(["SEGMENTO", "MÊS", "PAGO", "NÃO PAGO", "TOTAL APONTADO", "PAGO A MAIS"])
    c.active.append(["PODA", "ABRIL", 7, 3, "=SUM(C2:D2)", None])
    c.save(tmp_path / "c.xlsx")
    return tmp_path / "b.xlsx", tmp_path / "c.xlsx"


def test_importa_as_duas_planilhas_e_ignora_o_total(con, planilhas):
    importar(con, *planilhas, 2026)
    assert banco.ler_boletim(con, 2026) == [
        {"mes": 1, "valor": 10.5, "meta": 20.0}, {"mes": 3, "valor": None, "meta": 30.0},
        {"mes": 4, "valor": 7.0, "meta": None}]
    assert banco.ler_equipes(con, 2026) == [
        {"mes": 4, "equipe": "PODA", "tipo": "Custeio", "validado": 10.0, "pago": 7.0, "nao_pago": 3.0, "pago_a_mais": 0.0}]


def test_nao_importa_por_cima_do_que_o_bot_ja_gravou(con, planilhas):
    banco.gravar_total(con, 2026, 1, 99.0, banco.Autor(1, "Ana"))
    with pytest.raises(ValueError):
        importar(con, *planilhas, 2026)
    assert banco.ler_boletim(con, 2026)[0]["valor"] == 99.0
