from boletins import banco

ANA = banco.Autor(10, "Ana")
BIA = banco.Autor(20, "Bia")


def test_relancar_o_mes_substitui_sem_duplicar(con):
    banco.gravar_valor(con, 2026, 11, 100.0, ANA)
    banco.gravar_valor(con, 2026, 11, 250.0, BIA)
    assert banco.ler_boletim(con, 2026) == [{"mes": 11, "valor": 250.0, "meta": None}]


def test_valor_e_meta_nao_se_apagam(con):
    banco.gravar_meta(con, 2027, 1, 900.0, ANA)
    banco.gravar_valor(con, 2027, 1, 500.0, ANA)
    banco.gravar_meta(con, 2027, 1, 950.0, ANA)
    assert banco.ler_boletim(con, 2027) == [{"mes": 1, "valor": 500.0, "meta": 950.0}]


def test_custeio_substitui_so_o_segmento_lancado(con):
    banco.gravar_custeio(con, 2026, 9, "PODA", 10.0, 1.0, 0.0, ANA)
    banco.gravar_custeio(con, 2026, 9, "TAT", 20.0, 0.0, 0.0, ANA)
    banco.gravar_custeio(con, 2026, 9, "PODA", 15.0, 2.0, 3.0, ANA)
    assert banco.ler_custeio(con, 2026) == [
        {"mes": 9, "segmento": "PODA", "pago": 15.0, "nao_pago": 2.0, "pago_a_mais": 3.0},
        {"mes": 9, "segmento": "TAT", "pago": 20.0, "nao_pago": 0.0, "pago_a_mais": 0.0},
    ]


def test_historico_guarda_quem_lancou_e_o_valor_anterior(con):
    banco.gravar_valor(con, 2026, 11, 100.0, ANA)
    banco.gravar_valor(con, 2026, 11, 250.0, BIA)
    ultimo = banco.ultimo_lancamento(con)
    assert (ultimo["autor_id"], ultimo["autor_nome"]) == (20, "Bia")
    assert (ultimo["campo"], ultimo["anterior"], ultimo["novo"]) == ("valor", 100.0, 250.0)
    assert con.execute("select count(*) from lancamentos").fetchone()[0] == 2


def test_anos_e_segmentos_vem_do_que_foi_lancado(con):
    banco.gravar_valor(con, 2026, 1, 1.0, ANA)
    banco.gravar_custeio(con, 2027, 1, "TAT", 1.0, 0.0, 0.0, ANA)
    assert banco.anos(con) == [2026, 2027]
    assert banco.segmentos(con) == ["TAT"]


def test_dados_continuam_la_depois_de_reabrir(tmp_path):
    con = banco.conectar(tmp_path / "x.db")
    banco.gravar_valor(con, 2026, 1, 7.0, ANA)
    con.close()
    con = banco.conectar(tmp_path / "x.db")
    assert banco.ler_boletim(con, 2026)[0]["valor"] == 7.0
    con.close()
