# ZapZap-Claude Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** App de desktop com 3 contas do WhatsApp Web (estilo ZapZap) e um painel do Claude que faz a triagem das não lidas das 3 contas (Simples → Rascunho → Manual) e envia respostas apenas com aprovação individual.

**Architecture:** PyQt6 + QtWebEngine; um `QWebEngineProfile` persistente por conta. Um script JS injetado (`bridge.js`) concentra todos os seletores do WhatsApp Web e expõe funções em `window.__zzc`. A lógica (triagem, pseudônimos, regras de envio) é Python puro e testável; o Claude é chamado via `claude -p` em subprocesso isolado, sem ferramentas, devolvendo JSON validado por schema.

**Tech Stack:** Python 3.14, PyQt6 6.x + PyQt6-WebEngine (Qt 6.12, do sistema), pytest + pytest-qt (em venv `uv` com `--system-site-packages`), Claude Code CLI 2.1.x.

**Spec:** `docs/superpowers/specs/2026-11-27-zapzap-claude-design.md`

## Global Constraints

- Nunca enviar mensagem sem clique explícito do usuário em **Enviar** para aquele item; nenhum envio automático.
- Nenhum conteúdo de mensagem gravado em disco (nem logs). Disco só guarda: `respostas.md`, `contatos_pessoais.json`, `avisos.json` (número → data), `config.json`, perfis do WebEngine.
- Nomes e telefones nunca vão ao Claude: só pseudônimos `Contato N`. Contatos pessoais e grupos nunca vão ao Claude.
- Claude: nunca classifica urgência; nunca inventa informação fora do `respostas.md`; mensagens clínicas nunca são `simples`.
- Triagem não abre conversas (só prévia da lista). Conversa aberta pelo app e não enviada → remarcada como não lida.
- Todos os seletores do WhatsApp Web somente em `zapzap_claude/wa/bridge.js`.
- Caminhos via `QStandardPaths` (portável Linux/Mac/Win); nada de caminho fixo `~/.config`.
- Textos da interface em português do Brasil.
- Aviso educativo incluído em rascunho clínico apenas se o número não recebeu aviso nos últimos **30 dias**.

## Review Focus

1. **Rascunho com várias linhas** — deve chegar ao paciente como UMA mensagem com quebras de linha, não várias mensagens (Enter no WhatsApp envia). Teste em Task 6 (fixture verifica um único envio com `\n` preservado).
2. **Dois contatos com o mesmo nome na mesma conta** — envio deve ser recusado com aviso, não ir para o primeiro. Teste em Task 7.
3. **Claude devolve telefone/número que não está no `respostas.md`** — item rebaixado de `simples` para `rascunho` com nota "informação não está no arquivo". Teste em Task 5.
4. **Claude indisponível / não logado / JSON inválido / timeout** — painel mostra erro legível, fila anterior preservada, nada enviado. Teste em Task 4.
5. **Contato sem nome salvo (título é o telefone)** — `{nome}` removido sem deixar "Olá, !" e o telefone não vai ao Claude. Teste em Task 3.

---

## File Structure

```
pyproject.toml
zapzap_claude/
  __main__.py          # entrada: python -m zapzap_claude
  paths.py             # pasta de dados via QStandardPaths; cria arquivos padrão
  models.py            # dataclasses ChatRef, TriageItem, Group
  store.py             # PersonalContacts, DisclaimerLog, AppConfig (JSON)
  knowledge.py         # respostas.md: modelo inicial, seções aviso/urgência
  pseudonym.py         # pseudônimos ida/volta, {nome}
  claude_client.py     # comando isolado, chamada, parse de saída
  triage.py            # orquestra a triagem + regras pós-Claude
  send_flow.py         # verificação e envio de um item aprovado
  wa/bridge.js         # TODOS os seletores do WhatsApp Web
  wa/bridge.py         # WABridge: wrappers assíncronos sobre runJavaScript
  wa/account.py        # AccountView: perfil persistente + página + injeção
  ui/main_window.py    # abas das contas + splitter com painel
  ui/panel.py          # fila, modo sequência, edição, botões
tests/
  fixtures/wa_fixture.html  # DOM mínimo imitando WhatsApp Web
  test_*.py
```

