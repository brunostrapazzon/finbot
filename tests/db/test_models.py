from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from finbot.db.models import Categoria, Config, Transacao
from finbot.db.session import init_db
from tests.marcas import so_sqlite


def _tx(fonte, id_externo):
    return Transacao(
        fonte=fonte,
        id_externo=id_externo,
        data=date(2026, 11, 10),
        valor=-3200,
        descricao="ALMOCO",
        estabelecimento="ALMOCO",
        tipo="gasto",
        conta="corrente",
    )


def test_unicidade_fonte_id_externo(sessao):
    sessao.add_all([_tx("ofx", "A1"), _tx("pluggy", "A1")])
    sessao.commit()
    sessao.add(_tx("ofx", "A1"))
    with pytest.raises(IntegrityError):
        sessao.commit()


def test_init_db_cria_config_padrao(engine, sessao):
    init_db(engine)
    configs = sessao.scalars(select(Config)).all()
    assert len(configs) == 1
    assert configs[0].ciclo_tipo == "calendario"
    assert configs[0].alerta_pct == 80
    assert configs[0].onboarding_ok is False


def test_nome_de_categoria_unico_sem_diferenciar_maiusculas(sessao):
    sessao.add(Categoria(nome="Mercado"))
    sessao.commit()
    sessao.add(Categoria(nome="mercado"))
    with pytest.raises(IntegrityError):
        sessao.commit()


# No PostgreSQL o próprio servidor põe os valores no DETAIL da mensagem de erro. A proteção
# real é o bot nunca logar a mensagem de uma exceção, só o tipo (test_erro_global_loga_so_o_tipo).
@so_sqlite
def test_erro_de_banco_nao_expoe_valores(sessao):
    sessao.add(_tx("ofx", "SEGREDO-ID"))
    sessao.commit()
    sessao.add(_tx("ofx", "SEGREDO-ID"))
    with pytest.raises(IntegrityError) as e:
        sessao.commit()
    assert "SEGREDO-ID" not in str(e.value) and "ALMOCO" not in str(e.value)
