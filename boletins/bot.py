"""Bot do Telegram em que o analista lança os valores do mês.

Uso: python -m boletins.bot
"""
import logging
import os
import secrets
import sys
import unicodedata
import warnings
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ConversationHandler,
                          MessageHandler, filters)
from telegram.warnings import PTBUserWarning

from . import banco
from .config import FUSO, caminho_banco, ids_autorizados
from .formato import MESES, MESES_ABREV, brl, ler_valor

MES, EQUIPE, NOVA_EQUIPE, TIPO, META_ANO, META_MES, DIGITAR, CONFIRMAR = range(8)

PERGUNTAS = {
    "validado": "valor VALIDADO",
    "pago": "valor PAGO",
    "nao_pago": "valor NÃO PAGO (0 se não houve)",
    "pago_a_mais": "valor PAGO A MAIS (0 se não houve)",
    "meta": "meta do mês",
}
ROTULOS = {"validado": "Validado", "pago": "Pago", "nao_pago": "Não pago", "pago_a_mais": "Pago a mais",
           "meta": "Meta"}


def ultimos_meses(hoje):
    """Os 12 meses que terminam no atual, do mais antigo para o mais novo."""
    atual = hoje.year * 12 + hoje.month - 1
    return [(m // 12, m % 12 + 1) for m in range(atual - 11, atual + 1)]


def _teclado(opcoes, prefixo, colunas=1):
    botoes = [InlineKeyboardButton(rotulo, callback_data=f"{prefixo}:{dado}") for dado, rotulo in opcoes]
    return InlineKeyboardMarkup([botoes[i:i + colunas] for i in range(0, len(botoes), colunas)])


def _nome_do_mes(ano, mes):
    return f"{MESES[mes - 1]}/{ano}"


def _titulo(d):
    partes = [_nome_do_mes(d["ano"], d["mes"])] if "mes" in d else []
    return " · ".join(partes + [d[c] for c in ("equipe", "tipo") if c in d])


def _sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.upper()) if not unicodedata.combining(c))


