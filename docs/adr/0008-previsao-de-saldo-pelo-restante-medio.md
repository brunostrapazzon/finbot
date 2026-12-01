# 0008. Previsão do saldo do fim do mês pelo restante médio, e não por regressão

**Situação:** aceita.

## Contexto

O plano pede uma previsão do saldo do fim do mês por regressão simples, comparada com uma base ingênua. O histórico de um usuário tem no máximo 12 meses, ou seja, poucos pontos para ajustar um modelo.

## Decisão

- **Três métodos** (`ml/previsao.py`), todos sobre o saldo (entradas menos saídas, com as mesmas regras dos resumos):
  - **ingênua:** a média do saldo final dos meses anteriores;
  - **restante médio:** o saldo até ontem mais o que, em média, entrou e saiu depois daquele dia nos meses anteriores;
  - **regressão linear** (scikit-learn): saldo final = a + b x saldo até aquele dia.
- **Backtest** (`evals/previsao.py`): cada mês fechado, a partir do 4º, é previsto nos dias 1, 5, 10, 15, 20 e 25 só com os meses anteriores. O método é escolhido nas sementes 1 a 10 e medido nas sementes 11 a 30.

| Método | Dia 1 | Dia 10 | Dia 20 | Dia 25 | Geral |
|---|---|---|---|---|---|
| Ingênua | R$ 737,01 | R$ 737,01 | R$ 737,01 | R$ 737,01 | R$ 737,01 |
| Restante médio | R$ 764,91 | R$ 651,98 | R$ 396,10 | R$ 242,85 | **R$ 584,98** |
| Regressão linear | R$ 930,03 | R$ 884,18 | R$ 437,17 | R$ 334,44 | R$ 700,73 |

- **O bot usa o restante médio**, no comando `/previsao`. A mensagem diz que é uma estimativa e mostra quanto o método errou nos meses passados do próprio usuário.
- **O eval roda no CI** e reprova se o método do bot errar mais que a previsão ingênua.

## Por que a regressão perdeu

Com 3 a 10 meses de histórico, a reta se ajusta ao ruído desses poucos pontos (*overfitting*). O restante médio é uma regressão com a inclinação fixada em 1: tem um parâmetro a menos para errar.

## Consequências

- **Ganha:** um método que se explica numa frase e que foi o melhor no teste.
- **Perde:** nos primeiros dias do mês, antes do salário cair, a ingênua erra menos. Uma escolha por dia do mês resolveria isso, mas complica a explicação e ainda não foi medida.
