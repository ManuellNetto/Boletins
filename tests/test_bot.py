"""Conversa com o bot de verdade; só a rede do Telegram é simulada."""
import asyncio
import json
from datetime import datetime

import pytest
from telegram import Update
from telegram.request import BaseRequest

from boletins import banco
from boletins.bot import criar_aplicacao, ultimos_meses
from boletins.config import FUSO
from boletins.formato import MESES_ABREV

ANA, ESTRANHO = 10, 99
AGORA = datetime.now(FUSO)
ANO, MES = AGORA.year, AGORA.month
ESTE_MES = f"{MESES_ABREV[MES - 1]}/{ANO % 100}"
AUTOR = banco.Autor(1, "x")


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

    def botoes(self):
        return [b["text"] for linha in self.rede.enviados[-1]["reply_markup"]["inline_keyboard"] for b in linha]

    def rodar(self, *passos):
        async def tudo():
            async with self.app:
                for tipo, valor in passos:
                    await getattr(self, tipo)(valor)
        asyncio.run(tudo())


SIM = ("botao", "✅ Confirmar")


@pytest.fixture
def con(con):
    banco.gravar_equipe(con, ANO - 1, 1, "PODA", "Custeio", 1.0, 1.0, 0.0, 0.0, AUTOR)
    banco.gravar_equipe(con, ANO - 1, 1, "OUTRAS EQUIPES", "Custeio", 1.0, 1.0, 0.0, 0.0, AUTOR)
    return con


def ate_valores(equipe="PODA", tipo="Investimento"):
    return [("texto", "/lancar"), ("botao", ESTE_MES), ("botao", equipe), ("botao", tipo)]


def valores(*textos):
    return [("texto", t) for t in textos]


def lancados(con):
    return banco.ler_equipes(con, ANO)


def test_sequencia_mes_equipe_tipo_e_os_quatro_valores(con):
    c = Conversa(con)
    c.rodar(*ate_valores(), *valores("1.000,50", "800", "200,50", "30"), SIM)
    perguntas = [e["text"].splitlines()[-1] for e in c.rede.enviados[:8]]
    for texto, parte in zip(perguntas, ("mês", "equipe", "Custeio ou Investimento", "VALIDADO", "PAGO",
                                        "NÃO PAGO", "PAGO A MAIS", "Confirma?")):
        assert parte in texto
    assert lancados(con) == [{"mes": MES, "equipe": "PODA", "tipo": "Investimento", "validado": 1000.5,
                              "pago": 800.0, "nao_pago": 200.5, "pago_a_mais": 30.0}]


def test_nada_e_gravado_antes_de_confirmar(con):
    Conversa(con).rodar(*ate_valores(), *valores("1", "1", "0", "0"))
    assert lancados(con) == []


def test_cancelar_nao_grava(con):
    Conversa(con).rodar(*ate_valores(), *valores("1", "1", "0", "0"), ("botao", "❌ Cancelar"))
    assert lancados(con) == []


def test_resumo_mostra_o_valor_que_sera_substituido(con):
    banco.gravar_equipe(con, ANO, MES, "PODA", "Investimento", 900.0, 900.0, 0.0, 0.0, AUTOR)
    c = Conversa(con)
    c.rodar(*ate_valores(), *valores("1000", "1000", "0", "0"))
    assert "R$ 1.000,00 (substitui R$ 900,00)" in c.ultima


def test_resumo_avisa_quando_pago_mais_nao_pago_nao_fecha_com_o_validado(con):
    c = Conversa(con)
    c.rodar(*ate_valores(), *valores("100", "80", "10", "0"))
    assert "⚠️" in c.ultima and "R$ 90,00" in c.ultima
    c.rodar(*ate_valores(), *valores("100", "80", "20", "0"))
    assert "⚠️" not in c.ultima


def test_valor_invalido_pede_de_novo_sem_perder_o_lancamento(con):
    Conversa(con).rodar(*ate_valores(), *valores("cem", "100", "100", "0", "0"), SIM)
    assert lancados(con)[0]["validado"] == 100.0


