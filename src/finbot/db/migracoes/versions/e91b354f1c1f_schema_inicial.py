"""schema inicial

Revision ID: e91b354f1c1f
Revises:
Create Date: 2026-12-01 10:09:09.323220
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e91b354f1c1f"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "categorias",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nome", sa.String(length=60), nullable=False),
        sa.Column("limite_mensal", sa.Integer(), nullable=True),
        sa.Column("ativa", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    # Índice de expressão: o autogenerate não cria sozinho. Nome único sem diferenciar maiúsculas.
    op.create_index("uq_categorias_nome_lower", "categorias", [sa.text("lower(nome)")], unique=True)
    op.create_table(
        "config",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ciclo_tipo", sa.String(), nullable=False),
        sa.Column("ciclo_dia", sa.Integer(), nullable=False),
        sa.Column("semana_inicio", sa.Integer(), nullable=False),
        sa.Column("alerta_pct", sa.Integer(), nullable=False),
        sa.Column("resumo_diario", sa.String(), nullable=True),
        sa.Column("resumo_semanal", sa.String(), nullable=True),
        sa.Column("resumo_mensal", sa.String(), nullable=True),
        sa.Column("onboarding_ok", sa.Boolean(), nullable=False),
        sa.Column("alertas_enviados", sa.String(), nullable=False),
        sa.Column("ultimo_sync", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "resumos_enviados",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tipo", sa.String(), nullable=False),
        sa.Column("periodo_id", sa.String(), nullable=False),
        sa.Column(
            "enviado_em", sa.DateTime(), server_default=sa.func.current_timestamp(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tipo", "periodo_id"),
    )
    op.create_table(
        "metas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("descricao", sa.String(), nullable=False),
        sa.Column("tipo", sa.String(), nullable=False),
        sa.Column("valor", sa.Integer(), nullable=False),
        sa.Column("categoria_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["categoria_id"],
            ["categorias.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "regras_categorizacao",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("padrao", sa.String(), nullable=False),
        sa.Column("categoria_id", sa.Integer(), nullable=True),
        sa.Column("tipo", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["categoria_id"],
            ["categorias.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("padrao"),
    )
    op.create_table(
        "transacoes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fonte", sa.String(), nullable=False),
        sa.Column("id_externo", sa.String(), nullable=False),
        sa.Column("data", sa.Date(), nullable=False),
        sa.Column("valor", sa.Integer(), nullable=False),
        sa.Column("descricao", sa.String(), nullable=False),
        sa.Column("estabelecimento", sa.String(), nullable=False),
        sa.Column("categoria_id", sa.Integer(), nullable=True),
        sa.Column("tipo", sa.String(), nullable=False),
        sa.Column("conta", sa.String(), nullable=False),
        sa.Column("parcela", sa.String(), nullable=True),
        sa.Column("dica_categoria", sa.String(), nullable=True),
        sa.Column("pendente", sa.Boolean(), nullable=False),
        sa.Column("suspeita_de", sa.Integer(), nullable=True),
        sa.Column(
            "criado_em", sa.DateTime(), server_default=sa.func.current_timestamp(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["categoria_id"],
            ["categorias.id"],
        ),
        sa.ForeignKeyConstraint(["suspeita_de"], ["transacoes.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fonte", "id_externo"),
    )
    with op.batch_alter_table("transacoes", schema=None) as batch_op:
        batch_op.create_index("ix_transacoes_data_tipo", ["data", "tipo"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_transacoes_estabelecimento"), ["estabelecimento"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("transacoes", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_transacoes_estabelecimento"))
        batch_op.drop_index("ix_transacoes_data_tipo")

    op.drop_table("transacoes")
    op.drop_table("regras_categorizacao")
    op.drop_table("metas")
    op.drop_table("resumos_enviados")
    op.drop_table("config")
    op.drop_index("uq_categorias_nome_lower", table_name="categorias")
    op.drop_table("categorias")
