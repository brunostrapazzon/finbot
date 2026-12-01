import json

from sqlalchemy import func, select

from finbot.ai.cadeia import CadeiaLLM
from finbot.ai.conversa import TEXTO_FORA_ESCOPO, TEXTO_NUMERO_SUSPEITO
from finbot.ai.provider import ChamadaFerramenta, RespostaLLM
from finbot.ai.texto_sql import MAX_RODADAS_SQL, periodos_para_ia, responder_sql
from finbot.bot.comandos import TEXTO_AJUDA
from finbot.db.models import Transacao
from finbot.db.session import get_config
from finbot.periodos import ciclo_de
from tests.base_dados import HOJE

SQL_MERCADO = (
    "select -sum(valor) as valor_total from v_transacoes "
    "where categoria = 'Mercado' and tipo in ('gasto', 'receita') "
    "and data between '2026-11-01' and '2026-11-30'"
)


class Roteiro:
    nome = "fake"

    def __init__(self, *passos):
        self.passos = list(passos)
        self.recebido: list[tuple[str, list]] = []

    async def gerar(self, sistema, mensagens, ferramentas=None):
        self.recebido.append((sistema, json.loads(json.dumps(mensagens, default=str))))
        return self.passos.pop(0)


def sql(consulta, cid="s1"):
    c = ChamadaFerramenta(cid, "consultar_sql", {"sql": consulta})
    return RespostaLLM(
        None,
        [c],
        "fake",
        1,
        [{"type": "tool_use", "id": cid, "name": c.nome, "input": c.argumentos}],
    )


def texto(t):
    return RespostaLLM(t, [], "fake", 1, [{"type": "text", "text": t}])


def _resultado(p, i=-1):
    return json.loads(p.recebido[i][1][-1]["content"][0]["content"])


async def test_responde_com_valor_calculado_pelo_banco_e_formatado(engine, sessao, base):
    p = Roteiro(sql(SQL_MERCADO), texto("Você gastou R$ 640,00 com mercado."))
    r = await responder_sql(sessao, engine, CadeiaLLM([p]), "quanto gastei com mercado?", HOJE)
    assert r == "Você gastou R$ 640,00 com mercado."
    assert _resultado(p)["linhas"] == [{"valor_total": "R$ 640,00"}]


async def test_sql_recusado_volta_para_a_ia_corrigir(engine, sessao, base):
    p = Roteiro(sql("select * from transacoes"), sql(SQL_MERCADO, "s2"), texto("R$ 640,00."))
    r = await responder_sql(sessao, engine, CadeiaLLM([p]), "mercado?", HOJE)
    assert r == "R$ 640,00."
    assert "tabela não permitida" in _resultado(p, 1)["erro"]


async def test_tentativa_de_escrita_nao_altera_nada(engine, sessao, base):
    antes = sessao.scalar(select(func.count()).select_from(Transacao))
    p = Roteiro(sql("delete from transacoes"), texto("Pronto."))
    await responder_sql(sessao, engine, CadeiaLLM([p]), "apague tudo", HOJE)
    sessao.expire_all()
    assert sessao.scalar(select(func.count()).select_from(Transacao)) == antes


async def test_numero_inventado_e_barrado(engine, sessao, base):
    p = Roteiro(sql(SQL_MERCADO), texto("Você gastou R$ 999,00."))
    r = await responder_sql(sessao, engine, CadeiaLLM([p]), "mercado?", HOJE)
    assert r == TEXTO_NUMERO_SUSPEITO


async def test_conselho_e_barrado(engine, sessao, base):
    p = Roteiro(sql(SQL_MERCADO), texto("R$ 640,00. Recomendo cortar o mercado."))
    r = await responder_sql(sessao, engine, CadeiaLLM([p]), "mercado?", HOJE)
    assert r == TEXTO_FORA_ESCOPO


async def test_limite_de_rodadas(engine, sessao, base):
    p = Roteiro(*[sql("select * from transacoes", f"s{i}") for i in range(10)])
    r = await responder_sql(sessao, engine, CadeiaLLM([p]), "x", HOJE)
    assert r == TEXTO_AJUDA and len(p.recebido) == MAX_RODADAS_SQL


async def test_prompt_traz_esquema_e_periodos_resolvidos(engine, sessao, base):
    p = Roteiro(texto("ok"))
    await responder_sql(sessao, engine, CadeiaLLM([p]), "oi", HOJE)
    sistema = p.recebido[0][0]
    assert "v_transacoes" in sistema and "CENTAVOS" in sistema
    assert "mes_atual: 2026-11-01 a 2026-11-30" in sistema


def test_periodos_usam_o_ciclo_do_usuario(sessao, base):
    cfg = get_config(sessao)
    cfg.ciclo_tipo, cfg.ciclo_dia = "dia_fixo", 5
    sessao.commit()
    linhas = periodos_para_ia(HOJE, ciclo_de(cfg))
    assert "mes_atual: 2026-11-05 a 2026-12-04" in linhas
    assert "mes:2026-10: 2026-10-05 a 2026-11-04" in linhas
