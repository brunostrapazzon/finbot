import pytest

from finbot.db.session import criar_engine, init_db, sessionmaker_para


@pytest.fixture
def engine():
    eng = criar_engine("sqlite:///:memory:")
    init_db(eng)
    return eng


@pytest.fixture
def sessao(engine):
    with sessionmaker_para(engine)() as s:
        yield s


from tests.base_dados import base  # noqa: E402,F401  (fixture compartilhada)
