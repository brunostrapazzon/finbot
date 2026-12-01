"""coluna pessoa em transacoes, preenchida nas linhas existentes

Revision ID: a1c3f2d4b5e6
Revises: e91b354f1c1f
Create Date: 2026-12-01 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from finbot.ingest.classificar import parece_pessoa

revision: str = "a1c3f2d4b5e6"
down_revision: str | None = "e91b354f1c1f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("transacoes") as batch_op:
        batch_op.add_column(
            sa.Column("pessoa", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    conn = op.get_bind()
    linhas = conn.execute(sa.text("select id, descricao, estabelecimento from transacoes"))
    ids = [i for i, desc, estab in linhas if parece_pessoa(desc, estab)]
    for i in ids:
        conn.execute(
            sa.text("update transacoes set pessoa = :v where id = :i"), {"v": True, "i": i}
        )


def downgrade() -> None:
    with op.batch_alter_table("transacoes") as batch_op:
        batch_op.drop_column("pessoa")
