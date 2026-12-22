"""Bot do Telegram em que o analista lança os valores do mês.

Uso: python -m boletins.bot
"""
import logging
import os
import secrets
import sys
import warnings
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ConversationHandler,
                          MessageHandler, filters)
from telegram.warnings import PTBUserWarning

from . import banco
from .config import caminho_banco, ids_autorizados
from .formato import MESES, MESES_ABREV, brl, ler_valor

ESCOLHER_TIPO, ESCOLHER_ANO, ESCOLHER_MES, ESCOLHER_SEGMENTO, DIGITAR, CONFIRMAR = range(6)

TIPOS = {"valor": "Valor recebido", "meta": "Meta", "custeio": "Custeio"}
PERGUNTAS = {
    "valor": "valor recebido",
    "meta": "meta",
    "pago": "valor PAGO",
    "nao_pago": "valor NÃO PAGO (0 se não houve)",
    "pago_a_mais": "valor PAGO A MAIS (0 se não houve)",
}
ROTULOS = {"valor": "Recebido", "meta": "Meta", "pago": "Pago", "nao_pago": "Não pago",
           "pago_a_mais": "Pago a mais"}


def _teclado(opcoes, prefixo, colunas=1):
    botoes = [InlineKeyboardButton(rotulo, callback_data=f"{prefixo}:{dado}") for dado, rotulo in opcoes]
    return InlineKeyboardMarkup([botoes[i:i + colunas] for i in range(0, len(botoes), colunas)])


def _titulo(l):
    segmento = f" · {l['segmento']}" if l.get("segmento") else ""
    return f"{TIPOS[l['tipo']]} · {MESES[l['mes'] - 1]}/{l['ano']}{segmento}"


class Lancamento:
    def __init__(self, con, autorizados):
        self.con = con
        self.autorizados = autorizados

    async def iniciar(self, update, context):
        usuario = update.effective_user
        if usuario.id not in self.autorizados:
            await update.message.reply_text(
                f"Você ainda não tem acesso. Peça ao responsável para liberar o seu ID: {usuario.id}")
            return ConversationHandler.END
        context.user_data.clear()
        await update.message.reply_text("O que você quer lançar?", reply_markup=_teclado(TIPOS.items(), "tipo"))
        return ESCOLHER_TIPO

    async def tipo(self, update, context):
        tipo = await self._escolha(update)
        campos = list(banco.CAMPOS_CUSTEIO) if tipo == "custeio" else [tipo]
        context.user_data.update(tipo=tipo, campos=campos, novos={})
        ano = datetime.now().year
        # Meta se cadastra para a frente; o que foi recebido pode ser do ano que acabou.
        anos = (ano, ano + 1) if tipo == "meta" else (ano - 1, ano)
        await update.callback_query.edit_message_text(
            f"{TIPOS[tipo]}: de qual ano?", reply_markup=_teclado([(a, str(a)) for a in anos], "ano", 2))
        return ESCOLHER_ANO

    async def ano(self, update, context):
        context.user_data["ano"] = int(await self._escolha(update))
        await update.callback_query.edit_message_text(
            "De qual mês?", reply_markup=_teclado(enumerate(MESES_ABREV, start=1), "mes", 3))
        return ESCOLHER_MES

    async def mes(self, update, context):
        dados = context.user_data
        dados["mes"] = int(await self._escolha(update))
        if dados["tipo"] != "custeio":
            return await self._perguntar_valor(update.callback_query.edit_message_text, dados)
        dados["segmentos"] = banco.segmentos(self.con)
        await update.callback_query.edit_message_text(
            "De qual segmento?", reply_markup=_teclado(enumerate(dados["segmentos"]), "seg"))
        return ESCOLHER_SEGMENTO

    async def segmento(self, update, context):
        dados = context.user_data
        dados["segmento"] = dados["segmentos"][int(await self._escolha(update))]
        return await self._perguntar_valor(update.callback_query.edit_message_text, dados)

    async def digitar(self, update, context):
        dados = context.user_data
        valor = ler_valor(update.message.text)
        if valor is None:
            await update.message.reply_text("Não entendi o valor. Digite só o número, por exemplo 1.234.567,89")
            return DIGITAR
        dados["novos"][dados["campos"][len(dados["novos"])]] = valor
        if len(dados["novos"]) < len(dados["campos"]):
            return await self._perguntar_valor(update.message.reply_text, dados)

        atuais = self._atuais(dados)
        linhas = [_titulo(dados), ""]
        for campo, novo in dados["novos"].items():
            linha = f"{ROTULOS[campo]}: {brl(novo, centavos=True)}"
            if atuais.get(campo) is not None:
                linha += f" (substitui {brl(atuais[campo], centavos=True)})"
            linhas.append(linha)
        # A senha amarra o botão a este resumo: um "Confirmar" antigo não grava outro lançamento.
        dados["senha"] = secrets.token_hex(4)
        await update.message.reply_text("\n".join(linhas) + "\n\nConfirma?", reply_markup=_teclado(
            [(f"sim:{dados['senha']}", "✅ Confirmar"), (f"nao:{dados['senha']}", "❌ Cancelar")], "ok", 2))
        return CONFIRMAR

    async def confirmar(self, update, context):
        dados = context.user_data
        resposta, senha = (await self._escolha(update)).split(":")
        if senha != dados["senha"]:
            await update.callback_query.edit_message_text("Este resumo é antigo. Use o mais recente.")
            return CONFIRMAR
        if resposta == "nao":
            await update.callback_query.edit_message_text("Cancelado, nada foi gravado. Para recomeçar: /lancar")
            return ConversationHandler.END
        self._gravar(dados, banco.Autor(update.effective_user.id, update.effective_user.full_name))
        valores = "\n".join(f"{ROTULOS[c]}: {brl(v, centavos=True)}" for c, v in dados["novos"].items())
        await update.callback_query.edit_message_text(
            f"✅ Gravado\n{_titulo(dados)}\n{valores}\n\nPara outro lançamento: /lancar")
        return ConversationHandler.END

    async def cancelar(self, update, context):
        await update.message.reply_text("Cancelado, nada foi gravado. Para recomeçar: /lancar")
        return ConversationHandler.END

    async def botao_antigo(self, update, context):
        await update.callback_query.answer()
        await update.callback_query.edit_message_text("Este botão não vale mais. Para recomeçar: /lancar")

    async def ajuda(self, update, context):
        await update.message.reply_text("Para lançar os valores do mês, envie /lancar. Para desistir, /cancelar.")

    async def _escolha(self, update):
        await update.callback_query.answer()
        return update.callback_query.data.split(":", 1)[1]

    async def _perguntar_valor(self, responder, dados):
        campo = dados["campos"][len(dados["novos"])]
        await responder(f"{_titulo(dados)}\n\nDigite: {PERGUNTAS[campo]}")
        return DIGITAR

    def _atuais(self, d):
        if d["tipo"] == "custeio":
            linhas = [r for r in banco.ler_custeio(self.con, d["ano"]) if r["segmento"] == d["segmento"]]
        else:
            linhas = banco.ler_boletim(self.con, d["ano"])
        return next((r for r in linhas if r["mes"] == d["mes"]), {})

    def _gravar(self, d, autor):
        if d["tipo"] == "custeio":
            banco.gravar_custeio(self.con, d["ano"], d["mes"], d["segmento"], **d["novos"], autor=autor)
        elif d["tipo"] == "meta":
            banco.gravar_meta(self.con, d["ano"], d["mes"], d["novos"]["meta"], autor)
        else:
            banco.gravar_valor(self.con, d["ano"], d["mes"], d["novos"]["valor"], autor)


