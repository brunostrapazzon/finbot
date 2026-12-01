from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from finbot.db.models import Base, Config
from finbot.db.views import criar_views_engine

PASTA_MIGRACOES = Path(__file__).parent / "migracoes"


def _ativar_fk_sqlite(dbapi_conn, _) -> None:
    """O SQLite só respeita chave estrangeira (e o ON DELETE SET NULL) com este pragma."""
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


def criar_engine(url: str) -> Engine:
    # hide_parameters: mensagens de erro do SQL não levam descrições nem valores para o log
    if url in ("sqlite://", "sqlite:///:memory:"):
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            hide_parameters=True,
        )
    else:
        if url.startswith("sqlite:///"):
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, hide_parameters=True, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _ativar_fk_sqlite)
    return engine


def _garantir_config(engine: Engine) -> None:
    with Session(engine) as s:
        if s.scalars(select(Config)).first() is None:
            s.add(Config())
            s.commit()


def init_db(engine: Engine) -> None:
    """Schema direto dos modelos. Usado nos testes, que criam bancos novos o tempo todo."""
    Base.metadata.create_all(engine)
    criar_views_engine(engine)
    _garantir_config(engine)


def migrar(engine: Engine) -> None:
    """Aplica as migrations do Alembic até a última. É o caminho do bot em produção."""
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(PASTA_MIGRACOES))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    _garantir_config(engine)


def sessionmaker_para(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


def get_config(sessao: Session) -> Config:
    return sessao.scalars(select(Config)).one()
