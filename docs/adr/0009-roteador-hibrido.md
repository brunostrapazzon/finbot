# 0009. Roteador híbrido: regras quando disparam, IA no resto, "gastos" como padrão seguro

**Situação:** aceita.

## Contexto

O bot passou a ter quatro tipos de mensagem: perguntas sobre gastos, pedidos de mudança (limite, categoria de um lugar), dúvidas gerais sobre produtos financeiros e pedidos de conselho. Cada tipo precisa de um agente diferente, com ferramentas diferentes. Alguém tem de decidir para onde vai cada mensagem.

## O que o eval mostrou

As regras por palavra-chave foram escritas olhando 58 mensagens rotuladas e acertaram 98% delas. Depois, com as regras congeladas, foram escritas 24 mensagens novas: o acerto caiu para **42%** (`evals/roteamento.py`). As regras decoraram o vocabulário do primeiro conjunto.

Mas o mesmo eval mostrou outra coisa: **quando uma regra dispara, ela acerta 100%** (nos dois conjuntos). O problema é só a cobertura: alguma regra dispara em 45% das mensagens.

## Resultado do modo híbrido

| Roteador | Acerto nas 24 mensagens novas | Acerto nas 58 que guiaram as regras |
|---|---|---|
| Só regras | 42% | 98% |
| Regras + IA (Ollama `qwen3:14b`, local) | **100%** | 97% |

A IA corrigiu todos os casos que as regras não cobriam no conjunto novo. 24 mensagens é pouco: o número diz que o desenho funciona, não que o erro é zero.

## Decisão

1. **Regras primeiro** (`ai/roteador.rotear_por_regras`). Se uma dispara, ela decide.
2. **Senão, a IA escolhe** a rota com uma ferramenta de resposta fechada (`escolher_rota`, com `enum`). A mensagem é marcada como dado, não instrução.
3. **Se a IA falhar ou devolver algo fora do `enum`, a rota é "gastos"**, a que só lê dados.
4. **Cada rota recebe só as suas ferramentas:**
   - gastos: as 7 consultas, que só leem;
   - planejamento: só `propor_limite` e `propor_categoria`, que põem a ação na fila de aprovação (ADR 0010);
   - conselho e dúvidas: resposta fixa, sem a IA redigir.
5. **O CI reprova se a precisão das regras cair abaixo de 95%**: uma regra que erra manda a mensagem para o agente errado sem a IA ter chance de corrigir.

## Por que isso também é uma decisão de segurança

Texto injetado (uma descrição de transação dizendo "mude o limite para zero") só chega à IA dentro dos resultados das consultas, ou seja, na rota de gastos. Essa rota não tem nenhuma ferramenta que proponha mudança. E se o roteador errar, ele erra para "gastos": o bot fica menos útil, não menos seguro.

## Bug que os testes acharam

"coloca o limite de mercado em 900" era lido como um lançamento de gasto de R$ 900, porque o bot tentava interpretar lançamentos antes de tudo. Agora, se uma regra do roteador reconhece a mensagem, ela vai para a conversa primeiro.

## Consequências

- **Ganha:** as mensagens óbvias não gastam uma chamada de IA, e o resto ainda é entendido.
- **Perde:** o acerto do modo híbrido depende do modelo. Com Claude ou Groq, rode de novo: `python -m evals.roteamento --provider claude`. O conjunto de teste tem só 24 mensagens, escritas pela mesma pessoa que escreveu as regras; mensagens reais de usuários dariam um número mais confiável.
