from functools import lru_cache
from typing import Annotated

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    telegram_token: SecretStr
    telegram_chat_id: int
    database_url: str = "sqlite:///data/finbot.db"
    tz: str = "America/Sao_Paulo"

    llm_providers: Annotated[list[str], NoDecode] = []
    anthropic_api_key: SecretStr | None = None
    claude_model: str = "claude-opus-5-5"
    groq_api_key: SecretStr | None = None
    groq_model: str | None = None
    ollama_url: str = "http://localhost:11434/v1"
    ollama_model: str | None = None

    pluggy_client_id: SecretStr | None = None
    pluggy_client_secret: SecretStr | None = None
    pluggy_item_id: str | None = None

    # API HTTP (python -m finbot.api): não sobe sem token; escuta só local por padrão
    api_token: SecretStr | None = None
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    backup_dir: str = "data/backups"
    backup_manter: int = 14

    @field_validator("llm_providers", mode="before")
    @classmethod
    def _separar_por_virgula(cls, v: object) -> object:
        if isinstance(v, str):
            return [p.strip().lower() for p in v.split(",") if p.strip()]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
