"""Interface comum dos provedores de LLM.

O formato interno das mensagens é o da API da Anthropic (role + content com blocos
text / tool_use / tool_result). Provedores de outro formato convertem na ida e na volta.
"""

from dataclasses import dataclass, field
from typing import Literal, Protocol

Motivo = Literal["cota", "auth", "timeout", "recusa", "outro"]
TIMEOUT_S = 20.0


@dataclass(frozen=True)
class Ferramenta:
    nome: str
    descricao: str
    parametros: dict  # JSON Schema


@dataclass(frozen=True)
class ChamadaFerramenta:
    id: str
    nome: str
    argumentos: dict


@dataclass
class RespostaLLM:
    texto: str | None
    chamadas: list[ChamadaFerramenta]
    provedor: str
    latencia_ms: int
    # blocos do assistente no formato interno, para devolver no histórico sem alterar
    conteudo: list[dict] = field(default_factory=list)
    # uso informado pelo provedor (0 quando ele não informa): base para medir custo
    tokens_entrada: int = 0
    tokens_saida: int = 0


class ErroProvedor(Exception):
    def __init__(self, provedor: str, motivo: Motivo):
        super().__init__(f"{provedor}: {motivo}")
        self.provedor = provedor
        self.motivo = motivo


class LLMProvider(Protocol):
    nome: str

    async def gerar(
        self, sistema: str, mensagens: list[dict], ferramentas: list[Ferramenta] | None = None
    ) -> RespostaLLM: ...
