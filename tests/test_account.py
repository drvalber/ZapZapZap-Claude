from PyQt6.QtWidgets import QWidget

from zapzap_claude.store import AppConfig
from zapzap_claude.ui.main_window import MainWindow
from zapzap_claude.wa.account import AccountView
from zapzap_claude.wa.bridge import WABridge


def test_profiles_are_isolated_and_persistent(qtbot, tmp_path):
    a, b = AccountView(0, tmp_path, load=False), AccountView(1, tmp_path, load=False)
    qtbot.addWidget(a)
    qtbot.addWidget(b)
    assert a.page().profile().storageName() != b.page().profile().storageName()
    assert not a.page().profile().isOffTheRecord()
    assert str(tmp_path) in a.page().profile().persistentStoragePath()
    assert str(tmp_path) in a.page().profile().cachePath()
    assert isinstance(a.bridge, WABridge)
    assert "Chrome/" in a.page().profile().httpUserAgent()


def test_main_window_tabs_and_rename(qtbot, tmp_path, monkeypatch):
    panel = QWidget()
    w = MainWindow(tmp_path, panel=panel, load=False)
    qtbot.addWidget(w)
    assert len(w.accounts) == 3
    assert w.tabs.count() == 3
    assert w.tabs.tabText(0) == "Conta 1"
    assert w.panel is panel
    w.show_account(2)
    assert w.tabs.currentIndex() == 2
    monkeypatch.setattr(
        "zapzap_claude.ui.main_window.QInputDialog.getText",
        lambda *a, **k: ("Clínica", True),
    )
    w.rename_account(1)
    assert w.tabs.tabText(1) == "Clínica"
    assert AppConfig(tmp_path).account_names[1] == "Clínica"
