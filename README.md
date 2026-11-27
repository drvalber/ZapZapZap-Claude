# ZapZap-Claude

Aplicativo de desktop que reúne até 3 contas de WhatsApp Web em abas e, ao lado, um painel em que o Claude ajuda a triar as mensagens não lidas: sugere respostas, e **nada é enviado sem a sua aprovação explícita**.

## Como rodar (Linux)

```bash
cd /caminho/para/ZapZapZap-Claude
.venv/bin/python -m zapzap_claude
```

Se a pasta `.venv` não existir, recrie-a (precisa do `uv` e do PyQt6 com QtWebEngine instalados no sistema):

```bash
uv venv --system-site-packages .venv
uv pip install --python .venv/bin/python pytest pytest-qt   # só para desenvolvimento/testes
```

Para rodar os testes: `.venv/bin/pytest -q`.

O Claude Code precisa estar instalado e com login feito na sua máquina (comando `claude`).

## Primeiro uso: login por QR

Em cada aba (Conta 1, 2, 3), abra o WhatsApp no celular correspondente, vá em Aparelhos conectados e leia o QR Code. O login fica salvo; nas próximas vezes não precisa repetir. Para renomear uma conta, dê dois cliques no título da aba.

## Arquivo `respostas.md`

É a base de conhecimento que o Claude usa para responder. Fica em `~/.local/share/ZapZapClaude/respostas.md` (criado automaticamente na primeira execução). Também abre pelo botão **Editar respostas** no painel.

Preencha cada seção, em texto simples:

- **Secretária**: nome e quando ela assume a conversa.
- **Agendamento**: como agendar, remarcar e cancelar.
- **Planos de saúde aceitos / NÃO aceitos**: as duas listas.
- **Endereço e horários**: do consultório.
- **Tom das respostas**: estilo desejado (cordial, breve, sem diagnóstico por mensagem).
- **Aviso sobre o WhatsApp**: texto educativo anexado às respostas (ver Segurança).
- **Locais de urgência e emergência**: CAPS, UPA, pronto-socorro e telefones da sua região.

## Como funciona a fila

1. Clique em **Triar**. O app lê as conversas não lidas das 3 contas e o Claude classifica cada uma:
   - **Simples**: a resposta está no `respostas.md`; já vem pronta.
   - **Rascunho**: o Claude propõe um texto para você revisar e editar.
   - **Manual**: o Claude não sugere nada (ex.: áudio, assunto clínico); você responde.
2. Selecione um item e escolha:
   - **Enviar**: envia o texto exibido (pode editá-lo antes).
   - **Pular**: não envia nada e a conversa continua como não lida.
   - **Mover para…**: muda o item entre Simples, Rascunho e Manual.
   - **Marcar como pessoal**: o contato nunca mais vai para o Claude.
   - **Inserir locais de urgência**: acrescenta ao texto os locais cadastrados em `respostas.md`.
3. **Responder em sequência** percorre a fila item por item.
4. A mesma pessoa em 2 contas aparece como **um único item**.

## Garantias de segurança

- Nada é enviado sem você clicar em **Enviar**.
- Antes de enviar, o app confere se a conversa aberta é a do contato certo e se ela mudou desde a triagem (nova mensagem chegou); se mudou, a sugestão é refeita e você revê.
- **Pular** mantém a conversa como não lida.
- A cada 30 dias, por número, a resposta inclui o aviso educativo sobre o WhatsApp.
- Contatos pessoais e grupos nunca são enviados ao Claude.
- Nomes e telefones são pseudonimizados antes de ir ao Claude.

## Privacidade

- No momento da triagem, as prévias das mensagens (com nomes e telefones pseudonimizados) são enviadas à Anthropic por meio do Claude Code.
- O app não grava mensagens em disco; só arquivos de configuração (contas, nomes, contatos pessoais, datas dos avisos) e o `respostas.md`. As sessões do WhatsApp Web ficam em `perfis/` dentro da pasta de dados.
- O Claude Code roda isolado: sem acesso a ferramentas, arquivos ou internet.

## Riscos

- O WhatsApp pode mudar o site e quebrar a leitura/envio até que os seletores em `zapzap_claude/wa/bridge.js` sejam atualizados.
- Automação pode contrariar os termos de uso do WhatsApp; o risco é reduzido porque todo envio depende de aprovação humana.

## Limitações da v1

- Áudios, imagens e grupos não são tratados (áudio cai em Manual).
- Sem ícone na bandeja do sistema.
- Mac e Windows ainda não estão empacotados.
