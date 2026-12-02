import threading
from datetime import date

import pytest
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QTextCursor

from zapzap_claude.claude_client import ClaudeError
from zapzap_claude.knowledge import Knowledge
from zapzap_claude.models import ChatRef, TriageItem
from zapzap_claude.send_flow import Prepared, Refused
from zapzap_claude.store import AppConfig, PersonalContacts
from zapzap_claude.ui.panel import Panel

TODAY = date(2026, 11, 27)


class FakeBridge:
    def __init__(self, state="ready", chats=()):
        self.state = state
        self.chats = list(chats)
        self.calls = []

    def wait(self, fn, *args, timeout_ms=15000):
        self.calls.append((fn, args, timeout_ms))
        if fn == "state":
            return self.state
        if fn == "listUnread":
            return list(self.chats)
        return None


def chat(title, preview="oi", time="10:00", unread=1, is_group=False, media=None):
    return {"title": title, "preview": preview, "time": time, "unread": unread,
            "isGroup": is_group, "media": media}


class Fakes:
    """Triagem, preparação e envio falsos: nunca chamam o Claude nem o WhatsApp."""

    def __init__(self):
        self.groups = {}  # título -> grupo
        self.notes = {}
        self.triage_calls = []
        self.triage_threads = []
        self.triage_error = None
        self.prepare_calls = []
        self.prepare_result = {}  # título -> Prepared | Refused
        self.send_calls = []
        self.send_result = None
        self.send_btn_enabled_during_send = None
        self.close_calls = []
        self.close_notes = []
        self.skip_calls = []
        self.panel = None

    def triage(self, chats, personal, knowledge):
        self.triage_calls.append(list(chats))
        self.triage_threads.append(threading.current_thread())
        if self.triage_error:
            raise self.triage_error
        items = []
        for c in chats:
            g = self.groups.get(c.title, "simples")
            items.append(TriageItem(c, g, f"resumo {c.title}", "" if g == "manual" else f"Olá {c.title}",
                                    "motivo", g == "rascunho", False, note=self.notes.get(c.title, "")))
        return items

    def prepare(self, item, bridges, personal, disclaimers, knowledge, today):
        self.prepare_calls.append(item.ref.title)
        res = self.prepare_result.get(item.ref.title, Prepared(item.draft, "5511999", False))
        if isinstance(res, Exception):
            raise res
        return res

    def send(self, prepared, final_text, item, bridges, disclaimers, today):
        self.send_btn_enabled_during_send = self.panel.send_btn.isEnabled()
        self.send_calls.append((item.ref.title, final_text))
        return self.send_result

    def close_others(self, item, bridges, phone):
        self.close_calls.append((item.ref.title, phone))
        return list(self.close_notes)

    def skip(self, item, bridges):
        self.skip_calls.append(item.ref.title)


@pytest.fixture
def fakes():
    return Fakes()


@pytest.fixture
def make_panel(qtbot, tmp_path, fakes):
    def make(bridges):
        shown, opened = [], []
        p = Panel(tmp_path, bridges, show_account=shown.append, triage_fn=fakes.triage,
                  prepare_fn=fakes.prepare, send_fn=fakes.send, close_others_fn=fakes.close_others,
                  skip_fn=fakes.skip, today=lambda: TODAY, open_url=opened.append)
        p.shown, p.opened = shown, opened
        fakes.panel = p
        qtbot.addWidget(p)
        return p
    return make


@pytest.fixture
def panel_with_fakes(make_panel):
    bridges = [FakeBridge(chats=[chat("Ana"), chat("Bia")]), FakeBridge(chats=[chat("Caio")]),
               FakeBridge(chats=[chat("Duda")])]
    return make_panel(bridges)


def do_triage(qtbot, panel):
    panel.triage_btn.click()
    qtbot.waitUntil(lambda: not panel.busy, timeout=5000)


def select(panel, title):
    item = next(i for i in panel.items if i.ref.title == title)
    panel.queue.setCurrentItem(panel.tree_item_for(item))
    return item


