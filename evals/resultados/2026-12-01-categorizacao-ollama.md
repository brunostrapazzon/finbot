# Benchmark de categorização em 2026-12-01

200 descrições fictícias rotuladas: 100 de ajuste e 100 de teste. As regras de palavra-chave foram escritas pela mesma pessoa que escreveu o conjunto de teste, então o número delas é otimista.

| Método | Acurácia no teste | Acurácia no ajuste | Custo por 1.000 transações |
|---|---|---|---|
| Só regras (cobrem 91% do teste; o resto vira Outros) | **98%** | 100% | 0 chamadas |
| Só IA (ollama) | **67%** | - | 40 chamadas. 22.350 tokens de entrada e 52.880 de saída |
| Regras + IA (ollama) | **91%** | - | 10 chamadas. 3.790 tokens de entrada e 7.800 de saída |

## Erros no teste: só regras

- "XBOX GAME PASS": esperada Assinaturas, obtida Lazer
- "ETNA DECORACAO": esperada Casa, obtida Outros

## Erros no teste: só IA (ollama)

- "ZONA AZUL DIGITAL": esperada Transporte, obtida Outros
- "CONECTCAR TAG": esperada Transporte, obtida Outros
- "AUTO CENTER PNEUS": esperada Transporte, obtida Outros
- "LAVA RAPIDO BRILHO": esperada Transporte, obtida Outros
- "BAR E PETISCARIA ONDA": esperada Lazer, obtida Restaurantes
- "CHOPERIA GERMANIA": esperada Lazer, obtida Restaurantes
- "NINTENDO ESHOP": esperada Lazer, obtida Assinaturas
- "AIRBNB HMQ": esperada Lazer, obtida Outros
- "GOL LINHAS AEREAS": esperada Lazer, obtida Transporte
- "COND EDIFICIO AURORA": esperada Casa, obtida Outros
- "OI FIBRA": esperada Casa, obtida Outros
- "CLARO CELULAR CONTA": esperada Casa, obtida Outros
- "TELHA NORTE": esperada Casa, obtida Outros
- "WINE CLUBE DO VINHO": esperada Assinaturas, obtida Outros
- "DROGARIAS PACHECO": esperada Saúde, obtida Mercado
- "FARMACIA POPULAR": esperada Saúde, obtida Mercado
- "PANVEL FARMACIAS": esperada Saúde, obtida Mercado
- "BLUEFIT ACADEMIA": esperada Saúde, obtida Lazer
- "RIACHUELO": esperada Outros, obtida Mercado
- "HERING STORE": esperada Outros, obtida Mercado
- "NETSHOES": esperada Outros, obtida Mercado
- "FAST SHOP": esperada Outros, obtida Mercado
- "AMERICANAS.COM": esperada Outros, obtida Mercado
- "ALIEXPRESS": esperada Outros, obtida Mercado
- "PETLOVE": esperada Outros, obtida Mercado
- "CLINICA VETERINARIA PATA": esperada Outros, obtida Saúde
- "ALURA CURSOS": esperada Outros, obtida Assinaturas
- "SARAIVA LIVROS": esperada Outros, obtida Mercado
- "O BOTICARIO": esperada Outros, obtida Mercado
- "NATURA COSMETICOS": esperada Outros, obtida Mercado
- "BARBEARIA DO ZE": esperada Outros, obtida Lazer
- "CORREIOS SEDEX": esperada Outros, obtida Transporte
- "PAPELARIA KALUNGA": esperada Outros, obtida Mercado

## Erros no teste: regras + IA (ollama)

- "XBOX GAME PASS": esperada Assinaturas, obtida Lazer
- "RIACHUELO": esperada Outros, obtida Mercado
- "HERING STORE": esperada Outros, obtida Mercado
- "NETSHOES": esperada Outros, obtida Mercado
- "FAST SHOP": esperada Outros, obtida Mercado
- "O BOTICARIO": esperada Outros, obtida Casa
- "NATURA COSMETICOS": esperada Outros, obtida Casa
- "BARBEARIA DO ZE": esperada Outros, obtida Lazer
- "CORREIOS SEDEX": esperada Outros, obtida Transporte

Versões dos prompts: categorizacao `aa245228`, conversa `566f960e`, planejamento `42a00c07`, resumo `ab133f1a`, roteador `e49ebd3f`, texto_sql `6d9a3d10`
