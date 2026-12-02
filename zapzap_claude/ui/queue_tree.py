"""Árvore da fila única: seções Aulas e contratos → Simples → Rascunho → Manual com contagem.
A seção de aulas só aparece quando tem algum item."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem

from zapzap_claude.models import TriageItem

GROUPS = ("aulas", "simples", "rascunho", "manual")
GROUP_TITLES = {"aulas": "Aulas e contratos", "simples": "Simples", "rascunho": "Rascunho", "manual": "Manual"}


def item_label(item: TriageItem) -> str:
    accounts = " + ".join(f"C{r.account + 1}" for r in [item.ref, *item.others])
    return f"{item.ref.title} · {accounts} — {item.summary}"


class QueueTree(QTreeWidget):
    def __init__(self):
        super().__init__()
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self._rows: dict[int, QTreeWidgetItem] = {}

    def row_for(self, item: TriageItem) -> QTreeWidgetItem:
        return self._rows[id(item)]

    @staticmethod
    def key_of(row: QTreeWidgetItem | None):
        return row.data(0, Qt.ItemDataRole.UserRole) if row is not None else None

    def rebuild(self, items: list[TriageItem], current: TriageItem | None) -> None:
        """Reconstrói sem emitir sinais, mantendo `current` selecionado."""
        self.blockSignals(True)
        self.clear()
        self._rows = {}
        bold = QFont()
        bold.setBold(True)
        for g in GROUPS:
            members = [i for i in items if i.group == g]
            if g == "aulas" and not members:
                continue
            sec = QTreeWidgetItem([f"{GROUP_TITLES[g]} ({len(members)})"])
            sec.setFlags(Qt.ItemFlag.ItemIsEnabled)
            sec.setFont(0, bold)
            self.addTopLevelItem(sec)
            for it in members:
                row = QTreeWidgetItem([item_label(it)])
                row.setData(0, Qt.ItemDataRole.UserRole, id(it))
                if it.note:
                    row.setFont(0, bold)
                    row.setToolTip(0, it.note)
                sec.addChild(row)
                self._rows[id(it)] = row
            sec.setExpanded(True)
        if current is not None and id(current) in self._rows:
            self.setCurrentItem(self._rows[id(current)])
        self.blockSignals(False)

    def select_silently(self, item: TriageItem | None) -> None:
        self.blockSignals(True)
        self.setCurrentItem(self._rows[id(item)] if item is not None else None)
        self.blockSignals(False)
