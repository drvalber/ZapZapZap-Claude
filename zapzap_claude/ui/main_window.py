from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QInputDialog, QMainWindow, QMenu, QSplitter, QStackedLayout, QStackedWidget, QTabBar, QTabWidget, QWidget,
)

from zapzap_claude.store import AppConfig
from zapzap_claude.wa.account import AccountView

N_ACCOUNTS = 3
WHATSAPP_MIN_WIDTH = 640   # abaixo disso o WhatsApp Web não desenha as mensagens
PANEL_MIN_WIDTH = 300
PANEL_MAX_WIDTH = 480


SILENCED_MARK = "🔕 "


class _RenameTabBar(QTabBar):
    """Dois cliques renomeia; botão direito abre o menu da conta (silenciar)."""

    def __init__(self, on_rename, on_menu=None):
        super().__init__()
        self._on_rename = on_rename
        self._on_menu = on_menu

    def contextMenuEvent(self, e):
        i = self.tabAt(e.pos())
        if i >= 0 and self._on_menu is not None:
            self._on_menu(i, e.globalPos())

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
        self.tabs.setTabBar(_RenameTabBar(self.rename_account, self._account_menu))
        silenced = set(self.config.silenced_accounts)
        self.accounts = [AccountView(i, base, load=load, silenced=i in silenced) for i in range(N_ACCOUNTS)]
        for i, acc in enumerate(self.accounts):
            self.tabs.addTab(acc, "")
            self._update_tab(i)
            acc.downloadFinished.connect(self._on_download_finished)
        # As 3 contas ficam empilhadas e todas "visíveis"; a escolhida fica por cima. Numa aba
        # comum as de trás ficariam escondidas, e o Chromium congela o desenho e desacelera os
        # temporizadores delas: a triagem só conseguia ler a conta em tela.
        self.tabs.findChild(QStackedWidget).layout().setStackingMode(
            QStackedLayout.StackingMode.StackAll)
        self.panel = panel if panel is not None else QWidget()
        self._split = QSplitter(Qt.Orientation.Horizontal)
        self._split.addWidget(self.tabs)
        self._split.addWidget(self.panel)
        self.tabs.setMinimumWidth(WHATSAPP_MIN_WIDTH)
        self._split.setCollapsible(0, False)
        self.setCentralWidget(self._split)
        self._layout_split()

    def _layout_split(self) -> None:
        """WhatsApp fica com a maior parte da largura; o painel, uma coluna lateral.
        (Sem isso o painel podia empurrar o WhatsApp para ~120 px e ele não desenhava as mensagens.)"""
        # nunca mais estreito do que os botões do painel precisam (depende da fonte do sistema)
        need = max(PANEL_MIN_WIDTH, self.panel.minimumSizeHint().width())
        self.panel.setMinimumWidth(need)
        self.panel.setMaximumWidth(max(PANEL_MAX_WIDTH, need))
        self._split.setStretchFactor(0, 1)
        self._split.setStretchFactor(1, 0)
        total = max(self.width(), WHATSAPP_MIN_WIDTH + PANEL_MIN_WIDTH)
        side = min(self.panel.maximumWidth(), max(self.panel.minimumWidth(), total // 4))
        self._split.setSizes([total - side, side])

    def set_panel(self, panel: QWidget) -> None:
        """Troca o painel lateral (o Painel do Claude precisa das contas, criadas aqui)."""
        old = self._split.replaceWidget(1, panel)
        if old is not None and old is not panel:
            old.deleteLater()
        self.panel = panel
        self._layout_split()

    def closeEvent(self, e) -> None:
        """Ao fechar, a conversa aberta pelo app e não enviada volta a ficar não lida."""
        flush = getattr(self.panel, "flush_notes", None)
        if flush is not None:
            try:
                flush()
            except OSError:  # disco cheio etc.: não impede fechar
                pass
        leave = getattr(self.panel, "leave_current", None)
        if leave is not None:
            try:
                leave()
            except Exception:  # noqa: BLE001 - fechar a janela nunca deve falhar
                pass
        super().closeEvent(e)

    def _on_download_finished(self, path: str, ok: bool) -> None:
        """Aviso na barra de status: foto/vídeo baixado do WhatsApp foi salvo (ou não)."""
        if ok:
            self.statusBar().showMessage(f"Salvo em {path}", 8000)
        else:
            self.statusBar().showMessage(f"Não foi possível salvar {Path(path).name}", 8000)

    def show_account(self, i: int) -> None:
        self.tabs.setCurrentIndex(i)

    def _update_tab(self, i: int) -> None:
        acc = self.accounts[i]
        mark = SILENCED_MARK if acc.silenced else ""
        self.tabs.setTabText(i, mark + self.config.account_names[i])
        self.tabs.setTabToolTip(i, "Notificações sem som (botão direito para reativar)" if acc.silenced
                                else "Dois cliques renomeia; botão direito silencia as notificações")

    def toggle_silenced(self, i: int) -> None:
        on = not self.accounts[i].silenced
        self.accounts[i].set_silenced(on)
        self.config.set_silenced(i, on)
        self._update_tab(i)
        name = self.config.account_names[i]
        self.statusBar().showMessage(f"{name}: notificações {'sem som' if on else 'com som'}", 5000)

    def _account_menu(self, i: int, pos) -> None:
        menu = QMenu(self)
        label = "Reativar som das notificações" if self.accounts[i].silenced else "Silenciar notificações"
        menu.addAction(label, lambda: self.toggle_silenced(i))
        menu.addAction("Renomear…", lambda: self.rename_account(i))
        menu.exec(pos)

    def rename_account(self, i: int) -> None:
        name, ok = QInputDialog.getText(
            self, "Renomear conta", "Nome da conta:", text=self.config.account_names[i]
        )
        name = name.strip()
        if ok and name:
            self.config.set_account_name(i, name)
            self._update_tab(i)
