"""Leitura e exibição de valores e meses no formato brasileiro."""
import re

MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
         "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]
MESES_ABREV = [m[:3] for m in MESES]

_BRASILEIRO = re.compile(r"\d{1,3}(\.\d{3})+(,\d{1,2})?|\d+(,\d{1,2})?")
_PONTO_DECIMAL = re.compile(r"\d+\.\d{1,2}")


def ler_valor(texto):
    """Converte o que foi digitado em número; None se não der para entender."""
    s = re.sub(r"^R\$", "", texto.strip(), flags=re.IGNORECASE).strip()
    if _BRASILEIRO.fullmatch(s):
        return float(s.replace(".", "").replace(",", "."))
    if _PONTO_DECIMAL.fullmatch(s):
        return float(s)
    return None


def numero_do_mes(texto):
    """'MARÇO' -> 3; None para linhas que não são mês, como 'Total'."""
    inicio = str(texto or "").strip().lower()[:3]
    for i, abrev in enumerate(MESES_ABREV, start=1):
        if inicio == abrev.lower():
            return i
    return None


def _trocar_separadores(s):
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def brl(v, centavos=False):
    return "R$ " + _trocar_separadores(f"{v or 0:,.{2 if centavos else 0}f}")


def brl_curto(v):
    if abs(v) >= 1_000_000:
        return "R$ " + _trocar_separadores(f"{v / 1_000_000:.1f}") + "M"
    if abs(v) >= 1_000:
        return "R$ " + _trocar_separadores(f"{v / 1_000:.0f}") + "k"
    return f"R$ {v:.0f}"


def pct(v):
    return _trocar_separadores(f"{v:.1f}") + "%"
