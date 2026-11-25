import logging

import pytest

from finbot.ai.cadeia import CadeiaLLM, SemProvedor, montar_cadeia
from finbot.ai.provider import ErroProvedor, RespostaLLM
from finbot.config import Settings


class Fake:
    def __init__(self, nome, erro=None, texto="ok"):
        self.nome, self.erro, self.texto, self.chamadas = nome, erro, texto, 0

    async def gerar(self, sistema, mensagens, ferramentas=None):
        self.chamadas += 1
        if self.erro:
            raise ErroProvedor(self.nome, self.erro)
        return RespostaLLM(self.texto, [], self.nome, 5, [{"type": "text", "text": self.texto}])


async def test_cai_para_o_proximo_em_429():
    a, b = Fake("claude", "cota"), Fake("groq")
    r = await CadeiaLLM([a, b]).gerar("s", [{"role": "user", "content": "segredo"}])
    assert r.provedor == "groq" and a.chamadas == 1


async def test_key_revogada_cai_para_o_proximo():
    r = await CadeiaLLM([Fake("claude", "auth"), Fake("groq")]).gerar("s", [])
    assert r.provedor == "groq"


async def test_todos_falham_lanca_sem_provedor():
    with pytest.raises(SemProvedor):
        await CadeiaLLM([Fake("claude", "cota"), Fake("groq", "timeout")]).gerar("s", [])


async def test_cadeia_vazia_lanca_sem_provedor():
    with pytest.raises(SemProvedor):
        await CadeiaLLM([]).gerar("s", [])


async def test_log_tem_provedor_e_nao_tem_conteudo(caplog):
    caplog.set_level(logging.INFO)
    await CadeiaLLM([Fake("claude", "cota"), Fake("groq", texto="R$ 99,00")]).gerar(
        "s", [{"role": "user", "content": "mercado 640"}]
    )
    assert "claude" in caplog.text and "cota" in caplog.text and "groq" in caplog.text
    assert "mercado" not in caplog.text and "99,00" not in caplog.text


def _settings(monkeypatch, **env):
    monkeypatch.setenv("TELEGRAM_TOKEN", "x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return Settings(_env_file=None)


def test_montar_cadeia_respeita_ordem_e_pula_sem_key(monkeypatch):
    s = _settings(monkeypatch, LLM_PROVIDERS="groq,claude,ollama", GROQ_API_KEY="g", GROQ_MODEL="m")
    assert [p.nome for p in montar_cadeia(s).provedores] == ["groq"]


def test_montar_cadeia_com_ollama_e_claude(monkeypatch):
    s = _settings(
        monkeypatch, LLM_PROVIDERS="claude,ollama", ANTHROPIC_API_KEY="a", OLLAMA_MODEL="qwen"
    )
    assert [p.nome for p in montar_cadeia(s).provedores] == ["claude", "ollama"]


def test_montar_cadeia_so_um_provedor(monkeypatch):
    s = _settings(
        monkeypatch,
        LLM_PROVIDERS="claude,groq",
        ANTHROPIC_API_KEY="a",
        GROQ_API_KEY="g",
        GROQ_MODEL="m",
    )
    assert [p.nome for p in montar_cadeia(s, apenas="groq").provedores] == ["groq"]