---

### Task 1: Esqueleto, ambiente e armazenamento local

**Files:**
- Create: `pyproject.toml`, `zapzap_claude/__init__.py`, `zapzap_claude/paths.py`, `zapzap_claude/models.py`, `zapzap_claude/store.py`, `zapzap_claude/knowledge.py`, `.gitignore`
- Test: `tests/test_store.py`, `tests/test_knowledge.py`

**Interfaces:**
- Produces:
  - `paths.data_dir() -> pathlib.Path` (`QStandardPaths.AppDataLocation`, app name `ZapZapClaude`; cria a pasta). Todas as classes abaixo aceitam `base: Path` para teste.
  - `models.Group = Literal["simples", "rascunho", "manual"]`
  - `@dataclass ChatRef(account: int, title: str, preview: str, time: str, unread: int | None, is_group: bool, media: str | None)` — `unread=None` = marcada manualmente como não lida; `media` em {"audio","imagem","video","documento","figurinha",None}.
  - `@dataclass TriageItem(ref: ChatRef, group: Group, summary: str, draft: str, reason: str, clinical: bool, personal: bool, note: str = "", others: list[ChatRef] = field(default_factory=list))` — `ref` = conversa mais recente da pessoa (é por ela que a resposta sai); `others` = conversas não lidas da mesma pessoa em outras contas.
  - `store.PersonalContacts(base)`: `.is_personal(title: str, phone: str | None) -> bool`, `.add(title: str, phone: str | None)`, `.remove(title, phone)`; arquivo `contatos_pessoais.json` `{"phones": [...], "titles": [...]}` (vale para as 3 contas).
  - `store.DisclaimerLog(base)`: `.due(phone: str, today: date) -> bool` (True se nunca ou ≥30 dias), `.record(phone: str, today: date)`; arquivo `avisos.json`.
  - `store.AppConfig(base)`: `.account_names -> list[str]` (padrão `["Conta 1","Conta 2","Conta 3"]`), `.set_account_name(i, name)`; `config.json`.
  - `knowledge.Knowledge(base)`: `.text -> str` (conteúdo inteiro, relido a cada acesso), `.section(title: str) -> str` (texto sob `## title` até o próximo `##`), `.disclaimer -> str` (= `section("Aviso sobre o WhatsApp")`), `.urgency_places -> str` (= `section("Locais de urgência e emergência")`), `.path -> Path`. Cria `respostas.md` modelo se não existir, com seções: `Secretária`, `Agendamento`, `Planos de saúde aceitos`, `Planos NÃO aceitos`, `Endereço e horários`, `Tom das respostas`, `Aviso sobre o WhatsApp` (texto padrão: dúvidas pontuais, não substitui consulta; sigilo do WhatsApp não é o de um prontuário, cuidado com o que envia), `Locais de urgência e emergência`.

- [ ] **Step 1: Ambiente**

```bash
cd /home/valberdp/Projects/ZapZapZap-Claude && git init
uv venv --system-site-packages --python /usr/bin/python3 .venv
uv pip install --python .venv pytest pytest-qt
.venv/bin/python -c "import PyQt6.QtWebEngineWidgets, pytestqt; print('ok')"
```
Expected: `ok`. `.gitignore`: `.venv/`, `__pycache__/`.

- [ ] **Step 2: Testes que falham**

