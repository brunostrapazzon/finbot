from finbot.db.session import get_config, sessionmaker_para
from tests.bot.conftest import clique, msg


async def _fluxo(app, passos):
    for p in passos:
        u = clique(app, p[1:]) if p.startswith("@") else msg(app, p)
        await app.process_update(u)


def _config(engine):
    with sessionmaker_para(engine)() as s:
        return get_config(s)


async def test_onboarding_grava_config(bot_app, engine):
    await _fluxo(
        bot_app,
        ["/start", "@ciclo:dia_fixo", "5", "@semana:6", "08:00", "desligado", "09:30", "75"],
    )
    cfg = _config(engine)
    assert (cfg.ciclo_tipo, cfg.ciclo_dia, cfg.semana_inicio) == ("dia_fixo", 5, 6)
    assert (cfg.resumo_diario, cfg.resumo_semanal, cfg.resumo_mensal) == ("08:00", None, "09:30")
    assert cfg.alerta_pct == 75 and cfg.onboarding_ok is True
    assert "Configuração salva" in bot_app.fake.textos()[-1]


async def test_ciclo_calendario_pula_o_dia(bot_app, engine):
    await _fluxo(
        bot_app, ["/start", "@ciclo:calendario", "@semana:0", "8:00", "8:00", "8:00", "80"]
    )
    cfg = _config(engine)
    assert (cfg.ciclo_tipo, cfg.ciclo_dia, cfg.resumo_diario) == ("calendario", 1, "08:00")


async def test_horario_invalido_pede_de_novo(bot_app, engine):
    await _fluxo(bot_app, ["/start", "@ciclo:calendario", "@semana:0", "25:00", "8h"])
    assert _config(engine).onboarding_ok is False
    assert sum("Horário inválido" in t for t in bot_app.fake.textos()) == 2


async def test_dia_invalido_pede_de_novo(bot_app, engine):
    await _fluxo(bot_app, ["/start", "@ciclo:dia_fixo", "32", "0", "abc"])
    assert sum("dia de 1 a 31" in t for t in bot_app.fake.textos()) == 3


async def test_cancelar_nao_grava(bot_app, engine):
    await _fluxo(bot_app, ["/start", "@ciclo:dia_fixo", "/cancelar"])
    assert _config(engine).ciclo_tipo == "calendario"


async def test_config_reabre_o_fluxo(bot_app, engine):
    await _fluxo(
        bot_app,
        [
            "/config",
            "@ciclo:dia_fixo",
            "10",
            "@semana:0",
            "desligado",
            "desligado",
            "desligado",
            "90",
        ],
    )
    cfg = _config(engine)
    assert cfg.ciclo_dia == 10 and cfg.resumo_diario is None and cfg.alerta_pct == 90
