import pytest
from streamlit.testing.v1 import AppTest

from boletins import banco

AUTOR = banco.Autor(1, "Ana")


@pytest.fixture
def abrir(tmp_path, monkeypatch):
    con = banco.conectar(tmp_path / "dash.db")
    monkeypatch.setenv("BOLETINS_DB", str(tmp_path / "dash.db"))
    monkeypatch.setenv("DASH_SENHA", "segredo")

    def _abrir(senha="segredo"):
        at = AppTest.from_file("../app.py", default_timeout=20).run()
        if senha is not None:
            at.text_input[0].set_value(senha)
            at.button[0].click().run()
        assert not at.exception
        return at

    yield con, _abrir
    con.close()


def html(at):
    return "\n".join(m.value for m in at.markdown)


def popular(con):
    for mes in range(1, 13):
        banco.gravar_meta(con, 2026, mes, 100_000.0, AUTOR)
    banco.gravar_total(con, 2026, 1, 60_000.0, AUTOR)
    banco.gravar_equipe(con, 2026, 1, "PODA", "Custeio", 100_000.0, 80_000.0, 20_000.0, 5_000.0, AUTOR)
    banco.gravar_equipe(con, 2026, 1, "TAT", "Custeio", 40_000.0, 40_000.0, 0.0, 0.0, AUTOR)


def test_sem_senha_configurada_nao_mostra_nada(abrir, monkeypatch):
    con, _abrir = abrir
    popular(con)
    monkeypatch.delenv("DASH_SENHA")
    at = _abrir(senha=None)
    assert at.error and not at.text_input and "60.000" not in html(at)


def test_senha_errada_nao_mostra_os_valores(abrir):
    con, _abrir = abrir
    popular(con)
    at = _abrir("errada")
    assert at.error and "60.000" not in html(at)


def test_mostra_os_totais_do_ano(abrir):
    con, _abrir = abrir
    popular(con)
    pagina = html(_abrir())
    for trecho in ("R$ 60.000", "R$ 1.200.000", "R$ 1.140.000", "R$ 140.000", "85,7%", "Faltam 11 meses"):
        assert trecho in pagina, trecho


def test_filtro_de_equipe_recalcula_o_custeio(abrir):
    con, _abrir = abrir
    popular(con)
    at = _abrir()
    at.selectbox(key="equipe_Custeio").select("PODA").run()
    assert "80,0%" in html(at)


def test_lancamento_novo_aparece_ao_atualizar(abrir):
    con, _abrir = abrir
    popular(con)
    at = _abrir()
    banco.gravar_equipe(con, 2026, 2, "TAT", "Investimento", 40_000.0, 30_000.0, 10_000.0, 10_000.0, AUTOR)
    at.run()
    assert "R$ 100.000" in html(at) and "Faltam 10 meses" in html(at)


def test_investimento_tem_secao_propria_sem_misturar_com_custeio(abrir):
    con, _abrir = abrir
    popular(con)
    at = _abrir()
    assert any("Nenhum investimento" in i.value for i in at.info)
    banco.gravar_equipe(con, 2026, 1, "PODA", "Investimento", 500_000.0, 400_000.0, 100_000.0, 0.0, AUTOR)
    at.run()
    assert "R$ 500.000" in html(at) and "R$ 140.000" in html(at) and "R$ 640.000" not in html(at)


def test_banco_vazio_explica_o_que_fazer(abrir):
    _, _abrir = abrir
    assert "/lancar" in _abrir().info[0].value


def test_nome_de_segmento_nao_vira_html(abrir):
    con, _abrir = abrir
    banco.gravar_equipe(con, 2026, 1, "<b>X</b>", "Custeio", 1.0, 1.0, 0.0, 0.0, AUTOR)
    assert "<b>X</b>" not in html(_abrir())