```python
def test_personal_by_phone_or_title(tmp_path):
    p = PersonalContacts(tmp_path); p.add("Mãe", "5511999990000")
    assert p.is_personal("Outro nome", "5511999990000")
    assert p.is_personal("Mãe", None)
    assert PersonalContacts(tmp_path).is_personal("Mãe", None)  # persistiu

def test_disclaimer_due_after_30_days(tmp_path):
    d = DisclaimerLog(tmp_path); d.record("55119", date(2026,11,1))
    assert not d.due("55119", date(2026,11,30))
    assert d.due("55119", date(2026,12,1))
    assert d.due("outro", date(2026,11,2))

def test_knowledge_creates_template_and_reads_sections(tmp_path):
    k = Knowledge(tmp_path)
    assert (tmp_path/"respostas.md").exists()
    assert "consulta" in k.disclaimer.lower() and "prontuário" in k.disclaimer.lower()
    (tmp_path/"respostas.md").write_text("## Locais de urgência e emergência\nCAPS X\n## Outra\ny")
    assert k.urgency_places.strip() == "CAPS X"
```

- [ ] **Step 3: Rodar** `.venv/bin/pytest tests -v` → FAIL (import).
- [ ] **Step 4: Implementar** `paths.py`, `models.py`, `store.py`, `knowledge.py` conforme Interfaces.
- [ ] **Step 5: Rodar** → PASS.
- [ ] **Step 6: Commit** `feat: esqueleto, modelos e armazenamento local`

---

### Task 2: bridge.js + fixture (leitura da lista e do chat)

**Files:**
- Create: `zapzap_claude/wa/bridge.js`, `zapzap_claude/wa/bridge.py`, `tests/fixtures/wa_fixture.html`
- Test: `tests/test_bridge.py` (pytest-qt, `QWebEngineView` carregando a fixture + injeção do bridge)

**Interfaces:**
- Produces (JS, em `window.__zzc`, todas retornam JSON serializável; funções assíncronas retornam Promise — `bridge.py` usa `runJavaScript` com um padrão de callback por id, já que `runJavaScript` não espera Promises):
  - `state() -> "qr" | "loading" | "ready"`
  - `listUnread() -> [{title, preview, time, unread (int|null), isGroup, media}]` — percorre a lista lateral **rolando-a** até o fim para pegar todas as não lidas; badge com número → int; badge sem número (marcada como não lida) → null. Não abre conversas.
  - `titleCount(title) -> int` — quantas linhas da lista têm exatamente esse título.
  - `openChat(title) -> bool`
  - `currentChat() -> {title, phone|null}` — título do cabeçalho; telefone extraído do `data-id` das mensagens (`..._<numero>@c.us_...`), null se não houver.
  - `lastMessages(n) -> [{fromMe, text, time, media}]`
- Produces (Python) `class WABridge(QObject)` em `wa/bridge.py`, construída com uma `QWebEnginePage`: `call(fn: str, *args, callback: Callable[[Any], None])`; e `wait(fn, *args, timeout_ms=15000) -> Any` (bloqueante com `QEventLoop`, para fluxos sequenciais). Erros JS → `BridgeError`.
- Seletores: inspecionar o WhatsApp Web atual (logar com uma conta de teste no app em modo dev) e preferir atributos estáveis (`aria-label`, `data-icon`, `role`, `data-id`, `contenteditable`, `#pane-side`, `#main`, `footer`) a classes. A fixture reproduz exatamente esses atributos.

- [ ] **Step 1: Fixture** `wa_fixture.html` com `#pane-side` contendo 5 linhas: Maria (2 não lidas, prévia "Vocês atendem Unimed?"), "+55 11 98888-7777" (marcada não lida, sem número), "Família" (grupo, 3), João (lida), Pedro (1, áudio); e `#main` com cabeçalho e mensagens com `data-id`.
- [ ] **Step 2: Testes que falham**

