from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QInputDialog, QMainWindow, QSplitter, QTabBar, QTabWidget, QWidget

from zapzap_claude.store import AppConfig
from zapzap_claude.wa.account import AccountView

N_ACCOUNTS = 3


class _RenameTabBar(QTabBar):
    def __init__(self, on_rename):
        super().__init__()
        self._on_rename = on_rename

    def mouseDoubleClickEvent(self, e):
        i = self.tabAt(e.position().toPoint())
        if i >= 0:
            self._on_rename(i)
        else:
            super().mouseDoubleClickEvent(e)


class MainWindow(QMainWindow):
    def __init__(self, base: Path, panel: QWidget | None = None, load: bool = True):
        super().__init__()
        self.setWindowTitle("ZapZap Claude")
        self.resize(1400, 860)
        self.config = AppConfig(base)
        self.tabs = QTabWidget()
        self.tabs.setTabBar(_RenameTabBar(self.rename_account))
        self.accounts = [AccountView(i, base, load=load) for i in range(N_ACCOUNTS)]
        for acc, name in zip(self.accounts, self.config.account_names):
            self.tabs.addTab(acc, name)
        self.panel = panel if panel is not None else QWidget()
        self._split = QSplitter(Qt.Orientation.Horizontal)
        self._split.addWidget(self.tabs)
        self._split.addWidget(self.panel)
        self._split.setStretchFactor(0, 3)
        self._split.setStretchFactor(1, 1)
        self.setCentralWidget(self._split)

    def set_panel(self, panel: QWidget) -> None:
        """Troca o painel lateral (o Painel do Claude precisa das contas, criadas aqui)."""
        old = self._split.replaceWidget(1, panel)
        if old is not None and old is not panel:
            old.deleteLater()
        self.panel = panel

    def closeEvent(self, e) -> None:
        """Ao fechar, a conversa aberta pelo app e não enviada volta a ficar não lida."""
        leave = getattr(self.panel, "leave_current", None)
        if leave is not None:
            try:
                leave()
            except Exception:  # noqa: BLE001 - fechar a janela nunca deve falhar
                pass
        super().closeEvent(e)

    def show_account(self, i: int) -> None:
        self.tabs.setCurrentIndex(i)

    def rename_account(self, i: int) -> None:
        name, ok = QInputDialog.getText(
            self, "Renomear conta", "Nome da conta:", text=self.tabs.tabText(i)
        )
        name = name.strip()
        if ok and name:
            self.config.set_account_name(i, name)
            self.tabs.setTabText(i, name)
