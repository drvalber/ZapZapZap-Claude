"""Painel do Claude: fila única de não lidas das 3 contas e resposta item a item.

Nada é enviado sem clique em "Enviar". Toda chamada à ponte do WhatsApp roda na thread da interface;
só a triagem (subprocesso do Claude) roda numa thread do QThreadPool. Nenhum conteúdo de mensagem é
registrado em log nem gravado em disco aqui.
"""
from datetime import date
from pathlib import Path

from PyQt6.QtCore import Qt, QThreadPool, QUrl
from PyQt6.QtGui import QDesktopServices, QFont
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QMenu, QPlainTextEdit, QPushButton, QToolButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from zapzap_claude import send_flow
from zapzap_claude.knowledge import Knowledge
from zapzap_claude.models import ChatRef, TriageItem
from zapzap_claude.send_flow import Prepared, Refused
from zapzap_claude.store import AppConfig, DisclaimerLog, PersonalContacts
from zapzap_claude.triage import triage
from zapzap_claude.ui.triage_worker import TriageJob
from zapzap_claude.wa.bridge import BridgeError

GROUPS = ("simples", "rascunho", "manual")
GROUP_TITLES = {"simples": "Simples", "rascunho": "Rascunho", "manual": "Manual"}
SCAN_TIMEOUT_MS = 60000


def item_label(item: TriageItem) -> str:
    accounts = " + ".join(f"C{r.account + 1}" for r in [item.ref, *item.others])
    return f"{item.ref.title} · {accounts} — {item.summary}"


def _to_ref(account: int, c: dict) -> ChatRef:
    return ChatRef(account, c.get("title") or "", c.get("preview") or "", c.get("time") or "",
                   c.get("unread"), bool(c.get("isGroup")), c.get("media"))


