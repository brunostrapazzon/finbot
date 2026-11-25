# Assistente financeiro pessoal ("Pierre pessoal") — Design

> Nome do projeto: provisório. Data: 2026-11-24. Autor: Bruno (com Claude).
> Próximo passo: `superpowers:writing-plans` a partir deste documento.

## 1. Intenção e porquê

Um assistente de finanças pessoais, inspirado no Pierre (CloudWalk), feito para
**uso real do Bruno** com a conta dele no Banco Inter, e que também serve como
**projeto de portfólio** (LinkedIn / vagas em Porto Alegre). O foco da vitrine
é **IA aplicada + automação**: tool calling, provedores de LLM
intercambiáveis, avaliação (evals), integrações e jobs agendados. Segurança
entra como diferencial.

Ele registra os gastos sozinho, e no fim do dia, da semana e do mês manda um
resumo no Telegram: o que entrou, o que saiu, como cada categoria está contra os
limites que o próprio Bruno definiu, e o que mudou em relação ao período
anterior. Também dá pra conversar com ele ("quanto gastei com iFood em
novembro?").

**Princípio central (decisão do Bruno):** a IA não faz papel de contador nem de
consultor financeiro. Um assistente que desse conselho financeiro de verdade
precisaria ser treinado por alguém da área. Por isso **tudo é definido pelo
usuário**: categorias, limites, metas e horários. A IA só interpreta o que o
usuário escreve e explica em linguagem natural números que o código calculou.

## 2. Objetivos, não-objetivos e anti-objetivos

**Objetivos (v1)**
- Importar automaticamente as transações do Inter (cartão, Pix, boleto, salário).
- Permitir lançar gastos em dinheiro pelo Telegram, por texto livre ("almoço 32").
- Categorias, limites por categoria, metas e horários de resumo, todos
  configurados pelo usuário dentro do próprio Telegram.
- Resumos diário, semanal e mensal enviados no horário escolhido.
- Perguntas em linguagem natural sobre os próprios gastos.
- Continuar funcionando (com importação manual) se o Pluggy parar.

**Não-objetivos (v1)**
- Site/dashboard (fica para a v2, com modo demo e dados fictícios).
- App nativo de iOS.
- Integração com a Siri ou com o Atalhos (descartada pelo Bruno).
- Vários usuários. É mono-usuário: só o Bruno.
- Investimentos, imposto de renda, crédito.

**Anti-objetivos (é falha mesmo que "funcione")**
- A IA dar recomendação financeira por conta própria ("invista em X", "corte Y")
  que não venha de uma regra definida pelo usuário.
- A IA inventar ou calcular números. Todo valor mostrado tem que vir de consulta
  ao banco de dados.
- Contar o mesmo dinheiro duas vezes, como uma compra no cartão mais o pagamento
  da fatura.
- Vazar dados financeiros: o bot respondendo a outra pessoa, tokens no
  repositório, dados reais no modo demo.

## 3. Restrições

- **iPhone + Banco Inter.** O iOS não deixa um app ler as notificações de outro,
  então capturar a notificação do banco não é possível.
- **Pessoa física não acessa o Open Finance diretamente.** O acesso é via
  agregador. Escolhemos o **Meu Pluggy** (grátis, uso pessoal, até 5 conexões
  ativas, sem SLA nem contrato).
  - A conexão do banco no meu.pluggy.ai **só pode ser feita durante o trial de
    15 dias** do dashboard.pluggy.ai. Depois do trial a conta continua conectada,
    mas não dá mais para editar a lista de conectores. **Fazer isso no dia 1.**
  - Os dados atualizam **cerca de 1 vez por dia**. O resumo diário cobre o que
    já sincronizou, normalmente até o dia anterior.
  - A conexão pode expirar (token vencido ou consentimento revogado). Nesse caso
    é preciso reconectar.
  - Não há garantia de que o serviço continue grátis.
- **O Inter exporta extrato em OFX, CSV e PDF.** O OFX é o plano B oficial.
- Fuso horário: `America/Sao_Paulo`. Moeda: BRL.
- Custo mínimo na IA e na hospedagem: API do Claude com gasto limitado (sem
  recarga automática) + free tier do Groq como reserva + VM grátis (ver
  seção 12). Mandar para a IA o mínimo necessário (agregados e resultados
  de ferramenta, nunca o histórico inteiro).
- Não depender do PC do Bruno ficar ligado.

## 4. Abordagens consideradas

### Entrada de dados
| Opção | Prós | Contras | Decisão |
|---|---|---|---|
| Meu Pluggy (Open Finance) | Automático, completo, grátis | Sem garantia, sync diário, depende de trial | **Fonte principal** |
| OFX/CSV exportado do Inter | Não depende de terceiro | Manual, sem tempo real | **Plano B** |
| Lançamento manual no Telegram | Cobre dinheiro em espécie | Manual | **Complemento** |
| Automação "Transação" da Carteira (Atalhos) | Tempo real | Só pega Apple Pay | Descartada |
| Captura de notificação do banco | Automática | Impossível no iOS | Descartada |

**Decisão de arquitetura:** cada fonte é um **adaptador** que entrega transações
num formato único. O Pluggy é só um deles. Todo o histórico fica no banco de
dados local, então trocar ou perder uma fonte não apaga nada.

### Canal
| Opção | Decisão |
|---|---|
| Bot no Telegram (push + conversa, grátis) | **Escolhido** |
| Site/dashboard | v2, com modo demo |
| App nativo iOS | Descartado: precisa de Mac/Xcode e a conta gratuita expira o app em 7 dias |
| Siri + Notas | Descartado pelo Bruno |

## 5. Arquitetura (v1)

Um único processo Python. Não há servidor HTTP na v1: o bot usa long polling e
o Pluggy é consultado por um job agendado.

```
            ┌───────────────┐
 Pluggy ───►│ adapter_pluggy│──┐
 OFX/CSV ──►│ adapter_ofx   │──┼──► ingest (normaliza, deduplica, categoriza) ──► DB
 Telegram ─►│ adapter_manual│──┘                                                │
            └───────────────┘                                                    │
                                                                                 ▼
 Scheduler ──► sync diário / resumos ──► engine (SQL + regras do usuário) ──► LLM (só redação) ──► Telegram
 Telegram (pergunta) ──► LLM com tools ──► funções de consulta (SQL) ──► LLM (redação) ──► Telegram
```

**Componentes**
1. **Adaptadores** (`sources/`): `pluggy`, `ofx`, `manual`. Todos devolvem
   `TransacaoNormalizada`.
2. **Ingestão**: deduplicação, marcação de transferências internas e
   categorização.
3. **Motor de regras/cálculo**: puro SQL/Python, determinístico e testável.
   Calcula totais, comparação com o período anterior, % do limite e progresso
   de metas.
4. **Camada de IA**: (a) interpreta o texto do usuário, chamando ferramentas
   (*tool use*) que executam as consultas do motor; (b) transforma o resultado
   numérico em texto. Ela nunca recebe um pedido do tipo "analise e recomende".
5. **Bot do Telegram**: comandos, mensagens livres e botões inline para
   confirmações.
6. **Agendador**: sync diário do Pluggy e envio dos resumos nos horários
   definidos pelo usuário.

## 6. Modelo de dados (mínimo)

- `transacoes`: id, fonte (`pluggy|ofx|manual`), id_externo (id do Pluggy ou
  FITID do OFX), data, valor (centavos, inteiro; negativo = saída), descricao
  bruta, estabelecimento normalizado, categoria_id, tipo
  (`gasto|receita|transferencia_interna|pagamento_fatura`), conta, criado_em.
  Unicidade: `(fonte, id_externo)`.
- `categorias`: id, nome, limite_mensal (opcional), ativa. **Criadas pelo usuário.**
- `regras_categorizacao`: padrão (texto/estabelecimento) → categoria_id.
  **Criadas pelo usuário**, a partir das confirmações.
- `metas`: id, descrição, tipo (ex.: "gastar no máximo X em Y", "guardar X no
  mês"), valor, período.
- `config`: horários dos resumos (diário/semanal/mensal, liga/desliga + hora),
  % de alerta do limite (ex.: 80%), chat_id autorizado, **tipo de ciclo mensal**
  (`calendario` ou `dia_fixo` + dia de início, ex.: dia 5) e dia de início da
  semana.

**Primeiro uso (decisão do Bruno):** no `/start`, um assistente de configuração
pergunta o ciclo mensal (calendário ou dia de início, por exemplo o dia do
salário), os horários dos resumos e o % de alerta. Tudo pode ser mudado depois
por comando (ex.: `/config`). Todos os cálculos de período, limite e meta usam o
ciclo configurado. Ao mudar o ciclo, os períodos passados são recalculados na
hora da consulta: o ciclo não fica gravado na transação.
- `resumos_enviados`: tipo, período, enviado_em. Evita duplicar o envio e
  permite recuperar resumos perdidos.

## 7. Comportamento definido pelo usuário

- **Categorias:** começa vazio. O usuário cria (`/categoria nova Mercado`) ou
  aceita a criação quando aparece um gasto sem categoria.
- **Categorização:** quando chega um gasto de estabelecimento desconhecido, o
  bot pergunta com botões inline. Pode mostrar a categoria sugerida pelo Pluggy
  ou pela IA como **sugestão**, mas quem decide é o usuário, e a escolha vira uma
  regra. Transações sem categoria aparecem no resumo como "sem categoria", nunca
  como categoria inventada.
- **Limites e metas:** só existem se o usuário criar. Os alertas disparam pelo %
  configurado.
- **Resumos:** cada tipo pode ser ligado ou desligado, com horário configurável.
- **"Sugestões" no resumo:** são apenas fatos derivados das regras do usuário,
  por exemplo:
  - "Mercado: R$ 640 de R$ 800 (80%) com 9 dias para acabar o mês."
  - "Delivery subiu 35% em relação à semana passada."
  - "Meta 'guardar R$ 500': faltam R$ 120."
  Nada de conselho genérico.

## 8. Conteúdo dos resumos

- **Diário:** total gasto, as maiores saídas e categorias que cruzaram o % de
  alerta. Se nada sincronizou, diz isso.
- **Semanal:** total por categoria, comparação com a semana anterior e status
  dos limites.
- **Mensal:** entradas × saídas, saldo do mês, cada categoria contra o limite,
  metas atingidas ou não, comparação com o mês anterior e lista de "sem
  categoria" para revisar.

Os números são gerados pelo motor como estrutura (JSON). A IA só redige. Se a
chamada à IA falhar, o bot envia o resumo num template fixo, sem IA.

## 9. Regras de integridade (importantes)

- **Pagamento de fatura do cartão** na conta corrente é `pagamento_fatura` e
  **não conta como gasto**, porque as compras já contam no cartão.
- **Transferências entre contas próprias** são `transferencia_interna` e não
  contam.
- **Estorno/cashback**: entra como receita da mesma categoria (abate o gasto).
  A categoria vem da regra de categorização do **mesmo estabelecimento**; se
  não houver regra, o bot pergunta como em qualquer gasto novo. (Decidido em
  2026-11-25.)
- **Compras parceladas**: contam **parcela por parcela**, no mês em que cada
  parcela cai. Cada parcela é uma transação (o Pluggy já entrega assim; no
  lançamento manual, "tv 1200 em 12x" gera 12 transações). O valor cheio não
  conta no mês da compra. (Decidido em 2026-11-25.)
- **Deduplicação:** pela chave `(fonte, id_externo)`. Se o mesmo período for
  importado por Pluggy e por OFX, detectar o possível duplicado por data + valor
  + descrição e perguntar ao usuário em vez de apagar sozinho.
- **Valores sempre em centavos inteiros.**

## 10. Segurança

- O bot só responde ao `chat_id` do Bruno (allowlist). Mensagens de outros chats
  são ignoradas e registradas no log.
- Segredos (token do Telegram, client_id/secret do Pluggy, chave da API do LLM)
  ficam em `.env`, que fica no `.gitignore`. Rodar um scanner de segredos antes
  do commit.
- O banco de dados real nunca vai para o repositório. O repositório público
  inclui um script de seed com dados fictícios.
- Para o LLM vão só os dados necessários para a pergunta. Não mandar número de
  conta, CPF etc.
- O Ollama escuta só em `localhost` (padrão), nunca exposto na rede.
- Logs sem valores nem descrições de transações reais.
- **Risco aceito:** bots do Telegram não têm criptografia de ponta a ponta. Os
  resumos ficam nos servidores do Telegram. Por isso as mensagens trazem
  agregados e estabelecimentos, nunca número de conta, CPF ou saldo detalhado
  de contas.

## 11. Decisões já tomadas pelo Bruno

- Uso real, com a conta do Inter, além de portfólio.
- Entrada: Meu Pluggy + OFX de reserva + lançamento manual.
- Canal: Telegram. Sem Siri. Site só na v2.
- Tudo configurável pelo usuário; a IA não aconselha.
- Ciclo mensal escolhido no primeiro uso (calendário ou dia fixo), com opção de
  mudar depois.
- Custo de IA baixo e previsível: Claude via API com limite de gasto, com Groq
  (grátis) como reserva.
- Não depender do PC ligado: o app roda numa VM grátis na nuvem. Ollama só
  como opção local e para os evals.
- Ter evals comparando provedores de LLM (seção 16).
- Desenvolvimento com Claude Code.

## 12. Chamadas do Claude (o Bruno pode mudar)

- **Linguagem:** Python 3.12, porque é o que o Bruno usa no curso.
- **Bot:** `python-telegram-bot` (o JobQueue dele cobre o agendamento).
- **Banco:** SQLite + SQLAlchemy na v1, inclusive na VM (um usuário, um
  processo). Postgres só se surgir um motivo concreto (ex.: o site da v2).
- **HTTP:** `httpx` para a API do Pluggy. Conferir endpoints e autenticação na
  documentação oficial (usar `source-driven-development` / Context7), sem
  confiar em memória.
- **OFX:** biblioteca `ofxparse` ou equivalente.
- **LLM (decisão do Bruno: custo baixo, sem depender do PC ligado):** a camada
  de IA fica atrás de uma interface `LLMProvider`, com dois provedores
  escolhidos no `.env`:
  - **Claude (preferido, quando houver key):** API do Claude, com créditos
    pré-pagos e recarga automática **desligada**: quando os créditos acabam, a
    API para e nada mais é cobrado. Key sem saldo, revogada ou inválida é
    tratada como falha normal (cai para o próximo provedor).
  - **Groq (reserva):** free tier sem cartão. Ao estourar a cota devolve 429
    e não cobra. API compatível com OpenAI. Usar um modelo com tool calling da
    lista atual. **Antes de mandar dado real, ler a política de dados do
    Groq.**
  - **Ordem de fallback:** Claude → Groq → template fixo sem IA. Configurável
    no `.env` (`LLM_PROVIDERS=claude,groq`). Logar qual provedor atendeu cada
    pedido, para aparecer nos evals e no monitoramento.
  - **Ollama (local, opcional):** usado principalmente pelos evals (seção
    16), rodando no PC só quando o Bruno quiser. Não é necessário em produção.
  - **Descartado:** free tier da API do Gemini, porque no grátis os dados são
    usados para melhorar os produtos do Google.
  - **Minimização:** para redigir resumos, a IA recebe só agregados (categoria,
    total, limite, variação), não a lista de transações. Para perguntas, recebe
    só o resultado da ferramenta chamada.
  - **A IA não resolve datas.** As ferramentas recebem o período como
    identificador (`dia_atual`, `ontem`, `semana_atual`, `semana_anterior`,
    `mes_atual`, `mes_anterior`, `mes:AAAA-MM`, `semana:AAAA-MM-DD`) e o motor
    converte para datas usando o ciclo configurado. (Decidido em 2026-11-25.)
  - O template fixo sem IA (seção 8) é obrigatório e cobre 429, timeout e erro.
    Se a IA não entender uma pergunta, o bot responde com os comandos
    disponíveis em vez de chutar.
- **Hospedagem 24/7 (o Bruno não quer depender do PC ligado):** app em
  **Docker** (Dockerfile + docker compose), para rodar igual no PC e na nuvem.
  - **Alvo recomendado:** VM `e2-micro` do free tier do Google Cloud (1 por
    mês, só nas regiões us-west1, us-central1 e us-east1). Exige cartão para
    a conta de faturamento. Basta porque a IA roda fora da VM (Claude ou Groq).
    Configurar alerta de orçamento em US$ 1.
  - **Alternativa:** Oracle Cloud Always Free (Ampere A1, agora limitado a
    2 OCPU / 12 GB total desde 2026). Costuma ter falta de capacidade para
    criar a VM, e contas ociosas podem ser recuperadas pela Oracle.
  - Desenvolvimento local primeiro. O deploy é uma fase do plano, não o dia 1.
  - Ao iniciar, o agendador envia resumos pendentes (cobre reinícios).
  - Backup diário do SQLite (cópia com data, mantendo as últimas N).
  - Acesso à VM só por chave SSH. Nenhuma porta aberta além do SSH, porque o
    bot usa long polling.
- **Testes:** pytest. O motor de cálculo e a ingestão são cobertos por testes;
  os adaptadores usam fixtures (um OFX de exemplo e JSON de exemplo do Pluggy).

- **Lançamento manual** é para dinheiro em espécie. Se o usuário lançar à mão
  um gasto de cartão e depois o Pluggy trouxer o mesmo, cai na regra de possível
  duplicado da seção 9 (pergunta antes de juntar).
- **Contas:** a v1 cobre conta corrente e cartão do Inter. Os adaptadores já
  aceitam várias contas e bancos, para não travar a expansão.
- **Repositório público** (portfólio), sem nenhum dado real.

## 13. Deixado para quem for construir

- Estrutura exata de pastas e nomes de módulos.
- Formato visual das mensagens no Telegram (dentro do conteúdo da seção 8).
- Texto dos prompts da IA, desde que respeitem a seção 7 e os anti-objetivos.

## 14. Skills do Claude Code por fase

| Fase | Skills |
|---|---|
| Planejar | `superpowers:writing-plans` |
| Executar | `superpowers:subagent-driven-development` ou `superpowers:executing-plans` |
| Código | `superpowers:test-driven-development`, `zizi-skills:database-optimization` |
| Pluggy, Telegram e agendamento | `zizi-skills:integrations`, `zizi-skills:source-driven-development` |
| Segurança | `zizi-skills:security-and-hardening` |
| Docker e deploy na VM | `zizi-skills:infrastructure` |
| Logs do bot em produção | `zizi-skills:monitoring` |
| Bugs | `superpowers:systematic-debugging` |
| Antes de dar como pronto | `superpowers:verification-before-completion` |
| Portfólio | `makeDoc` (README + /docs), no fim |

## 15. Checklist do dia 1 (antes de codar)

1. Criar conta em dashboard.pluggy.ai (o trial de 15 dias começa aqui).
2. Criar conta em meu.pluggy.ai e conectar o Inter.
3. Adicionar o conector Meu Pluggy no dashboard e pegar client_id/secret.
4. Criar o bot com o @BotFather e guardar o token.
5. Descobrir o próprio `chat_id`.
6. Exportar um OFX do Inter (último mês) para usar como fixture de teste.
7. Criar conta no console.groq.com e gerar a API key (reserva, e o que roda
   enquanto não houver key do Claude).
8. Gerar a key da API do Claude no Console, com a recarga automática
   desligada. (Pode vir depois: o app funciona só com o Groq.)
9. Criar o repositório com `.gitignore` (`.env`, `*.db`) **antes** do primeiro commit.

(Ollama e Google Cloud ficam para as fases de evals e de deploy.)

## 16. Avaliação da IA (evals)

Objetivo: medir com dados, e não no achismo, se a IA escolhe a ferramenta e os
parâmetros certos, e comparar provedores (Groq × Ollama, e qualquer outro no
futuro).

- **Conjunto:** cerca de 30 perguntas reais do Bruno em `evals/casos.yaml`.
  Cada caso tem a pergunta, a ferramenta esperada e os parâmetros esperados
  (categoria, identificador do período, como `mes:2026-10`, e tipo de
  agregação).
  Exemplos: "quanto gastei com Uber em outubro?", "qual categoria mais subiu
  essa semana?", "tô dentro do limite de mercado?". Incluir casos que **não**
  devem chamar ferramenta (pedido de conselho genérico → recusar e mostrar o
  que o bot faz) e perguntas ambíguas (o bot deve pedir esclarecimento).
- **Banco fixo:** os evals rodam contra o banco de seed com dados fictícios,
  para que os resultados sejam reproduzíveis e possam ir para o repositório
  público.
- **Métricas por provedor/modelo:** % de ferramenta certa, % de parâmetros
  certos, % de recusas corretas, latência média e p95, e taxa de erro/429.
- **Provedores comparados:** Claude × Groq × Ollama.
- **Saída:** script `python -m evals.run --provider claude|groq|ollama` gera uma
  tabela em Markdown (`evals/resultados/AAAA-MM-DD-<provider>.md`). O README
  mostra a comparação mais recente.
- **Regressão:** o script retorna código de saída ≠ 0 se o acerto de
  ferramenta cair abaixo de um limite configurado. Pode rodar no CI com o
  Groq (com cuidado com a cota) ou manualmente.
- A checagem compara estruturas (ferramenta + parâmetros), não texto livre.
  Não usar uma IA para julgar outra na v1.
