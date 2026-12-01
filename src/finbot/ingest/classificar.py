"""Normalização de estabelecimento, escolha de regra e classificação do tipo."""

import re
import unicodedata
from collections.abc import Sequence

from finbot.db.models import RegraCategorizacao
from finbot.sources.base import TransacaoNormalizada

# Prefixos que dizem o meio de pagamento, não o estabelecimento. Ordem: mais longo primeiro.
PREFIXOS_MEIO = [
    "COMPRA NO CREDITO",
    "COMPRA NO DEBITO",
    "COMPRA CREDITO",
    "COMPRA DEBITO",
    "COMPRA CARTAO",
    "PIX ENVIADO",
    "PIX RECEBIDO",
    "PIX QR CODE",
    "PIX",
    "TED ENVIADA",
    "TED RECEBIDA",
    "TRANSFERENCIA ENVIADA",
    "TRANSFERENCIA RECEBIDA",
    "PAGAMENTO DE BOLETO",
    "ESTORNO",
    "CASHBACK",
    "REEMBOLSO",
]
# Intermediadores que aparecem como "XXX*LOJA".
PREFIXOS_INTERMEDIADOR = [
    "IFD",
    "PAG",
    "PG",
    "MP",
    "EC",
    "PICPAY",
    "PAGSEGURO",
    "SUMUP",
    "MERCPAGO",
]
PADROES_FATURA = ["PAGAMENTO FATURA", "PAGAMENTO DE FATURA", "PAG FATURA", "PAGTO FATURA"]
PADROES_ESTORNO = ["ESTORNO", "CASHBACK", "REEMBOLSO"]

_INTERMEDIADOR = re.compile(r"^(?:" + "|".join(PREFIXOS_INTERMEDIADOR) + r")\s?\*")


def sem_acento_maiusculo(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).upper()


# Documentos e contatos que aparecem em descrições de Pix/TED. Ordem importa: mais específico
# primeiro. A máscara de privacidade da IA usa a mesma lista (ai/privacidade.py).
IDENTIFICADORES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[EMAIL]"),
    (re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b"), "[CNPJ]"),
    (re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"), "[CPF]"),
    (re.compile(r"\(?\b\d{2}\)?\s?9?\d{4}-\d{4}\b"), "[TELEFONE]"),
    (re.compile(r"\b\d{4,6}-\d\b"), "[CONTA]"),
    (re.compile(r"\b\d{6,}\b"), "[NUMERO]"),
]
_ROTULOS_DOCUMENTO = re.compile(r"\b(CPF|CNPJ|AGENCIA|AG|CONTA|CC|TEL|TELEFONE|FONE|EMAIL)\b")


def normalizar_estabelecimento(descricao: str) -> str:
    t = sem_acento_maiusculo(descricao).strip()
    t = _INTERMEDIADOR.sub("", t)
    # Documentos saem ANTES de tirar a pontuação: "123.456.789-09" viraria "123 456 789 09".
    for padrao, _ in IDENTIFICADORES:
        t = padrao.sub(" ", t)
    t = _ROTULOS_DOCUMENTO.sub(" ", t)
    t = re.sub(r"[^A-Z0-9/ ]", " ", t)  # pontuação e '*' viram espaço
    t = re.sub(r"\s+", " ", t).strip()
    for p in PREFIXOS_MEIO:
        if t == p or t.startswith(p + " "):
            t = t[len(p) :].strip()
            break
    t = re.sub(r"\b\d{1,2}/\d{1,2}(/\d{2,4})?\b", " ", t)  # parcela ou data
    t = re.sub(r"\b\d{4,}\b", " ", t)  # códigos longos
    return re.sub(r"\s+", " ", t).strip()


def achar_regra(
    estabelecimento: str, regras: Sequence[RegraCategorizacao]
) -> RegraCategorizacao | None:
    """Casamento exato primeiro; depois o padrão mais longo contido no estabelecimento."""
    for r in regras:
        if r.padrao == estabelecimento:
            return r
    contidas = [r for r in regras if r.padrao and r.padrao in estabelecimento]
    return max(contidas, key=lambda r: len(r.padrao), default=None)


def eh_estorno(descricao: str) -> bool:
    t = sem_acento_maiusculo(descricao)
    return any(p in t for p in PADROES_ESTORNO)


def classificar_tipo(
    t: TransacaoNormalizada, estabelecimento: str, regras: Sequence[RegraCategorizacao]
) -> str:
    regra = achar_regra(estabelecimento, regras)
    if regra is not None and regra.tipo:
        return regra.tipo
    if t.dica_tipo:
        return t.dica_tipo
    bruto = sem_acento_maiusculo(t.descricao)
    if any(p in bruto for p in PADROES_FATURA):
        return "pagamento_fatura"
    return "gasto" if t.valor < 0 else "receita"


_TRANSFERENCIA = re.compile(r"^(PIX|TED|DOC|TRANSF)")
_EMPRESA = re.compile(
    r"\b(LTDA|ME|MEI|EPP|EIRELI|SA|S A|COMERCIO|SERVICOS|INDUSTRIA|RESTAURANTE|MERCADO|"
    r"LOJA|FARMACIA|PADARIA|POSTO|BAR|HOTEL|CLINICA|ESCOLA|BANCO)\b"
)


def parece_pessoa(descricao: str, estabelecimento: str) -> bool:
    """Pix/TED para alguém que não tem cara de empresa: o "estabelecimento" é o nome de uma
    pessoa, que não deve ir para a IA. Heurística conservadora: na dúvida, trata como pessoa."""
    bruto = sem_acento_maiusculo(descricao).strip()
    if not estabelecimento or not _TRANSFERENCIA.match(bruto):
        return False
    return not _EMPRESA.search(estabelecimento)
