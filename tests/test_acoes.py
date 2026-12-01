"""Fila de aprovação: nada que a IA propõe altera dados antes de o usuário confirmar."""

import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from finbot.acoes import (
    MAX_PENDENTES,
    VALIDADE,
    AcaoInvalida,
    aprovar,
    pendentes,
    propor_categoria,
    propor_limite,
    recusar,
)
from finbot.db.models import AcaoPendente, Auditoria, Categoria, RegraCategorizacao, Transacao

AGORA = datetime(2026, 11, 25, 15, 0)


def _cat(sessao, nome):
    return sessao.scalar(select(Categoria).where(Categoria.nome == nome))


def _auditoria(sessao):
    return [(a.quem, a.acao) for a in sessao.scalars(select(Auditoria).order_by(Auditoria.id))]


def test_propor_nao_altera_nada_e_fica_pendente(sessao, base):
    acao = propor_limite(sessao, "mercado", 120000, origem="ia", agora=AGORA)
    assert _cat(sessao, "Mercado").limite_mensal == 80000
    assert acao.estado == "pendente"
    assert acao.descricao == ("definir o limite mensal de Mercado em R$ 1.200,00 (hoje: R$ 800,00)")
    assert [a.id for a in pendentes(sessao, agora=AGORA)] == [acao.id]
    assert _auditoria(sessao) == [("ia", "proposta")]


def test_aprovar_executa_uma_vez_e_audita(sessao, base):
    acao = propor_limite(sessao, "Mercado", 120000, origem="ia", agora=AGORA)
    msg = aprovar(sessao, acao.id, agora=AGORA + timedelta(minutes=1))
    assert msg == "Feito: limite mensal de Mercado agora é R$ 1.200,00."
    assert _cat(sessao, "Mercado").limite_mensal == 120000
    assert aprovar(sessao, acao.id, agora=AGORA) == "Essa ação já foi aprovada."
    assert _auditoria(sessao) == [("ia", "proposta"), ("usuario", "aprovada")]
    detalhes = json.loads(sessao.scalars(select(Auditoria.detalhes)).all()[-1])
    assert detalhes["resultado"] == msg


def test_recusar_nao_executa(sessao, base):
    acao = propor_limite(sessao, "Mercado", 120000, origem="ia", agora=AGORA)
    assert recusar(sessao, acao.id, agora=AGORA) == "Ok, não fiz nada."
    assert _cat(sessao, "Mercado").limite_mensal == 80000
    assert aprovar(sessao, acao.id, agora=AGORA) == "Essa ação já foi recusada."
    assert pendentes(sessao, agora=AGORA) == []


def test_acao_velha_expira_sem_executar(sessao, base):
    acao = propor_limite(sessao, "Mercado", 120000, origem="ia", agora=AGORA)
    depois = AGORA + VALIDADE + timedelta(seconds=1)
    assert aprovar(sessao, acao.id, agora=depois).startswith("Essa ação expirou")
    assert _cat(sessao, "Mercado").limite_mensal == 80000
    assert sessao.get(AcaoPendente, acao.id).estado == "expirada"
    assert _auditoria(sessao)[-1] == ("usuario", "expirada")


def test_aprovar_acao_inexistente(sessao, base):
    assert aprovar(sessao, 999, agora=AGORA) == "Essa ação não existe."


@pytest.mark.parametrize(
    ("categoria", "valor", "erro"),
    [
        ("Investimentos", 1000, "não existe"),
        ("Mercado", 0, "valor"),
        ("Mercado", -500, "valor"),
        ("Mercado", 100_000_01, "valor"),
    ],
)
def test_proposta_invalida_nao_entra_na_fila(sessao, base, categoria, valor, erro):
    with pytest.raises(AcaoInvalida, match=erro):
        propor_limite(sessao, categoria, valor, origem="ia", agora=AGORA)
    assert pendentes(sessao, agora=AGORA) == []


def test_categorizar_acha_o_lugar_e_aplica_so_depois_de_aprovar(sessao, base):
    acao = propor_categoria(sessao, "padaria", "Mercado", origem="ia", agora=AGORA)
    assert acao.descricao == (
        "colocar PADARIA na categoria Mercado (1 gasto sem categoria e as próximas compras)"
    )
    padaria = sessao.scalar(select(Transacao).where(Transacao.estabelecimento == "PADARIA"))
    assert padaria.categoria_id is None
    aprovar(sessao, acao.id, agora=AGORA)
    sessao.refresh(padaria)
    assert padaria.categoria_id == _cat(sessao, "Mercado").id
    assert sessao.scalar(select(RegraCategorizacao).where(RegraCategorizacao.padrao == "PADARIA"))


def test_categorizar_com_nome_ambiguo_pede_para_escolher(sessao, base):
    with pytest.raises(AcaoInvalida, match="IFOOD, IFOOD RESTAURANTE"):
        propor_categoria(sessao, "ifo", "Delivery", origem="ia", agora=AGORA)


def test_categorizar_lugar_desconhecido(sessao, base):
    with pytest.raises(AcaoInvalida, match="Nenhum gasto"):
        propor_categoria(sessao, "joalheria", "Mercado", origem="ia", agora=AGORA)


def test_se_a_categoria_sumiu_antes_de_aprovar_a_acao_falha(sessao, base):
    acao = propor_limite(sessao, "Transporte", 30000, origem="ia", agora=AGORA)
    cat = _cat(sessao, "Transporte")
    for t in sessao.scalars(select(Transacao).where(Transacao.categoria_id == cat.id)):
        t.categoria_id = None
    sessao.delete(cat)
    sessao.commit()
    assert aprovar(sessao, acao.id, agora=AGORA).startswith("Não deu para fazer")
    assert sessao.get(AcaoPendente, acao.id).estado == "falhou"


def test_fila_tem_teto_para_nao_ser_inundada(sessao, base):
    for i in range(MAX_PENDENTES):
        propor_limite(sessao, "Mercado", 1000 + i, origem="mcp", agora=AGORA)
    with pytest.raises(AcaoInvalida, match="pendentes"):
        propor_limite(sessao, "Mercado", 5000, origem="mcp", agora=AGORA)
    # expiradas não contam: depois de 24 horas, a fila volta a aceitar
    depois = AGORA + VALIDADE + timedelta(minutes=1)
    assert propor_limite(sessao, "Mercado", 5000, origem="mcp", agora=depois).estado == "pendente"


def test_proposta_igual_a_uma_pendente_nao_duplica(sessao, base):
    a = propor_limite(sessao, "Mercado", 90000, origem="ia", agora=AGORA)
    b = propor_limite(sessao, "mercado", 90000, origem="ia", agora=AGORA)
    assert a.id == b.id and len(pendentes(sessao, agora=AGORA)) == 1


def test_aprovacao_concorrente_executa_uma_vez(sessao, base, engine):
    from sqlalchemy import update

    from finbot.db.session import sessionmaker_para

    acao = propor_limite(sessao, "Mercado", 90000, origem="ia", agora=AGORA)
    sessao.get(AcaoPendente, acao.id)  # esta sessão viu a ação pendente
    with sessionmaker_para(engine)() as outra:  # outro processo decidiu antes
        outra.execute(
            update(AcaoPendente).where(AcaoPendente.id == acao.id).values(estado="aprovada")
        )
        outra.commit()
    assert aprovar(sessao, acao.id, agora=AGORA) == "Essa ação já foi decidida."
    assert _cat(sessao, "Mercado").limite_mensal == 80000
    assert [x for x in _auditoria(sessao) if x[1] == "aprovada"] == []
