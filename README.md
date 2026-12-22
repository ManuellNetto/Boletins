# Boletins
Proposta de dash usando: HTML, CSS e JavaScript, para visualizar recebimento de boletins de pagamento. 


https://manuellnetto.github.io/Boletins/


## Versão em Streamlit com bot do Telegram

O analista lança os valores do mês pelo bot, o bot grava em um banco SQLite e o dash em Streamlit lê esse banco (atualiza sozinho a cada minuto). As planilhas servem só para a carga inicial.

| Arquivo | O que faz |
|---|---|
| `app.py` | Dash em Streamlit, com senha |
| `boletins/bot.py` | Bot do Telegram |
| `boletins/banco.py` | Banco e histórico de quem lançou o quê |
| `boletins/calculos.py` | Contas do dash |
| `boletins/importar.py` | Carga inicial das planilhas |

### Como rodar (Linux)

O dash e o bot precisam rodar na mesma máquina, porque dividem o arquivo do banco.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # preencha a senha, o token e os IDs
set -a; . ./.env; set +a

python -m boletins.importar Boletim.xlsx CUSTEIO_2026.xlsx 2026   # só na primeira vez
streamlit run app.py          # dash, em http://localhost:8501
python -m boletins.bot        # bot, em outro terminal com o mesmo .env carregado
```

No domínio da empresa, publique o dash sempre com HTTPS e faça backup da pasta `dados/`.

### Bot

- `/lancar`: escolhe valor recebido, meta ou custeio, depois o ano e o mês, digita o valor e confirma.
- `/cancelar`: desiste do lançamento.
- Lançar de novo o mesmo mês corrige o valor anterior. O histórico fica na tabela `lancamentos`.

### Testes

```bash
pip install pytest && pytest
```
