# 0010. A IA só propõe: fila de aprovação humana e auditoria para toda mudança de dados

**Situação:** aceita.

## Contexto

O plano pede que o assistente execute ações (definir um limite, categorizar um lugar), mas também que **a IA nunca altere dados sem a confirmação do usuário**. Agora as ações podem chegar por três caminhos: o chat do Telegram, a API e um cliente MCP.

## Decisão

- **A IA (e a API, e o MCP) só propõe** (`acoes.propor`):
  - a proposta é validada no código, sem IA: a categoria existe? o valor está entre R$ 0,01 e R$ 100.000,00? o nome do lugar aponta para um único estabelecimento?
  - se for válida, vira uma `AcaoPendente` com uma descrição em português do que vai acontecer, por exemplo "definir o limite mensal de Mercado em R$ 900,00 (hoje: R$ 800,00)".
- **O texto de confirmação é montado pelo código.** A IA não redige essa mensagem, então não tem como dizer "já fiz".
- **Só o usuário aprova:** botão Confirmar no Telegram, `/acoes` para ver as pendentes, ou `POST /acoes/{id}/aprovar` na API. A ação:
  - vale por 24 horas;
  - é validada de novo na hora de executar, porque o banco pode ter mudado;
  - executa uma vez só: aprovar de novo devolve "Essa ação já foi aprovada".
- **Auditoria** (tabela `auditoria`): cada proposta, aprovação, recusa, expiração e falha vira uma linha com quem (`ia`, `mcp`, `api`, `usuario`), quando e o quê. O código só insere nessa tabela.
- **Nenhum tipo de ação move dinheiro.** Os tipos possíveis são só os de `acoes.EXECUTORES`.

## Alternativas descartadas

- **Executar e oferecer "desfazer":** o dado errado fica valendo até o usuário perceber, e um resumo pode sair com ele.
- **Confiar no prompt ("só faça se o usuário pedir"):** é exatamente o que uma injeção de prompt consegue contornar.

## Consequências

- **Ganha:** a IA pode ajudar a mudar dados sem que um erro ou uma injeção mude alguma coisa sozinho, e cada mudança tem dono e horário.
- **Perde:** um toque a mais para o usuário em toda mudança feita pelo chat.
