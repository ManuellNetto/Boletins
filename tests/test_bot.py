"""Conversa com o bot de verdade; só a rede do Telegram é simulada."""
import asyncio
import json
from datetime import datetime

from telegram import Update
from telegram.request import BaseRequest

from boletins import banco
from boletins.bot import criar_aplicacao

ANA, ESTRANHO = 10, 99
ANO = datetime.now().year


class TelegramSimulado(BaseRequest):
    def __init__(self):
        self.enviados = []

    @property
    def read_timeout(self):
        return 5

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    async def do_request(self, url, method, request_data=None, **_):
        metodo = url.rsplit("/", 1)[1]
        dados = request_data.parameters if request_data else {}
        if metodo == "getMe":
            r = {"id": 1, "is_bot": True, "first_name": "Bot", "username": "bot"}
        elif metodo == "answerCallbackQuery":
            r = True
        else:
            self.enviados.append(dados)
            r = {"message_id": 1, "date": 0, "chat": {"id": 1, "type": "private"}, "text": "x"}
        return 200, json.dumps({"ok": True, "result": r}).encode()


class Conversa:
    def __init__(self, con, usuario=ANA, chat="private", autorizados=frozenset({ANA})):
        self.rede = TelegramSimulado()
        self.app = criar_aplicacao("1:teste", con, autorizados, request=self.rede)
        self.usuario = {"id": usuario, "is_bot": False, "first_name": "Ana"}
        self.chat = {"id": usuario if chat == "private" else -5, "type": chat, "title": "g"}
        self.n = 0

    async def _receber(self, corpo):
        self.n += 1
        await self.app.process_update(Update.de_json({"update_id": self.n, **corpo}, self.app.bot))

    async def texto(self, t):
        msg = {"message_id": 1, "date": 0, "chat": self.chat, "from": self.usuario, "text": t}
        if t.startswith("/"):
            msg["entities"] = [{"type": "bot_command", "offset": 0, "length": len(t)}]
        await self._receber({"message": msg})

    async def botao(self, rotulo):
        """Aperta um botão que está de fato na última mensagem."""
        teclado = self.rede.enviados[-1]["reply_markup"]["inline_keyboard"]
        dado = next(b["callback_data"] for linha in teclado for b in linha if b["text"] == rotulo)
        await self.dado(dado)

    async def dado(self, dado):
        await self._receber({"callback_query": {
            "id": "1", "from": self.usuario, "chat_instance": "1", "data": dado,
            "message": {"message_id": 1, "date": 0, "chat": self.chat, "text": "x"}}})

    @property
    def ultima(self):
        return self.rede.enviados[-1]["text"]

    def rodar(self, *passos):
        async def tudo():
            async with self.app:
                for tipo, valor in passos:
                    await getattr(self, tipo)(valor)
        asyncio.run(tudo())


INICIO = [("texto", "/lancar")]
VALOR = INICIO + [("botao", "Valor recebido"), ("botao", str(ANO)), ("botao", "Nov")]


def test_lanca_valor_do_mes_depois_de_confirmar(con):
    c = Conversa(con)
    c.rodar(*VALOR, ("texto", "1.234,50"))
    assert "R$ 1.234,50" in c.ultima
    assert banco.ler_boletim(con, ANO) == []
    c = Conversa(con)
    c.rodar(*VALOR, ("texto", "1.234,50"), ("botao", "✅ Confirmar"))
    assert banco.ler_boletim(con, ANO) == [{"mes": 11, "valor": 1234.5, "meta": None}]
    assert banco.ultimo_lancamento(con)["autor_id"] == ANA


def test_resumo_mostra_o_valor_que_sera_substituido(con):
    banco.gravar_valor(con, ANO, 11, 900.0, banco.Autor(1, "x"))
    c = Conversa(con)
    c.rodar(*VALOR, ("texto", "1000"))
    assert "R$ 900,00" in c.ultima and "R$ 1.000,00" in c.ultima


def test_valor_invalido_pede_de_novo_sem_perder_o_lancamento(con):
    c = Conversa(con)
    c.rodar(*VALOR, ("texto", "mil reais"), ("texto", "1000"), ("botao", "✅ Confirmar"))
    assert banco.ler_boletim(con, ANO)[0]["valor"] == 1000.0


def test_cancelar_nao_grava(con):
    c = Conversa(con)
    c.rodar(*VALOR, ("texto", "1000"), ("botao", "❌ Cancelar"))
    assert banco.ler_boletim(con, ANO) == []


def test_lanca_meta_do_ano_seguinte(con):
    c = Conversa(con)
    c.rodar(*INICIO, ("botao", "Meta"), ("botao", str(ANO + 1)), ("botao", "Jan"),
            ("texto", "500"), ("botao", "✅ Confirmar"))
    assert banco.ler_boletim(con, ANO + 1) == [{"mes": 1, "valor": None, "meta": 500.0}]


def test_lanca_os_tres_valores_do_custeio(con):
    banco.gravar_custeio(con, ANO, 1, "OUTRAS EQUIPES", 1.0, 0.0, 0.0, banco.Autor(1, "x"))
    c = Conversa(con)
    c.rodar(*INICIO, ("botao", "Custeio"), ("botao", str(ANO)), ("botao", "Set"),
            ("botao", "OUTRAS EQUIPES"), ("texto", "100"), ("texto", "20"), ("texto", "0"),
            ("botao", "✅ Confirmar"))
    assert banco.ler_custeio(con, ANO)[1] == {
        "mes": 9, "segmento": "OUTRAS EQUIPES", "pago": 100.0, "nao_pago": 20.0, "pago_a_mais": 0.0}


def test_quem_nao_esta_na_lista_nao_lanca_e_recebe_o_proprio_id(con):
    c = Conversa(con, usuario=ESTRANHO)
    c.rodar(("texto", "/lancar"))
    assert str(ESTRANHO) in c.ultima and "reply_markup" not in c.rede.enviados[-1]


def test_nao_responde_em_grupo(con):
    c = Conversa(con, chat="group")
    c.rodar(("texto", "/lancar"))
    assert c.rede.enviados == []


def test_botao_de_conversa_antiga_avisa_para_recomecar(con):
    c = Conversa(con)
    c.rodar(("dado", "ok"))
    assert "/lancar" in c.ultima
    assert banco.anos(con) == []


def test_sem_lista_de_autorizados_ninguem_lanca_mas_descobre_o_id(con):
    c = Conversa(con, autorizados=set())
    c.rodar(("texto", "/lancar"))
    assert str(ANA) in c.ultima and "reply_markup" not in c.rede.enviados[-1]


def test_confirmar_de_um_resumo_antigo_nao_grava_o_novo(con):
    c = Conversa(con)
    c.rodar(*VALOR, ("texto", "1000"))
    antigo = c.rede.enviados[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    c.rodar(*VALOR, ("texto", "2000"), ("dado", antigo))
    assert banco.ler_boletim(con, ANO) == []
