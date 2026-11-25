"""Cadeia de fallback: tenta os provedores na ordem do .env (ex.: claude, groq)."""

import logging

from finbot.ai.claude import ProvedorClaude
from finbot.ai.openai_compat import ProvedorOpenAICompat
from finbot.ai.provider import TIMEOUT_S, ErroProvedor, Ferramenta, LLMProvider, RespostaLLM
from finbot.config import Settings

log = logging.getLogger("finbot.llm")
GROQ_URL = "https://api.groq.com/openai/v1"


class SemProvedor(Exception):
    """Todos os provedores falharam (ou nenhum está configurado): usar o template fixo."""


class CadeiaLLM:
    def __init__(self, provedores: list[LLMProvider]):
        self.provedores = provedores

    async def gerar(
        self, sistema: str, mensagens: list[dict], ferramentas: list[Ferramenta] | None = None
    ) -> RespostaLLM:
        for p in self.provedores:
            try:
                r = await p.gerar(sistema, mensagens, ferramentas)
            except ErroProvedor as e:
                log.warning("llm falhou: provedor=%s motivo=%s", e.provedor, e.motivo)
                continue
            log.info("llm atendeu: provedor=%s latencia_ms=%d", r.provedor, r.latencia_ms)
            return r
        raise SemProvedor


def _segredo(v) -> str | None:
    return v.get_secret_value() if v is not None else None


def _provedor(nome: str, s: Settings, timeout: float = TIMEOUT_S) -> LLMProvider | None:
    if nome == "claude" and s.anthropic_api_key:
        return ProvedorClaude(_segredo(s.anthropic_api_key), s.claude_model, timeout=timeout)
    if nome == "groq" and s.groq_api_key and s.groq_model:
        return ProvedorOpenAICompat(
            "groq", GROQ_URL, _segredo(s.groq_api_key), s.groq_model, timeout=timeout
        )
    if nome == "ollama" and s.ollama_model:
        return ProvedorOpenAICompat(
            "ollama", s.ollama_url, "ollama", s.ollama_model, timeout=timeout
        )
    return None


def montar_cadeia(settings: Settings, apenas: str | None = None) -> CadeiaLLM:
    nomes = [apenas] if apenas else settings.llm_providers
    provedores = [p for n in nomes if (p := _provedor(n, settings)) is not None]
    return CadeiaLLM(provedores)
