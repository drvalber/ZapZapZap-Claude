# Bloco de notas Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Terceiro espaço "terminal v1" no painel, com texto persistente e divisórias arrastáveis lembradas.

**Architecture:** `NotesStore` (store.py) grava `notas.txt` atômico 0600; `NotesView` (ui/notes_view.py) é um `QPlainTextEdit` estilizado com salvamento por `QTimer` de 1 s; o `Panel` troca o empilhamento fixo fila/item por um `QSplitter` vertical fila/item/notas, com tamanhos em `AppConfig.panel_sizes`.

**Tech Stack:** PyQt6 do sistema, pytest-qt.

**Spec:** `docs/superpowers/specs/2026-11-30-bloco-de-notas-design.md`

## Global Constraints
- Arquivo `notas.txt` na pasta de dados, permissão 0600, gravação atômica.
- Cores: texto `#33ff66` sobre `#0a0a0a`, fonte monoespaçada, cursor bloco.
- O texto das notas nunca vai para log, Claude ou WhatsApp.

## Review Focus
- Fechar a janela até 1 s depois de digitar: o texto tem que estar salvo (flush no `closeEvent`).
- `notas.txt` ausente ou com bytes inválidos: abre vazio/legível, sem erro.
- `panel_sizes` ausente ou com tamanho errado em `config.json`: usa o padrão.
- Texto com acentos e emoji sobrevive à ida e volta (UTF-8).
- Arquivo antigo com permissão aberta: regravar deixa 0600.

---

### Task 1: NotesStore + AppConfig.panel_sizes

**Files:** Modify `zapzap_claude/store.py`; Test `tests/test_store.py`

**Interfaces — Produces:** `NotesStore(base).load() -> str`, `.save(text: str) -> None`; `AppConfig.panel_sizes -> list[int] | None`, `AppConfig.set_panel_sizes(sizes: list[int]) -> None`.

- [ ] Testes: `test_notes_roundtrip_utf8_and_0600` (salva "ligar sexta ✓ 😀", relê igual, `stat().st_mode & 0o777 == 0o600`, inclusive sobre arquivo pré-existente 0644); `test_notes_missing_or_bad_bytes` (sem arquivo → ""; bytes `b"\xff"` → string sem exceção); `test_panel_sizes` (ausente → None; set [1,2,3] → [1,2,3]; valor não-lista ou com ≠3 inteiros → None).
- [ ] Rodar: falham. Implementar (leitura com `errors="replace"`; escrita tmp via `os.open(..., 0o600)` + `replace`). Rodar: passam. Commit.

### Task 2: NotesView + splitter no Panel

**Files:** Create `zapzap_claude/ui/notes_view.py`; Modify `zapzap_claude/ui/panel.py`, `zapzap_claude/ui/main_window.py` (closeEvent chama `panel.flush_notes()` se existir); Test `tests/test_panel.py`

**Interfaces — Consumes:** Task 1. **Produces:** `NotesView(store: NotesStore)` com `.flush() -> None`; `Panel.splitter: QSplitter`, `Panel.notes: NotesView`, `Panel.flush_notes() -> None`.

- [ ] Testes: `test_notes_persist_across_panels` (digita, `qtbot.wait(1300)`, novo Panel na mesma pasta mostra o texto); `test_notes_flush_on_close` (digita e chama `flush_notes()` na hora → arquivo tem o texto); `test_panel_splitter_sizes_remembered` (splitter tem 3 widgets: queue, detail, notes; `splitterMoved` grava; novo Panel aplica `panel_sizes`).
- [ ] Rodar: falham. Implementar; estilo via stylesheet e `setCursorWidth(fontMetrics().horizontalAdvance("M"))`; placeholder "> lembretes e rascunhos longos — salvos sozinhos". Rodar suíte inteira: passa. Renderizar o painel offscreen e olhar. Commit.
