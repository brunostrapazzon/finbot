# Eval de anomalias em 2026-12-01

Sementes de ajuste: 1 a 10. Sementes de teste: 11 a 30 (120 anomalias plantadas e 7940 gastos normais).

| Método | Parâmetro (escolhido no ajuste) | Precisão | Recall | F1 | Falsos alarmes |
|---|---|---|---|---|---|
| Regra (valor > fator x referência) | fator 4.0 | 96% | 100% | 98% | 5 |
| Isolation Forest | contaminação 0.02 | 88% | 100% | 93% | 17 |

O bot usa: **regra, fator 4.0** (F1 98% nas sementes de teste).
