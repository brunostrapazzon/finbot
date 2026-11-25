from dataclasses import dataclass
from datetime import date


@dataclass
class TransacaoNormalizada:
    """Formato único que todo adaptador (Pluggy, OFX, manual) entrega para a ingestão."""

    fonte: str  # pluggy | ofx | manual
    id_externo: str
    data: date  # data local (America/Sao_Paulo)
    valor: int  # centavos; negativo = saída
    descricao: str
    conta: str
    parcela: str | None = None  # "3/12"
    dica_tipo: str | None = None
    dica_categoria: str | None = None
    pendente: bool = False  # Pluggy: compra do cartão ainda na fatura aberta