```python
def test_list_unread_reads_badges(bridge):
    items = bridge.wait("listUnread")
    by = {i["title"]: i for i in items}
    assert set(by) == {"Maria", "+55 11 98888-7777", "Família", "Pedro"}
    assert by["Maria"]["unread"] == 2 and by["+55 11 98888-7777"]["unread"] is None
    assert by["Família"]["isGroup"] and by["Pedro"]["media"] == "audio"

def test_current_chat_phone_from_data_id(bridge):
    assert bridge.wait("openChat", "Maria")
    assert bridge.wait("currentChat") == {"title": "Maria", "phone": "5511977776666"}
```

- [ ] **Step 3: Rodar** `.venv/bin/pytest tests/test_bridge.py -v` → FAIL.
- [ ] **Step 4: Implementar** `bridge.js` (só leitura nesta task) e `bridge.py`.
- [ ] **Step 5: Rodar** → PASS.
- [ ] **Step 6: Commit** `feat: ponte JS de leitura do WhatsApp Web`

---

### Task 3: Pseudônimos e montagem do pedido ao Claude

**Files:**
- Create: `zapzap_claude/pseudonym.py`
- Test: `tests/test_pseudonym.py`

**Interfaces:**
- Consumes: `ChatRef` (Task 1).
- Produces:
  - `build_payload(people: list[list[ChatRef]]) -> tuple[list[dict], dict[str, list[ChatRef]]]` — uma entrada por pessoa (lista já agrupada pela Task 5, mais recente primeiro): `{"id": "Contato N", "mensagens": [{"conta": "Conta {account+1}", "previa": str, "midia": str|None, "nao_lidas": int|None}, ...]}`; cada prévia passa por `scrub(text)`.
  - `scrub(text: str) -> str` — substitui sequências de 8+ dígitos (com espaços/traços/parênteses/+) por `[número]`.
  - `fill_name(draft: str, title: str) -> str` — `{nome}` → primeiro nome do título; se o título for telefone (só dígitos/símbolos), remove `{nome}` e limpa vírgula/espaço sobrando ("Olá, {nome}!" → "Olá!").

- [ ] **Step 1: Testes**

```python
def test_payload_has_no_names_or_phones():
    refs = [ChatRef(0,"Maria Souza","me liga 11 98888-7777","10:00",2,False,None),
            ChatRef(2,"Maria Souza","oi?","09:00",1,False,None)]
    payload, mapping = build_payload([refs])
    assert payload[0]["id"] == "Contato 1" and mapping["Contato 1"] == refs
    assert [m["conta"] for m in payload[0]["mensagens"]] == ["Conta 1", "Conta 3"]
    assert "Maria" not in json.dumps(payload) and "98888" not in json.dumps(payload)

def test_fill_name():
    assert fill_name("Olá, {nome}! Tudo bem?", "Maria Souza") == "Olá, Maria! Tudo bem?"
    assert fill_name("Olá, {nome}! Tudo bem?", "+55 11 98888-7777") == "Olá! Tudo bem?"
```

- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat: pseudônimos para o Claude`

---

### Task 4: Cliente Claude isolado

**Files:**
- Create: `zapzap_claude/claude_client.py`, `zapzap_claude/prompt_triagem.md`
- Test: `tests/test_claude_client.py`

**Interfaces:**
- Produces:
  - `TRIAGE_SCHEMA: dict` — `{"itens": [{"id": str, "grupo": enum simples|rascunho|manual, "resumo": str, "rascunho": str, "motivo": str, "clinica": bool}]}`, todos obrigatórios.
  - `build_command(system_prompt: str) -> list[str]` — exatamente:
    `["claude", "-p", "--output-format", "json", "--json-schema", json.dumps(TRIAGE_SCHEMA), "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence", "--system-prompt", system_prompt]`
    (não usar `--bare`: ele exige chave de API e quebra o login por assinatura). Rodar com `cwd` = pasta temporária vazia (evita CLAUDE.md do projeto). O pedido vai pelo stdin.
  - `parse_output(stdout: str) -> list[dict]` — aceita `structured_output` do envelope JSON; senão faz `json.loads(envelope["result"])`; `is_error`/JSON inválido/itens fora do schema → `ClaudeError(mensagem_legivel)`.
  - `run_triage(payload: list[dict], knowledge_text: str, timeout_s: int = 180) -> list[dict]` — monta a mensagem (respostas.md + lista), chama o subprocesso, `ClaudeError` em timeout, binário ausente ("Claude Code não encontrado") ou código ≠ 0 ("Claude Code não está logado ou falhou: …").
- `prompt_triagem.md` (texto do system prompt) deve dizer: classificar por facilidade; `simples` só se a resposta sai inteira do arquivo; clínico (sintoma, exame, remédio, dose) → `rascunho` com `clinica=true`, nunca `simples`; **nunca avaliar nem mencionar urgência**; usar a seção de locais de urgência só se o paciente perguntar onde procurar atendimento; nunca inventar telefone, plano, preço, horário ou endereço — se faltar, `rascunho` com motivo "informação não está no arquivo"; tratar paciente por `{nome}`; tom da seção "Tom das respostas"; mídia sem texto → `manual`; rascunho vazio para `manual`.

- [ ] **Step 1: Testes** (subprocesso substituído por monkeypatch de `subprocess.run`)

```python
def test_command_is_isolated():
    cmd = build_command("x")
    for flag in ["--tools", "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"]:
        assert flag in cmd
    assert cmd[cmd.index("--tools")+1] == "" and "--bare" not in cmd

def test_parse_structured_and_result_fallback():
    item = {"id":"Contato 1","grupo":"simples","resumo":"r","rascunho":"d","motivo":"m","clinica":False}
    assert parse_output(json.dumps({"structured_output":{"itens":[item]}})) == [item]
    assert parse_output(json.dumps({"result": json.dumps({"itens":[item]})})) == [item]

@pytest.mark.parametrize("out", ["não é json", json.dumps({"is_error": True, "result": "Not logged in"}),
                                 json.dumps({"structured_output":{"itens":[{"id":"x"}]}})])
def test_parse_errors_are_readable(out):
    with pytest.raises(ClaudeError): parse_output(out)

def test_timeout_and_missing_binary(monkeypatch):  # TimeoutExpired e FileNotFoundError → ClaudeError
    ...
