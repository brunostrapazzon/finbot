from datetime import date, timedelta
from statistics import median

from sqlalchemy import func, select

from finbot.db.models import Transacao
from finbot.ingest.classificar import parece_pessoa
from finbot.seed import ANOMALIAS, ids_anomalias, popular

HOJE = date(2026, 11, 25)


def test_cobre_12_meses(sessao):
    popular(sessao, HOJE)
    datas = list(sessao.scalars(select(Transacao.data)))
    meses = {(d.year, d.month) for d in datas}
    assert len(meses) == 12
    assert min(datas) >= HOJE - timedelta(days=366) and max(datas) <= HOJE


def test_anomalias_plantadas_estao_marcadas(sessao):
    popular(sessao, HOJE)
    ids = ids_anomalias(sessao)
    assert len(ids) == len(ANOMALIAS) >= 5


def test_anomalias_destoam_do_normal_do_lugar(sessao):
    popular(sessao, HOJE)
    anomalas = set(ids_anomalias(sessao))
    for tx in sessao.scalars(select(Transacao).where(Transacao.id.in_(anomalas))):
        normais = [
            -t.valor
            for t in sessao.scalars(
                select(Transacao).where(
                    Transacao.estabelecimento == tx.estabelecimento,
                    Transacao.id.not_in(anomalas),
                )
            )
        ]
        if normais:  # lugar conhecido: bem acima da mediana
            assert -tx.valor > 3 * median(normais), tx.estabelecimento


def test_tem_pix_para_pessoa_ficticia(sessao):
    popular(sessao, HOJE)
    pix = sessao.scalars(
        select(Transacao).where(Transacao.descricao.like("PIX ENVIADO JOAO%"))
    ).all()
    assert len(pix) >= 11
    assert all(parece_pessoa(t.descricao, t.estabelecimento) for t in pix)


def test_volume_razoavel(sessao):
    popular(sessao, HOJE)
    assert sessao.scalar(select(func.count()).select_from(Transacao)) > 500
