"""Bloco de notas do painel, no estilo de um terminal antigo: lembretes e rascunhos longos.

Salva sozinho ~1 s depois de parar de digitar (e ao fechar). O texto nunca vai para log,
Claude ou WhatsApp.
"""
from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtWidgets import QPlainTextEdit

from zapzap_claude.store import NotesStore

SAVE_DELAY_MS = 1000
STYLE = """
QPlainTextEdit {
    background: #0a0a0a;
    color: #33ff66;
    selection-background-color: #33ff66;
    selection-color: #0a0a0a;
    border: 1px solid #1f5f2f;
    padding: 4px;
}
"""


class NotesView(QPlainTextEdit):
    def __init__(self, store: NotesStore):
        super().__init__()
        self._store = store
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setStyleSheet(STYLE)
        self.setPlaceholderText("> lembretes e rascunhos longos — salvos sozinhos")
        self.setCursorWidth(self.fontMetrics().horizontalAdvance("M"))  # cursor bloco
        self.setToolTip("Bloco de notas: fica só neste computador e é salvo sozinho.")
        self.setPlainText(store.load())
        self._dirty = False
        self._timer = QTimer(self, singleShot=True, interval=SAVE_DELAY_MS)
        self._timer.timeout.connect(self.flush)
        self.textChanged.connect(self._changed)

    def _changed(self) -> None:
        self._dirty = True
        self._timer.start()

    def flush(self) -> None:
        self._timer.stop()
        if self._dirty:
            self._store.save(self.toPlainText())
            self._dirty = False
