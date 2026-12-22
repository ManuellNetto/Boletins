"""Dash de boletins em Streamlit. Uso: streamlit run app.py"""
import base64
import hmac
import os
from datetime import datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import plotly.graph_objects as go
import streamlit as st

from boletins import banco
from boletins.calculos import resumo_boletim, resumo_custeio
from boletins.config import caminho_banco
from boletins.formato import MESES, MESES_ABREV, brl, brl_curto, pct

AZUL, VERDE, VERMELHO, ROXO, LARANJA = "#4da3ff", "#22c55e", "#ef4444", "#a855f7", "#f59e0b"
ROXO_PROJECAO = "#8141b6"
TEXTO, APAGADO, FUNDO_GRAFICO = "#e8eefc", "#8ea0c4", "#212c44"
FUSO = ZoneInfo("America/Sao_Paulo")

CSS = """
<style>
.block-container{max-width:1500px;padding-top:3.5rem}
.topbar{display:flex;align-items:center;gap:16px;background:linear-gradient(90deg,#111a2c,#1c2942);
  padding:16px 24px;border-radius:14px;border:1px solid #2a3554}
.topbar img{height:44px}
.topbar .nome{font-size:20px;font-weight:600}
.topbar .sub{color:#8ea0c4;font-size:12px}
.titulo{font-size:22px;font-weight:700;padding-left:12px;border-left:4px solid #4da3ff;margin-top:16px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px;margin-bottom:8px}
.card{background:#1a2233;border:1px solid #2a3554;border-left:4px solid var(--cor);border-radius:12px;padding:18px}
.card .label{color:#8ea0c4;font-size:12px;text-transform:uppercase;letter-spacing:.5px}
.card .value{font-size:22px;font-weight:700;margin:6px 0}
.card .sub{font-size:12px;color:#8ea0c4}
.caixa{background:#212c44;border:1px solid #2a3554;border-radius:12px;padding:18px;height:390px;overflow:auto;margin-bottom:16px}
.caixa .cab{font-size:14px;color:#8ea0c4;margin-bottom:12px}
.caixa table{width:100%;border-collapse:collapse;font-size:13px;margin:0}
.caixa th,.caixa td{padding:9px 12px;border:0;border-bottom:1px solid #2a3554;text-align:right;
  font-variant-numeric:tabular-nums}
.caixa th{color:#8ea0c4;font-size:11px;text-transform:uppercase}
.caixa th:first-child,.caixa td:first-child{text-align:left}
.caixa tr.total td{font-weight:700;background:#182238}
.barra{display:inline-block;height:6px;border-radius:3px;margin-right:8px;vertical-align:middle}
.anel{display:flex;flex-direction:column;align-items:center;text-align:center;gap:10px}
.anel svg{width:200px;height:200px}
</style>
"""


def html(conteudo):
    st.markdown(conteudo, unsafe_allow_html=True)


def pedir_senha():
    """Só deixa passar quem digitou a senha de DASH_SENHA."""
    senha = os.environ.get("DASH_SENHA")
    if not senha:
        st.error("O acesso está bloqueado: defina a senha do dash na variável DASH_SENHA.")
        st.stop()
    if st.session_state.get("liberado"):
        return
    with st.form("entrar"):
        st.subheader("Boletins DPL")
        digitada = st.text_input("Senha", type="password")
        if st.form_submit_button("Entrar"):
            if hmac.compare_digest(digitada.encode(), senha.encode()):
                st.session_state["liberado"] = True
                st.rerun()
            st.error("Senha incorreta.")
    st.stop()


@st.cache_data
def logo():
    return base64.b64encode((Path(__file__).parent / "Logo_Branco.png").read_bytes()).decode()


def topo(ano, ultimo):
    texto = ""
    if ultimo:
        quando = datetime.fromisoformat(ultimo["quando"]).astimezone(FUSO)
        texto = f"Último lançamento em {quando:%d/%m/%Y às %H:%M} por {escape(ultimo['autor_nome'])}"
    html(f'<div class="topbar"><img src="data:image/png;base64,{logo()}" alt="DPL Construções">'
         f'<div><div class="nome">Boletins {ano}</div><div class="sub">{texto}</div></div></div>')


