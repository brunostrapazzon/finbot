import json
from datetime import date

from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.provider import ErroProvedor, RespostaLLM
from finbot.ai.redacao import redigir
from finbot.ai.template import renderizar_template
from finbot.engine.resumos import montar_resumo
from tests.ai.test_conversa import Roteiro


def _txt(t):
    return RespostaLLM(t, [], "fake", 1, [{"type": "text", "text": t}])


def _resumo(sessao):
    return montar_resumo(sessao, "mensal", date(2026, 12, 2))


async def test_redacao_usa_texto_da_ia_e_anexa_sem_categoria(sessao, base):
    p = Roteiro(_txt("Novembro: saídas de R$ 712,90 e saldo de R$ 4.287,10."))
    r = await redigir(CadeiaLLM([p]), _resumo(sessao))
    assert r.startswith("Novembro: saídas de R$ 712,90")
    assert "PADARIA" in r  # lista de revisão anexada pelo código, não pela IA


async def test_redacao_com_numero_inventado_cai_no_template(sessao, base):
    resumo = _resumo(sessao)
    p = Roteiro(_txt("Você gastou R$ 999,99."))
    assert await redigir(CadeiaLLM([p]), resumo) == renderizar_template(resumo)


async def test_redacao_escapa_html_da_ia(sessao, base):
    p = Roteiro(_txt("<b>oi</b> R$ 712,90"))
    assert "&lt;b&gt;oi&lt;/b&gt;" in await redigir(CadeiaLLM([p]), _resumo(sessao))


async def test_sem_provedor_usa_template(sessao, base):
    resumo = _resumo(sessao)
    p = Roteiro(ErroProvedor("fake", "timeout"))
    assert await redigir(CadeiaLLM([p]), resumo) == renderizar_template(resumo)


async def test_sem_dados_nao_chama_ia(sessao):
    resumo = montar_resumo(sessao, "diario", date(2026, 11, 22))
    p = Roteiro()
    assert await redigir(CadeiaLLM([p]), resumo) == renderizar_template(resumo)
    assert p.recebido == []


async def test_ia_recebe_so_agregados(sessao, base):
    p = Roteiro(_txt("ok"))
    await redigir(CadeiaLLM([p]), _resumo(sessao))
    enviado = json.dumps(p.recebido[0][1])
    assert "sem_categoria_lista" not in enviado
    assert "PADARIA" not in enviado


async def test_redacao_com_conselho_cai_no_template(sessao, base):
    resumo = _resumo(sessao)
    p = Roteiro(_txt("Saídas de R$ 712,90. Você deveria investir o saldo."))
    assert await redigir(CadeiaLLM([p]), resumo) == renderizar_template(resumo)


def test_detector_de_conselho():
    from finbot.ai.checagem import tem_conselho

    assert tem_conselho("Sugiro reduzir o mercado")
    assert tem_conselho("considere investir")
    assert not tem_conselho("Mercado: R$ 640,00 de R$ 800,00 (80%).")
    assert not tem_conselho("Delivery caiu 55% em relação ao mês anterior.")


def test_numero_no_fim_da_frase_e_reconhecido():
    from finbot.ai.checagem import numeros_ok

    assert numeros_ok("Foram R$ 640.", {"total": 64000})
    assert numeros_ok("Total: R$ 1.234,56. Ok.", {"total": 123456})
    assert not numeros_ok("Foram R$ 641.", {"total": 64000})


async def test_ia_recebe_valores_em_reais_e_percentuais_como_numero(sessao, base):
    p = Roteiro(_txt("ok"))
    await redigir(CadeiaLLM([p]), _resumo(sessao))
    dados = json.loads(p.recebido[0][1][0]["content"])
    assert dados["total"]["total"].startswith("R$ ")
    for limite in dados["limites"]:
        assert limite["gasto"].startswith("R$ ") and limite["limite"].startswith("R$ ")
        assert isinstance(limite["pct"], int)
