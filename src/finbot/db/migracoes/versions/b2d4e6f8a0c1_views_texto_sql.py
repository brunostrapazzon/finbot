"""views de leitura para o texto para SQL

Revision ID: b2d4e6f8a0c1
Revises: a1c3f2d4b5e6
Create Date: 2026-12-01 13:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b2d4e6f8a0c1"
down_revision: str | None = "a1c3f2d4b5e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# SQL copiado aqui de propósito: a migration não pode mudar se finbot.db.views mudar depois.
V_TRANSACOES = """
CREATE VIEW v_transacoes AS
SELECT t.id, t.data, t.valor, t.tipo, t.conta, t.parcela,
       c.nome AS categoria,
       CASE WHEN t.pessoa THEN 'PIX PARA PESSOA' ELSE t.estabelecimento END AS estabelecimento
FROM transacoes t
LEFT JOIN categorias c ON c.id = t.categoria_id
WHERE t.suspeita_de IS NULL
"""
V_CATEGORIAS = """
CREATE VIEW v_categorias AS
SELECT nome, limite_mensal FROM categorias WHERE ativa
"""


def upgrade() -> None:
    op.execute(V_TRANSACOES)
    op.execute(V_CATEGORIAS)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_categorias")
    op.execute("DROP VIEW IF EXISTS v_transacoes")
