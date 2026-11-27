# ZapZap-Claude — Design

Data: 2026-11-27 · Status: rascunho para aprovação

## 1. Intenção e o porquê

O usuário é um profissional de saúde que atende pacientes por WhatsApp em **3 números**. As contas já foram separadas (profissional × pessoal), mas os números pessoais vazaram: hoje **as 3 contas recebem mensagens de pacientes misturadas com mensagens pessoais**.

A maior parte do volume são perguntas repetitivas — contato da secretária, agendamento, se atende determinado plano de saúde. O objetivo é **zerar a caixa de entrada das 3 contas com o mínimo de esforço**, começando pelo mais fácil: "depois de limpar a caixa de entrada fica mais tranquilo na minha cabeça".

O produto é um app de desktop inspirado no [ZapZap](https://github.com/rafatosta/zapzap) (WhatsApp Web em janela própria, várias contas logadas ao mesmo tempo) com um **painel do Claude** ao lado, no espírito da extensão Claude in Chrome com o WhatsApp Web aberto: o Claude lê as conversas, propõe respostas e envia — sempre com aprovação.

## 2. Objetivos

1. **Multi-conta como no ZapZap:** 3 contas do WhatsApp Web logadas simultaneamente, cada uma com sessão persistente (QR code só na primeira vez), em abas.
2. **Fila de triagem única das 3 contas**, organizada por facilidade (não por urgência):
   - **Simples** — perguntas respondíveis pelo arquivo de respostas padrão (secretária, agendamento, planos de saúde, endereço, horários). O Claude traz a resposta pronta.
   - **Rascunho** — dúvidas específicas. O Claude escreve um rascunho; o usuário revisa/edita.
   - **Manual** — o Claude só resume e marca; não escreve nada. Inclui mensagens pessoais (família/amigos) e o que ele não souber classificar.
3. **Modo "responder em sequência"** para o grupo Simples: mostra conversa + resposta proposta → [Enviar] [Editar] [Pular] → próxima.
4. **Envio pelo Claude, com aprovação individual** — cada envio exige clique explícito do usuário mostrando o texto exato e o destinatário (conta + contato). Nunca existe envio automático.
5. **Arquivo de respostas padrão único** para as 3 contas, editável pelo usuário (texto simples), contendo: contato da secretária, como agendar, planos aceitos e não aceitos, endereço, horários, tom das respostas, aviso educativo sobre o uso do WhatsApp e sigilo, e lista de locais de urgência/emergência que o usuário indica.
6. O usuário pode **mover uma conversa entre grupos** (ex.: Simples → Manual) e **marcar um contato como pessoal** (a partir daí sempre Manual, sem rascunho).
7. Começa no **Linux (ThinkPad)**; código deve ser portátil para **macOS e Windows** depois.

## 3. Não-objetivos (v1)

- Envio automático de qualquer tipo, inclusive de respostas padrão.
- Responder áudios, imagens, documentos (vão para Manual; o resumo diz "áudio", "imagem" etc.).
- Grupos do WhatsApp (ignorados na triagem; continuam utilizáveis normalmente na aba).
- Agendamento real em agenda/sistema de consultório.
- Usar bibliotecas não oficiais de protocolo (whatsapp-web.js, Baileys etc.).
- Instaladores para Mac/Windows (só manter o código portátil).

## 4. Anti-objetivos (fracasso mesmo que "funcione")

- **Número banido** pelo WhatsApp por comportamento de robô.
- **Informação inventada para paciente** — o Claude nunca cria telefone, plano, preço ou horário que não esteja no arquivo de respostas. Se a informação faltar, a conversa vai para Rascunho/Manual com a nota "informação não está no arquivo".
- **Resposta de consultório enviada a contato pessoal**, ou mensagem enviada para a conversa/conta errada.
- **Conteúdo clínico respondido como "simples"** (sintomas, exames, doses → nunca Simples; vão para Rascunho com aviso educativo).
- **O Claude julgando se um sintoma é urgente** (psiquiatria: subjetivo demais) — ele não faz isso.

## 5. Restrições

- Ambiente atual: Linux, Python 3.14, PyQt6 + PyQt6-WebEngine (Qt 6.12) instalados; Claude Code CLI 2.1.332 instalado e autenticado na assinatura do usuário.
- O Claude deve rodar **via Claude Code do usuário** (sem chave de API separada).
- **Privacidade:** o conteúdo das mensagens só sai da máquina para o Claude (Anthropic) no momento da triagem/rascunho. O app **não grava conteúdo de mensagens em disco** (nem logs); só grava configuração, arquivo de respostas, lista de contatos pessoais e estado das sessões do WhatsApp (que já é do próprio WebEngine).
- Leitura e envio são feitos pela interface do WhatsApp Web (DOM), o que é frágil a mudanças de layout do WhatsApp — os seletores devem ficar isolados num único módulo fácil de atualizar.

## 6. Abordagens consideradas

| | Abordagem | Prós | Contras |
|---|---|---|---|
| **A (escolhida)** | App próprio PyQt6 + QtWebEngine (como o ZapZap), uma aba por conta, painel do Claude ao lado; lê e envia pelo DOM do WhatsApp Web | Fila única das 3 contas; WhatsApp Web normal; roda em Linux/Mac/Win | Quebra quando o WhatsApp muda o layout; precisa de manutenção nos seletores |
| B | 3 perfis do Chrome + extensão Claude in Chrome com instruções fixas | Pronto hoje, zero código | Uma aba por vez, sem fila única; triagem 3 vezes |
| C | Biblioteca não oficial (whatsapp-web.js/Baileys) + UI própria | Leitura de mensagens confiável | Risco alto de banimento; perde a tela normal do WhatsApp |

O usuário escolheu **A**, com a intenção de usar no Linux agora e talvez Mac/Windows depois. B continua possível como quebra-galho.

## 7. O que foi decidido

**Decidido pelo usuário:**
- Claude trabalha nas 3 contas; as 3 recebem pacientes.
- Prioridade = facilidade (Simples → Rascunho → Manual), objetivo é zerar a caixa.
- Claude envia, mas cada envio é aprovado individualmente.
- Algumas conversas serão totalmente manuais.
- **"Caixa de entrada" = só conversas não lidas.** Lidas não precisam de atenção. O usuário usa "marcar como não lida" como lembrete de pendência → conversas marcadas manualmente como não lidas (bolinha sem número) **entram na fila**.
- **Regra decorrente:** o estado "não lida" é o sistema de pendências do usuário e deve ser preservado. A triagem não abre conversas (usa a prévia da lista). Se o app abrir uma conversa para ler contexto/enviar e o usuário **não** enviar (Pular, fechar, erro), o app **remarca a conversa como não lida**. Após envio aprovado, a conversa fica lida (sai da fila).

- **Mensagens clínicas** (sintomas, exames, remédios, doses) **podem ir para Rascunho** — nunca para Simples. O usuário revisa sempre.
- **Educar os pacientes:** rascunhos de dúvidas clínicas incluem um aviso de que (1) o WhatsApp serve para dúvidas pontuais e não substitui consulta médica, e (2) o sigilo do WhatsApp não é o de um prontuário, então o paciente deve ter cuidado com o que envia por esse canal. O texto do aviso fica no `respostas.md`, editável pelo usuário.

**Decisões minhas após a revisão (abertas a correção):**
- **Frequência do aviso:** incluído no rascunho clínico se aquele número não recebeu o aviso nos últimos 30 dias (o app guarda só número + data do último aviso, nunca conteúdo). O usuário pode apagar o aviso ao editar.

**Decididos pelo usuário na revisão final:**
- Área do usuário: **psiquiatria**. Avaliar urgência por sintomas é subjetivo nessa área → **o Claude não classifica nem destaca mensagens como urgentes** e não julga se algo é ou não urgência. A ordem da fila continua só por facilidade.
- **Lista de locais de urgência/emergência** que o usuário costuma indicar fica no `respostas.md`. O Claude a usa num rascunho **apenas quando o paciente pergunta para onde ir/onde procurar atendimento**; o painel também tem um botão "Inserir locais de urgência" para o usuário colocar a lista no texto quando quiser.
- **Sem regra especial de tom para rascunhos clínicos por enquanto** (fica de fora da v1). Vale a regra geral: nada inventado fora do `respostas.md`, e o usuário revisa tudo.
- **Isolamento do Claude:** a chamada ao Claude Code roda com configuração isolada — sem MCP/Composio, sem CLAUDE.md do usuário, sem ferramentas, sem persistência de sessão/transcrição em disco (ou, se impossível, diretório de config dedicado do app que é limpo após cada chamada).
- **Pseudônimos:** nomes e telefones não vão ao Claude; o app envia "Contato 1, 2…" e mapeia de volta localmente. Se a resposta precisar do nome do paciente, o app insere localmente (placeholder `{nome}`).
- **Contatos pessoais não são enviados ao Claude**: vão direto para Manual com rótulo "pessoal", sem resumo.
- **Identidade da conversa = conta + número de telefone** (ou id interno do chat). "Pessoal" é por número e vale para as 3 contas. Antes de enviar, o app confere conta + número/cabeçalho; qualquer ambiguidade → não envia e avisa.
- **As 3 contas funcionam como uma caixa só** (pedido do usuário): fila única; a mesma pessoa escrevendo em mais de uma conta vira **um item só** ("Maria · C1 + C3"), o Claude lê as prévias juntas, a resposta sai pela conta da mensagem mais recente e a conversa da outra conta é marcada como lida (se o app não confirmar que é o mesmo número, deixa não lida e avisa).
- **Conversa mudou entre triagem e envio** (nova mensagem do paciente, ou usuário respondeu pelo celular): o app não envia o texto aprovado, avisa e refaz a sugestão daquela conversa.

**Propostas minhas (aceitas implicitamente, abertas a correção):**
- Um único arquivo de respostas para as 3 contas.
- Contatos pessoais → sempre Manual; marcação manual de "pessoal".
- Usuário pode mover conversas entre grupos.

## 8. Arquitetura proposta (decisões do construtor salvo onde indicado)

```
┌───────────────────────────────────────────────────────────────┐
│ [Conta 1] [Conta 2] [Conta 3]                    │ Painel     │
│                                                  │ Claude     │
│   QWebEngineView (WhatsApp Web da conta ativa)   │ ─ Fila     │
│                                                  │ ─ Sequência│
│                                                  │ ─ [Triar]  │
└───────────────────────────────────────────────────────────────┘
```

- **Contas:** um `QWebEngineProfile` persistente e nomeado por conta (isolamento de cookies/IndexedDB, como o ZapZap); user-agent de Chrome desktop atual. Nome/apelido de cada conta configurável.
- **Camada WhatsApp (`wa_bridge`)** — JS injetado via `runJavaScript`, todos os seletores num só lugar:
  - `listar_nao_lidas()` → da lista lateral: contato, prévia, horário, contagem de não lidas, se é grupo.
  - `abrir_conversa(contato)` e `ler_ultimas_mensagens(n)` → do painel da conversa aberta (texto, autor eu/outro, hora, tipo mídia).
  - `escrever_e_enviar(texto)` → abre a conversa certa, **confere o nome do contato no cabeçalho** antes, insere o texto na caixa e clica Enviar; retorna sucesso/erro.
- **Triagem:** ao clicar **[Triar]** (sob demanda, não em segundo plano), o app coleta as não lidas das 3 contas e envia ao Claude: lista de conversas + arquivo de respostas + lista de contatos pessoais. O Claude devolve JSON por conversa: `grupo`, `resumo`, `resposta_proposta` (vazia para Manual), `motivo`.
  - **Leitura vs. confirmação de leitura:** abrir uma conversa no WhatsApp Web marca como lida. A triagem usa **só a prévia da lista** (inclusive conversas marcadas manualmente como não lidas); a conversa só é aberta quando o usuário vai respondê-la, e é remarcada como não lida se ele não enviar (ver seção 7).
  - `remarcar_nao_lida(contato)` também faz parte da camada `wa_bridge`.
- **Claude:** chamado via Claude Code do usuário — preferência pelo **Claude Agent SDK para Python** (`claude-agent-sdk`, ainda não instalado) ou `claude -p --output-format json` em subprocesso; sem ferramentas habilitadas (o Claude só recebe texto e devolve JSON; quem age no WhatsApp é o app). Modelo: o padrão do Claude Code do usuário. *Escolha entre SDK e subprocesso é do construtor.*
- **Painel:** fila agrupada (Simples/Rascunho/Manual com contagens), item mostra conta + contato + resumo; modo sequência para Simples; editar texto antes de enviar; botões mover-de-grupo e marcar-como-pessoal. Ao clicar num item, a aba da conta correspondente é ativada e a conversa aberta.
- **Dados locais** (pasta de config do usuário, multiplataforma via `QStandardPaths`): `respostas.md` (editável, com botão "Editar respostas" no app), `contatos_pessoais.json`, `config.json` (apelidos das contas).
- **Notificações / bandeja** com total de não lidas: desejável, como no ZapZap; prioridade baixa.

## 9. Deixado para o construtor

- Estrutura de pastas/módulos, testes, empacotamento.
- Seletores exatos do WhatsApp Web (inspecionar o DOM atual).
- Formato exato do prompt e do JSON de triagem.
- Quantas mensagens de contexto ler por conversa.
- Visual do painel (seguir o espírito do esboço acima).
