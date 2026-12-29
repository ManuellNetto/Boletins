import sqlite3
import threading

import pytest

from boletins import banco

ANA = banco.Autor(10, "Ana")
BIA = banco.Autor(20, "Bia")

# Esquema da primeira versão, como está na VM.
ESQUEMA_V1 = """
create table boletim (ano integer not null, mes integer not null, valor real, meta real, primary key (ano, mes));
create table custeio (ano integer not null, mes integer not null, segmento text not null, pago real not null,
    nao_pago real not null, pago_a_mais real not null, primary key (ano, mes, segmento));
create table lancamentos (id integer primary key, quando text not null, autor_id integer not null,
    autor_nome text not null, ano integer not null, mes integer not null, segmento text, campo text not null,
    anterior real, novo real);
insert into boletim values (2026, 10, 6000, 5000), (2026, 12, null, 5000);
insert into custeio values (2026, 8, 'PODA', 80, 20, 5), (2026, 11, 'TAT', 40, 0, 0);
insert into lancamentos values (1, '2026-12-23T12:00:00+00:00', 10, 'Ana', 2026, 11, 'TAT', 'pago', null, 40);
"""


def equipe(con, mes, nome, tipo, pago, autor=ANA, validado=None):
    banco.gravar_equipe(con, 2026, mes, nome, tipo, validado or pago, pago, 0.0, 0.0, autor)


def valor(con, mes):
    return next((l["valor"] for l in banco.ler_boletim(con, 2026) if l["mes"] == mes), None)


def test_total_do_boletim_soma_custeio_e_investimento_de_todas_as_equipes(con):
    equipe(con, 11, "TAT", "Custeio", 100.0)
    equipe(con, 11, "TAT", "Investimento", 1000.0)
    equipe(con, 11, "PODA", "Custeio", 10.0)
    assert valor(con, 11) == 1110.0


def test_pago_a_mais_entra_no_total_e_nao_pago_fica_fora(con):
    banco.gravar_equipe(con, 2026, 11, "TAT", "Custeio", 100.0, 80.0, 20.0, 5.0, ANA)
    assert valor(con, 11) == 85.0
    assert banco.soma_das_equipes(con, 2026, 11) == 85.0


def test_relancar_substitui_so_aquela_equipe_e_tipo(con):
    equipe(con, 11, "TAT", "Custeio", 100.0)
    equipe(con, 11, "TAT", "Investimento", 1000.0)
    equipe(con, 11, "TAT", "Custeio", 150.0, BIA)
    assert [(l["tipo"], l["pago"]) for l in banco.ler_equipes(con, 2026)] == [("Custeio", 150.0), ("Investimento", 1000.0)]


def test_total_fechado_vale_ate_alguem_trocar_pela_soma(con):
    banco.gravar_total(con, 2026, 9, 5000.0, ANA)
    equipe(con, 9, "TAT", "Investimento", 300.0)
    assert valor(con, 9) == 5000.0
    assert banco.total_fechado(con, 2026, 9) == 5000.0
    banco.usar_soma(con, 2026, 9, BIA)
    assert valor(con, 9) == 300.0
    assert banco.total_fechado(con, 2026, 9) is None
    ultimo = banco.ultimo_lancamento(con)
    assert (ultimo["autor_nome"], ultimo["anterior"], ultimo["novo"]) == ("Bia", 5000.0, None)


def test_meta_e_valor_nao_se_apagam(con):
    banco.gravar_meta(con, 2026, 1, 900.0, ANA)
    banco.gravar_total(con, 2026, 1, 500.0, ANA)
    banco.gravar_meta(con, 2026, 1, 950.0, ANA)
    assert banco.ler_boletim(con, 2026) == [{"mes": 1, "valor": 500.0, "meta": 950.0}]


def test_historico_guarda_tipo_autor_e_valor_anterior(con):
    equipe(con, 11, "TAT", "Investimento", 100.0)
    equipe(con, 11, "TAT", "Investimento", 250.0, BIA)
    linhas = [dict(r) for r in con.execute("select * from lancamentos where campo = 'pago' order by id")]
    assert [(l["autor_nome"], l["segmento"], l["tipo"], l["anterior"], l["novo"]) for l in linhas] == [
        ("Ana", "TAT", "Investimento", None, 100.0), ("Bia", "TAT", "Investimento", 100.0, 250.0)]


def test_anos_e_equipes_vem_do_que_foi_lancado(con):
    banco.gravar_meta(con, 2027, 1, 1.0, ANA)
    equipe(con, 1, "TAT", "Custeio", 1.0)
    assert banco.anos(con) == [2026, 2027]
    assert banco.equipes(con) == ["TAT"]


def test_tipo_desconhecido_nao_entra(con):
    with pytest.raises(sqlite3.IntegrityError):
        equipe(con, 1, "TAT", "Outro", 1.0)


@pytest.fixture
def caminho_v1(tmp_path):
    antigo = sqlite3.connect(tmp_path / "v1.db")
    antigo.executescript(ESQUEMA_V1)
    antigo.close()
    return tmp_path / "v1.db"


def test_banco_da_vm_vira_custeio_sem_perder_nada(caminho_v1):
    con = banco.conectar(caminho_v1)
    assert banco.ler_equipes(con, 2026) == [
        {"mes": 8, "equipe": "PODA", "tipo": "Custeio", "validado": 100.0, "pago": 80.0, "nao_pago": 20.0, "pago_a_mais": 5.0},
        {"mes": 11, "equipe": "TAT", "tipo": "Custeio", "validado": 40.0, "pago": 40.0, "nao_pago": 0.0, "pago_a_mais": 0.0}]
    assert valor(con, 10) == 6000.0
    assert banco.ultimo_lancamento(con)["tipo"] == "Custeio"
    assert con.execute("select count(*) from custeio_v1").fetchone()[0] == 2
    con.close()


def test_dash_e_bot_podem_atualizar_o_banco_ao_mesmo_tempo(caminho_v1):
    erros = []

    def abrir():
        try:
            banco.conectar(caminho_v1).close()
        except Exception as e:
            erros.append(e)

    tarefas = [threading.Thread(target=abrir) for _ in range(8)]
    [t.start() for t in tarefas]
    [t.join() for t in tarefas]
    assert erros == []
    con = banco.conectar(caminho_v1)
    assert len(banco.ler_equipes(con, 2026)) == 2
    con.close()


def test_excluir_apaga_so_aquela_equipe_e_tipo_e_guarda_no_historico(con):
    equipe(con, 11, "TAT", "Custeio", 100.0)
    equipe(con, 11, "TAT", "Investimento", 1000.0)
    assert banco.excluir_equipe(con, 2026, 11, "TAT", "Investimento", BIA)
    assert [(l["equipe"], l["tipo"]) for l in banco.ler_equipes(con, 2026)] == [("TAT", "Custeio")]
    assert valor(con, 11) == 100.0
    historico = con.execute("select campo, anterior, novo from lancamentos where autor_id = 20 order by id").fetchall()
    assert [tuple(r) for r in historico] == [
        ("validado", 1000.0, None), ("pago", 1000.0, None), ("nao_pago", 0.0, None), ("pago_a_mais", 0.0, None)]


def test_excluir_o_que_ja_foi_excluido_nao_mexe_no_historico(con):
    assert not banco.excluir_equipe(con, 2026, 11, "TAT", "Custeio", BIA)
    assert banco.ultimo_lancamento(con) is None
