"""Ambiente do Alembic. Usa a conexão que migrar() passa; na linha de comando, a DATABASE_URL.

ATENÇÃO (SQLite): o modo batch recria a tabela a partir do que o SQLite consegue ler, e ele não
lê índices de expressão. Uma migration em batch sobre `categorias` perderia o índice
uq_categorias_nome_lower: recrie-o na própria migration.
"""

import os

from alembic import context
from sqlalchemy import create_engine

from finbot.db.models import Base

alvo = Base.metadata


def _rodar(conexao) -> None:
    context.configure(
        connection=conexao,
        target_metadata=alvo,
        render_as_batch=conexao.dialect.name == "sqlite",  # SQLite altera tabela recriando
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


conexao = context.config.attributes.get("connection")
if conexao is not None:
    _rodar(conexao)
else:
    url = os.environ.get("DATABASE_URL", "sqlite:///data/finbot.db")
    with create_engine(url).connect() as c:
        _rodar(c)
        c.commit()
