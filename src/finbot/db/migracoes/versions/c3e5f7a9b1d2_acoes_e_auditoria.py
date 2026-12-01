"""fila de aprovação de ações e registro de auditoria

Revision ID: c3e5f7a9b1d2
Revises: b2d4e6f8a0c1
Create Date: 2026-12-01 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3e5f7a9b1d2"
down_revision: str | None = "b2d4e6f8a0c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "acoes_pendentes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tipo", sa.String(), nullable=False),
        sa.Column("argumentos", sa.String(), nullable=False),
        sa.Column("descricao", sa.String(), nullable=False),
        sa.Column("origem", sa.String(), nullable=False),
        sa.Column("estado", sa.String(), nullable=False),
        sa.Column("criada_em", sa.DateTime(), nullable=False),
        sa.Column("decidida_em", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "auditoria",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("quando", sa.DateTime(), nullable=False),
        sa.Column("quem", sa.String(), nullable=False),
        sa.Column("acao", sa.String(), nullable=False),
        sa.Column("acao_id", sa.Integer(), nullable=True),
        sa.Column("detalhes", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["acao_id"], ["acoes_pendentes.id"]),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("auditoria")
    op.drop_table("acoes_pendentes")
