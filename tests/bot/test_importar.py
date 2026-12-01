from pathlib import Path

from sqlalchemy import func, select

from finbot.db.models import Transacao
from finbot.db.session import sessionmaker_para
from tests.bot.conftest import documento, msg

OFX = (Path(__file__).parent.parent / "fixtures" / "inter_exemplo.ofx").read_bytes()


async def test_importar_explica(bot_app):
    await bot_app.process_update(msg(bot_app, "/importar"))
    assert ".ofx" in bot_app.fake.textos()[0] and ".csv" in bot_app.fake.textos()[0]


async def test_ofx_duas_vezes_responde_zero_novas(bot_app, engine):
    await bot_app.process_update(documento(bot_app, "extrato.ofx", OFX))
    assert "4 novas" in bot_app.fake.textos()[0]
    bot_app.fake.limpar()
    await bot_app.process_update(documento(bot_app, "extrato.OFX", OFX))
    assert "0 novas, 4 repetidas" in bot_app.fake.textos()[0]
    with sessionmaker_para(engine)() as s:
        assert s.scalar(select(func.count()).select_from(Transacao)) == 4


async def test_arquivo_invalido(bot_app):
    await bot_app.process_update(documento(bot_app, "x.ofx", b"lixo"))
    assert "Não consegui ler" in bot_app.fake.textos()[0]


async def test_documento_que_nao_e_ofx_e_ignorado_com_aviso(bot_app):
    await bot_app.process_update(documento(bot_app, "foto.pdf", b"%PDF"))
    assert ".ofx" in bot_app.fake.textos()[0] and ".csv" in bot_app.fake.textos()[0]


CSV = (Path(__file__).parent.parent / "fixtures" / "extrato_exemplo.csv").read_bytes()


async def test_importa_csv(bot_app, engine):
    await bot_app.process_update(documento(bot_app, "extrato.csv", CSV))
    assert "5 novas" in bot_app.fake.textos()[0]
    with sessionmaker_para(engine)() as s:
        fontes = set(s.scalars(select(Transacao.fonte)))
    assert fontes == {"csv"}


async def test_csv_invalido_explica(bot_app):
    await bot_app.process_update(documento(bot_app, "x.csv", b"nada;a;ver\n1;2;3\n"))
    assert "Não consegui ler" in bot_app.fake.textos()[0]
