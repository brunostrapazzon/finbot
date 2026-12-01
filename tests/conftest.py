import os

import pytest

from finbot.db.models import Base
from finbot.db.session import criar_engine, init_db, sessionmaker_para
from finbot.db.views import VIEWS

# Com TEST_DATABASE_URL (ex.: postgresql+psycopg://...), a suíte inteira roda nesse banco.
# Sem ela, cada teste usa um SQLite em memória.
URL_TESTE = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture
def engine():
    if URL_TESTE:
        eng = criar_engine(URL_TESTE)
        with eng.begin() as conn:
            for v in VIEWS:
                conn.exec_driver_sql(f"DROP VIEW IF EXISTS {v}")
        Base.metadata.drop_all(eng)
        init_db(eng)
        yield eng
        eng.dispose()
        return
    eng = criar_engine("sqlite:///:memory:")
    init_db(eng)
    yield eng


@pytest.fixture
def sessao(engine):
    with sessionmaker_para(engine)() as s:
        yield s


from tests.base_dados import base  # noqa: E402,F401  (fixture compartilhada)
