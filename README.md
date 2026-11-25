# finbot: assistente de finanças pessoais no Telegram

Um bot que registra os gastos sozinho (Open Finance via Meu Pluggy, extrato OFX ou texto livre no chat), calcula totais, limites e metas definidos pelo usuário e manda resumos diários, semanais e mensais. Também responde perguntas como *"quanto gastei com mercado esse mês?"*.

> Projeto pessoal e de portfólio. Mono-usuário. O repositório não tem nenhum dado real: os testes e os evals usam uma base fictícia.

## A regra central: a IA não faz conta nem dá conselho

| Quem faz | O quê |
|---|---|
| **Código (SQL)** | todos os números: totais, comparações, % do limite, metas, intervalos de datas |
| **Usuário** | categorias, limites, metas, horários, ciclo do mês |
| **IA** | entender a pergunta, escolher a ferramenta (*tool calling*) e redigir o resultado |

Isso é garantido em código, não só no prompt:

- a IA passa o período como identificador (`mes_atual`, `mes:2026-10`) e o motor converte em datas usando o ciclo do usuário (ex.: mês que começa no dia do salário);
- todo `R$` que a IA escreve é conferido contra os resultados das ferramentas, e se algum valor não bater o bot descarta o texto e usa um template fixo;
- pedido de conselho cai numa ferramenta `fora_do_escopo`, que devolve uma resposta fixa.

## Arquitetura

```
 Pluggy ─┐
 OFX ────┼─► adaptadores ─► ingestão (dedup, tipo, categoria) ─► SQLite
 Texto ──┘                                                         │
 Agenda ─► resumos (dict) ─► IA redige ──(falhou?)──► template ─► Telegram
 Pergunta ─► IA + ferramentas ─► consultas SQL ─► IA redige ─────► Telegram
```

- **Provedores de IA intercambiáveis** atrás de uma interface `LLMProvider`. A cadeia tenta, na ordem do `.env`, Claude, depois Groq, depois o template sem IA. Ollama fica para uso local e para os evals.
- **Integridade:**
  - pagamento de fatura e transferência entre contas próprias não contam como gasto;
  - parcela conta no mês em que cai;
  - estorno abate a categoria do estabelecimento;
  - um possível duplicado entre fontes vira uma pergunta, nunca uma exclusão automática.
- **Valores em centavos inteiros**, datas no fuso `America/Sao_Paulo`.

## Evals

`evals/casos.yaml` tem 31 perguntas com a ferramenta e os argumentos esperados, incluindo pedidos de conselho (o bot deve recusar) e perguntas ambíguas (o bot deve pedir esclarecimento). Os evals rodam contra a base fictícia com "hoje" fixo, então são reproduzíveis.

```powershell
python -m uv run python -m evals.run --provider groq
```

Cada execução grava `evals/resultados/AAAA-MM-DD-<provedor>.md`. O comando sai com código 1 se o acerto de ferramenta ficar abaixo de `--min-acerto`, o que permite usá-lo no CI.

**Most recent result** ([evals/resultados/2026-11-25-ollama.md](evals/resultados/2026-11-25-ollama.md)):

| Provider | Correct tool | Correct arguments | Correct refusals | Average / p95 latency | Errors |
|---|---|---|---|---|---|
| Ollama `qwen3:14b` (local PC) | 90% | 87% | 88% | 58 s / 130 s | 3% (timeout) |

Claude and Groq haven't been measured yet: that needs API keys.

## Rodar localmente

```powershell
python -m pip install --user uv
python -m uv sync
copy .env.example .env    # preencha TELEGRAM_TOKEN e TELEGRAM_CHAT_ID
python -m uv run python -m finbot
```

- Testes: `python -m uv run pytest`
- Base demo: `python -m uv run python -m finbot.seed --db sqlite:///data/demo.db`
- Deploy numa VM grátis: [docs/deploy.md](docs/deploy.md)

## Segurança

- O bot só responde ao `TELEGRAM_CHAT_ID` configurado, em chat privado. Grupos e callbacks de outros chats são ignorados e registrados no log sem o conteúdo.
- Segredos ficam só no `.env`, que está no `.gitignore` desde o primeiro commit. Nenhuma porta fica aberta, porque o bot usa long polling.
- Para a IA vão só agregados ou o resultado da ferramenta. O código não guarda o CPF nem o número da conta, que a API do Pluggy devolve.
- Riscos aceitos:
  - Bots do Telegram não têm criptografia de ponta a ponta.
  - Nomes de estabelecimento (que vêm do banco) chegam à IA em "maiores gastos". As ferramentas são só de leitura e os números da resposta são conferidos, então uma injeção de prompt por ali não consegue alterar dados nem inventar valores.

## Stack

Python 3.12 · python-telegram-bot 22 · SQLAlchemy 2 + SQLite · httpx · SDKs `anthropic` e `openai` (Groq/Ollama) · pytest · Docker.
