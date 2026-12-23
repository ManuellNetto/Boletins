import pytest

from boletins.calculos import resumo_boletim, resumo_equipes


def linhas(valores, meta=100.0):
    return [{"mes": i + 1, "valor": v, "meta": meta} for i, v in enumerate(valores)]


def test_gap_e_dividido_pelos_meses_que_faltam():
    r = resumo_boletim(linhas([60.0] * 10 + [None, None]))
    assert (r.recebido, r.meta_anual, r.gap) == (600.0, 1200.0, 600.0)
    assert (r.ultimo_mes, r.meses_restantes, r.necessario_por_mes) == (10, 2, 300.0)
    assert r.projecao == [None] * 10 + [300.0, 300.0]


def test_situacao_nao_diz_meta_atingida_quando_o_ano_fecha_com_gap():
    assert resumo_boletim(linhas([60.0] * 12)).situacao == "Ano encerrado abaixo da meta"
    assert resumo_boletim(linhas([100.0] * 12)).situacao == "Meta atingida"
    assert resumo_boletim(linhas([60.0], meta=None)).situacao == "Meta não cadastrada"


def test_sem_nada_lancado_faltam_doze_meses():
    r = resumo_boletim(linhas([None] * 12))
    assert (r.ultimo_mes, r.meses_restantes, r.necessario_por_mes) == (None, 12, 100.0)


def test_grafico_tem_os_doze_meses_mesmo_com_um_so_lancado():
    r = resumo_boletim([{"mes": 1, "valor": 5.0, "meta": 10.0}])
    assert len(r.valores) == len(r.metas) == len(r.projecao) == 12


EQUIPES = [
    {"mes": 1, "equipe": "PODA", "validado": 100.0, "pago": 80.0, "nao_pago": 20.0, "pago_a_mais": 5.0},
    {"mes": 2, "equipe": "TAT", "validado": 100.0, "pago": 100.0, "nao_pago": 0.0, "pago_a_mais": 0.0},
]


def test_resumo_das_equipes():
    r = resumo_equipes(EQUIPES)
    assert (r.validado, r.pago, r.nao_pago, r.extra) == (200.0, 180.0, 20.0, 5.0)
    assert r.pct_pago == pytest.approx(90.0)
    assert r.por_mes == [(1, 100.0, 80.0), (2, 100.0, 100.0)]
    assert r.por_equipe["pago"] == [("TAT", 100.0), ("PODA", 80.0)]


def test_sem_equipes_nao_divide_por_zero():
    assert resumo_equipes([]).pct_pago == 0
