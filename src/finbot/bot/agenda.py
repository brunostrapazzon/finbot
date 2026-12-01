"""Envio agendado dos resumos, recuperação de pendentes após reinício e alertas de limite."""

import json
import logging
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from telegram.ext import Application, ContextTypes

from finbot.bot.comandos import texto_do_resumo
from finbot.bot.tg import dados_do_job, fila
from finbot.db.models import ResumoEnviado
from finbot.db.session import get_config
from finbot.engine import consultas
from finbot.engine.resumos import TipoResumo, fato_limite, montar_resumo
from finbot.periodos import anterior, ciclo_de, resolver
from finbot.relogio import TZ, agora, hoje

log = logging.getLogger("finbot.agenda")
TIPOS: tuple[TipoResumo, ...] = ("diario", "semanal", "mensal")
CAMPO = {"diario": "resumo_diario", "semanal": "resumo_semanal", "mensal": "resumo_mensal"}


def dia_ptb(semana_inicio: int) -> int:
    """Config usa 0 = segunda (Python); o JobQueue do PTB usa 0 = domingo."""
    return (semana_inicio + 1) % 7


def _hora(hhmm: str) -> time:
    h, m = hhmm.split(":")
    return time(int(h), int(m), tzinfo=TZ)


def agendar(app: Application) -> None:
    """(Re)cria os jobs de resumo conforme a Config. Pode ser chamada de novo após /config."""
    jq = fila(app)
    for job in jq.jobs():
        if job.name and job.name.startswith("resumo:"):
            job.schedule_removal()
    with app.bot_data["db"]() as s:
        cfg = get_config(s)
        horarios = {t: getattr(cfg, CAMPO[t]) for t in TIPOS}
        semana = cfg.semana_inicio
    for tipo, hhmm in horarios.items():
        if not hhmm:
            continue
        # O mensal roda todo dia e só envia no dia de início do ciclo (que varia: 28 a 31).
        dias = (dia_ptb(semana),) if tipo == "semanal" else tuple(range(7))
        jq.run_daily(job_resumo, _hora(hhmm), days=dias, data=tipo, name=f"resumo:{tipo}")


async def job_resumo(context: ContextTypes.DEFAULT_TYPE) -> None:
    tipo = dados_do_job(context)
    h = hoje()
    app = context.application
    if tipo == "mensal":
        with app.bot_data["db"]() as s:
            if resolver("mes_atual", h, ciclo_de(get_config(s))).inicio != h:
                return
    await enviar_resumo(app, tipo, h)


async def enviar_resumo(app: Application, tipo: TipoResumo, dia: date) -> bool:
    """Envia o resumo que vence em `dia`. Idempotente por (tipo, período)."""
    with app.bot_data["db"]() as s:
        r = montar_resumo(s, tipo, dia)
        pid = r["periodo"]["id"]
        if s.scalar(
            select(ResumoEnviado).where(ResumoEnviado.tipo == tipo, ResumoEnviado.periodo_id == pid)
        ):
            return False
    texto = await texto_do_resumo(app, r)
    await app.bot.send_message(app.bot_data["settings"].telegram_chat_id, texto, parse_mode="HTML")
    with app.bot_data["db"]() as s:
        s.add(ResumoEnviado(tipo=tipo, periodo_id=pid))
        try:
            s.commit()
        except IntegrityError:  # outro envio gravou antes
            s.rollback()
    log.info("resumo enviado: tipo=%s periodo=%s", tipo, pid)
    return True


def slot_mais_recente(
    tipo: str,
    hhmm: str,
    momento: datetime,
    semana_inicio: int,
    inicio_ciclo: date,
    inicio_ciclo_anterior: date | None = None,
) -> date:
    """Dia do último horário de envio que já passou."""
    d = momento.date()
    passou = momento.timetz().replace(tzinfo=None) >= _hora(hhmm).replace(tzinfo=None)
    if tipo == "diario":
        return d if passou else d - timedelta(days=1)
    if tipo == "semanal":
        s = d - timedelta(days=(d.weekday() - semana_inicio) % 7)
        return s if (s != d or passou) else s - timedelta(days=7)
    if inicio_ciclo == d and not passou and inicio_ciclo_anterior is not None:
        return inicio_ciclo_anterior
    return inicio_ciclo


async def enviar_pendentes(app: Application, momento: datetime) -> list[str]:
    """Na inicialização: manda o resumo do último horário vencido de cada tipo, se faltou."""
    with app.bot_data["db"]() as s:
        cfg = get_config(s)
        ciclo = ciclo_de(cfg)
        horarios = {t: getattr(cfg, CAMPO[t]) for t in TIPOS}
    atual = resolver("mes_atual", momento.date(), ciclo)
    ant = anterior(atual, ciclo)
    enviados: list[str] = []
    for tipo, hhmm in horarios.items():
        if not hhmm:
            continue
        dia = slot_mais_recente(tipo, hhmm, momento, ciclo.semana_inicio, atual.inicio, ant.inicio)
        try:
            if await enviar_resumo(app, tipo, dia):
                enviados.append(tipo)
        except Exception as e:  # noqa: BLE001 - um resumo que falha não pode impedir o bot de subir
            log.error("resumo pendente falhou: tipo=%s erro=%s", tipo, type(e).__name__)
    return enviados


def checar_alertas(sessao: Session, dia: date) -> list[str]:
    """Categorias que cruzaram o % de alerta no ciclo atual e ainda não foram avisadas nele."""
    cfg = get_config(sessao)
    avisados: dict[str, str] = json.loads(cfg.alertas_enviados or "{}")
    novos = []
    for lim in consultas.status_limites(sessao, "mes_atual", dia):
        pid = resolver("mes_atual", dia, ciclo_de(cfg)).periodo_id
        if lim["pct"] >= cfg.alerta_pct and avisados.get(lim["categoria"]) != pid:
            avisados[lim["categoria"]] = pid
            novos.append(fato_limite(lim))
    if novos:
        cfg.alertas_enviados = json.dumps(avisados, ensure_ascii=False)
        sessao.commit()
    return novos


async def alertar(app: Application) -> None:
    with app.bot_data["db"]() as s:
        textos = checar_alertas(s, hoje())
    for t in textos:
        await app.bot.send_message(app.bot_data["settings"].telegram_chat_id, f"⚠️ {t}")


async def ao_iniciar(app: Application) -> None:
    """post_init do Application: agenda e recupera o que ficou pendente."""
    from finbot.backup import agendar_backup
    from finbot.bot.sync import agendar_sync

    agendar(app)
    agendar_sync(app)
    agendar_backup(app)
    enviados = await enviar_pendentes(app, agora())
    if enviados:
        log.info("pendentes enviados: %s", enviados)
