# Benchmark de categorização em 2026-12-01

200 descrições fictícias rotuladas: 100 de ajuste e 100 de teste. As regras de palavra-chave foram escritas pela mesma pessoa que escreveu o conjunto de teste, então o número delas é otimista.

| Método | Acurácia no teste | Acurácia no ajuste | Custo por 1.000 transações |
|---|---|---|---|
| Só regras (cobrem 91% do teste; o resto vira Outros) | **98%** | 100% | 0 chamadas |

## Erros no teste: só regras

- "XBOX GAME PASS": esperada Assinaturas, obtida Lazer
- "ETNA DECORACAO": esperada Casa, obtida Outros
