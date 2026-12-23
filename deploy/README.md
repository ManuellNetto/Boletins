# Instalar na VM Linux

O instalador põe três serviços na VM: o dash, o bot e um backup diário do banco. Ele usa pasta, usuário e porta próprios, então não mexe nos outros serviços que já rodam lá.

Precisa de systemd e Python 3.11 ou mais novo (no Ubuntu 22.04: `sudo apt install python3.11 python3.11-venv`).

## 1. Dash

Na VM:

```bash
git clone https://github.com/ManuellNetto/Boletins.git boletins-codigo
cd boletins-codigo
sudo bash deploy/instalar.sh
```

O instalador pede uma senha para o dash, carrega as planilhas no banco e termina com "Pronto". O dash fica na porta 8502, visível só dentro da VM. Se a porta estiver ocupada, ele avisa e não muda nada; escolha outra com `sudo DASH_PORTA=8510 bash deploy/instalar.sh`.

## 2. Túnel da Cloudflare

Use o túnel que já existe. O caminho depende de como ele foi criado.

**Pelo painel da Cloudflare:** Networking > Tunnels > seu túnel > Routes > Add route > Published application. Escolha o endereço, por exemplo `boletins` no domínio da empresa, e em Service URL ponha `http://localhost:8502`.

**Por arquivo na VM** (`config.yml` do cloudflared): inclua a regra antes da última linha, sem apagar as que já existem.

```yaml
ingress:
  # ... regras que já existem ...
  - hostname: boletins.SEU-DOMINIO
    service: http://localhost:8502
  - service: http_status:404
```

Depois confira e aplique. Reiniciar o cloudflared derruba por alguns segundos os outros serviços do túnel.

```bash
cloudflared tunnel ingress validate
cloudflared tunnel route dns NOME-DO-TUNEL boletins.SEU-DOMINIO
sudo systemctl restart cloudflared
```

## 3. Bot do Telegram

1. No Telegram, fale com o @BotFather, mande `/newbot` e copie o token.
2. Na VM, rode `sudo bash deploy/instalar.sh token` e cole o token.
3. Quem vai lançar manda `/lancar` para o bot, que responde com o ID da pessoa.
4. Libere cada pessoa com `sudo bash deploy/instalar.sh autorizar ID`.

## Atualizar

```bash
cd boletins-codigo && git pull && sudo bash deploy/instalar.sh
```

A senha, o token e os lançamentos são mantidos. Antes de trocar o programa, o instalador guarda uma cópia do banco em `/var/lib/boletins/antes-de-atualizar`.

## Onde fica cada coisa

| O quê | Onde |
|---|---|
| Programa | `/opt/boletins` |
| Senha, token e IDs liberados | `/etc/boletins.env` (só o root lê) |
| Banco | `/var/lib/boletins/boletins.db` |
| Backups, um por dia, últimos 30 | `/var/lib/boletins/backup` |
| Mensagens de erro | `journalctl -u boletins-dash` e `journalctl -u boletins-bot` |

Os backups ficam na mesma VM. Copie essa pasta para outro lugar de tempos em tempos.

## Desinstalar

```bash
sudo systemctl disable --now boletins-dash boletins-bot boletins-backup.timer
sudo rm /etc/systemd/system/boletins-*
sudo systemctl daemon-reload
```

O banco e a configuração continuam na VM até você apagar as pastas da tabela acima.
