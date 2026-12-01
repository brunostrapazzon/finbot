"""Provedor Claude (SDK oficial `anthropic`)."""

import time

import anthropic

from finbot.ai.provider import (
    TIMEOUT_S,
    ChamadaFerramenta,
    ErroProvedor,
    Ferramenta,
    RespostaLLM,
)

# Modelos que aceitam o fallback de recusa no servidor (beta server-side-fallback-2026-07-01).
MODELOS_COM_FALLBACK = {
    "claude-fable-5-2",
    "claude-fable-5-1",
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
}
BETA_FALLBACK = "server-side-fallback-2026-07-01"


class ProvedorClaude:
    nome = "claude"

    def __init__(self, api_key: str, modelo: str, http_client=None, timeout: float = TIMEOUT_S):
        self.modelo = modelo
        # Sem retry no SDK: quem trata falha é a cadeia (cai para o próximo provedor).
        self._cliente = anthropic.AsyncAnthropic(
            api_key=api_key, max_retries=0, timeout=timeout, http_client=http_client
        )

    async def gerar(
        self, sistema: str, mensagens: list[dict], ferramentas: list[Ferramenta] | None = None
    ) -> RespostaLLM:
        params: dict = {
            "model": self.modelo,
            "max_tokens": 8000,
            "system": sistema,
            "messages": mensagens,
            # Tarefa curta (escolher ferramenta, redigir): esforço baixo basta.
            "output_config": {"effort": "low"},
        }
        if ferramentas:
            params["tools"] = [
                {"name": f.nome, "description": f.descricao, "input_schema": f.parametros}
                for f in ferramentas
            ]
        inicio = time.monotonic()
        try:
            if self.modelo in MODELOS_COM_FALLBACK:
                resp = await self._cliente.beta.messages.create(
                    **params, betas=[BETA_FALLBACK], fallbacks="default"
                )
            else:
                resp = await self._cliente.messages.create(**params)
        except anthropic.RateLimitError as e:
            raise ErroProvedor(self.nome, "cota") from e
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
            raise ErroProvedor(self.nome, "auth") from e
        except anthropic.APITimeoutError as e:
            raise ErroProvedor(self.nome, "timeout") from e
        except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
            raise ErroProvedor(self.nome, "outro") from e
        latencia = int((time.monotonic() - inicio) * 1000)

        if resp.stop_reason == "refusal":
            raise ErroProvedor(self.nome, "recusa")
        conteudo = [b.to_dict() for b in resp.content]
        textos = [b.text for b in resp.content if b.type == "text"]
        chamadas = [
            ChamadaFerramenta(b.id, b.name, dict(b.input))
            for b in resp.content
            if b.type == "tool_use"
        ]
        uso = getattr(resp, "usage", None)
        return RespostaLLM(
            "".join(textos) or None,
            chamadas,
            self.nome,
            latencia,
            conteudo,
            tokens_entrada=int(getattr(uso, "input_tokens", 0) or 0),
            tokens_saida=int(getattr(uso, "output_tokens", 0) or 0),
        )
