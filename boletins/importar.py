"""Carga inicial: copia as duas planilhas para o banco, uma única vez.

Uso: python -m boletins.importar Boletim.xlsx CUSTEIO_2026.xlsx 2026
"""
import sys

import openpyxl

from . import banco
from .config import caminho_banco
from .formato import numero_do_mes

AUTOR = banco.Autor(0, "Carga da planilha")


def _linhas(arquivo):
    aba = openpyxl.load_workbook(arquivo, data_only=True).worksheets[0]
    linhas = aba.iter_rows(values_only=True)
    titulos = [str(t or "").strip().upper() for t in next(linhas)]
    for linha in linhas:
        registro = dict(zip(titulos, linha))
        registro["mes"] = numero_do_mes(registro["MÊS"])
        if registro["mes"]:
            yield registro


def importar(con, arquivo_boletim, arquivo_custeio, ano):
    if ano in banco.anos(con):
        raise ValueError(f"O banco já tem dados de {ano}. A carga foi cancelada para não apagar lançamentos.")
    # Lê e converte tudo antes de gravar, para um erro na planilha não deixar a carga pela metade.
    boletim = [(r["mes"], *(None if r[c] is None else float(r[c]) for c in ("VALOR", "META")))
               for r in _linhas(arquivo_boletim)]
    custeio = [(r["mes"], r["SEGMENTO"].strip(), *(float(r[c] or 0) for c in ("PAGO", "NÃO PAGO", "PAGO A MAIS")))
               for r in _linhas(arquivo_custeio)]
    for mes, valor, meta in boletim:
        if valor is not None:
            banco.gravar_total(con, ano, mes, valor, AUTOR)
        if meta is not None:
            banco.gravar_meta(con, ano, mes, meta, AUTOR)
    for mes, equipe, pago, nao_pago, pago_a_mais in custeio:
        banco.gravar_equipe(con, ano, mes, equipe, "Custeio", pago + nao_pago, pago, nao_pago, pago_a_mais, AUTOR)
    return len(boletim), len(custeio)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    try:
        n = importar(banco.conectar(caminho_banco()), sys.argv[1], sys.argv[2], int(sys.argv[3]))
    except ValueError as erro:
        sys.exit(str(erro))
    print(f"Importados {n[0]} meses de boletim e {n[1]} linhas de custeio.")
