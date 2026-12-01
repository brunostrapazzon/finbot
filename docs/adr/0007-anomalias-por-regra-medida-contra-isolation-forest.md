# 0007. Gastos fora do padrão: regra simples, escolhida contra o Isolation Forest num eval

**Situação:** aceita.

## Contexto

O plano pede detecção de anomalias com Isolation Forest. Mas uma regra simples ("o gasto passa de N vezes o normal daquele lugar") também detecta, é mais fácil de explicar ao usuário e não depende de um modelo. A escolha precisa sair de uma medição, não de preferência.

## Decisão

- **Referência de cada gasto** (`ml/anomalias.referencias`), calculada só com o histórico anterior a ele, para a própria anomalia não puxar o normal para cima:
  - com 3 compras ou mais no mesmo lugar, a mediana delas;
  - senão, o percentil 90 da categoria; senão, o percentil 90 de todos os gastos.
- **Parcelas ficam fora**: não são uma compra nova.
- **Dois detectores medidos no mesmo gabarito** (`evals/anomalias.py`):
  - as 6 anomalias plantadas pelo seed, em 30 bases fictícias diferentes;
  - o parâmetro de cada método é escolhido nas sementes 1 a 10 e o resultado vem das sementes 11 a 30, que o ajuste não viu.

| Método | Parâmetro | Precisão | Recall | F1 | Falsos alarmes |
|---|---|---|---|---|---|
| Regra | fator 4 | 96% | 100% | 98% | 5 |
| Isolation Forest | contaminação 2% | 88% | 100% | 93% | 17 |

- **O bot usa a regra.** Cada gasto fora do padrão vira um fato no resumo, com o valor e a referência. Se for Pix para pessoa, o nome não entra no texto.
- **O eval roda no CI** e reprova se o F1 da configuração do bot cair abaixo de 90%.

## O que o eval mudou

A primeira versão usava a **mediana** da categoria quando o lugar ainda não tinha histórico. Todos os falsos alarmes eram o mesmo caso: o primeiro abastecimento no posto (R$ 150) comparado com o Transporte, cuja mediana é puxada pelo Uber (R$ 25). Com o percentil 90, a categoria passa a representar o topo do que é normal nela.

## Alternativas descartadas

- **Só o Isolation Forest:** perdeu no eval e é mais difícil explicar por que um gasto foi marcado.
- **Z-score por categoria** (não medido): a distribuição dos gastos é muito assimétrica, e a média e o desvio padrão são puxados pela própria anomalia.

## Consequências

- **Ganha:** um alerta que o usuário entende ("R$ 900,00, quando a referência é R$ 140,00") e que é verificado a cada mudança.
- **Perde:** as anomalias do seed são evidentes (de 6 a 18 vezes a referência). Em dados reais, golpes pequenos e repetidos não seriam pegos por nenhum dos dois métodos.
