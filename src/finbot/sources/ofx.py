"""Adaptador de OFX (extrato exportado do Inter): o plano B quando o Pluggy para."""

import io
import re
from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import ofxparse

from finbot.sources.base import TransacaoNormalizada

TZ_LOCAL = ZoneInfo("America/Sao_Paulo")
_DT_COM_FUSO = re.compile(rb"<DTPOSTED>\s*\d{8,14}(\.\d+)?\[")


def _data_local(dt: datetime, tem_fuso: bool):
    # Com fuso no arquivo, o ofxparse devolve a hora em UTC (sem tzinfo). Sem fuso, é hora local.
    if tem_fuso:
        return dt.replace(tzinfo=UTC).astimezone(TZ_LOCAL).date()
    return dt.date()


def ler_ofx(conteudo: bytes, conta: str) -> list[TransacaoNormalizada]:
    try:
        ofx = ofxparse.OfxParser.parse(io.BytesIO(conteudo))
    except Exception as e:  # ofxparse levanta tipos variados para arquivo inválido
        raise ValueError("arquivo OFX inválido") from e
    tem_fuso = bool(_DT_COM_FUSO.search(conteudo))
    itens: list[TransacaoNormalizada] = []
    for conta_ofx in ofx.accounts:
        for t in conta_ofx.statement.transactions:
            descricao = (t.memo or t.payee or "").strip()
            itens.append(
                TransacaoNormalizada(
                    fonte="ofx",
                    id_externo=str(t.id),
                    data=_data_local(t.date, tem_fuso),
                    valor=int(Decimal(t.amount) * 100),
                    descricao=descricao,
                    conta=conta,
                )
            )
    return itens
