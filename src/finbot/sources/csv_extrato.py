"""Adaptador de extrato em CSV (formato comum dos bancos brasileiros).

Reconhece as colunas pelo nome do cabeçalho (data, histórico/descrição, valor), aceita
separador ";" ou ",", datas dd/mm/aaaa ou aaaa-mm-dd e valores "1.234,56" ou "1234.56".
Linhas antes do cabeçalho (título, período) e linhas quebradas são ignoradas.

O id de cada linha é derivado do conteúdo (data, descrição, valor e a ordem entre linhas
iguais), então reimportar o mesmo extrato não duplica nada.
"""

import csv
import hashlib
import logging
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from finbot.ingest.classificar import sem_acento_maiusculo
from finbot.sources.base import TransacaoNormalizada

log = logging.getLogger("finbot.csv")

COLUNAS_DATA = {"DATA", "DATA LANCAMENTO", "DATA MOVIMENTO", "DATA DA TRANSACAO", "DATE"}
COLUNAS_DESCRICAO = ["HISTORICO", "DESCRICAO", "LANCAMENTO", "ESTABELECIMENTO", "DESCRIPTION"]
COLUNAS_VALOR = {"VALOR", "VALOR (R$)", "VALOR R$", "MONTANTE", "AMOUNT"}


def _decodificar(conteudo: bytes) -> str:
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252")


def _norm(celula: str) -> str:
    return sem_acento_maiusculo(celula).strip()


def _data(texto: str) -> date:
    t = texto.strip()
    for formato in ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y"):
        try:
            return datetime.strptime(t, formato).date()
        except ValueError:
            continue
    raise ValueError(f"data inválida: {texto!r}")


def _valor(texto: str) -> int:
    t = texto.strip().upper().replace("R$", "").replace(" ", "")
    negativo = t.startswith("-") or t.endswith("-")
    t = t.strip("+-")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1:
        t = t.replace(".", "")
    try:
        centavos = int((Decimal(t) * 100).to_integral_value())
    except InvalidOperation as e:
        raise ValueError(f"valor inválido: {texto!r}") from e
    return -centavos if negativo else centavos


def _achar_cabecalho(linhas: list[str]) -> tuple[int, str, dict[str, list[int]]]:
    for i, linha in enumerate(linhas):
        separador = ";" if linha.count(";") >= linha.count(",") else ","
        celulas = [_norm(c) for c in next(csv.reader([linha], delimiter=separador))]
        data = [j for j, c in enumerate(celulas) if c in COLUNAS_DATA]
        valor = [j for j, c in enumerate(celulas) if c in COLUNAS_VALOR]
        descricao = [j for nome in COLUNAS_DESCRICAO for j, c in enumerate(celulas) if c == nome]
        if data and valor and descricao:
            return i, separador, {"data": data[:1], "valor": valor[:1], "descricao": descricao}
    raise ValueError("colunas não reconhecidas: o CSV precisa de data, descrição e valor")


def ler_csv(conteudo: bytes, conta: str) -> list[TransacaoNormalizada]:
    linhas = _decodificar(conteudo).splitlines()
    inicio, separador, cols = _achar_cabecalho(linhas)
    vistas: Counter[tuple[date, str, int]] = Counter()
    itens: list[TransacaoNormalizada] = []
    puladas = 0
    for celulas in csv.reader(linhas[inicio + 1 :], delimiter=separador):
        if not any(c.strip() for c in celulas):
            continue
        try:
            dia = _data(celulas[cols["data"][0]])
            valor = _valor(celulas[cols["valor"][0]])
            descricao = " ".join(
                celulas[j].strip() for j in cols["descricao"] if celulas[j].strip()
            )
        except (ValueError, IndexError):
            puladas += 1
            continue
        if valor == 0 or not descricao:
            continue
        chave = (dia, descricao, valor)
        vistas[chave] += 1
        bruto = f"{dia.isoformat()}|{descricao}|{valor}|{vistas[chave]}".encode()
        itens.append(
            TransacaoNormalizada(
                fonte="csv",
                id_externo=hashlib.sha256(bruto).hexdigest()[:24],
                data=dia,
                valor=valor,
                descricao=descricao,
                conta=conta,
            )
        )
    if puladas:
        log.warning("csv: %d linhas ignoradas por formato inválido", puladas)
    return itens
