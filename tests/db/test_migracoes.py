"""As migrations (Alembic) têm que gerar exatamente o schema dos modelos."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from finbot.db.models import Base, Categoria
from finbot.db.session import _ativar_fk_sqlite, criar_engine, migrar


@pytest.mark.filterwarnings("ignore:Skipped unsupported reflection of expression-based index")
def test_migrations_batem_com_os_modelos(tmp_path):
    engine = criar_engine(f"sqlite:///{(tmp_path / 'm.db').as_posix()}")
    migrar(engine)
    with engine.connect() as conn:
        diferencas = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diferencas == []


def test_migrar_cria_tabelas_e_config_e_e_idempotente(tmp_path):
    engine = criar_engine(f"sqlite:///{(tmp_path / 'm.db').as_posix()}")
    migrar(engine)
    migrar(engine)
    tabelas = set(inspect(engine).get_table_names())
    assert {"transacoes", "categorias", "config", "alembic_version"} <= tabelas
    with engine.connect() as conn:
        assert conn.exec_driver_sql("select count(*) from config").scalar() == 1


def test_pragma_so_no_sqlite():
    sqlite = criar_engine("sqlite:///:memory:")
    postgres = criar_engine("postgresql+psycopg://u:p@localhost:5432/x")  # não conecta
    assert event.contains(sqlite, "connect", _ativar_fk_sqlite)
    assert not event.contains(postgres, "connect", _ativar_fk_sqlite)


def test_migration_cria_o_indice_de_nome_sem_diferenciar_maiusculas(tmp_path):
    engine = criar_engine(f"sqlite:///{(tmp_path / 'm.db').as_posix()}")
    migrar(engine)
    with Session(engine) as s:
        s.add(Categoria(nome="Mercado"))
        s.commit()
        s.add(Categoria(nome="mercado"))
        with pytest.raises(IntegrityError):
            s.commit()