def test_mostra_o_total_do_boletim_depois_de_gravar(con):
    banco.gravar_equipe(con, ANO, MES, "PODA", "Custeio", 50.0, 50.0, 0.0, 0.0, AUTOR)
    c = Conversa(con)
    c.rodar(*ate_valores(), *valores("100", "100", "0", "0"), SIM)
    assert "R$ 150,00" in c.ultima


def test_mes_com_total_fechado_so_muda_se_a_pessoa_pedir(con):
    banco.gravar_total(con, ANO, MES, 9000.0, AUTOR)
    c = Conversa(con)
    c.rodar(*ate_valores(), *valores("100", "100", "0", "0"), SIM)
    assert "R$ 9.000,00" in c.ultima
    assert banco.ler_boletim(con, ANO)[0]["valor"] == 9000.0
    c.rodar(("botao", "Usar a soma das equipes"))
    assert banco.ler_boletim(con, ANO)[0]["valor"] == 100.0
    assert banco.ultimo_lancamento(con)["autor_id"] == ANA


def test_quem_perdeu_o_acesso_nao_troca_o_total(con):
    banco.gravar_total(con, ANO, MES, 9000.0, AUTOR)
    Conversa(con, usuario=ESTRANHO).rodar(("dado", f"soma:{ANO}:{MES}"))
    assert banco.total_fechado(con, ANO, MES) == 9000.0


def test_equipe_nova_e_cadastrada_no_lancamento(con):
    Conversa(con).rodar(("texto", "/lancar"), ("botao", ESTE_MES), ("botao", "➕ Outra equipe"),
                        ("texto", " construção  norte "), ("botao", "Investimento"),
                        *valores("5", "5", "0", "0"), SIM)
    assert lancados(con)[0]["equipe"] == "CONSTRUÇÃO NORTE"


def test_nome_de_equipe_que_ja_existe_nao_vira_outra(con):
    banco.gravar_equipe(con, ANO - 1, 1, "MANUTENÇÃO", "Custeio", 1.0, 1.0, 0.0, 0.0, AUTOR)
    Conversa(con).rodar(("texto", "/lancar"), ("botao", ESTE_MES), ("botao", "➕ Outra equipe"),
                        ("texto", "manutencao"), ("botao", "Custeio"), *valores("5", "5", "0", "0"), SIM)
    assert lancados(con)[0]["equipe"] == "MANUTENÇÃO"


def test_oferece_os_ultimos_doze_meses_virando_o_ano():
    meses = ultimos_meses(datetime(2027, 1, 5))
    assert meses[0] == (2026, 2) and meses[-2:] == [(2026, 12), (2027, 1)] and len(meses) == 12


def test_lanca_meta_do_ano_seguinte(con):
    Conversa(con).rodar(("texto", "/meta"), ("botao", str(ANO + 1)), ("botao", "Jan"), ("texto", "500"), SIM)
    assert banco.ler_boletim(con, ANO + 1) == [{"mes": 1, "valor": None, "meta": 500.0}]


def test_quem_nao_esta_na_lista_nao_lanca_e_recebe_o_proprio_id(con):
    for comando in ("/lancar", "/meta", "/excluir"):
        c = Conversa(con, usuario=ESTRANHO)
        c.rodar(("texto", comando))
        assert str(ESTRANHO) in c.ultima and "reply_markup" not in c.rede.enviados[-1]


def test_sem_lista_de_autorizados_ninguem_lanca_mas_descobre_o_id(con):
    c = Conversa(con, autorizados=set())
    c.rodar(("texto", "/lancar"))
    assert str(ANA) in c.ultima and "reply_markup" not in c.rede.enviados[-1]


def test_nao_responde_em_grupo(con):
    c = Conversa(con, chat="group")
    c.rodar(("texto", "/lancar"))
    assert c.rede.enviados == []


