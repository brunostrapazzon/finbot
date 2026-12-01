import json

import anthropic
import httpx2
import openai
import pytest

from finbot.ai.claude import ProvedorClaude
from finbot.ai.openai_compat import ProvedorOpenAICompat
from finbot.ai.provider import ChamadaFerramenta, ErroProvedor, Ferramenta

FERR = [Ferramenta("gasto_total", "Total gasto", {"type": "object", "properties": {}})]
MSGS = [{"role": "user", "content": "quanto gastei?"}]


def _claude(handler, modelo="claude-opus-5-5"):
    http = anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler))
    return ProvedorClaude("k", modelo, http_client=http)


def _groq(handler):
    http = openai.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler))
    return ProvedorOpenAICompat(
        "groq", "https://api.groq.com/openai/v1", "k", "m", http_client=http
    )


def _msg_claude(content, stop="tool_use"):
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": content,
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 120, "output_tokens": 15},
    }


async def test_claude_converte_tool_use_e_preserva_conteudo():
    enviado = {}

    def handler(req):
        enviado.update(json.loads(req.content))
        return httpx2.Response(
            200,
            json=_msg_claude(
                [
                    {"type": "thinking", "thinking": "", "signature": "sig"},
                    {
                        "type": "tool_use",
                        "id": "tu_1",
                        "name": "gasto_total",
                        "input": {"periodo_id": "mes_atual"},
                    },
                ]
            ),
        )

    r = await _claude(handler).gerar("sistema", MSGS, FERR)
    assert r.chamadas == [ChamadaFerramenta("tu_1", "gasto_total", {"periodo_id": "mes_atual"})]
    assert r.provedor == "claude" and r.texto is None
    assert (r.tokens_entrada, r.tokens_saida) == (120, 15)
    assert [b["type"] for b in r.conteudo] == ["thinking", "tool_use"]
    assert enviado["model"] == "claude-opus-5-5"
    assert enviado["system"] == "sistema"
    assert enviado["tools"][0]["name"] == "gasto_total"
    assert enviado["fallbacks"] == "default"
    assert "thinking" not in enviado


async def test_claude_haiku_nao_manda_fallbacks():
    enviado = {}

    def handler(req):
        enviado.update(json.loads(req.content))
        return httpx2.Response(200, json=_msg_claude([{"type": "text", "text": "oi"}], "end_turn"))

    r = await _claude(handler, "claude-haiku-5-5").gerar("s", MSGS, FERR)
    assert r.texto == "oi"
    assert "fallbacks" not in enviado


@pytest.mark.parametrize(
    "status,motivo", [(429, "cota"), (401, "auth"), (403, "auth"), (500, "outro")]
)
async def test_claude_erros_viram_erro_provedor(status, motivo):
    def handler(req):
        return httpx2.Response(
            status, json={"type": "error", "error": {"type": "x", "message": "m"}}
        )

    with pytest.raises(ErroProvedor) as e:
        await _claude(handler).gerar("s", MSGS, FERR)
    assert (e.value.provedor, e.value.motivo) == ("claude", motivo)


async def test_claude_timeout():
    def handler(req):
        raise httpx2.ReadTimeout("lento", request=req)

    with pytest.raises(ErroProvedor) as e:
        await _claude(handler).gerar("s", MSGS, FERR)
    assert e.value.motivo == "timeout"


async def test_claude_recusa_vira_erro():
    def handler(req):
        return httpx2.Response(200, json=_msg_claude([], "refusal"))

    with pytest.raises(ErroProvedor) as e:
        await _claude(handler).gerar("s", MSGS, FERR)
    assert e.value.motivo == "recusa"


def _resp_openai(message):
    return {
        "id": "c1",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [{"index": 0, "finish_reason": "tool_calls", "message": message}],
        "usage": {"prompt_tokens": 90, "completion_tokens": 12, "total_tokens": 102},
    }


async def test_openai_compat_converte_tool_call_para_chamada_ferramenta():
    enviado = {}

    def handler(req):
        enviado.update(json.loads(req.content))
        return httpx2.Response(
            200,
            json=_resp_openai(
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "gasto_total",
                                "arguments": '{"periodo_id": "mes_atual"}',
                            },
                        }
                    ],
                }
            ),
        )

    r = await _groq(handler).gerar("sistema", MSGS, FERR)
    assert r.chamadas == [ChamadaFerramenta("call_1", "gasto_total", {"periodo_id": "mes_atual"})]
    assert r.provedor == "groq"
    assert (r.tokens_entrada, r.tokens_saida) == (90, 12)
    assert r.conteudo == [
        {
            "type": "tool_use",
            "id": "call_1",
            "name": "gasto_total",
            "input": {"periodo_id": "mes_atual"},
        }
    ]
    assert enviado["messages"][0] == {"role": "system", "content": "sistema"}
    assert enviado["tools"][0]["function"]["name"] == "gasto_total"


async def test_openai_compat_converte_historico_com_resultado_de_ferramenta():
    enviado = {}

    def handler(req):
        enviado.update(json.loads(req.content))
        return httpx2.Response(
            200, json=_resp_openai({"role": "assistant", "content": "Você gastou R$ 10,00."})
        )

    historico = MSGS + [
        {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "", "signature": "s"},
                {"type": "tool_use", "id": "tu_1", "name": "gasto_total", "input": {"a": 1}},
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "tu_1", "content": '{"total": 1000}'},
            ],
        },
    ]
    r = await _groq(handler).gerar("s", historico, FERR)
    assert r.texto == "Você gastou R$ 10,00."
    msgs = enviado["messages"]
    assert msgs[2]["role"] == "assistant"
    assert msgs[2]["tool_calls"][0]["function"] == {"name": "gasto_total", "arguments": '{"a": 1}'}
    assert msgs[3] == {"role": "tool", "tool_call_id": "tu_1", "content": '{"total": 1000}'}


async def test_openai_compat_429_vira_cota():
    def handler(req):
        return httpx2.Response(429, json={"error": {"message": "rate"}})

    with pytest.raises(ErroProvedor) as e:
        await _groq(handler).gerar("s", MSGS, FERR)
    assert e.value.motivo == "cota"


async def test_openai_compat_argumentos_invalidos_viram_dict_vazio():
    def handler(req):
        return httpx2.Response(
            200,
            json=_resp_openai(
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "c",
                            "type": "function",
                            "function": {"name": "gasto_total", "arguments": "{quebrado"},
                        }
                    ],
                }
            ),
        )

    r = await _groq(handler).gerar("s", MSGS, FERR)
    assert r.chamadas[0].argumentos == {}
