"""Área do item: destinatário, resumo, nota em destaque e texto final editável."""
from PyQt6.QtWidgets import QLabel, QPlainTextEdit, QVBoxLayout, QWidget

from zapzap_claude.models import TriageItem


class ItemView(QWidget):
    def __init__(self):
        super().__init__()
        self.recipient = QLabel()
        self.summary_label = QLabel()
        self.summary_label.setWordWrap(True)
        self.note_label = QLabel()
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color: #b00020; font-weight: bold;")
        self.editor = QPlainTextEdit()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        for w in (self.recipient, self.summary_label, self.note_label):
            lay.addWidget(w)
        lay.addWidget(self.editor, 1)

    def show_item(self, it: TriageItem | None, account_name: str, text: str | None, keep: bool) -> None:
        """`text` None = editor somente leitura e vazio; senão editável com `text` (keep: mantém o atual)."""
        if it is None or it.personal:
            self.recipient.setText("")
            self.summary_label.setText("pessoal" if it is not None else "")
            self.note_label.setText("")
        else:
            self.recipient.setText(f"Para: {it.ref.title} · {account_name}")
            self.summary_label.setText(f"Resumo: {it.summary}" + (f"\nMotivo: {it.reason}" if it.reason else ""))
            self.note_label.setText(it.note)
        self.editor.setReadOnly(text is None)
        if text is None:
            self.editor.setPlainText("")
        elif not keep:
            self.editor.setPlainText(text)
