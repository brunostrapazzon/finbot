"""Provedores com API compatível com OpenAI: Groq (reserva) e Ollama (local, evals)."""

import json
import time

import openai

from finbot.ai.provider import (
    TIMEOUT_S,
    ChamadaFerramenta,
    ErroProvedor,
    Ferramenta,
    RespostaLLM,
)


def _para_openai(sistema: str, mensagens: list[dict]) -> list[dict]:
    saida: list[dict] = [{"role": "system", "content": sistema}]
    for m in mensagens:
        conteudo = m["content"]
        if isinstance(conteudo, str):
            saida.append({"role": m["role"], "content": conteudo})
            continue
        if m["role"] == "assistant":
            texto = "".join(b.get("text", "") for b in conteudo if b["type"] == "text")
            chamadas = [
                {
                    "id": b["id"],
                    "type": "function",
                    "function": {"name": b["name"], "arguments": json.dumps(b["input"])},
                }
                for b in conteudo
                if b["type"] == "tool_use"
            ]
            msg: dict = {"role": "assistant", "content": texto or None}
            if chamadas:
                msg["tool_calls"] = chamadas
            saida.append(msg)  # blocos de thinking são do Claude: ficam de fora
            continue
        textos = []
        for b in conteudo:
            if b["type"] == "tool_result":
                c = b["content"]
                saida.append(
                    {
                        "role": "tool",
                        "tool_call_id": b["tool_use_id"],
                        "content": c if isinstance(c, str) else json.dumps(c),
                    }
                )
            elif b["type"] == "text":
                textos.append(b["text"])
        if textos:
            saida.append({"role": m["role"], "content": "\n".join(textos)})
    return saida


def _args(texto: str | None) -> dict:
    try:
        valor = json.loads(texto or "{}")
    except json.JSONDecodeError:
        return {}
    return valor if isinstance(valor, dict) else {}


class ProvedorOpenAICompat:
    def __init__(
        self,
        nome: str,
        base_url: str,
        api_key: str,
        modelo: str,
        http_client=None,
        timeout: float = TIMEOUT_S,
    ):
        self.nome = nome
        self.modelo = modelo
        self._cliente = openai.AsyncOpenAI(
            base_url=base_url,
            api_key=api_key,
            max_retries=0,
            timeout=timeout,
            http_client=http_client,
        )

    async def gerar(
        self, sistema: str, mensagens: list[dict], ferramentas: list[Ferramenta] | None = None
    ) -> RespostaLLM:
        params: dict = {"model": self.modelo, "messages": _para_openai(sistema, mensagens)}
        if ferramentas:
            params["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": f.nome,
                        "description": f.descricao,
                        "parameters": f.parametros,
                    },
                }
                for f in ferramentas
            ]
        inicio = time.monotonic()
        try:
            resp = await self._cliente.chat.completions.create(**params)
        except openai.RateLimitError as e:
            raise ErroProvedor(self.nome, "cota") from e
        except (openai.AuthenticationError, openai.PermissionDeniedError) as e:
            raise ErroProvedor(self.nome, "auth") from e
        except openai.APITimeoutError as e:
            raise ErroProvedor(self.nome, "timeout") from e
        except (openai.APIStatusError, openai.APIConnectionError) as e:
            raise ErroProvedor(self.nome, "outro") from e
        latencia = int((time.monotonic() - inicio) * 1000)

        msg = resp.choices[0].message
        chamadas = [
            ChamadaFerramenta(tc.id, tc.function.name, _args(tc.function.arguments))
            for tc in (msg.tool_calls or [])
        ]
        conteudo: list[dict] = []
        if msg.content:
            conteudo.append({"type": "text", "text": msg.content})
        conteudo += [
            {"type": "tool_use", "id": c.id, "name": c.nome, "input": c.argumentos}
            for c in chamadas
        ]
        uso = getattr(resp, "usage", None)
        return RespostaLLM(
            msg.content or None,
            chamadas,
            self.nome,
            latencia,
            conteudo,
            tokens_entrada=int(getattr(uso, "prompt_tokens", 0) or 0),
            tokens_saida=int(getattr(uso, "completion_tokens", 0) or 0),
        )
