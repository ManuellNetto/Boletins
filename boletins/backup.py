"""Copia o banco com segurança, mesmo com o bot e o dash ligados.

Uso: python -m boletins.backup PASTA
"""
import sqlite3
import sys
from datetime import date
from pathlib import Path

from .config import caminho_banco


def fazer_backup(banco, pasta, hoje, manter=30):
    if not Path(banco).exists():
        raise FileNotFoundError(f"Banco não encontrado: {banco}")
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"boletins-{hoje:%Y-%m-%d}.db"
    origem, copia = sqlite3.connect(banco), sqlite3.connect(destino)
    try:
        origem.backup(copia)
    finally:
        copia.close()
        origem.close()
    for antigo in sorted(pasta.glob("boletins-????-??-??.db"))[:-manter]:
        antigo.unlink()
    return destino


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print("Backup salvo em", fazer_backup(caminho_banco(), sys.argv[1], date.today()))
