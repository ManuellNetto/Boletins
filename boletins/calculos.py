"""Contas do dash, iguais às do painel antigo em JavaScript."""
from collections import defaultdict
from typing import NamedTuple


class ResumoBoletim(NamedTuple):
    recebido: float
    meta_anual: float
    meta_mensal: float
    gap: float
    ultimo_mes: int | None
    meses_restantes: int
    necessario_por_mes: float
    situacao: str
    valores: list
    metas: list
    projecao: list


def resumo_boletim(linhas):
    por_mes = {l["mes"]: l for l in linhas}
    valores = [por_mes.get(m, {}).get("valor") for m in range(1, 13)]
    metas = [por_mes.get(m, {}).get("meta") for m in range(1, 13)]
    com_meta = [m for m in metas if m is not None]

    recebido = sum(v or 0 for v in valores)
    meta_anual = sum(com_meta)
    gap = max(0, meta_anual - recebido)
    ultimo = max((i + 1 for i, v in enumerate(valores) if v), default=None)
    restantes = 12 - (ultimo or 0)
    necessario = gap / restantes if restantes else 0

    if not meta_anual:
        situacao = "Meta não cadastrada"
    elif not gap:
        situacao = "Meta atingida"
    elif not restantes:
        situacao = "Ano encerrado abaixo da meta"
    else:
        situacao = "Falta 1 mês" if restantes == 1 else f"Faltam {restantes} meses"

    return ResumoBoletim(
        recebido, meta_anual, meta_anual / len(com_meta) if com_meta else 0, gap,
        ultimo, restantes, necessario, situacao, valores, metas,
        [necessario if gap and m > (ultimo or 0) else None for m in range(1, 13)])


class ResumoCusteio(NamedTuple):
    validado: float
    pago: float
    nao_pago: float
    extra: float
    pct_pago: float
    por_mes: list
    por_segmento: dict


def resumo_custeio(linhas):
    meses = defaultdict(lambda: [0, 0])
    segmentos = {c: defaultdict(float) for c in ("pago", "nao_pago", "pago_a_mais")}
    for l in linhas:
        meses[l["mes"]][0] += l["pago"] + l["nao_pago"]
        meses[l["mes"]][1] += l["pago"]
        for campo, soma in segmentos.items():
            soma[l["segmento"]] += l[campo]

    pago, nao_pago, extra = (sum(s.values()) for s in segmentos.values())
    validado = pago + nao_pago
    return ResumoCusteio(
        validado, pago, nao_pago, extra, pago / validado * 100 if validado else 0,
        [(m, *meses[m]) for m in sorted(meses)],
        {c: sorted(s.items(), key=lambda x: -x[1]) for c, s in segmentos.items()})
