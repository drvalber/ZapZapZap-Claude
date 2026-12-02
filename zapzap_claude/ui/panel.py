"""Painel do Claude: fila única de não lidas das 3 contas e resposta item a item.

Nada é enviado sem clique em "Enviar". Toda chamada à ponte do WhatsApp roda na thread da interface;
só a triagem (subprocesso do Claude) roda numa thread do QThreadPool. Nenhum conteúdo de mensagem é
registrado em log nem gravado em disco aqui.
"""
from datetime import date
from pathlib import Path

from PyQt6.QtCore import Qt, QThreadPool, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QGridLayout, QLabel, QMenu, QSplitter, QPushButton, QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from zapzap_claude import send_flow
from zapzap_claude.knowledge import Knowledge
from zapzap_claude.models import ChatRef, TriageItem
from zapzap_claude.send_flow import Prepared, Refused
from zapzap_claude.store import AppConfig, DisclaimerLog, NotesStore, PersonalContacts
from zapzap_claude.triage import triage
from zapzap_claude.ui.item_view import ItemView
from zapzap_claude.ui.notes_view import NotesView
from zapzap_claude.ui.queue_tree import GROUP_TITLES, GROUPS, QueueTree, item_label  # noqa: F401
from zapzap_claude.ui.triage_worker import TriageJob
from zapzap_claude.wa.bridge import SCAN_TIMEOUT_MS, BridgeError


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
        self._base = Path(base)

        self.items: list[TriageItem] = []
        self.current: TriageItem | None = None
        self.prepared: Prepared | None = None
        self.busy = False
        self.sequence = False
        self._jobs: set = set()  # mantém os jobs vivos até o sinal chegar
        self._just_opened: TriageItem | None = None  # evita reabrir no itemClicked do mesmo clique
        # A conversa do item atual foi aberta no WhatsApp pelo app e ainda não foi enviada nem
        # remarcada: ao sair dela (outro item, Triar, fechar a janela) o app a remarca como não lida.
        self._opened_unsent = False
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
        self.queue = QueueTree()
        self.detail = ItemView()
        self.recipient, self.summary_label = self.detail.recipient, self.detail.summary_label
        self.note_label, self.editor = self.detail.note_label, self.detail.editor
        self.notes = NotesView(NotesStore(self._base))
        # fila / item / notas: divisórias arrastáveis, alturas lembradas ao reabrir
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        for i, w in enumerate((self.queue, self.detail, self.notes)):
            self.splitter.addWidget(w)
            self.splitter.setCollapsible(i, False)
            self.splitter.setStretchFactor(i, (2, 1, 1)[i])
        sizes = self.config.panel_sizes
        if sizes is not None and sum(sizes) > 0:
            self.splitter.setSizes(sizes)
        self.splitter.splitterMoved.connect(
            lambda *_: self.config.set_panel_sizes(self.splitter.sizes()))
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

        tips = {
            self.triage_btn: "Lê as conversas não lidas das 3 contas e o Claude separa em "
                             "Simples, Rascunho e Manual.",
            self.sequence_btn: "Abre os itens de Simples um após o outro: revise, clique Enviar "
                               "e o próximo abre sozinho.",
            self.edit_btn: "Abre o arquivo de respostas (horários, valores, endereços) "
                           "que o Claude usa nas sugestões.",
            self.send_btn: "Envia o texto da caixa acima para a conversa aberta. "
                           "Nada é enviado sem este clique.",
            self.skip_btn: "Deixa este item para depois; a conversa continua não lida.",
            self.move_btn: "Muda o item de grupo (Aulas e contratos, Simples, Rascunho ou Manual).",
            self.personal_btn: "Contato pessoal: nunca mais vai para o Claude e a conversa "
                               "continua não lida. Em item pessoal, desfaz a marcação.",
            self.urgency_btn: "Insere no texto os locais de atendimento de urgência "
                              "do arquivo de respostas.",
        }
        for w, tip in tips.items():
            w.setToolTip(tip)

        # Grades que cabem na largura mínima do painel: os botões de texto longo ocupam a
        # linha inteira, para nenhum ficar cortado.
        top = QGridLayout()
        top.addWidget(self.triage_btn, 0, 0)
        top.addWidget(self.edit_btn, 0, 1)
        top.addWidget(self.sequence_btn, 1, 0, 1, 2)
        bottom = QGridLayout()
        bottom.addWidget(self.send_btn, 0, 0)
        bottom.addWidget(self.skip_btn, 0, 1)
        bottom.addWidget(self.move_btn, 0, 2)
        bottom.addWidget(self.personal_btn, 1, 0, 1, 3)
        bottom.addWidget(self.urgency_btn, 2, 0, 1, 3)
        self.move_btn.setSizePolicy(self.send_btn.sizePolicy())
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.status)
        lay.addWidget(self.splitter, 1)
        lay.addLayout(bottom)

        self.triage_btn.clicked.connect(self.start_triage)
        self.sequence_btn.clicked.connect(self.start_sequence)
        self.edit_btn.clicked.connect(self.edit_answers)
        self.send_btn.clicked.connect(self.send_current)
        self.skip_btn.clicked.connect(self.skip_current)
        self.personal_btn.clicked.connect(self.toggle_personal)
        self.urgency_btn.clicked.connect(self.insert_urgency)
        self.queue.currentItemChanged.connect(self._on_tree_current)
        self.queue.itemClicked.connect(self._on_tree_clicked)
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
        is_personal = has and self.current.personal
        self.personal_btn.setText("Desmarcar como pessoal" if is_personal else "Marcar como pessoal")
        self.personal_btn.setEnabled(idle and has)
        self.urgency_btn.setEnabled(idle and self._editable())

    def _say(self, *lines: str) -> None:
        self.status.setText("\n".join(line for line in lines if line))

    def tree_item_for(self, item: TriageItem) -> QTreeWidgetItem:
        return self.queue.row_for(item)

    def refresh(self) -> None:
        """Reconstrói a fila (Simples → Rascunho → Manual), mantendo o item atual selecionado."""
        self.queue.rebuild(self.items, self.current)

    def _render_detail(self, set_text: bool) -> None:
        it = self.current
        name = self.config.account_names[it.ref.account] if it is not None else ""
        editable = self._editable()
        self.detail.show_item(it, name, self.prepared.text if editable else None, keep=not set_text)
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

    def leave_current(self) -> None:
        """Sai do item atual: se a conversa foi aberta e não enviada, remarca como não lida (uma vez)."""
        if not self._opened_unsent or self.current is None:
            self._opened_unsent = False
            return
        item = self.current
        self._opened_unsent = False
        was_busy = self.busy
        self._set_busy(True)
        try:
            self._skip(item, self.bridges)
        finally:
            self._set_busy(was_busy)
        if self.current is item:
            self.prepared = None
            self._render_detail(set_text=False)

    def start_triage(self) -> None:
        if self.busy:
            return
        self.leave_current()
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

    def _retriage(self, old: TriageItem, reason: str, reopen: bool = False) -> None:
        """Re-tria só aquela conversa (mesma conta, mesmo título). Chamado com busy=True.

        Com reopen=True (recusa no envio), reabre o item novo para mostrar a nova sugestão.
        """
        chats, lines, _ = self._collect([old.ref.account])
        if lines:  # conta indisponível ou erro de leitura: mantém o item
            self._say(reason, *lines, "Item mantido na fila; tente de novo quando a conta estiver pronta.")
            self._set_busy(False)
            return
        chats = [c for c in chats if c.title == old.ref.title]
        if not chats:
            self._remove(old)
            self._say(reason, "A conversa não está mais não lida; saiu da fila.")
            self._set_busy(False)
            return
        self._say(reason, "Refazendo a triagem desta conversa…")

        def done(items):
            if not any(i is old for i in self.items):
                self._set_busy(False)
                return
            new = list(items)
            for n in new:
                if not n.others:
                    n.others = list(old.others)
            k = next(k for k, i in enumerate(self.items) if i is old)
            self.items[k:k + 1] = new
            was_current = self.current is old
            if was_current:
                self.current, self.prepared = None, None
            self.refresh()
            self._render_detail(set_text=True)
            self._set_busy(False)
            if reopen and was_current and new:
                if self.sequence and new[0].group != "simples":
                    self.sequence = False
                self._select(new[0])
                if isinstance(self.prepared, Prepared):
                    self._say(reason, "Seu texto anterior foi substituído porque a conversa mudou; "
                                      "revise a nova sugestão.", self.status.text())
                return
            if was_current and self.sequence:
                self.sequence = False
                self._say(reason, "Sugestão refeita; clique no item para revisar.",
                          "Sequência interrompida; clique em Responder em sequência para continuar.")
                return
            self._say(reason, "Sugestão refeita; clique no item para revisar.")

        def failed(msg):
            self._say(reason, f"Erro na triagem: {msg}", "Item mantido na fila.")
            self._set_busy(False)

        self._run_job((chats, self.personal, self.knowledge), done, failed)

    # ---------- item atual ----------
    def _on_tree_current(self, cur: QTreeWidgetItem | None, _prev=None) -> None:
        key = self.queue.key_of(cur)
        item = next((i for i in self.items if id(i) == key), None)
        if item is None or self.busy or (item is self.current and self.prepared is not None):
            return
        if self.sequence and item.group != "simples":
            self.sequence = False
        self._just_opened = item
        self._open(item)

    def _on_tree_clicked(self, cur: QTreeWidgetItem | None, _col=0) -> None:
        """Clique no item atual sem preparo válido (ex.: recusado) reabre a conversa."""
        key = self.queue.key_of(cur)
        just, self._just_opened = self._just_opened, None
        item = self.current
        if (item is None or id(item) != key or item is just or self.busy
                or self.prepared is not None or item.personal):
            return
        self._open(item)

    def _select(self, item: TriageItem) -> None:
        self.queue.select_silently(item)
        self._open(item)

    def _open(self, item: TriageItem) -> None:
        self.leave_current()
        self.current, self.prepared = item, None
        self._show_account(item.ref.account)
        self._say("")
        self._render_detail(set_text=True)
        if item.personal:  # contato pessoal: não abre a conversa
            return
        self._set_busy(True)
        retriage_reason = None
        try:
            try:
                res = self._prepare(item, self.bridges, self.personal, self.disclaimers,
                                    self.knowledge, self._today())
            except BridgeError as e:
                res = Refused(f"erro de comunicação com o WhatsApp: {e}")
            except Exception as e:  # noqa: BLE001 - mensagem legível, sem conteúdo de conversa
                # a conversa pode ter sido aberta antes do erro: remarca ao sair dela
                self._opened_unsent = True
                res = Refused(f"erro inesperado ao preparar ({type(e).__name__}); responda manualmente")
            if self.current is not item:  # trocou de item durante a espera (fila desabilitada)
                return
            if isinstance(res, Refused):
                # Em sequência, uma recusa não interrompe: "Pular" segue para o próximo.
                reason = f"Não preparado: {res.reason}"
                self._render_detail(set_text=True)
                self._say(reason, "Clique Pular para seguir para o próximo." if self.sequence else "")
                if res.retriage:
                    retriage_reason = reason
                return
            self.prepared = res
            self._opened_unsent = True
            self._render_detail(set_text=True)
            if item.group == "manual":
                self._say("Conversa aberta — se não responder agora, clique Pular para manter como não lida.")
        finally:
            if retriage_reason is None:
                self._set_busy(False)
            else:
                self._retriage(item, retriage_reason)

    def _next_in_sequence(self) -> TriageItem | None:
        simples = [i for i in self.items if i.group == "simples"]
        k = next((k for k, i in enumerate(simples) if i is self.current), None)
        return simples[k + 1] if k is not None and k + 1 < len(simples) else None

    def _advance(self, nxt: TriageItem | None) -> None:
        if self.sequence and nxt is not None:
            self.refresh()  # tira da árvore o item enviado e atualiza as contagens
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
        retriage_reason = None
        # enviado: fica lida; recusado: send_flow já remarcou como não lida
        self._opened_unsent = False
        try:
            res = self._send(prepared, text, item, self.bridges, self.disclaimers, self._today())
            if isinstance(res, Refused):
                self._say(f"Não enviado: {res.reason}")
                if res.retriage:
                    retriage_reason = f"Não enviado: {res.reason}"
                return
            notes = self._close_others(item, self.bridges, prepared.phone)
        finally:
            if retriage_reason is None:
                self._set_busy(False)
            else:
                self._retriage(item, retriage_reason, reopen=True)
        self.items = [i for i in self.items if i is not item]
        self._say("Enviado.", *notes)
        self._advance(nxt)

    def skip_current(self) -> None:
        if self.busy or self.current is None:
            return
        item, nxt = self.current, self._next_in_sequence()
        self._opened_unsent = False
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
        self._opened_unsent = False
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

    def toggle_personal(self) -> None:
        if self.current is not None and self.current.personal:
            self.unmark_personal()
        else:
            self.mark_personal()

    def unmark_personal(self) -> None:
        """Desfaz "Marcar como pessoal": tira o contato da lista e refaz a triagem da conversa."""
        it = self.current
        if self.busy or it is None or not it.personal:
            return
        for ref in [it.ref, *it.others]:
            self.personal.remove(ref.title, None)
        it.personal, it.summary = False, ""
        self.prepared = None
        if self.sequence:
            self.sequence = False
        self._set_busy(True)
        self._retriage(it, "Desmarcado como pessoal.")

    def flush_notes(self) -> None:
        """Grava o bloco de notas já (chamado ao fechar a janela)."""
        self.notes.flush()

    def insert_urgency(self) -> None:
        if self._editable():
            self.editor.insertPlainText(self.knowledge.urgency_places)

    def edit_answers(self) -> None:
        self._open_url(QUrl.fromLocalFile(str(self.knowledge.path)))
