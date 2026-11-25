from datetime import date

import httpx
import pytest
import time_machine

from finbot.bot import sync as sync_mod
from finbot.ingest.pipeline import ResultadoIngestao
from finbot.sources.pluggy import ConexaoExpirada
from tests.bot.conftest import msg


@pytest.fixture(autouse=True)
def _relogio():
    with time_machine.travel("2026-11-25 06:00 -03:00", tick=False):
        yield


@pytest.fixture
def com_pluggy(bot_app, monkeypatch):
    s = bot_app.bot_data["settings"]
    monkeypatch.setattr(s, "pluggy_client_id", "id")
    monkeypatch.setattr(s, "pluggy_client_secret", "segredo")
    monkeypatch.setattr(s, "pluggy_item_id", "item")
    return bot_app


def _envios(app):
    return [d["text"] for e, d in app.fake.chamadas if e == "sendMessage"]


async def test_sem_credenciais_nao_faz_nada(bot_app, monkeypatch):
    chamado = []
    monkeypatch.setattr(sync_mod, "sincronizar", lambda *a: chamado.append(a))
    assert await sync_mod.executar_sync(bot_app) is None
    assert chamado == []


async def test_conexao_expirada_avisa_uma_vez_por_dia(com_pluggy, monkeypatch):
    async def falha(*a):
        raise ConexaoExpirada

    monkeypatch.setattr(sync_mod, "sincronizar", falha)
    await sync_mod.executar_sync(com_pluggy)
    await sync_mod.executar_sync(com_pluggy)
    avisos = [t for t in _envios(com_pluggy) if "meu.pluggy.ai" in t]
    assert len(avisos) == 1
    with time_machine.travel("2026-11-26 06:00 -03:00", tick=False):
        await sync_mod.executar_sync(com_pluggy)
    assert len([t for t in _envios(com_pluggy) if "meu.pluggy.ai" in t]) == 2


async def test_erro_de_rede_nao_derruba_e_nao_manda_mensagem(com_pluggy, monkeypatch, caplog):
    async def falha(*a):
        raise httpx.ConnectError("sem rede")

    monkeypatch.setattr(sync_mod, "sincronizar", falha)
    assert await sync_mod.executar_sync(com_pluggy) is None
    assert _envios(com_pluggy) == []
    assert "sync pluggy falhou" in caplog.text


async def test_sucesso_processa_resultado(com_pluggy, monkeypatch):
    recebido = {}

    async def ok(sessao, cliente, item_id, hoje):
        recebido.update(item_id=item_id, hoje=hoje)
        return ResultadoIngestao(novas=[1, 2])

    monkeypatch.setattr(sync_mod, "sincronizar", ok)
    res = await sync_mod.executar_sync(com_pluggy)
    assert res.novas == [1, 2]
    assert recebido == {"item_id": "item", "hoje": date(2026, 11, 25)}


async def test_comando_sincronizar_responde(com_pluggy, monkeypatch):
    async def ok(*a):
        return ResultadoIngestao(novas=[1], repetidas=3)

    monkeypatch.setattr(sync_mod, "sincronizar", ok)
    await com_pluggy.process_update(msg(com_pluggy, "/sincronizar"))
    assert "1 novas, 3 repetidas" in _envios(com_pluggy)[-1]


async def test_comando_sincronizar_sem_pluggy_explica(bot_app):
    await bot_app.process_update(msg(bot_app, "/sincronizar"))
    assert "Pluggy não está configurado" in _envios(bot_app)[-1]