def criar_aplicacao(token, con, autorizados, request=None):
    if not autorizados:
        raise ValueError("Defina TELEGRAM_AUTORIZADOS com o ID de quem pode lançar.")
    l = Lancamento(con, autorizados)
    privado = filters.ChatType.PRIVATE
    comecar = CommandHandler("lancar", l.iniciar, privado)

    construtor = Application.builder().token(token)
    if request:
        construtor = construtor.request(request)
    app = construtor.build()
    # Aviso sobre botões de mensagens antigas; aqui eles já são tratados em botao_antigo e na senha.
    warnings.filterwarnings("ignore", ".*per_message=False", PTBUserWarning)
    app.add_handler(ConversationHandler(
        entry_points=[comecar],
        states={
            ESCOLHER_TIPO: [CallbackQueryHandler(l.tipo, "^tipo:")],
            ESCOLHER_ANO: [CallbackQueryHandler(l.ano, "^ano:")],
            ESCOLHER_MES: [CallbackQueryHandler(l.mes, "^mes:")],
            ESCOLHER_SEGMENTO: [CallbackQueryHandler(l.segmento, "^seg:")],
            DIGITAR: [MessageHandler(privado & filters.TEXT & ~filters.COMMAND, l.digitar)],
            CONFIRMAR: [CallbackQueryHandler(l.confirmar, "^ok:")],
        },
        fallbacks=[CommandHandler("cancelar", l.cancelar, privado)],
        allow_reentry=True))
    app.add_handler(CallbackQueryHandler(l.botao_antigo))
    app.add_handler(MessageHandler(privado, l.ajuda))
    return app


def main():
    logging.basicConfig(level=logging.INFO)
    # O httpx escreve a URL de cada chamada no log, e ela contém o token do bot.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    token = os.environ.get("TELEGRAM_TOKEN")
    if not token:
        sys.exit("Defina TELEGRAM_TOKEN com o token criado no @BotFather.")
    try:
        app = criar_aplicacao(token, banco.conectar(caminho_banco()), ids_autorizados())
    except ValueError as erro:
        sys.exit(str(erro))
    app.run_polling(allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY])


if __name__ == "__main__":
    main()
