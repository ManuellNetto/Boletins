"""Banco SQLite compartilhado pelo bot (grava) e pelo dash (lê)."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

ESQUEMA = """
create table if not exists boletim (
    ano   integer not null,
    mes   integer not null check (mes between 1 and 12),
    valor real,
    meta  real,
    primary key (ano, mes)
);
create table if not exists custeio (
    ano         integer not null,
    mes         integer not null check (mes between 1 and 12),
    segmento    text not null,
    pago        real not null,
    nao_pago    real not null,
    pago_a_mais real not null,
    primary key (ano, mes, segmento)
);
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
);
"""

CAMPOS_CUSTEIO = ("pago", "nao_pago", "pago_a_mais")


class Autor(NamedTuple):
    id: int
    nome: str


def conectar(caminho):
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("pragma journal_mode = wal")
    con.executescript(ESQUEMA)
    return con


def _registrar(con, autor, ano, mes, segmento, campo, anterior, novo):
    con.execute(
        "insert into lancamentos (quando, autor_id, autor_nome, ano, mes, segmento, campo, anterior, novo)"
        " values (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (datetime.now(timezone.utc).isoformat(timespec="seconds"),
         autor.id, autor.nome, ano, mes, segmento, campo, anterior, novo))


def _gravar_boletim(con, campo, ano, mes, novo, autor):
    with con:
        con.execute("begin immediate")
        atual = con.execute(f"select {campo} from boletim where ano = ? and mes = ?", (ano, mes)).fetchone()
        con.execute(
            f"insert into boletim (ano, mes, {campo}) values (?, ?, ?)"
            f" on conflict (ano, mes) do update set {campo} = excluded.{campo}", (ano, mes, novo))
        _registrar(con, autor, ano, mes, None, campo, atual[campo] if atual else None, novo)


def gravar_valor(con, ano, mes, valor, autor):
    _gravar_boletim(con, "valor", ano, mes, valor, autor)


def gravar_meta(con, ano, mes, meta, autor):
    _gravar_boletim(con, "meta", ano, mes, meta, autor)


def gravar_custeio(con, ano, mes, segmento, pago, nao_pago, pago_a_mais, autor):
    novos = dict(zip(CAMPOS_CUSTEIO, (pago, nao_pago, pago_a_mais)))
    with con:
        con.execute("begin immediate")
        atual = con.execute("select * from custeio where ano = ? and mes = ? and segmento = ?",
                            (ano, mes, segmento)).fetchone()
        con.execute("insert or replace into custeio values (?, ?, ?, ?, ?, ?)",
                    (ano, mes, segmento, pago, nao_pago, pago_a_mais))
        for campo, novo in novos.items():
            _registrar(con, autor, ano, mes, segmento, campo, atual[campo] if atual else None, novo)


def ler_boletim(con, ano):
    return [dict(r) for r in con.execute(
        "select mes, valor, meta from boletim where ano = ? order by mes", (ano,))]


def ler_custeio(con, ano):
    return [dict(r) for r in con.execute(
        "select mes, segmento, pago, nao_pago, pago_a_mais from custeio"
        " where ano = ? order by mes, segmento", (ano,))]


def anos(con):
    return [r[0] for r in con.execute("select ano from boletim union select ano from custeio order by 1")]


def segmentos(con):
    return [r[0] for r in con.execute("select distinct segmento from custeio order by 1")]


def ultimo_lancamento(con):
    r = con.execute("select * from lancamentos order by id desc limit 1").fetchone()
    return dict(r) if r else None