class Panel(QWidget):
    def __init__(self, base: Path, bridges: list, show_account=lambda i: None, *,
                 triage_fn=triage, prepare_fn=send_flow.prepare, send_fn=send_flow.send,
                 close_others_fn=send_flow.close_others, skip_fn=send_flow.skip,
                 today=date.today, open_url=QDesktopServices.openUrl, pool: QThreadPool | None = None):
        super().__init__()
        self.bridges = bridges
        self._show_account = show_account
        self._triage, self._prepare, self._send = triage_fn, prepare_fn, send_fn
        self._close_others, self._skip = close_others_fn, skip_fn
        self._today, self._open_url = today, open_url
        self._pool = pool or QThreadPool.globalInstance()
        self.knowledge = Knowledge(base)
        self.personal = PersonalContacts(base)
        self.disclaimers = DisclaimerLog(base)
        self.config = AppConfig(base)

        self.items: list[TriageItem] = []
        self.current: TriageItem | None = None
        self.prepared: Prepared | None = None
        self.busy = False
        self.sequence = False
        self._jobs: set = set()  # mantém os jobs vivos até o sinal chegar
        self._tree_items: dict[int, QTreeWidgetItem] = {}
        self._build_ui()
        self.refresh()
        self._render_detail(set_text=True)

    # ---------- montagem ----------
    def _build_ui(self) -> None:
        self.triage_btn = QPushButton("Triar")
        self.sequence_btn = QPushButton("Responder em sequência")
        self.edit_btn = QPushButton("Editar respostas")
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.queue = QTreeWidget()
        self.queue.setHeaderHidden(True)
        self.queue.setRootIsDecorated(False)
        self.recipient = QLabel()
        self.summary_label = QLabel()
        self.summary_label.setWordWrap(True)
        self.note_label = QLabel()
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color: #b00020; font-weight: bold;")
        self.editor = QPlainTextEdit()
        self.send_btn = QPushButton("Enviar")
        self.skip_btn = QPushButton("Pular")
        self.move_btn = QToolButton()
        self.move_btn.setText("Mover para…")
        self.move_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.move_btn)
        for g in GROUPS:
            menu.addAction(GROUP_TITLES[g], lambda g=g: self.move_current(g))
        self.move_btn.setMenu(menu)
        self.personal_btn = QPushButton("Marcar como pessoal")
        self.urgency_btn = QPushButton("Inserir locais de urgência")

        top = QHBoxLayout()
        for w in (self.triage_btn, self.sequence_btn, self.edit_btn):
            top.addWidget(w)
        row1, row2 = QHBoxLayout(), QHBoxLayout()
        for w in (self.send_btn, self.skip_btn, self.move_btn):
            row1.addWidget(w)
        for w in (self.personal_btn, self.urgency_btn):
            row2.addWidget(w)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.status)
        lay.addWidget(self.queue, 2)
        for w in (self.recipient, self.summary_label, self.note_label):
            lay.addWidget(w)
        lay.addWidget(self.editor, 1)
        lay.addLayout(row1)
        lay.addLayout(row2)

        self.triage_btn.clicked.connect(self.start_triage)
        self.sequence_btn.clicked.connect(self.start_sequence)
        self.edit_btn.clicked.connect(self.edit_answers)
        self.send_btn.clicked.connect(self.send_current)
        self.skip_btn.clicked.connect(self.skip_current)
        self.personal_btn.clicked.connect(self.mark_personal)
        self.urgency_btn.clicked.connect(self.insert_urgency)
        self.queue.currentItemChanged.connect(self._on_tree_current)
        self.editor.textChanged.connect(self._update_buttons)

    # ---------- estado / exibição ----------
    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.queue.setEnabled(not busy)
        self._update_buttons()

    def _editable(self) -> bool:
        it = self.current
        return (it is not None and not it.personal and it.group != "manual"
                and isinstance(self.prepared, Prepared))

    def _update_buttons(self) -> None:
        idle, has = not self.busy, self.current is not None
        self.triage_btn.setEnabled(idle)
        self.sequence_btn.setEnabled(idle)
        self.send_btn.setEnabled(idle and self._editable() and bool(self.editor.toPlainText().strip()))
        self.skip_btn.setEnabled(idle and has)
        self.move_btn.setEnabled(idle and has and not self.current.personal)
        self.personal_btn.setEnabled(idle and has and not self.current.personal)
        self.urgency_btn.setEnabled(idle and self._editable())

    def _say(self, *lines: str) -> None:
        self.status.setText("\n".join(line for line in lines if line))

    def tree_item_for(self, item: TriageItem) -> QTreeWidgetItem:
        return self._tree_items[id(item)]

    def refresh(self) -> None:
        """Reconstrói a fila (Simples → Rascunho → Manual), mantendo o item atual selecionado."""
        self.queue.blockSignals(True)
        self.queue.clear()
        self._tree_items = {}
        bold = QFont()
        bold.setBold(True)
        for g in GROUPS:
            members = [i for i in self.items if i.group == g]
            sec = QTreeWidgetItem([f"{GROUP_TITLES[g]} ({len(members)})"])
            sec.setFlags(Qt.ItemFlag.ItemIsEnabled)
            sec.setFont(0, bold)
            self.queue.addTopLevelItem(sec)
            for it in members:
                child = QTreeWidgetItem([item_label(it)])
                child.setData(0, Qt.ItemDataRole.UserRole, id(it))
                if it.note:
                    child.setFont(0, bold)
                    child.setToolTip(0, it.note)
                sec.addChild(child)
                self._tree_items[id(it)] = child
            sec.setExpanded(True)
        if self.current is not None and id(self.current) in self._tree_items:
            self.queue.setCurrentItem(self._tree_items[id(self.current)])
        self.queue.blockSignals(False)

    def _render_detail(self, set_text: bool) -> None:
        it = self.current
        names = self.config.account_names
        if it is None:
            self.recipient.setText("")
            self.summary_label.setText("")
            self.note_label.setText("")
        elif it.personal:
            self.recipient.setText("")
            self.summary_label.setText("pessoal")
            self.note_label.setText("")
        else:
            self.recipient.setText(f"Para: {it.ref.title} · {names[it.ref.account]}")
            self.summary_label.setText(f"Resumo: {it.summary}" + (f"\nMotivo: {it.reason}" if it.reason else ""))
            self.note_label.setText(it.note)
        editable = self._editable()
        self.editor.setReadOnly(not editable)
        if set_text or not editable:
            self.editor.setPlainText(self.prepared.text if editable else "")
        self._update_buttons()

    # ---------- triagem ----------
    def _collect(self, accounts) -> tuple[list[ChatRef], list[str], bool]:
        names = self.config.account_names
        chats, lines, any_ready = [], [], False
        for i in accounts:
            b = self.bridges[i]
            try:
                ready = b.wait("state") == "ready"
            except BridgeError:
                ready = False
            if not ready:
                lines.append(f"{names[i]}: não conectada")
                continue
            try:
                raw = b.wait("listUnread", timeout_ms=SCAN_TIMEOUT_MS) or []
            except BridgeError:
                lines.append(f"{names[i]}: não consegui ler as conversas")
                continue
            any_ready = True
            chats.extend(_to_ref(i, c) for c in raw)
        return chats, lines, any_ready

    def _run_job(self, args, on_done, on_fail) -> None:
        job = TriageJob(self._triage, *args)
        self._jobs.add(job)

        def finish(handler, value):
            self._jobs.discard(job)
            handler(value)

        job.signals.done.connect(lambda r: finish(on_done, r))
        job.signals.failed.connect(lambda m: finish(on_fail, m))
        self._pool.start(job)

    def start_triage(self) -> None:
        if self.busy:
            return
        self._set_busy(True)
        self._say("Lendo conversas…")
        chats, lines, any_ready = self._collect(range(len(self.bridges)))
        if not any_ready:
            self._say(*lines, "Nenhuma conta conectada; fila anterior mantida.")
            self._set_busy(False)
            return
        self._say(*lines, "Triando…")

        def done(items):
            self.items, self.current, self.prepared, self.sequence = list(items), None, None, False
            self.refresh()
            self._render_detail(set_text=True)
            self._say(*lines, f"{len(self.items)} conversa(s) na fila." if self.items
                      else "Nenhuma conversa não lida.")
            self._set_busy(False)

        def failed(msg):
            self._say(*lines, f"Erro na triagem: {msg}", "Fila anterior mantida.")
            self._set_busy(False)

        self._run_job((chats, self.personal, self.knowledge), done, failed)

    def _retriage(self, old: TriageItem, reason: str) -> None:
        """Re-tria só aquela conversa (mesma conta, mesmo título). Chamado com busy=True."""
        chats, lines, _ = self._collect([old.ref.account])
        chats = [c for c in chats if c.title == old.ref.title]
        if not chats:
            self._remove(old)
            self._say(reason, *lines, "A conversa não está mais não lida; saiu da fila.")
            self._set_busy(False)
            return
        self._say(reason, "Refazendo a triagem desta conversa…")

        def done(items):
            if any(i is old for i in self.items):
                new = list(items)
                for n in new:
                    if not n.others:
                        n.others = list(old.others)
                k = next(k for k, i in enumerate(self.items) if i is old)
                self.items[k:k + 1] = new
                if self.current is old:
                    self.current, self.prepared = None, None
                self.refresh()
                self._render_detail(set_text=True)
            self._say(reason, "Sugestão refeita; clique no item para revisar.")
            self._set_busy(False)

        def failed(msg):
            self._say(reason, f"Erro na triagem: {msg}")
            self._set_busy(False)

        self._run_job((chats, self.personal, self.knowledge), done, failed)

    # ---------- item atual ----------
    def _on_tree_current(self, cur: QTreeWidgetItem | None, _prev=None) -> None:
        key = cur.data(0, Qt.ItemDataRole.UserRole) if cur is not None else None
        item = next((i for i in self.items if id(i) == key), None)
        if item is None or item is self.current or self.busy:
            return
        if self.sequence and item.group != "simples":
            self.sequence = False
        self._open(item)

    def _select(self, item: TriageItem) -> None:
        self.queue.blockSignals(True)
        self.queue.setCurrentItem(self.tree_item_for(item))
        self.queue.blockSignals(False)
        self._open(item)

    def _open(self, item: TriageItem) -> None:
        self.current, self.prepared = item, None
        self._show_account(item.ref.account)
        self._say("")
        if item.personal:  # contato pessoal: não abre a conversa
            self._render_detail(set_text=True)
            return
        self._render_detail(set_text=True)
        self._set_busy(True)
        try:
            res = self._prepare(item, self.bridges, self.personal, self.disclaimers,
                                self.knowledge, self._today())
        except BridgeError as e:
            res = Refused(f"erro de comunicação com o WhatsApp: {e}")
        if self.current is not item:  # trocou de item durante a espera (não deveria: fila desabilitada)
            self._set_busy(False)
            return
        if isinstance(res, Refused):
            self._render_detail(set_text=True)
            reason = f"Não preparado: {res.reason}"
            self._say(reason)
            if res.retriage:
                self._retriage(item, reason)
                return
            self._set_busy(False)
            return
        self.prepared = res
        self._render_detail(set_text=True)
        self._set_busy(False)

    def _next_in_sequence(self) -> TriageItem | None:
        simples = [i for i in self.items if i.group == "simples"]
        k = next((k for k, i in enumerate(simples) if i is self.current), None)
        return simples[k + 1] if k is not None and k + 1 < len(simples) else None

    def _advance(self, nxt: TriageItem | None) -> None:
        if self.sequence and nxt is not None:
            self._select(nxt)
            return
        if self.sequence:
            self.sequence = False
            self.status.setText(self.status.text() + "\nFim da sequência.")
        self.current, self.prepared = None, None
        self.refresh()
        self.queue.setCurrentItem(None)
        self._render_detail(set_text=True)

    def _remove(self, item: TriageItem) -> None:
        self.items = [i for i in self.items if i is not item]
        if self.current is item:
            self.current, self.prepared = None, None
        self.refresh()
        self._render_detail(set_text=True)

    # ---------- ações ----------
    def start_sequence(self) -> None:
        if self.busy:
            return
        first = next((i for i in self.items if i.group == "simples"), None)
        if first is None:
            self._say("Nenhum item em Simples.")
            return
        self.sequence = True
        self._select(first)

    def send_current(self) -> None:
        if self.busy or not self._editable():
            return
        item, prepared, text = self.current, self.prepared, self.editor.toPlainText()
        if not text.strip():
            return
        nxt = self._next_in_sequence()
        self._set_busy(True)
        try:
            res = self._send(prepared, text, item, self.bridges, self.disclaimers, self._today())
            if isinstance(res, Refused):
                self._say(f"Não enviado: {res.reason}")
                return
            notes = self._close_others(item, self.bridges, prepared.phone)
        finally:
            self._set_busy(False)
        self.items = [i for i in self.items if i is not item]
        self._say("Enviado.", *notes)
        self._advance(nxt)

    def skip_current(self) -> None:
        if self.busy or self.current is None:
            return
        item, nxt = self.current, self._next_in_sequence()
        self._set_busy(True)
        try:
            self._skip(item, self.bridges)
        finally:
            self._set_busy(False)
        self._say("Pulado; a conversa continua não lida.")
        self._advance(nxt)

    def move_current(self, group: str) -> None:
        it = self.current
        if self.busy or it is None or it.personal or group not in GROUPS:
            return
        it.group = group
        self.refresh()
        self._render_detail(set_text=group != "manual")

    def mark_personal(self) -> None:
        it = self.current
        if self.busy or it is None or it.personal:
            return
        phone = self.prepared.phone if isinstance(self.prepared, Prepared) else None
        nxt = self._next_in_sequence()
        self.personal.add(it.ref.title, phone)
        it.group, it.personal, it.summary, it.draft, it.note = "manual", True, "pessoal", "", ""
        self._set_busy(True)
        try:
            self._skip(it, self.bridges)
        finally:
            self._set_busy(False)
        self.prepared = None
        self.refresh()
        self._render_detail(set_text=True)
        self._say("Marcado como pessoal; a conversa continua não lida.")
        if self.sequence:
            self._advance(nxt)

    def insert_urgency(self) -> None:
        if self._editable():
            self.editor.insertPlainText(self.knowledge.urgency_places)

    def edit_answers(self) -> None:
        self._open_url(QUrl.fromLocalFile(str(self.knowledge.path)))
