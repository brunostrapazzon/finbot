import pytest
from pydantic import ValidationError

from finbot.config import Settings


def test_le_chat_id_e_lista_de_provedores(monkeypatch):
    monkeypatch.setenv("TELEGRAM_TOKEN", "x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123")
    monkeypatch.setenv("LLM_PROVIDERS", "claude,groq")
    s = Settings(_env_file=None)
    assert s.telegram_chat_id == 123
    assert s.llm_providers == ["claude", "groq"]


def test_provedores_vazio_vira_lista_vazia(monkeypatch):
    monkeypatch.setenv("TELEGRAM_TOKEN", "x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123")
    monkeypatch.setenv("LLM_PROVIDERS", "")
    assert Settings(_env_file=None).llm_providers == []


def test_sem_token_falha(monkeypatch):
    monkeypatch.delenv("TELEGRAM_TOKEN", raising=False)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_token_nao_aparece_no_repr(monkeypatch):
    monkeypatch.setenv("TELEGRAM_TOKEN", "segredo123")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    assert "segredo123" not in repr(Settings(_env_file=None))
