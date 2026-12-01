from datetime import date, datetime

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint, false, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

FONTES = ("pluggy", "ofx", "csv", "manual")
TIPOS = ("gasto", "receita", "transferencia_interna", "pagamento_fatura")


class Base(DeclarativeBase):
    pass


class Categoria(Base):
    __tablename__ = "categorias"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(60))
    limite_mensal: Mapped[int | None]
    ativa: Mapped[bool] = mapped_column(default=True)


class Transacao(Base):
    __tablename__ = "transacoes"
    __table_args__ = (
        UniqueConstraint("fonte", "id_externo"),
        Index("ix_transacoes_data_tipo", "data", "tipo"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    fonte: Mapped[str]
    id_externo: Mapped[str]
    data: Mapped[date]
    valor: Mapped[int]
    descricao: Mapped[str]
    estabelecimento: Mapped[str] = mapped_column(index=True)
    categoria_id: Mapped[int | None] = mapped_column(ForeignKey("categorias.id"))
    tipo: Mapped[str]
    conta: Mapped[str]
    parcela: Mapped[str | None]
    dica_categoria: Mapped[str | None]
    pendente: Mapped[bool] = mapped_column(default=False)
    # Pix/TED para pessoa física: o nome não vai para a IA (ver ingest.classificar.parece_pessoa)
    pessoa: Mapped[bool] = mapped_column(default=False, server_default=false())
    suspeita_de: Mapped[int | None] = mapped_column(
        ForeignKey("transacoes.id", ondelete="SET NULL")
    )
    criado_em: Mapped[datetime] = mapped_column(server_default=func.current_timestamp())


class RegraCategorizacao(Base):
    __tablename__ = "regras_categorizacao"

    id: Mapped[int] = mapped_column(primary_key=True)
    padrao: Mapped[str] = mapped_column(unique=True)
    categoria_id: Mapped[int | None] = mapped_column(ForeignKey("categorias.id"))
    tipo: Mapped[str | None]


class Meta(Base):
    __tablename__ = "metas"

    id: Mapped[int] = mapped_column(primary_key=True)
    descricao: Mapped[str]
    tipo: Mapped[str]  # gasto_maximo | economia
    valor: Mapped[int]
    categoria_id: Mapped[int | None] = mapped_column(ForeignKey("categorias.id"))


class Config(Base):
    __tablename__ = "config"

    id: Mapped[int] = mapped_column(primary_key=True)
    ciclo_tipo: Mapped[str] = mapped_column(default="calendario")
    ciclo_dia: Mapped[int] = mapped_column(default=1)
    semana_inicio: Mapped[int] = mapped_column(default=0)  # 0 = segunda, 6 = domingo
    alerta_pct: Mapped[int] = mapped_column(default=80)
    resumo_diario: Mapped[str | None]
    resumo_semanal: Mapped[str | None]
    resumo_mensal: Mapped[str | None]
    onboarding_ok: Mapped[bool] = mapped_column(default=False)
    alertas_enviados: Mapped[str] = mapped_column(default="{}")
    ultimo_sync: Mapped[date | None]


class AcaoPendente(Base):
    """Ação que altera dados, proposta pela IA (ou pela API): só executa se o usuário aprovar."""

    __tablename__ = "acoes_pendentes"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str]  # definir_limite | categorizar_estabelecimento
    argumentos: Mapped[str]  # JSON já validado
    descricao: Mapped[str]  # o que o usuário lê antes de confirmar
    origem: Mapped[str]  # ia | api
    estado: Mapped[str] = mapped_column(default="pendente")
    criada_em: Mapped[datetime]  # UTC
    decidida_em: Mapped[datetime | None]


class Auditoria(Base):
    """Registro de quem fez o quê e quando. O código só insere: nunca altera nem apaga."""

    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    quando: Mapped[datetime]  # UTC
    quem: Mapped[str]  # usuario | ia | api | sistema
    acao: Mapped[str]
    acao_id: Mapped[int | None] = mapped_column(ForeignKey("acoes_pendentes.id"))
    detalhes: Mapped[str]  # JSON


class ResumoEnviado(Base):
    __tablename__ = "resumos_enviados"
    __table_args__ = (UniqueConstraint("tipo", "periodo_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str]
    periodo_id: Mapped[str]
    enviado_em: Mapped[datetime] = mapped_column(server_default=func.current_timestamp())


# Nome de categoria é único sem diferenciar maiúsculas, em SQLite e em PostgreSQL.
Index("uq_categorias_nome_lower", func.lower(Categoria.nome), unique=True)
