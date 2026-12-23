#!/usr/bin/env bash
# Instala ou atualiza o dash, o bot e o backup diário dos boletins em uma VM Linux com systemd.
#
#   sudo bash deploy/instalar.sh                  instala ou atualiza
#   sudo bash deploy/instalar.sh token            grava o token do bot e liga o bot
#   sudo bash deploy/instalar.sh autorizar ID     libera uma pessoa no bot
set -euo pipefail

APP=/opt/boletins
CONFIG=/etc/boletins.env
DADOS=/var/lib/boletins
ORIGEM=$(cd "$(dirname "$0")/.." && pwd)

erro() { echo "ERRO: $*" >&2; exit 1; }
ler_config() { sed -n "s/^$1=//p" "$CONFIG"; }
gravar_config() {  # troca o valor da chave sem mostrar nada na tela
    local novo; novo=$(mktemp "$CONFIG.XXXX")
    grep -v "^$1=" "$CONFIG" > "$novo" || true
    printf '%s=%s\n' "$1" "$2" >> "$novo"
    chmod 600 "$novo"; mv "$novo" "$CONFIG"
}

[ "$(id -u)" = 0 ] || erro "rode com sudo."

pedir_token() {
    local token
    read -rsp "Token do @BotFather (não aparece na tela): " token; echo
    [[ $token =~ ^[0-9]+:[A-Za-z0-9_-]+$ ]] || erro "isso não parece um token do BotFather."
    gravar_config TELEGRAM_TOKEN "$token"
}
ligar_bot() { systemctl enable boletins-bot; systemctl restart boletins-bot; }

case "${1:-}" in
    "") ;;
    token)
        [ -f "$CONFIG" ] || erro "instale primeiro, sem argumentos."
        pedir_token; ligar_bot
        echo "Bot ligado. Mande /lancar para ele no Telegram para descobrir o seu ID."
        exit ;;
    autorizar)
        [ -f "$CONFIG" ] || erro "instale primeiro, sem argumentos."
        [[ ${2:-} =~ ^[0-9]+$ ]] || erro "informe o ID numérico, por exemplo: autorizar 123456789"
        atuais=$(ler_config TELEGRAM_AUTORIZADOS)
        [[ ",$atuais," == *",$2,"* ]] || gravar_config TELEGRAM_AUTORIZADOS "${atuais:+$atuais,}$2"
        ligar_bot
        echo "ID $2 liberado."
        exit ;;
    *) erro "opção desconhecida: $1" ;;
esac

command -v systemctl >/dev/null || erro "esta VM não usa systemd."
PYTHON=
for p in python3 python3.14 python3.13 python3.12 python3.11; do
    if command -v $p >/dev/null && $p -c 'import sys, venv, ensurepip; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
        PYTHON=$p; break
    fi
done
[ -n "$PYTHON" ] || erro "falta o Python 3.11 ou mais novo com venv. No Ubuntu ou Debian: apt install python3.11 python3.11-venv (ou python3-venv, se o python3 já for novo)."

if [ ! -f "$CONFIG" ]; then
    PORTA=${DASH_PORTA:-8502}
    "$PYTHON" -c 'import socket, sys; socket.socket().bind(("127.0.0.1", int(sys.argv[1])))' "$PORTA" 2>/dev/null \
        || erro "a porta $PORTA já está em uso. Escolha outra: sudo DASH_PORTA=8510 bash deploy/instalar.sh"
    read -rsp "Crie a senha do dash (não aparece na tela): " senha; echo
    [[ $senha =~ ^[A-Za-z0-9@%+=:,.!_-]{8,}$ ]] || erro "use 8 ou mais letras sem acento, números ou @ % + = : , . ! _ -"
    install -m 600 /dev/null "$CONFIG"
    printf 'DASH_PORTA=%s\nDASH_SENHA=%s\nTELEGRAM_TOKEN=\nTELEGRAM_AUTORIZADOS=\n' "$PORTA" "$senha" > "$CONFIG"
fi

id boletins >/dev/null 2>&1 || useradd --system --home-dir "$DADOS" --shell /usr/sbin/nologin boletins
install -d -o boletins -g boletins -m 700 "$DADOS"
install -d "$APP"

if [ -f "$DADOS/boletins.db" ] && [ -f "$APP/boletins/backup.py" ]; then
    echo "Guardando uma cópia do banco antes de atualizar"
    copia="$DADOS/antes-de-atualizar/$(date +%Y-%m-%d-%H%M%S)"
    (cd "$APP" && runuser -u boletins -- env BOLETINS_DB="$DADOS/boletins.db" .venv/bin/python -m boletins.backup "$copia")
fi

echo "Copiando o programa para $APP"
for item in app.py boletins .streamlit static Logo_Branco.png requirements.txt; do
    rm -rf "${APP:?}/$item"
    cp -r "$ORIGEM/$item" "$APP/$item"
done
chmod -R a+rX "$APP"

echo "Instalando as bibliotecas (leva alguns minutos na primeira vez)"
[ -x "$APP/.venv/bin/python" ] || "$PYTHON" -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install --quiet --disable-pip-version-check -r "$APP/requirements.txt"

if [ ! -f "$DADOS/boletins.db" ]; then
    echo "Carregando as planilhas no banco"
    carga=$(mktemp -d); trap 'rm -rf "$carga"' EXIT
    cp "$ORIGEM/Boletim.xlsx" "$ORIGEM/CUSTEIO_2026.xlsx" "$carga"
    chown -R boletins "$carga"
    (cd "$APP" && runuser -u boletins -- env BOLETINS_DB="$DADOS/boletins.db" .venv/bin/python -m boletins.importar \
        "$carga/Boletim.xlsx" "$carga/CUSTEIO_2026.xlsx" 2026)
fi

cp "$ORIGEM"/deploy/boletins-*.service "$ORIGEM"/deploy/boletins-*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable boletins-dash
systemctl restart boletins-dash
systemctl enable --now boletins-backup.timer
if [ -n "$(ler_config TELEGRAM_TOKEN)" ]; then ligar_bot; fi

PORTA=$(ler_config DASH_PORTA)
for _ in $(seq 30); do
    if "$PYTHON" -c 'import sys, urllib.request; urllib.request.urlopen(f"http://127.0.0.1:{sys.argv[1]}/_stcore/health", timeout=2)' "$PORTA" 2>/dev/null; then
        echo "Pronto: o dash está rodando em http://localhost:$PORTA (só dentro da VM)."
        exit
    fi
    sleep 1
done
erro "o dash não respondeu. Veja o motivo com: journalctl -u boletins-dash -n 50"