def cards(*itens):
    html('<div class="cards">' + "".join(
        f'<div class="card" style="--cor:{cor}"><div class="label">{rotulo}</div>'
        f'<div class="value">{valor}</div><div class="sub">{sub}</div></div>'
        for cor, rotulo, valor, sub in itens) + "</div>")


def barras(nome, x, y, cor, **extra):
    return go.Bar(
        name=nome, x=x, y=y, marker={"color": cor, "cornerradius": 4, **extra.pop("marker", {})},
        text=[brl_curto(v) if v else "" for v in y], textposition="outside", cliponaxis=False,
        textfont={"color": TEXTO, "size": 11}, customdata=[brl(v) for v in y],
        hovertemplate="%{customdata}<extra>" + nome + "</extra>", **extra)


def grafico(titulo, chave, *series, **layout):
    fig = go.Figure(series)
    fig.update_layout(
        title={"text": titulo, "font": {"size": 14, "color": APAGADO}, "x": 0.015, "xanchor": "left"},
        height=400, paper_bgcolor=FUNDO_GRAFICO, plot_bgcolor=FUNDO_GRAFICO, font={"color": TEXTO},
        separators=",.", hovermode="x unified", hoverlabel={"bgcolor": "#0b1220"},
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 1, "xanchor": "right"},
        margin={"l": 100, "r": 20, "t": 80, "b": 20}, bargap=0.35, **layout)
    fig.update_xaxes(showgrid=False, tickfont={"color": APAGADO})
    fig.update_yaxes(gridcolor="rgba(255,255,255,.06)", tickprefix="R$ ", tickformat=",.0f",
                     tickfont={"color": APAGADO}, rangemode="tozero")
    st.plotly_chart(fig, key=chave, config={"displayModeBar": False}, theme=None)


def secao_boletim(linhas):
    html('<div class="titulo">📊 Boletins Anuais</div>')
    r = resumo_boletim(linhas)
    mes = st.selectbox("Mês do gráfico", [None, *range(1, 13)], key="mes_boletim", width=260,
                       format_func=lambda m: MESES[m - 1] if m else "Todos os meses")
    restantes = "1 mês restante" if r.meses_restantes == 1 else f"{r.meses_restantes} meses restantes"
    cards(
        (VERDE, "Total Recebido", brl(r.recebido),
         f"Acumulado até {MESES[r.ultimo_mes - 1]}" if r.ultimo_mes else "Nada lançado ainda"),
        (AZUL, "Meta Anual", brl(r.meta_anual), f"Meta mensal: {brl(r.meta_mensal)}"),
        (VERMELHO if r.gap else VERDE, "Gap Restante", brl(r.gap), r.situacao),
        (LARANJA, "Meta p/ Mês Restante", brl(r.necessario_por_mes), restantes))

    corte = slice(mes - 1, mes) if mes else slice(None)
    nomes = MESES[corte]
    grafico("Recebido vs Meta Mensal + Projeção para fechar o Gap", "g_boletim",
            barras("Recebido", nomes, r.valores[corte], AZUL),
            barras("Necessário p/ fechar gap", nomes, r.projecao[corte], ROXO_PROJECAO),
            go.Scatter(name="Meta Mensal", x=nomes, y=r.metas[corte], mode="lines+markers",
                       line={"color": VERMELHO, "width": 2}, marker={"size": 8},
                       customdata=[brl(v) for v in r.metas[corte]],
                       hovertemplate="%{customdata}<extra>Meta Mensal</extra>"),
            barmode="overlay")


def anel(r):
    volta = 2 * 3.14159265 * 70
    cor = VERDE if r.pct_pago >= 90 else LARANJA if r.pct_pago >= 70 else VERMELHO
    html(f'<div class="caixa anel"><div class="cab">Percentual do Apontado que foi Pago</div>'
         f'<svg viewBox="0 0 160 160"><circle cx="80" cy="80" r="70" stroke="#2a3554" stroke-width="10" fill="none"/>'
         f'<circle cx="80" cy="80" r="70" stroke="{cor}" stroke-width="10" fill="none" stroke-linecap="round"'
         f' stroke-dasharray="{volta}" stroke-dashoffset="{volta * (1 - r.pct_pago / 100)}"'
         f' transform="rotate(-90 80 80)"/><text x="80" y="89" text-anchor="middle" fill="{TEXTO}"'
         f' font-size="26" font-weight="700">{pct(r.pct_pago)}</text></svg>'
         f'<div class="cab">{brl(r.pago)} pagos de {brl(r.validado)} validados</div></div>')