def titles(panel, group=None):
    return [i.ref.title for i in panel.items if group is None or i.group == group]


def test_send_requires_click(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Caio")
    assert fakes.prepare_calls == ["Caio"]
    assert p.shown[-1] == 1
    assert p.editor.toPlainText() == "Olá Caio"
    assert fakes.send_calls == []
    assert p.send_btn.isEnabled()
    p.editor.setPlainText("Olá Caio, editado")
    p.send_btn.click()
    assert fakes.send_calls == [("Caio", "Olá Caio, editado")]
    assert fakes.send_btn_enabled_during_send is False  # sem duplo envio
    assert fakes.close_calls == [("Caio", "5511999")]
    assert "Caio" not in titles(p)
    assert fakes.skip_calls == []


def test_triage_collects_ready_accounts_in_worker(qtbot, make_panel, fakes, tmp_path):
    AppConfig(tmp_path).set_account_name(1, "Clínica")
    bridges = [FakeBridge(chats=[chat("Ana")]), FakeBridge(state="qr", chats=[chat("X")]),
               FakeBridge(chats=[chat("Grupo", is_group=True), chat("Duda")])]
    p = make_panel(bridges)
    refresh_threads = []
    orig_refresh = p.refresh
    p.refresh = lambda: (refresh_threads.append(threading.current_thread()), orig_refresh())
    do_triage(qtbot, p)
    assert refresh_threads == [threading.main_thread()]  # resultado volta na thread da interface
    sent = fakes.triage_calls[0]
    assert [(c.account, c.title) for c in sent] == [(0, "Ana"), (2, "Grupo"), (2, "Duda")]
    assert sent[1].is_group is True
    assert ("listUnread", (), 60000) in bridges[0].calls
    assert not any(c[0] == "listUnread" for c in bridges[1].calls)
    assert "Clínica: não conectada" in p.status.text()
    assert fakes.triage_threads[0] is not threading.main_thread()
    assert p.queue.topLevelItem(0).text(0) == "Simples (3)"
    assert p.queue.topLevelItem(1).text(0) == "Rascunho (0)"
    assert p.queue.topLevelItem(2).text(0) == "Manual (0)"


def test_item_labels_and_recipient(qtbot, make_panel, fakes):
    fakes.notes["Ana"] = "informação não está no arquivo"
    p = make_panel([FakeBridge(chats=[chat("Ana")]), FakeBridge(), FakeBridge()])
    do_triage(qtbot, p)
    p.items[0].others = [ChatRef(2, "Ana", "x", "09:00", 1, False, None)]
    p.refresh()
    assert p.tree_item_for(p.items[0]).text(0) == "Ana · C1 + C3 — resumo Ana"
    select(p, "Ana")
    assert p.recipient.text() == "Para: Ana · Conta 1"
    assert "informação não está no arquivo" in p.note_label.text()


def test_sequence_advances_after_send_and_skip(qtbot, panel_with_fakes, fakes):
    fakes.groups["Duda"] = "rascunho"
    p = panel_with_fakes
    do_triage(qtbot, p)
    p.sequence_btn.click()
    assert p.current.ref.title == "Ana"
    p.send_btn.click()  # Ana enviada -> Bia
    assert p.current.ref.title == "Bia"
    assert "Ana" not in titles(p)
    sec = p.queue.topLevelItem(0)
    assert sec.text(0) == "Simples (2)"
    assert [sec.child(k).text(0).split(" ·")[0] for k in range(sec.childCount())] == ["Bia", "Caio"]
    assert p.queue.currentItem() is p.tree_item_for(p.current)
    p.skip_btn.click()  # Bia pulada -> Caio
    assert fakes.skip_calls == ["Bia"]
    assert p.current.ref.title == "Caio"
    assert "Bia" in titles(p)
    p.skip_btn.click()  # fim dos Simples: não entra no Rascunho
    assert p.current is None
    assert fakes.prepare_calls == ["Ana", "Bia", "Caio"]
    assert [c[0] for c in fakes.send_calls] == ["Ana"]


def test_send_refused_keeps_item(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Ana")
    fakes.send_result = Refused("não enviado: falhou")
    p.send_btn.click()
    assert "Ana" in titles(p)
    assert "não enviado: falhou" in p.status.text()
    assert fakes.close_calls == []
    assert len(fakes.triage_calls) == 1


def test_send_refused_retriage_reopens_new_suggestion(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Ana")
    p.editor.setPlainText("meu texto")
    fakes.send_result = Refused("conversa mudou: refaça a sugestão", retriage=True)
    fakes.groups["Ana"] = "rascunho"
    p.send_btn.click()
    qtbot.waitUntil(lambda: not p.busy and p.current is not None, timeout=5000)
    assert [c.title for c in fakes.triage_calls[-1]] == ["Ana"]
    assert fakes.prepare_calls == ["Ana", "Ana"]
    assert p.current.ref.title == "Ana" and p.current.group == "rascunho"
    assert p.editor.toPlainText() == "Olá Ana"
    assert "conversa mudou" in p.status.text()
    assert "substituído" in p.status.text()
    assert len(fakes.send_calls) == 1


def test_click_current_item_reopens_after_refusal(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    fakes.prepare_result["Bia"] = Refused("não consegui abrir a conversa; responda manualmente")
    select(p, "Bia")
    p.queue.itemClicked.emit(p.queue.currentItem(), 0)  # o mesmo clique que mudou o item
    assert fakes.prepare_calls == ["Bia"]
    del fakes.prepare_result["Bia"]
    p.queue.itemClicked.emit(p.queue.currentItem(), 0)
    assert fakes.prepare_calls == ["Bia", "Bia"]
    assert p.editor.toPlainText() == "Olá Bia"
    p.queue.itemClicked.emit(p.queue.currentItem(), 0)  # já preparado: não reabre
    assert fakes.prepare_calls == ["Bia", "Bia"]


def test_retriage_keeps_item_when_account_unavailable(qtbot, make_panel, fakes):
    bridges = [FakeBridge(chats=[chat("Ana"), chat("Bia")]), FakeBridge(), FakeBridge()]
    p = make_panel(bridges)
    do_triage(qtbot, p)
    fakes.prepare_result["Bia"] = Refused("conversa mudou: refaça a sugestão", retriage=True)
    bridges[0].state = "loading"
    select(p, "Bia")
    qtbot.waitUntil(lambda: not p.busy, timeout=5000)
    assert "Bia" in titles(p)
    assert "Conta 1: não conectada" in p.status.text()
    assert "não está mais não lida" not in p.status.text()
    assert len(fakes.triage_calls) == 1


def test_prepare_exception_clears_busy(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    fakes.prepare_result["Bia"] = RuntimeError("conteúdo da conversa")
    select(p, "Bia")
    assert not p.busy
    assert "erro inesperado" in p.status.text()
    assert "conteúdo da conversa" not in p.status.text()
    assert p.triage_btn.isEnabled()


def test_sequence_survives_prepare_refusal(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    fakes.prepare_result["Bia"] = Refused("contato não encontrado na lista")
    p.sequence_btn.click()
    p.skip_btn.click()  # Ana -> Bia (recusada)
    assert p.current.ref.title == "Bia" and p.sequence
    p.skip_btn.click()  # Bia -> Caio
    assert p.current.ref.title == "Caio"


def test_manual_item_open_hint(qtbot, panel_with_fakes, fakes):
    fakes.groups["Caio"] = "manual"
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Caio")
    assert "Conversa aberta — se não responder agora, clique Pular para manter como não lida." in p.status.text()


def test_excepthook_shows_message_without_content(monkeypatch, capsys):
    import zapzap_claude.__main__ as m
    shown = []
    monkeypatch.setattr(m.QMessageBox, "critical", lambda *a: shown.append(a))
    try:
        raise ValueError("conteúdo secreto do paciente")
    except ValueError as e:
        m.excepthook(type(e), e, e.__traceback__)
    assert len(shown) == 1
    assert "ValueError" in shown[0][2] and "secreto" not in shown[0][2]
    assert "secreto" not in capsys.readouterr().err


def test_close_others_notes_shown(qtbot, panel_with_fakes, fakes):
    fakes.close_notes = ["Conta 3: não confirmei que é a mesma pessoa; deixei não lida"]
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Ana")
    p.send_btn.click()
    assert "Conta 3: não confirmei" in p.status.text()


def test_claude_error_keeps_previous_queue(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    before = titles(p)
    fakes.triage_error = ClaudeError("Claude não respondeu a tempo")
    do_triage(qtbot, p)
    assert titles(p) == before
    assert "Claude não respondeu a tempo" in p.status.text()
    assert p.triage_btn.isEnabled()


def test_insert_urgency_places(qtbot, panel_with_fakes, fakes, tmp_path):
    k = Knowledge(tmp_path)
    k.path.write_text(k.path.read_text(encoding="utf-8").replace(
        "(Liste CAPS, UPA, pronto-socorro e telefones de emergência da região.)",
        "UPA Centro: Rua A, 1"), encoding="utf-8")
    fakes.groups["Ana"] = "rascunho"
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Ana")
    p.editor.setPlainText("Procure: ")
    p.editor.moveCursor(QTextCursor.MoveOperation.End)
    p.urgency_btn.click()
    assert p.editor.toPlainText() == "Procure: UPA Centro: Rua A, 1"


def test_move_between_groups(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    item = select(p, "Bia")
    p.move_current("manual")
    assert item.group == "manual"
    assert titles(p, "manual") == ["Bia"]
    assert p.queue.topLevelItem(0).text(0) == "Simples (3)"
    assert p.queue.topLevelItem(2).text(0) == "Manual (1)"
    assert p.editor.isReadOnly()
    assert not p.send_btn.isEnabled()
    p.move_current("rascunho")
    assert titles(p, "rascunho") == ["Bia"]
    assert fakes.skip_calls == [] and fakes.send_calls == []


def test_manual_item_readonly(qtbot, panel_with_fakes, fakes):
    fakes.groups["Caio"] = "manual"
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Caio")
    assert p.editor.isReadOnly()
    assert p.editor.toPlainText() == ""
    assert "resumo Caio" in p.summary_label.text()
    assert not p.send_btn.isEnabled()


def test_mark_personal(qtbot, panel_with_fakes, fakes, tmp_path):
    p = panel_with_fakes
    do_triage(qtbot, p)
    item = select(p, "Ana")
    p.personal_btn.click()
    assert PersonalContacts(tmp_path).is_personal("Ana", None)
    assert PersonalContacts(tmp_path).is_personal("outro", "5511999")
    assert item.group == "manual" and item.personal
    assert fakes.skip_calls == ["Ana"]
    assert p.tree_item_for(item).text(0) == "Ana · C1 — pessoal"


def test_unmark_personal(qtbot, panel_with_fakes, fakes, tmp_path):
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Ana")
    p.personal_btn.click()
    assert p.personal_btn.text() == "Desmarcar como pessoal"
    assert p.personal_btn.isEnabled()
    p.personal_btn.click()
    qtbot.waitUntil(lambda: not p.busy, timeout=5000)
    store = PersonalContacts(tmp_path)
    assert not store.is_personal("Ana", None)
    assert not store.is_personal("outro", "5511999")  # telefone gravado junto com o título sai também
    ana = next(i for i in p.items if i.ref.title == "Ana")
    assert not ana.personal and ana.group == "simples"
    assert "Desmarcado como pessoal" in p.status.text()
    assert p.personal_btn.text() == "Marcar como pessoal"


def test_personal_item_not_prepared(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    item = p.items[0]
    item.group, item.personal, item.summary, item.draft = "manual", True, "pessoal", ""
    p.refresh()
    select(p, item.ref.title)
    assert fakes.prepare_calls == []
    assert p.summary_label.text() == "pessoal"
    assert not p.send_btn.isEnabled()


def test_refused_with_retriage_replaces_item(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    fakes.prepare_result["Bia"] = Refused("conversa mudou: refaça a sugestão", retriage=True)
    fakes.groups["Bia"] = "rascunho"
    select(p, "Bia")
    qtbot.waitUntil(lambda: not p.busy, timeout=5000)
    assert "conversa mudou" in p.status.text()
    assert [c.title for c in fakes.triage_calls[-1]] == ["Bia"]
    assert titles(p, "rascunho") == ["Bia"]
    assert len(titles(p)) == 4


def test_refused_without_retriage_only_shows_reason(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    fakes.prepare_result["Bia"] = Refused("contato não encontrado na lista")
    select(p, "Bia")
    assert "contato não encontrado" in p.status.text()
    assert len(fakes.triage_calls) == 1
    assert not p.send_btn.isEnabled()


def test_edit_answers_opens_file(qtbot, panel_with_fakes, tmp_path):
    p = panel_with_fakes
    p.edit_btn.click()
    assert p.opened == [QUrl.fromLocalFile(str(Knowledge(tmp_path).path))]


def test_main_window_set_panel(qtbot, tmp_path):
    from zapzap_claude.ui.main_window import MainWindow
    w = MainWindow(tmp_path, load=False)
    qtbot.addWidget(w)
    p = Panel(tmp_path, [a.bridge for a in w.accounts], show_account=w.show_account)
    w.set_panel(p)
    assert w.panel is p
    assert w.centralWidget().widget(1) is p
    p._show_account(2)
    assert w.tabs.currentIndex() == 2


def test_whatsapp_keeps_most_of_the_width(qtbot, tmp_path):
    """Numa conta real o painel empurrou o WhatsApp para ~120 px e ele não desenhava as mensagens."""
    from zapzap_claude.ui.main_window import MainWindow, WHATSAPP_MIN_WIDTH
    w = MainWindow(tmp_path, load=False)
    qtbot.addWidget(w)
    w.set_panel(Panel(tmp_path, [a.bridge for a in w.accounts], show_account=w.show_account))
    w.resize(1400, 860)
    w.show()
    qtbot.waitExposed(w)
    tabs_w, panel_w = w._split.sizes()
    assert tabs_w >= WHATSAPP_MIN_WIDTH
    assert tabs_w > 2 * panel_w


# ---- conversa aberta e não enviada volta a ficar não lida ao sair dela ----

def test_switching_items_skips_previous_once(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Ana")
    assert fakes.skip_calls == []
    select(p, "Bia")
    assert fakes.skip_calls == ["Ana"]
    select(p, "Caio")
    assert fakes.skip_calls == ["Ana", "Bia"]


def test_switching_after_refusal_does_not_skip(qtbot, panel_with_fakes, fakes):
    # recusa no preparo: send_flow já remarcou como não lida
    p = panel_with_fakes
    do_triage(qtbot, p)
    fakes.prepare_result["Ana"] = Refused("contato não encontrado na lista")
    select(p, "Ana")
    select(p, "Bia")
    assert fakes.skip_calls == []


def test_no_skip_after_send_or_explicit_skip(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Ana")
    p.send_btn.click()
    select(p, "Bia")
    assert fakes.skip_calls == []
    p.skip_btn.click()
    assert fakes.skip_calls == ["Bia"]
    select(p, "Caio")
    assert fakes.skip_calls == ["Bia"]


def test_no_double_skip_after_failed_send(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Ana")
    fakes.send_result = Refused("não enviado: falhou")  # send_flow já remarcou
    p.send_btn.click()
    select(p, "Bia")
    assert fakes.skip_calls == []


def test_triage_with_open_item_skips_it(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Ana")
    do_triage(qtbot, p)
    assert fakes.skip_calls == ["Ana"]
    do_triage(qtbot, p)
    assert fakes.skip_calls == ["Ana"]


def test_mark_personal_skips_once(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Ana")
    p.personal_btn.click()
    select(p, "Bia")
    assert fakes.skip_calls == ["Ana"]


def test_move_keeps_conversation_open_then_leaving_skips(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    select(p, "Ana")
    p.move_current("manual")  # continua aberta para responder direto no WhatsApp
    assert fakes.skip_calls == []
    select(p, "Bia")
    assert fakes.skip_calls == ["Ana"]


def test_sequence_skip_not_doubled(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    p.sequence_btn.click()
    p.skip_btn.click()  # Ana -> Bia
    p.send_btn.click()  # Bia enviada -> Caio
    assert fakes.skip_calls == ["Ana"]


def test_close_window_skips_current(qtbot, tmp_path, make_panel, fakes):
    from zapzap_claude.ui.main_window import MainWindow
    p = make_panel([FakeBridge(chats=[chat("Ana")]), FakeBridge(), FakeBridge()])
    w = MainWindow(tmp_path, load=False)
    qtbot.addWidget(w)
    w.set_panel(p)
    do_triage(qtbot, p)
    select(p, "Ana")
    w.close()
    assert fakes.skip_calls == ["Ana"]


def test_close_window_without_open_item(qtbot, tmp_path, make_panel, fakes):
    from zapzap_claude.ui.main_window import MainWindow
    p = make_panel([FakeBridge(chats=[chat("Ana")]), FakeBridge(), FakeBridge()])
    w = MainWindow(tmp_path, load=False)
    qtbot.addWidget(w)
    w.set_panel(p)
    do_triage(qtbot, p)
    select(p, "Ana")
    p.skip_btn.click()
    w.close()
    assert fakes.skip_calls == ["Ana"]


def test_notes_persist_across_panels(qtbot, make_panel, tmp_path):
    p = make_panel([FakeBridge(), FakeBridge(), FakeBridge()])
    p.notes.setPlainText("ligar p/ farmácia sexta")
    qtbot.wait(1300)
    assert (tmp_path / "notas.txt").read_text(encoding="utf-8") == "ligar p/ farmácia sexta"
    q = make_panel([FakeBridge(), FakeBridge(), FakeBridge()])
    assert q.notes.toPlainText() == "ligar p/ farmácia sexta"


def test_notes_flush_on_close(qtbot, make_panel, tmp_path):
    p = make_panel([FakeBridge(), FakeBridge(), FakeBridge()])
    p.notes.setPlainText("rascunho longo")
    p.flush_notes()
    assert (tmp_path / "notas.txt").read_text(encoding="utf-8") == "rascunho longo"


def test_panel_splitter_sizes_remembered(qtbot, make_panel, tmp_path):
    p = make_panel([FakeBridge(), FakeBridge(), FakeBridge()])
    assert [p.splitter.widget(i) for i in range(3)] == [p.queue, p.detail, p.notes]
    p.splitter.splitterMoved.emit(10, 1)
    assert AppConfig(tmp_path).panel_sizes == p.splitter.sizes()
    AppConfig(tmp_path).set_panel_sizes([300, 200, 100])
    q = make_panel([FakeBridge(), FakeBridge(), FakeBridge()])
    q.resize(400, 900)
    q.show()
    qtbot.waitExposed(q)
    s = q.splitter.sizes()
    assert s[0] > s[1] > s[2]


def test_aulas_section_on_top_only_when_present(qtbot, panel_with_fakes, fakes):
    p = panel_with_fakes
    do_triage(qtbot, p)
    assert p.queue.topLevelItem(0).text(0) == "Simples (4)"  # sem aulas: seção oculta
    item = select(p, "Bia")
    p.move_current("aulas")
    assert item.group == "aulas"
    assert p.queue.topLevelItem(0).text(0) == "Aulas e contratos (1)"
    assert p.queue.topLevelItem(1).text(0) == "Simples (3)"
    assert not p.editor.isReadOnly()  # tem rascunho editável