def test_botao_de_conversa_antiga_avisa_para_recomecar(con):
    c = Conversa(con)
    c.rodar(("dado", "ok:sim:0000"))
    assert "/lancar" in c.ultima


def test_confirmar_de_um_resumo_antigo_nao_grava_o_novo(con):
    c = Conversa(con)
    c.rodar(*ate_valores(), *valores("1", "1", "0", "0"))
    antigo = c.rede.enviados[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    c.rodar(*ate_valores(), *valores("2", "2", "0", "0"), ("dado", antigo))
    assert lancados(con) == []


EXCLUIR = ("botao", "🗑️ Excluir")


@pytest.fixture
def com_lancamentos(con):
    for equipe, tipo, valor in (("PODA", "Custeio", 50.0), ("PODA", "Investimento", 700.0), ("TAT", "Custeio", 30.0)):
        banco.gravar_equipe(con, ANO, MES, equipe, tipo, valor, valor, 0.0, 0.0, AUTOR)
    return con


ATE_EXCLUIR = [("texto", "/excluir"), ("botao", ESTE_MES), ("botao", "PODA"), ("botao", "Investimento")]


def test_excluir_mostra_os_valores_e_so_apaga_depois_de_confirmar(com_lancamentos):
    con = com_lancamentos
    c = Conversa(con)
    c.rodar(*ATE_EXCLUIR)
    assert "PODA · Investimento" in c.ultima and "R$ 700,00" in c.ultima
    assert len(lancados(con)) == 3
    c.rodar(*ATE_EXCLUIR, EXCLUIR)
    assert [(l["equipe"], l["tipo"]) for l in lancados(con)] == [("PODA", "Custeio"), ("TAT", "Custeio")]
    assert "R$ 80,00" in c.ultima
    assert banco.ultimo_lancamento(con)["autor_id"] == ANA


def test_desistir_de_excluir_mantem_tudo(com_lancamentos):
    Conversa(com_lancamentos).rodar(*ATE_EXCLUIR, ("botao", "Manter"))
    assert len(lancados(com_lancamentos)) == 3


def test_excluir_so_oferece_o_que_existe(com_lancamentos):
    c = Conversa(com_lancamentos)
    c.rodar(("texto", "/excluir"), ("botao", ESTE_MES))
    assert c.botoes() == ["PODA", "TAT"]
    c.rodar(("botao", "TAT"))
    assert c.botoes() == ["Custeio"]


def test_excluir_em_mes_de_total_fechado_avisa_que_o_total_nao_muda(com_lancamentos):
    banco.gravar_total(com_lancamentos, ANO, MES, 9000.0, AUTOR)
    c = Conversa(com_lancamentos)
    c.rodar(*ATE_EXCLUIR, EXCLUIR)
    assert "R$ 9.000,00" in c.ultima and "R$ 80,00" in c.ultima
    assert banco.total_fechado(com_lancamentos, ANO, MES) == 9000.0


def test_valores_mudados_durante_a_conversa_pedem_nova_conferencia(com_lancamentos):
    c = Conversa(com_lancamentos)
    c.rodar(*ATE_EXCLUIR)
    banco.gravar_equipe(com_lancamentos, ANO, MES, "PODA", "Investimento", 1.0, 1.0, 0.0, 0.0, AUTOR)
    c.rodar(EXCLUIR)
    assert len(lancados(com_lancamentos)) == 3
    assert "mudaram" in c.ultima


def test_excluir_sem_nada_lancado_avisa(con):
    con.execute("delete from equipes")
    con.commit()
    c = Conversa(con)
    c.rodar(("texto", "/excluir"))
    assert "Não há" in c.ultima


def test_confirmacao_antiga_de_exclusao_nao_apaga_outro_lancamento(com_lancamentos):
    c = Conversa(com_lancamentos)
    c.rodar(*ATE_EXCLUIR)
    antigo = c.rede.enviados[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    c.rodar(*ATE_EXCLUIR[:2], ("botao", "TAT"), ("botao", "Custeio"), ("dado", antigo))
    assert len(lancados(com_lancamentos)) == 3
