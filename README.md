# ZapZap-Claude

Aplicativo de desktop que reúne até 3 contas de WhatsApp Web em abas e, ao lado, um painel em que o Claude ajuda a triar as mensagens não lidas: sugere respostas, e **nada é enviado sem a sua aprovação explícita**.

## Como rodar (Linux)

```bash
cd /caminho/para/ZapZapZap-Claude
.venv/bin/python -m zapzap_claude
```

O PyQt6 e o QtWebEngine vêm do sistema, não do pip: os pacotes do pip não tocam os vídeos do WhatsApp (H.264/AAC), e os do Arch tocam. Instale-os como pacotes explícitos, para que não sejam removidos junto com outro programa:

```bash
sudo pacman -S --asexplicit python-pyqt6 python-pyqt6-webengine
```

Se a pasta `.venv` não existir, recrie-a enxergando os pacotes do sistema (não instale `PyQt6` pelo pip dentro dela, ou os vídeos param de tocar):

```bash
uv venv --system-site-packages .venv
uv pip install --python .venv/bin/python pytest pytest-qt     # só para desenvolvimento/testes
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
- **Aviso sobre o WhatsApp**: texto educativo anexado apenas às respostas a perguntas clínicas, e só se esse número não o recebeu nos últimos 30 dias. Você pode apagá-lo no editor ao revisar; se apagar, não conta como enviado.
- **Locais de urgência e emergência**: CAPS, UPA, pronto-socorro e telefones da sua região.

## Como funciona a fila

1. Clique em **Triar**. O app lê as conversas não lidas das 3 contas e o Claude classifica cada uma:
   - **Simples**: a resposta está no `respostas.md`; já vem pronta.
   - **Rascunho**: o Claude propõe um texto para você revisar e editar.
   - **Manual**: o Claude não sugere nada e o app não envia (mensagens só com áudio ou imagem, sem texto compreensível, conversas que não são de pacientes ou não classificáveis, e contatos pessoais); você responde direto no WhatsApp.
   - Perguntas clínicas vão para **Rascunho**: o Claude redige e você revisa.
2. Selecione um item. **Selecionar um item abre a conversa no WhatsApp** (para conferir o contato e a última mensagem), e o WhatsApp a marca como lida. Então escolha:
   - **Enviar**: envia o texto exibido (pode editá-lo antes). Depois do envio a conversa fica lida e sai da fila.
   - **Pular**: não envia nada e o app remarca a conversa como não lida (o "não lida" é o seu lembrete de pendência).
   - **Mover para…**: muda o item entre Simples, Rascunho e Manual (a conversa continua aberta).
   - **Marcar como pessoal**: o contato nunca mais vai para o Claude (veja abaixo). Marcou por engano? Com o item pessoal selecionado, o mesmo botão vira **Desmarcar como pessoal**: o contato sai da lista e a conversa é triada de novo.
   - **Inserir locais de urgência**: acrescenta ao texto os locais cadastrados em `respostas.md`.

   Se você sair de um item aberto sem enviar (selecionando outro item, clicando **Triar** de novo ou fechando o app), o app faz o mesmo que **Pular**: remarca a conversa como não lida. Se a preparação falhar (contato não encontrado, conversa mudou etc.), a conversa continua (ou volta a ficar) não lida.
3. **Responder em sequência** percorre só o grupo **Simples**, item por item (Enviar ou Pular passam para o próximo); Rascunho e Manual você abre clicando no item.
4. A mesma pessoa em 2 contas aparece como **um único item**. Conversas diferentes com a **mesma última mensagem** (por exemplo, alguém escrevendo de dois números desconhecidos) continuam separadas, mas cada uma ganha a nota "mesma mensagem que …". Mensagens curtas, com menos de 20 letras ("Bom dia!"), não contam.
5. **Contatos pessoais** são reconhecidos pelo nome salvo na triagem (e também pelo número quando a conversa é aberta). Se a mesma pessoa estiver salva com outro nome em outra conta, aquela conversa ainda pode ir para o Claude até você marcá-la como pessoal lá também.

## Bloco de notas

O espaço preto com letra verde, abaixo da área do item, é um bloco de notas seu: lembretes ou mensagens longas que você escreve aos poucos. Ele é salvo sozinho (cerca de 1 segundo depois que você para de digitar, e ao fechar o app) em `notas.txt`, na pasta de dados do app, legível só pelo seu usuário. O texto nunca vai para o Claude nem para o WhatsApp. As divisórias entre a fila, o item e as notas podem ser arrastadas, e as alturas ficam guardadas.

## Garantias de segurança

- Nada é enviado sem você clicar em **Enviar**.
- Antes de enviar, o app confere se a conversa aberta é a do contato certo e se ela mudou desde a triagem (nova mensagem chegou); se mudou, a sugestão é refeita e você revê.
- **Pular** (ou sair do item sem enviar) remarca a conversa como não lida.
- O envio só é dado como feito quando a mensagem aparece na conversa; se não aparecer em ~3 s, o app avisa "envio não confirmado" (confira no WhatsApp se saiu antes de tentar de novo) e remarca a conversa como não lida. O app nunca clica em Enviar duas vezes.
- O aviso educativo sobre o WhatsApp é anexado só às respostas a perguntas clínicas e só se aquele número não o recebeu nos últimos 30 dias (se você apagá-lo no editor, ele não é contado como enviado).
- Grupos e contatos marcados como pessoais (pelo nome salvo) nunca são enviados ao Claude.
- O nome salvo do contato (título da conversa) não vai ao Claude: cada pessoa vira "Contato N". Números de telefone escritos nas prévias são trocados por "[número]".

## Privacidade

- No momento da triagem, o texto da prévia da última mensagem de cada conversa não lida (mais o seu `respostas.md`) é enviado à Anthropic por meio do Claude Code.
- O que é retido: **só o nome salvo do contato** (o título da conversa), que vira "Contato N", e os números de telefone que aparecem nas prévias, trocados por "[número]". **Nomes e outros dados pessoais escritos dentro da mensagem** (por exemplo "aqui é a Maria, mãe do João, CPF…") **vão para a Anthropic** como estão.
- O app não grava mensagens em disco; só arquivos de configuração (nomes das contas; nome e número dos contatos que você marcou como pessoais, em `contatos_pessoais.json`) e o `respostas.md`. O `avisos.json` guarda apenas o número de telefone (ou, quando o WhatsApp não mostra o número, um código HMAC irreversível do nome, gerado com uma chave aleatória local em `segredo.key`) e a data do último aviso, nunca nomes ou mensagens. Contatos cujo número o WhatsApp esconde (identificador `@lid`) são controlados por esse código: se você renomear o contato, o aviso pode ser repetido.
- As sessões do WhatsApp Web ficam em `perfis/` dentro da pasta de dados.
- Arquivos que você baixar no WhatsApp (fotos, documentos, áudios) são salvos automaticamente em `~/Downloads` (a pasta de downloads do sistema), sem perguntar.
- O Claude Code roda isolado: sem acesso a ferramentas, arquivos ou internet.

## Riscos

- O WhatsApp pode mudar o site e quebrar a leitura/envio até que os seletores em `zapzap_claude/wa/bridge.js` sejam atualizados.
- Automação pode contrariar os termos de uso do WhatsApp; o risco é reduzido porque todo envio depende de aprovação humana.

## Limitações da v1

- Áudios, imagens e grupos não são tratados (áudio cai em Manual).
- Sem ícone na bandeja do sistema.
- Mac e Windows ainda não estão empacotados.