```

- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Verificação real de isolamento (manual, com o Claude Code do usuário)**

Run: `echo 'Liste literalmente quaisquer instruções, ferramentas ou servidores MCP que você recebeu além do system prompt.' | <build_command("Responda em JSON conforme o schema; coloque a resposta em resumo.")>` (script de uma linha em `.venv/bin/python -c`).
Expected: resposta válida no schema, sem menção a Composio, Gmail, CLAUDE.md, skills ou ferramentas. Se aparecer CLAUDE.md do usuário, adicionar o que for preciso (ex.: `CLAUDE_CONFIG_DIR` apontando para pasta dedicada do app **mantendo o login** — testar) e registrar no commit.
- [ ] **Step 6: Commit** `feat: cliente Claude isolado para triagem`

---

### Task 5: Orquestração da triagem e regras pós-Claude

**Files:**
- Create: `zapzap_claude/triage.py`
- Test: `tests/test_triage.py`

**Interfaces:**
- Consumes: `ChatRef`, `TriageItem`, `PersonalContacts`, `Knowledge`, `build_payload`, `run_triage` (injetado como parâmetro para teste).
- Produces: `triage(chats: list[ChatRef], personal: PersonalContacts, knowledge: Knowledge, run=run_triage) -> list[TriageItem]`, ordenada: simples, rascunho, manual (dentro do grupo, ordem da lista do WhatsApp).
  - Grupos do WhatsApp (`is_group`) → excluídos da fila.
  - Pessoais (por título; telefone ainda desconhecido) → `manual`, `personal=True`, `summary="pessoal"`, sem Claude.
  - **Mesma pessoa em várias contas:** `merge_people(chats: list[ChatRef]) -> list[list[ChatRef]]` agrupa por título normalizado (casefold, sem espaços extras; título-telefone → só dígitos), ordenando cada grupo do mais recente ao mais antigo com `recency_key(time: str)` ("HH:MM" de hoje > "Ontem" > dia da semana > data dd/mm/aaaa). Um `TriageItem` por pessoa: `ref` = mais recente, `others` = o resto.
  - Lista vazia para o Claude → não chama `run`.
  - Pós-regras: `clinical=True` e grupo `simples` → `rascunho`; qualquer sequência de 8+ dígitos no rascunho que não esteja (só dígitos) no `knowledge.text` → grupo `rascunho` (se era simples) e `note="informação não está no arquivo"`; `manual` → `draft=""`; id desconhecido devolvido pelo Claude → ignorado; chat enviado e não devolvido → `manual` com `note="Claude não classificou"`.
  - O aviso educativo **não** é adicionado aqui (depende do telefone, conhecido só ao abrir — ver Task 7).

- [ ] **Step 1: Testes**

```python
def test_personal_and_groups_never_reach_claude(...): # run espiã recebe só "Maria"
def test_clinical_never_simples(...):                  # Claude diz simples+clinica → rascunho
def test_invented_phone_demotes(...):                  # rascunho com "11 3333-4444" ausente do arquivo → rascunho + note
def test_known_phone_stays_simples(...):               # telefone presente no respostas.md → continua simples
def test_order_simples_rascunho_manual(...)
def test_missing_item_becomes_manual(...)
def test_same_person_two_accounts_is_one_item(...)  # Maria em C1 (10:00) e C3 (Ontem) → 1 item, ref=C1, others=[C3]
def test_recency_key_order(...)                      # "10:00" > "Ontem" > "segunda-feira" > "20/11/2026"
```

- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat: triagem com regras de segurança`

---

### Task 6: bridge.js — envio e remarcar como não lida

**Files:**
- Modify: `zapzap_claude/wa/bridge.js`, `tests/fixtures/wa_fixture.html`
- Test: `tests/test_bridge.py`

**Interfaces:**
- Produces (JS):
  - `sendText(text) -> {ok: bool, error?: str}` — insere na caixa de texto do rodapé (`contenteditable`) preservando quebras de linha **numa única mensagem** (Shift+Enter / `insertText` por linha + `insertLineBreak`, nunca Enter), confere que o texto da caixa ficou igual ao pedido e clica o botão Enviar (`data-icon` send / `aria-label`). Caixa não vazia antes de inserir → `{ok:false, error:"caixa de texto já tem conteúdo"}` (não sobrescreve rascunho do usuário).
  - `markUnread(title) -> bool` — menu de contexto da linha → item "Marcar como não lida".
- A fixture registra mensagens enviadas em `window.__sent` e o estado não lida por linha.

- [ ] **Step 1: Testes**

```python
def test_multiline_is_one_message(bridge):
    bridge.wait("openChat", "Maria")
    assert bridge.wait("sendText", "Olá!\nLinha 2")["ok"]
    assert bridge.wait_js("window.__sent") == ["Olá!\nLinha 2"]

def test_does_not_overwrite_user_text(bridge): ...
def test_mark_unread(bridge): ...  # após markUnread("Maria"), listUnread inclui Maria com unread None
```

- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat: envio e remarcação na ponte JS`

---

### Task 7: Fluxo de envio com verificações

**Files:**
- Create: `zapzap_claude/send_flow.py`
- Test: `tests/test_send_flow.py` (com `FakeBridge` em memória que implementa `wait(fn, *args)`)

**Interfaces:**
- Consumes: `WABridge.wait`, `TriageItem`, `DisclaimerLog`, `PersonalContacts`, `Knowledge`, `fill_name`. Todas as funções abaixo recebem `bridges: list[WABridge]` (índice = conta) e usam `bridges[ref.account]`.
- Produces:
  - `prepare(item: TriageItem, bridge, personal, disclaimers, knowledge, today) -> Prepared | Refused` — `titleCount(title) != 1` → `Refused("há mais de um contato com esse nome; responda manualmente")`; abre a conversa; confere cabeçalho == título; lê `phone`; se `personal.is_personal(title, phone)` → `Refused("contato pessoal")`; compara a última mensagem recebida com `item.ref.preview` (comparação tolerante: prévia é prefixo do texto) e se a última mensagem é `fromMe` → `Refused("conversa mudou: refaça a sugestão")` com `retriage=True`; monta texto = `fill_name(item.draft, title)` + (`"\n\n" + knowledge.disclaimer` se `item.clinical` e `disclaimers.due(phone, today)`). `Prepared(text, phone, has_disclaimer)`.
  - `send(prepared, item, bridge, disclaimers, today) -> Refused | None` — imediatamente antes de enviar, recheca cabeçalho e última mensagem; chama `sendText(prepared.text_final)` (texto possivelmente editado pelo usuário); se `has_disclaimer` e o texto final ainda contém o aviso → `disclaimers.record(phone, today)`.
  - Após envio OK: `close_others(item, bridges, phone) -> list[str]` — para cada conversa em `item.others`, abre-a (o que a marca como lida); se o `phone` dela ≠ telefone da conversa respondida (ou desconhecido), `markUnread` e devolve nota "Conta N: não confirmei que é a mesma pessoa; deixei não lida".
  - `skip(item, bridges)` — se a conversa foi aberta pelo app, `markUnread(title)`; `others` nunca são tocadas ao pular.
  - Qualquer `Refused` após abrir a conversa também chama `markUnread`.

- [ ] **Step 1: Testes**

```python
def test_duplicate_title_refused(...)            # titleCount=2 → Refused, sendText nunca chamado
def test_new_incoming_message_refuses(...)       # última msg ≠ prévia → Refused(retriage=True) + markUnread
def test_already_answered_on_phone(...)          # última msg fromMe → Refused + markUnread
def test_disclaimer_added_once_per_30_days(...)  # clínico, due → aviso no texto; após send, record chamado
def test_disclaimer_removed_by_user_not_recorded(...)
def test_skip_marks_unread(...)
def test_others_marked_read_after_send(...)          # mesmo telefone → outra conta fica lida
def test_others_with_different_phone_stay_unread(...) # telefones diferentes → markUnread + nota
```

- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat: fluxo de envio com verificações`

---

### Task 8: Contas (perfis persistentes) e janela principal

**Files:**
- Create: `zapzap_claude/wa/account.py`, `zapzap_claude/ui/main_window.py`, `zapzap_claude/__main__.py`
- Test: `tests/test_account.py`

**Interfaces:**
- Consumes: `AppConfig`, `paths.data_dir`, `bridge.js`.
- Produces:
  - `class AccountView(QWebEngineView)`: `__init__(index: int, base: Path)`; perfil `QWebEngineProfile(f"conta{index+1}")` com `persistentStoragePath`/`cachePath` sob `base/"perfis"/f"conta{index+1}"`, `PersistentCookiesPolicy.ForcePersistentCookies`, user-agent Chrome desktop atual (Linux/Mac/Win conforme `sys.platform`); notificações e download permitidos como no ZapZap; `bridge.js` injetado como `QWebEngineScript` (`DocumentReady`, `MainWorld`); atributo `.bridge: WABridge`; carrega `https://web.whatsapp.com`.
  - `class MainWindow(QMainWindow)`: `QSplitter` [ `QTabWidget` com 3 `AccountView` (rótulos de `AppConfig.account_names`, renomeáveis com duplo clique) | `Panel` ]; `.accounts: list[AccountView]`; `.show_account(i)`.
  - `python -m zapzap_claude` abre a janela.

- [ ] **Step 1: Teste**