def tabela(titulo, itens, cor):
    total = sum(v for _, v in itens)
    linhas = ""
    for setor, valor in itens:
        parte = valor / total * 100 if total else 0
        linhas += (f'<tr><td>{escape(setor)}</td><td>{brl(valor)}</td><td><span class="barra" '
                   f'style="width:{parte * 0.8:.0f}px;background:{cor}"></span>{pct(parte)}</td></tr>')
    html(f'<div class="caixa"><div class="cab">{titulo} (participação %)</div><table>'
         f'<tr><th>Setor</th><th>Valor</th><th>Participação</th></tr>{linhas}'
         f'<tr class="total"><td>Total</td><td>{brl(total)}</td><td>{"100%" if total else "—"}</td></tr></table></div>')


def secao_custeio(linhas, ano):
    html(f'<div class="titulo">💰 Custeio {ano}</div>')
    if not linhas:
        st.info(f"Nenhum custeio lançado em {ano}.")
        return
    a, b, _ = st.columns([1, 1, 3])
    setor = a.selectbox("Setor", [None, *sorted({l["segmento"] for l in linhas})], key="setor",
                        format_func=lambda s: s or "Todos os setores")
    mes = b.selectbox("Mês", [None, *sorted({l["mes"] for l in linhas})], key="mes_custeio",
                      format_func=lambda m: MESES[m - 1] if m else "Todos os meses")
    filtradas = [l for l in linhas if setor in (None, l["segmento"]) and mes in (None, l["mes"])]
    r = resumo_custeio(filtradas)
    do_validado = lambda v: f"{pct(v / r.validado * 100 if r.validado else 0)} do validado"
    cards(
        (AZUL, "Total Validado", brl(r.validado), f"{len(filtradas)} registros"),
        (VERDE, "Total Pago", brl(r.pago), do_validado(r.pago)),
        (VERMELHO, "Não Pago", brl(r.nao_pago), do_validado(r.nao_pago)),
        (ROXO, "Ordens Extras", brl(r.extra), "Valores pagos a mais"))

    nomes = [MESES_ABREV[m - 1] for m, _, _ in r.por_mes]
    grafico("Validado vs Pago por Mês", "g_custeio",
            barras("Validado", nomes, [v for _, v, _ in r.por_mes], AZUL),
            barras("Pago", nomes, [p for _, _, p in r.por_mes], VERDE),
            barmode="group", bargroupgap=0.06)

    esquerda, direita = st.columns(2)
    with esquerda:
        anel(r)
        tabela("Não Pago por Setor", r.por_segmento["nao_pago"], VERMELHO)
    with direita:
        tabela("Pago por Setor", r.por_segmento["pago"], VERDE)
        tabela("Ordens Extras por Setor", r.por_segmento["pago_a_mais"], ROXO)


@st.fragment(run_every="1m")
def dash():
    con = banco.conectar(caminho_banco())
    try:
        anos = banco.anos(con)
        if not anos:
            st.info("O banco está vazio. Faça a carga das planilhas ou lance pelo bot com /lancar.")
            return
        cabecalho, escolha = st.columns([5, 1], vertical_alignment="bottom")
        # Abre no ano mais recente que já tem algum valor, não no que só tem meta cadastrada.
        com_valor = [a for a in anos if any(l["valor"] for l in banco.ler_boletim(con, a))]
        ano = escolha.selectbox("Ano", anos, index=anos.index(max(com_valor or anos)), key="ano")
        with cabecalho:
            topo(ano, banco.ultimo_lancamento(con))
        secao_boletim(banco.ler_boletim(con, ano))
        secao_custeio(banco.ler_custeio(con, ano), ano)
    finally:
        con.close()


st.set_page_config(page_title="Boletins DPL", page_icon="📊", layout="wide")
html(CSS)
pedir_senha()
dash()
