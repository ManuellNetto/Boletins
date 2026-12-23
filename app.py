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
from boletins.calculos import resumo_boletim, resumo_equipes
from boletins.config import caminho_banco
from boletins.formato import MESES, MESES_ABREV, brl, brl_curto, pct

# Cores do sistema Aderência DPL.
AZUL, AZUL_CLARO, LARANJA, VERMELHO = "#174ac3", "#8fa8e3", "#f5822a", "#b42318"
TEXTO, APAGADO, BORDA = "#14212b", "#52606b", "#dce2e7"
FONTE = "Reddit Sans, sans-serif"
FUSO = ZoneInfo("America/Sao_Paulo")

CSS = """
<style>
.block-container{max-width:1400px;padding-top:3rem}
.cab .sub{color:#52606b;font-size:13px}
.cab .nome{font-size:25px;font-weight:700;line-height:1.3}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:4px 0 14px}
.card,.caixa{background:#fff;border:1px solid #dce2e7;border-radius:10px;padding:14px 16px}
.card .label,.card .sub{color:#52606b;font-size:12px}
.card .value{color:var(--cor);font-size:26px;font-weight:700;line-height:1.3}
.caixa{padding:16px 18px;height:100%}
.caixa .tit{font-size:15px;font-weight:700;margin-bottom:12px}
.caixa table{width:100%;border-collapse:collapse;font-size:13px;margin:0}
.caixa td{padding:5px 0;border:0;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.caixa td:first-child{text-align:left}
.caixa td.trilha{width:35%;padding:5px 10px}
.caixa td + td + td + td{padding-left:12px}
.caixa tr.total td{font-weight:700;border-top:1px solid #dce2e7;padding-top:9px}
.trilho{background:#f4f6f8;border-radius:3px;height:14px}
.trilho div{height:14px;border-radius:3px}
.anel{height:395px;display:flex;flex-direction:column;align-items:center;justify-content:space-between;text-align:center}
.anel svg{width:210px;height:210px}
.anel .sub{color:#52606b;font-size:13px}
.st-key-caixa_boletim,.st-key-caixa_custeio,.st-key-caixa_investimento{background:#fff;border:1px solid #dce2e7;border-radius:10px;padding:16px 18px;gap:0}
.tit-grafico{font-size:15px;font-weight:700;margin-bottom:16px}
[data-testid="stForm"]{background:#fff;max-width:380px;margin:8vh auto 0}
[data-testid="stSidebar"] .marca img{width:130px;display:block;margin-bottom:14px}
[data-testid="stSidebar"] .marca .nome{font-size:16px;font-weight:700}
[data-testid="stSidebar"] .marca .sub{font-size:12px}
[data-testid="stSidebar"] .menu a{display:block;color:#fff;text-decoration:none;padding:9px 10px;border-radius:8px;
  border-left:4px solid transparent}
[data-testid="stSidebar"] .menu a:hover,[data-testid="stSidebar"] .menu a:focus{background:#123a9c;
  border-left-color:#f5822a}
[data-testid="stSidebar"] [data-testid="stSelectbox"] > div *{color:#14212b}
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
        if st.form_submit_button("Entrar", type="primary"):
            if hmac.compare_digest(digitada.encode(), senha.encode()):
                st.session_state["liberado"] = True
                st.rerun()
            st.error("Senha incorreta.")
    st.stop()


@st.cache_data
def logo():
    return base64.b64encode((Path(__file__).parent / "Logo_Branco.png").read_bytes()).decode()


def lateral(anos, ano_inicial):
    with st.sidebar:
        html(f'<div class="marca"><img src="data:image/png;base64,{logo()}" alt="DPL Construções">'
             '<div class="nome">Boletins DPL</div><div class="sub">Custeio e investimento</div></div>')
        html('<div class="menu"><a href="#boletins" target="_self">Boletins anuais</a>'
             '<a href="#custeio" target="_self">Custeio</a>'
             '<a href="#investimento" target="_self">Investimento</a></div>')
        st.divider()
        return st.selectbox("ANO", anos, index=anos.index(ano_inicial), key="ano")


def cabecalho(ancora, titulo, detalhe):
    html(f'<div class="cab" id="{ancora}"><div class="sub">{detalhe}</div><div class="nome">{titulo}</div></div>')


def texto_ultimo_lancamento(ultimo):
    if not ultimo:
        return "nenhum lançamento"
    quando = datetime.fromisoformat(ultimo["quando"]).astimezone(FUSO)
    return f"último lançamento em {quando:%d/%m/%Y às %H:%M} por {escape(ultimo['autor_nome'])}"


def cards(*itens):
    html('<div class="cards">' + "".join(
        f'<div class="card" style="--cor:{cor}"><div class="label">{rotulo}</div>'
        f'<div class="value">{valor}</div><div class="sub">{sub}</div></div>'
        for cor, rotulo, valor, sub in itens) + "</div>")


def barras(nome, x, y, cor, **extra):
    return go.Bar(
        name=nome, x=x, y=y, marker={"color": cor, "cornerradius": 4, **extra.pop("marker", {})},
        text=[brl_curto(v).removeprefix("R$ ") if v else "" for v in y], textposition="outside", textangle=0,
        constraintext="outside", cliponaxis=False,
        textfont={"color": TEXTO, "size": 11}, customdata=[brl(v) for v in y],
        hovertemplate="%{customdata}<extra>" + nome + "</extra>", **extra)


def grafico(titulo, chave, *series, **layout):
    fig = go.Figure(series)
    fig.update_layout(
        height=335, paper_bgcolor="#fff", plot_bgcolor="#fff", font={"color": TEXTO, "family": FONTE},
        separators=",.", hovermode="x unified", hoverlabel={"bgcolor": "#fff", "bordercolor": BORDA},
        legend={"orientation": "h", "y": 1.03, "yanchor": "bottom", "x": 0, "xanchor": "left"},
        margin={"l": 10, "r": 10, "t": 60, "b": 30}, bargap=0.22,
        uniformtext={"minsize": 8, "mode": "hide"}, **layout)
    fig.update_xaxes(showgrid=False, tickfont={"color": APAGADO}, linecolor=BORDA, tickangle=0)
    fig.update_yaxes(gridcolor=BORDA, tickprefix="R$ ", tickformat="~s",
                     tickfont={"color": APAGADO}, rangemode="tozero", automargin=True)
    with st.container(key=f"caixa_{chave}"):
        html(f'<div class="tit-grafico">{titulo}</div>')
        st.plotly_chart(fig, key=f"grafico_{chave}", config={"displayModeBar": False}, theme=None)


def secao_boletim(linhas, ano, ultimo):
    r = resumo_boletim(linhas)
    titulo, filtro = st.columns([4, 1], vertical_alignment="bottom")
    with titulo:
        cabecalho("boletins", "Boletins anuais", f"{ano} · {texto_ultimo_lancamento(ultimo)}")
    mes = filtro.selectbox("Mês do gráfico", [None, *range(1, 13)], key="mes_boletim",
                           format_func=lambda m: MESES[m - 1] if m else "Todos os meses")
    restantes = "1 mês restante" if r.meses_restantes == 1 else f"{r.meses_restantes} meses restantes"
    cards(
        (AZUL, "Total recebido", brl(r.recebido),
         f"Acumulado até {MESES[r.ultimo_mes - 1]}" if r.ultimo_mes else "Nada lançado ainda"),
        (AZUL, "Meta anual", brl(r.meta_anual), f"Meta mensal: {brl(r.meta_mensal)}"),
        (VERMELHO if r.gap else AZUL, "Gap restante", brl(r.gap), r.situacao),
        (TEXTO, "Meta por mês restante", brl(r.necessario_por_mes), restantes))

    corte = slice(mes - 1, mes) if mes else slice(None)
    nomes = MESES_ABREV[corte]
    grafico("Recebido vs meta mensal e projeção para fechar o gap", "boletim",
            barras("Recebido", nomes, r.valores[corte], AZUL),
            barras("Necessário para fechar o gap", nomes, r.projecao[corte], AZUL_CLARO),
            go.Scatter(name="Meta mensal", x=nomes, y=r.metas[corte], mode="lines+markers",
                       line={"color": LARANJA, "width": 2, "dash": "dash"}, marker={"size": 8},
                       customdata=[brl(v) for v in r.metas[corte]],
                       hovertemplate="%{customdata}<extra>Meta mensal</extra>"),
            barmode="overlay")


def anel(r):
    volta = 2 * 3.14159265 * 70
    html(f'<div class="caixa anel"><div class="tit">Percentual do apontado que foi pago</div>'
         f'<svg viewBox="0 0 160 160"><circle cx="80" cy="80" r="70" stroke="{BORDA}" stroke-width="12" fill="none"/>'
         f'<circle cx="80" cy="80" r="70" stroke="{AZUL}" stroke-width="12" fill="none"'
         f' stroke-dasharray="{volta}" stroke-dashoffset="{volta * (1 - min(r.pct_pago, 100) / 100)}"'
         f' transform="rotate(-90 80 80)"/><text x="80" y="89" text-anchor="middle" fill="{AZUL}"'
         f' font-size="26" font-weight="700">{pct(r.pct_pago)}</text></svg>'
         f'<div class="sub">{brl(r.pago)} pagos de {brl(r.validado)} validados</div></div>')


def por_equipe(titulo, itens, cor):
    total = sum(v for _, v in itens)
    linhas = ""
    for equipe, valor in itens:
        parte = valor / total * 100 if total else 0
        linhas += (f'<tr><td>{escape(equipe)}</td><td class="trilha"><div class="trilho">'
                   f'<div style="width:{parte:.1f}%;background:{cor}"></div></div></td>'
                   f'<td>{brl(valor)}</td><td>{pct(parte)}</td></tr>')
    html(f'<div class="caixa"><div class="tit">{titulo}</div><table>{linhas}'
         f'<tr class="total"><td>Total</td><td class="trilha"></td><td>{brl(total)}</td>'
         f'<td>{"100%" if total else "—"}</td></tr></table></div>')


def secao_equipes(tipo, linhas, ano):
    titulo, a, b = st.columns([3, 1, 1], vertical_alignment="bottom")
    with titulo:
        cabecalho(tipo.lower(), tipo, f"{ano} · validado, pago e pago a mais por equipe")
    if not linhas:
        st.info(f"Nenhum {tipo.lower()} lançado em {ano}.")
        return
    equipe = a.selectbox("Equipe", [None, *sorted({l["equipe"] for l in linhas})], key=f"equipe_{tipo}",
                         format_func=lambda s: s or "Todas as equipes")
    mes = b.selectbox("Mês", [None, *sorted({l["mes"] for l in linhas})], key=f"mes_{tipo}",
                      format_func=lambda m: MESES[m - 1] if m else "Todos os meses")
    filtradas = [l for l in linhas if equipe in (None, l["equipe"]) and mes in (None, l["mes"])]
    r = resumo_equipes(filtradas)
    do_validado = lambda v: f"{pct(v / r.validado * 100 if r.validado else 0)} do validado"
    cards(
        (AZUL, "Total validado", brl(r.validado), f"{len(filtradas)} registros"),
        (AZUL, "Total pago", brl(r.pago), do_validado(r.pago)),
        (VERMELHO, "Não pago", brl(r.nao_pago), do_validado(r.nao_pago)),
        (TEXTO, "Pago a mais", brl(r.extra), "Serviços atrasados de outros meses"))

    nomes = [MESES_ABREV[m - 1] for m, _, _ in r.por_mes]
    esquerda, direita = st.columns([2, 1])
    with esquerda:
        grafico("Validado vs pago por mês", tipo.lower(),
                barras("Validado", nomes, [v for _, v, _ in r.por_mes], AZUL_CLARO),
                barras("Pago", nomes, [p for _, _, p in r.por_mes], AZUL),
                barmode="group", bargroupgap=0.04)
    with direita:
        anel(r)
    for coluna, titulo_equipe, campo, cor in zip(
            st.columns(3), ("Pago por equipe", "Não pago por equipe", "Pago a mais por equipe"),
            ("pago", "nao_pago", "pago_a_mais"), (AZUL, VERMELHO, LARANJA)):
        with coluna:
            por_equipe(titulo_equipe, r.por_equipe[campo], cor)


def ler(funcao, *args):
    con = banco.conectar(caminho_banco())
    try:
        return funcao(con, *args)
    finally:
        con.close()


@st.fragment(run_every="1m")
def dash(ano):
    secao_boletim(ler(banco.ler_boletim, ano), ano, ler(banco.ultimo_lancamento))
    linhas = ler(banco.ler_equipes, ano)
    for tipo in banco.TIPOS:
        secao_equipes(tipo, [l for l in linhas if l["tipo"] == tipo], ano)


def principal():
    anos = ler(banco.anos)
    if not anos:
        st.info("O banco está vazio. Faça a carga das planilhas ou lance pelo bot com /lancar.")
        return
    # Abre no ano mais recente que já tem algum valor, não no que só tem meta cadastrada.
    com_valor = [a for a in anos if any(l["valor"] for l in ler(banco.ler_boletim, a))]
    dash(lateral(anos, max(com_valor or anos)))


st.set_page_config(page_title="Boletins DPL", page_icon="📊", layout="wide")
html(CSS)
pedir_senha()
principal()
