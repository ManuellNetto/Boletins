"""Configuração por variáveis de ambiente (veja .env.example)."""
import os
from pathlib import Path


def caminho_banco():
    return Path(os.environ.get("BOLETINS_DB", "dados/boletins.db"))


def ids_autorizados():
    return {int(i) for i in os.environ.get("TELEGRAM_AUTORIZADOS", "").replace(",", " ").split()}