class Lancamento:
    def __init__(self, con, autorizados):
        self.con = con
        self.autorizados = autorizados

    async def _pode(self, update):
        usuario = update.effective_user
        if usuario.id in self.autorizados:
            return True
        await update.effective_message.reply_text(
            f"Você ainda não tem acesso. Peça ao responsável para liberar o seu ID: {usuario.id}")
        return False

    # Lançamento das equipes: mês, equipe, tipo e os quatro valores

    async def lancar(self, update, context):
        if not await self._pode(update):
            return ConversationHandler.END
        context.user_data.clear()
        context.user_data.update(campos=banco.CAMPOS_EQUIPE, novos={})
        meses = [(f"{a}:{m}", f"{MESES_ABREV[m - 1]}/{a % 100}") for a, m in ultimos_meses(datetime.now(FUSO))]
        await update.message.reply_text("Qual é o mês do lançamento?", reply_markup=_teclado(meses, "mes", 3))
        return MES

    async def mes(self, update, context):
        dados = context.user_data
        dados["ano"], dados["mes"] = map(int, (await self._escolha(update)).split(":"))
        dados["equipes"] = banco.equipes(self.con)
        opcoes = [*enumerate(dados["equipes"]), ("nova", "➕ Outra equipe")]
        await update.callback_query.edit_message_text(
            f"{_titulo(dados)}\n\nQual é a equipe?", reply_markup=_teclado(opcoes, "equipe", 2))
        return EQUIPE

    async def equipe(self, update, context):
        dados = context.user_data
        escolha = await self._escolha(update)
        if escolha == "nova":
            await update.callback_query.edit_message_text(f"{_titulo(dados)}\n\nDigite o nome da equipe")
            return NOVA_EQUIPE
        dados["equipe"] = dados["equipes"][int(escolha)]
        return await self._perguntar_tipo(update.callback_query.edit_message_text, dados)

    async def nova_equipe(self, update, context):
        dados = context.user_data
        nome = " ".join(update.message.text.upper().split())
        if not 2 <= len(nome) <= 30:
            await update.message.reply_text("O nome precisa ter de 2 a 30 letras. Digite de novo")
            return NOVA_EQUIPE
        # "manutencao" é a mesma equipe que "MANUTENÇÃO".
        dados["equipe"] = next((e for e in dados["equipes"] if _sem_acento(e) == _sem_acento(nome)), nome)
        return await self._perguntar_tipo(update.message.reply_text, dados)

    async def _perguntar_tipo(self, responder, dados):
        await responder(f"{_titulo(dados)}\n\nÉ Custeio ou Investimento?",
                        reply_markup=_teclado([(t, t) for t in banco.TIPOS], "tipo", 2))
        return TIPO

    async def tipo(self, update, context):
        context.user_data["tipo"] = await self._escolha(update)
        return await self._perguntar_valor(update.callback_query.edit_message_text, context.user_data)

    # Meta do mês

    async def meta(self, update, context):
        if not await self._pode(update):
            return ConversationHandler.END
        context.user_data.clear()
        context.user_data.update(campos=("meta",), novos={})
        ano = datetime.now(FUSO).year
        await update.message.reply_text(
            "Meta de qual ano?", reply_markup=_teclado([(a, str(a)) for a in (ano, ano + 1)], "ano", 2))
        return META_ANO

    async def meta_ano(self, update, context):
        context.user_data["ano"] = int(await self._escolha(update))
        await update.callback_query.edit_message_text(
            "De qual mês?", reply_markup=_teclado(enumerate(MESES_ABREV, start=1), "metames", 3))
        return META_MES

    async def meta_mes(self, update, context):
        context.user_data["mes"] = int(await self._escolha(update))
        return await self._perguntar_valor(update.callback_query.edit_message_text, context.user_data)

    # Valores e confirmação

    async def _perguntar_valor(self, responder, dados):
        campo = dados["campos"][len(dados["novos"])]
        await responder(f"{_titulo(dados)}\n\nDigite: {PERGUNTAS[campo]}")
        return DIGITAR

    async def digitar(self, update, context):
        dados = context.user_data
        valor = ler_valor(update.message.text)
        if valor is None:
            await update.message.reply_text("Não entendi o valor. Digite só o número, por exemplo 1.234.567,89")
            return DIGITAR
        dados["novos"][dados["campos"][len(dados["novos"])]] = valor
        if len(dados["novos"]) < len(dados["campos"]):
            return await self._perguntar_valor(update.message.reply_text, dados)

        # A senha amarra o botão a este resumo: um "Confirmar" antigo não grava outro lançamento.
        dados["senha"] = secrets.token_hex(4)
        await update.message.reply_text(self._resumo(dados) + "\n\nConfirma?", reply_markup=_teclado(
            [(f"sim:{dados['senha']}", "✅ Confirmar"), (f"nao:{dados['senha']}", "❌ Cancelar")], "ok", 2))
        return CONFIRMAR

    def _resumo(self, dados):
        atuais, novos = self._atuais(dados), dados["novos"]
        linhas = [_titulo(dados), ""]
        for campo, novo in novos.items():
            linha = f"{ROTULOS[campo]}: {brl(novo, centavos=True)}"
            if atuais.get(campo) is not None:
                linha += f" (substitui {brl(atuais[campo], centavos=True)})"
            linhas.append(linha)
        if "validado" in novos:
            soma = novos["pago"] + novos["nao_pago"]
            if abs(soma - novos["validado"]) >= 0.01:
                linhas += ["", f"⚠️ Pago + não pago dá {brl(soma, centavos=True)}, diferente do validado."]
        return "\n".join(linhas)

    async def confirmar(self, update, context):
        dados = context.user_data
        resposta, senha = (await self._escolha(update)).split(":")
        if senha != dados["senha"]:
            await update.callback_query.edit_message_text("Este resumo é antigo. Use o mais recente.")
            return CONFIRMAR
        if resposta == "nao":
            await update.callback_query.edit_message_text("Cancelado, nada foi gravado. Para recomeçar: /lancar")
            return ConversationHandler.END

        autor = self._autor(update)
        ano, mes, novos = dados["ano"], dados["mes"], dados["novos"]
        valores = "\n".join(f"{ROTULOS[c]}: {brl(v, centavos=True)}" for c, v in novos.items())
        texto, teclado = f"✅ Gravado\n{_titulo(dados)}\n{valores}\n\n", None
        if "meta" in novos:
            banco.gravar_meta(self.con, ano, mes, novos["meta"], autor)
        else:
            banco.gravar_equipe(self.con, ano, mes, dados["equipe"], dados["tipo"], **novos, autor=autor)
            soma = brl(banco.soma_das_equipes(self.con, ano, mes), centavos=True)
            fechado = banco.total_fechado(self.con, ano, mes)
            if fechado is None:
                texto += f"Boletim de {_nome_do_mes(ano, mes)} até agora (pago + pago a mais): {soma}\n\n"
            else:
                texto += (f"O boletim de {_nome_do_mes(ano, mes)} continua com o total já fechado de "
                          f"{brl(fechado, centavos=True)}. A soma das equipes está em {soma}.\n\n")
                teclado = _teclado([(f"{ano}:{mes}", "Usar a soma das equipes")], "soma")
        await update.callback_query.edit_message_text(
            texto + "Para outro lançamento: /lancar", reply_markup=teclado)
        return ConversationHandler.END

    async def usar_soma(self, update, context):
        ano, mes = map(int, (await self._escolha(update)).split(":"))
        if not await self._pode(update):
            return
        banco.usar_soma(self.con, ano, mes, self._autor(update))
        soma = brl(banco.soma_das_equipes(self.con, ano, mes), centavos=True)
        await update.callback_query.edit_message_text(
            f"✅ O boletim de {_nome_do_mes(ano, mes)} agora é a soma das equipes: {soma}\n\n"
            "Para outro lançamento: /lancar")

    async def cancelar(self, update, context):
        await update.message.reply_text("Cancelado, nada foi gravado. Para recomeçar: /lancar")
        return ConversationHandler.END

    async def botao_antigo(self, update, context):
        await update.callback_query.answer()
        await update.callback_query.edit_message_text("Este botão não vale mais. Para recomeçar: /lancar")

    async def ajuda(self, update, context):
        await update.message.reply_text(
            "/lancar: valores de uma equipe no mês\n/meta: meta do mês\n/cancelar: desistir do lançamento")

    async def _escolha(self, update):
        await update.callback_query.answer()
        return update.callback_query.data.split(":", 1)[1]

    def _autor(self, update):
        return banco.Autor(update.effective_user.id, update.effective_user.full_name)

    def _atuais(self, d):
        if "meta" in d["novos"]:
            linhas = banco.ler_boletim(self.con, d["ano"])
        else:
            linhas = [r for r in banco.ler_equipes(self.con, d["ano"])
                      if (r["equipe"], r["tipo"]) == (d["equipe"], d["tipo"])]
        return next((r for r in linhas if r["mes"] == d["mes"]), {})


