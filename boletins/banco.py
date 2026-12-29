"""Banco SQLite compartilhado pelo bot (grava) e pelo dash (lê)."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

VERSAO = 2
TIPOS = ("Custeio", "Investimento")
CAMPOS_EQUIPE = ("validado", "pago", "nao_pago", "pago_a_mais")
# O boletim é o que foi recebido no mês: o pago mais os atrasados de outros meses (pago a mais).
# O não pago são os cortes e fica fora.
TOTAL_DAS_EQUIPES = "sum(pago + pago_a_mais)"

# boletim.valor é um total fechado, como os que vieram da planilha.
# Quando está vazio, o total do mês é a soma das equipes.
TABELAS = ("""
create table if not exists boletim (
    ano   integer not null,
    mes   integer not null check (mes between 1 and 12),
    valor real,
    meta  real,
    primary key (ano, mes)
)""", """
create table equipes (
    ano         integer not null,
    mes         integer not null check (mes between 1 and 12),
    equipe      text not null,
    tipo        text not null check (tipo in ('Custeio', 'Investimento')),
    validado    real not null,
    pago        real not null,
    nao_pago    real not null,
    pago_a_mais real not null,
    primary key (ano, mes, equipe, tipo)
)""", """
create table if not exists lancamentos (
    id         integer primary key,
    quando     text not null,
    autor_id   integer not null,
    autor_nome text not null,
    ano        integer not null,
    mes        integer not null,
    segmento   text,
    campo      text not null,
    anterior   real,
    novo       real
)""", "alter table lancamentos add column tipo text")

# A primeira versão só tinha custeio. A tabela antiga fica guardada como custeio_v1.
MIGRAR_V1 = (
    "insert into equipes select ano, mes, segmento, 'Custeio', pago + nao_pago, pago, nao_pago, pago_a_mais"
    " from custeio",
    "update lancamentos set tipo = 'Custeio' where segmento is not null",
    "alter table custeio rename to custeio_v1",
)


class Autor(NamedTuple):
    id: int
    nome: str


def conectar(caminho):
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("pragma journal_mode = wal")
    if _versao(con) < VERSAO:
        _atualizar_esquema(con)
    return con


def _versao(con):
    return con.execute("pragma user_version").fetchone()[0]


def _atualizar_esquema(con):
    with con:
        con.execute("begin immediate")
        if _versao(con) >= VERSAO:  # o dash ou o bot atualizou enquanto este esperava
            return
        tem_v1 = con.execute("select 1 from sqlite_master where type = 'table' and name = 'custeio'").fetchone()
        for comando in TABELAS + (MIGRAR_V1 if tem_v1 else ()):
            con.execute(comando)
        con.execute(f"pragma user_version = {VERSAO}")


def _registrar(con, autor, ano, mes, campo, anterior, novo, equipe=None, tipo=None):
    con.execute(
        "insert into lancamentos (quando, autor_id, autor_nome, ano, mes, segmento, tipo, campo, anterior, novo)"
        " values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (datetime.now(timezone.utc).isoformat(timespec="seconds"),
         autor.id, autor.nome, ano, mes, equipe, tipo, campo, anterior, novo))


def _gravar_boletim(con, campo, ano, mes, novo, autor):
    with con:
        con.execute("begin immediate")
        atual = con.execute(f"select {campo} from boletim where ano = ? and mes = ?", (ano, mes)).fetchone()
        con.execute(
            f"insert into boletim (ano, mes, {campo}) values (?, ?, ?)"
            f" on conflict (ano, mes) do update set {campo} = excluded.{campo}", (ano, mes, novo))
        _registrar(con, autor, ano, mes, campo, atual[campo] if atual else None, novo)


def gravar_total(con, ano, mes, valor, autor):
    """Fecha o total do mês em um valor, no lugar da soma das equipes."""
    _gravar_boletim(con, "valor", ano, mes, valor, autor)


def usar_soma(con, ano, mes, autor):
    """Desfaz o total fechado: o mês passa a valer a soma das equipes."""
    _gravar_boletim(con, "valor", ano, mes, None, autor)


def gravar_meta(con, ano, mes, meta, autor):
    _gravar_boletim(con, "meta", ano, mes, meta, autor)


def gravar_equipe(con, ano, mes, equipe, tipo, validado, pago, nao_pago, pago_a_mais, autor):
    novos = dict(zip(CAMPOS_EQUIPE, (validado, pago, nao_pago, pago_a_mais)))
    with con:
        con.execute("begin immediate")
        atual = con.execute("select * from equipes where ano = ? and mes = ? and equipe = ? and tipo = ?",
                            (ano, mes, equipe, tipo)).fetchone()
        con.execute("insert or replace into equipes (ano, mes, equipe, tipo, validado, pago, nao_pago, pago_a_mais)"
                    " values (?, ?, ?, ?, ?, ?, ?, ?)", (ano, mes, equipe, tipo, *novos.values()))
        for campo, novo in novos.items():
            _registrar(con, autor, ano, mes, campo, atual[campo] if atual else None, novo, equipe, tipo)


def excluir_equipe(con, ano, mes, equipe, tipo, autor):
    """Apaga o lançamento e guarda os valores no histórico. Devolve False se ele não existe."""
    chave = (ano, mes, equipe, tipo)
    with con:
        con.execute("begin immediate")
        atual = con.execute("select * from equipes where ano = ? and mes = ? and equipe = ? and tipo = ?",
                            chave).fetchone()
        if not atual:
            return False
        con.execute("delete from equipes where ano = ? and mes = ? and equipe = ? and tipo = ?", chave)
        for campo in CAMPOS_EQUIPE:
            _registrar(con, autor, ano, mes, campo, atual[campo], None, equipe, tipo)
    return True


def ler_boletim(con, ano):
    return [dict(r) for r in con.execute(
        f"""with soma as (select mes, {TOTAL_DAS_EQUIPES} total from equipes where ano = :ano group by mes),
                 meses as (select mes from boletim where ano = :ano union select mes from soma)
            select meses.mes, coalesce(b.valor, soma.total) valor, b.meta
            from meses left join soma using (mes) left join boletim b on b.ano = :ano and b.mes = meses.mes
            order by meses.mes""", {"ano": ano})]


def total_fechado(con, ano, mes):
    r = con.execute("select valor from boletim where ano = ? and mes = ?", (ano, mes)).fetchone()
    return r["valor"] if r else None


def soma_das_equipes(con, ano, mes):
    return con.execute(f"select coalesce({TOTAL_DAS_EQUIPES}, 0) from equipes where ano = ? and mes = ?",
                       (ano, mes)).fetchone()[0]


def ler_equipes(con, ano):
    return [dict(r) for r in con.execute(
        "select mes, equipe, tipo, validado, pago, nao_pago, pago_a_mais from equipes"
        " where ano = ? order by mes, equipe, tipo", (ano,))]


def anos(con):
    return [r[0] for r in con.execute("select ano from boletim union select ano from equipes order by 1")]


def meses_com_equipes(con, limite):
    """Os meses mais recentes com lançamento, do mais antigo para o mais novo."""
    linhas = con.execute("select distinct ano, mes from equipes order by ano desc, mes desc limit ?", (limite,))
    return [tuple(r) for r in linhas][::-1]


def equipes(con):
    return [r[0] for r in con.execute("select distinct equipe from equipes order by 1")]


def ultimo_lancamento(con):
    r = con.execute("select * from lancamentos order by id desc limit 1").fetchone()
    return dict(r) if r else None
