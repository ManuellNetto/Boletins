import pytest

from boletins.formato import brl, brl_curto, ler_valor


@pytest.mark.parametrize("texto, esperado", [
    ("1234567,89", 1234567.89),
    ("R$ 1.234.567,89", 1234567.89),
    ("1.234.567", 1234567.0),
    ("1.234", 1234.0),
    ("1234.56", 1234.56),
    ("0", 0.0),
])
def test_le_valores_como_o_analista_digita(texto, esperado):
    assert ler_valor(texto) == esperado


@pytest.mark.parametrize("texto", ["", "abc", "-10", "1,2,3", "12 mil", "1.23.456", "nan", "inf", "1,234.56"])
def test_recusa_valor_que_nao_da_para_entender(texto):
    assert ler_valor(texto) is None


def test_formata_em_reais():
    assert brl(1234567.891) == "R$ 1.234.568"
    assert brl(1234.5, centavos=True) == "R$ 1.234,50"
    assert brl_curto(1260000) == "R$ 1,3M"
    assert brl_curto(4500) == "R$ 4,5k"
