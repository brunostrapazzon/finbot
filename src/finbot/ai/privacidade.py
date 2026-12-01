"""Máscara reversível: tira dados pessoais do que vai para a IA e devolve na resposta.

- Nome de pessoa (Pix/TED para pessoa física) vira um apelido estável: PESSOA_1, PESSOA_2...
- CPF, CNPJ, conta, e-mail, telefone e números longos viram marcadores ([CPF], [CONTA]...).
- Nome de estabelecimento é cortado em 40 caracteres: limita texto injetado em descrições.

Só strings são mascaradas; valores (inteiros) e datas ficam intactos, então a checagem de
números continua funcionando. A pergunta do próprio usuário não passa pela máscara.
"""

import re
from typing import Any

from finbot.ingest.classificar import IDENTIFICADORES

MAX_ESTABELECIMENTO = 40

_APELIDO = re.compile(r"PESSOA_\d+")


class Mascara:
    def __init__(self) -> None:
        self._apelidos: dict[str, str] = {}  # nome real -> apelido
        self._nomes: dict[str, str] = {}  # apelido -> nome real

    def _apelido(self, nome: str) -> str:
        if nome not in self._apelidos:
            apelido = f"PESSOA_{len(self._apelidos) + 1}"
            self._apelidos[nome] = apelido
            self._nomes[apelido] = nome
        return self._apelidos[nome]

    def _texto(self, s: str) -> str:
        for padrao, marcador in IDENTIFICADORES:
            s = padrao.sub(marcador, s)
        return s

    def mascarar(self, obj: Any) -> Any:
        if isinstance(obj, str):
            return self._texto(obj)
        if isinstance(obj, list):
            return [self.mascarar(x) for x in obj]
        if isinstance(obj, dict):
            saida = {k: self.mascarar(v) for k, v in obj.items()}
            estab = obj.get("estabelecimento")
            if isinstance(estab, str):
                if obj.get("pessoa") is True:
                    saida["estabelecimento"] = self._apelido(estab)
                else:
                    saida["estabelecimento"] = saida["estabelecimento"][:MAX_ESTABELECIMENTO]
            return saida
        return obj

    def desmascarar(self, texto: str) -> str:
        return _APELIDO.sub(lambda m: self._nomes.get(m.group(0), m.group(0)), texto)