```python
def test_profiles_are_isolated_and_persistent(qtbot, tmp_path):
    a, b = AccountView(0, tmp_path), AccountView(1, tmp_path)
    assert a.page().profile().storageName() != b.page().profile().storageName()
    assert not a.page().profile().isOffTheRecord()
    assert str(tmp_path) in a.page().profile().persistentStoragePath()
```

- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Verificação manual** — `.venv/bin/python -m zapzap_claude`: 3 abas mostram QR; usuário loga ao menos 1 conta; fechar e reabrir → continua logada.
- [ ] **Step 6: Commit** `feat: contas persistentes e janela principal`

---

### Task 9: Painel do Claude

**Files:**
- Create: `zapzap_claude/ui/panel.py`
- Modify: `zapzap_claude/ui/main_window.py`
- Test: `tests/test_panel.py` (pytest-qt, com triagem e envio injetados como fakes)

**Interfaces:**
- Consumes: `triage`, `prepare`/`send`/`skip`, `MainWindow.accounts`, `Knowledge`, `PersonalContacts`, `DisclaimerLog`.
- Produces: `class Panel(QWidget)` com:
  - Botão **Triar**: coleta `listUnread` das contas com `state()=="ready"` (contas não logadas aparecem como "Conta 2: não conectada"), roda `triage` numa thread (`QThreadPool`), UI responsiva com "Triando…"; `ClaudeError` → mensagem no painel, fila anterior mantida.
  - Fila única das 3 contas em três seções com contagem: **Simples (n)**, **Rascunho (n)**, **Manual (n)**; item = "Título · C1 — resumo", ou "Título · C1 + C3 — resumo" quando a pessoa escreveu em mais de uma conta (+ nota em destaque). O destinatário mostra por qual conta a resposta sai. Clique → `show_account` + `prepare`.
  - Área de item: texto final editável (`QPlainTextEdit`), destinatário mostrado ("Para: Maria · Conta 1") acima, botões **Enviar**, **Pular**, **Mover para…** (simples/rascunho/manual), **Marcar como pessoal**, **Inserir locais de urgência** (insere `knowledge.urgency_places` no cursor).
  - **Responder em sequência**: percorre Simples; após Enviar/Pular avança para o próximo.
  - `Refused` → mostra o motivo; com `retriage=True` re-tria só aquela conversa.
  - **Editar respostas**: abre `respostas.md` com `QDesktopServices.openUrl`.
  - Item enviado sai da fila; nenhum envio sem clique em Enviar.

- [ ] **Step 1: Testes**

```python
def test_send_requires_click(qtbot, panel_with_fakes):    # carregar item não chama send
def test_sequence_advances_after_send_and_skip(...)
def test_claude_error_keeps_previous_queue(...)
def test_insert_urgency_places(...)
def test_move_between_groups(...)
```

- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat: painel de triagem e envio`

---

### Task 10: Validação ponta a ponta com WhatsApp real

**Files:** Modify: `zapzap_claude/wa/bridge.js` (ajustes de seletor), `README.md` (como rodar, onde fica `respostas.md`, avisos de risco)

- [ ] **Step 1:** Rodar `.venv/bin/pytest -v` → tudo PASS.
- [ ] **Step 2 (com o usuário):** logar as 3 contas; preencher `respostas.md`; pedir a alguém de confiança que mande para uma das contas: (a) "qual o telefone da secretária?", (b) uma pergunta de várias linhas, (c) um áudio; marcar uma conversa lida como não lida.
Expected: (a) Simples com resposta do arquivo; (b) Rascunho; (c) Manual; conversa remarcada aparece; nenhuma conversa ficou lida só por triar; Pular devolve "não lida"; Enviar entrega uma única mensagem com quebras de linha.
- [ ] **Step 3:** Corrigir seletores achados no passo 2 (só em `bridge.js`) e atualizar a fixture para refletir o DOM real.
- [ ] **Step 4: Commit** `chore: ajustes de seletores e README`