def criar_aplicacao(token, con, autorizados, request=None):
    l = Lancamento(con, autorizados)
    privado = filters.ChatType.PRIVATE
    texto = privado & filters.TEXT & ~filters.COMMAND

    construtor = Application.builder().token(token)
    if request:
        construtor = construtor.request(request)
    app = construtor.build()
    # Aviso sobre botões de mensagens antigas; aqui eles já são tratados em botao_antigo e na senha.
    warnings.filterwarnings("ignore", ".*per_message=False", PTBUserWarning)
    app.add_handler(ConversationHandler(
        entry_points=[CommandHandler("lancar", l.lancar, privado), CommandHandler("meta", l.meta, privado)],
        states={
            MES: [CallbackQueryHandler(l.mes, "^mes:")],
            EQUIPE: [CallbackQueryHandler(l.equipe, "^equipe:")],
            NOVA_EQUIPE: [MessageHandler(texto, l.nova_equipe)],
            TIPO: [CallbackQueryHandler(l.tipo, "^tipo:")],
            META_ANO: [CallbackQueryHandler(l.meta_ano, "^ano:")],
            META_MES: [CallbackQueryHandler(l.meta_mes, "^metames:")],
            DIGITAR: [MessageHandler(texto, l.digitar)],
            CONFIRMAR: [CallbackQueryHandler(l.confirmar, "^ok:")],
        },
        fallbacks=[CommandHandler("cancelar", l.cancelar, privado)],
        allow_reentry=True))
    app.add_handler(CallbackQueryHandler(l.usar_soma, r"^soma:\d+:\d+$"))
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
    autorizados = ids_autorizados()
    if not autorizados:
        logging.warning("TELEGRAM_AUTORIZADOS está vazio: ninguém consegue lançar, o bot só informa o ID.")
    app = criar_aplicacao(token, banco.conectar(caminho_banco()), autorizados)
    app.run_polling(allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY])


if __name__ == "__main__":
    main()
