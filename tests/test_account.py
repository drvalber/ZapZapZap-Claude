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


def test_links_open_in_system_browser(qtbot, tmp_path, monkeypatch):
    from PyQt6.QtCore import QUrl
    from PyQt6.QtWebEngineCore import QWebEnginePage
    from zapzap_claude.wa import account

    opened = []
    monkeypatch.setattr(account.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()) or True)
    v = AccountView(0, tmp_path, load=False)
    qtbot.addWidget(v)
    page = v.page()
    link = QWebEnginePage.NavigationType.NavigationTypeLinkClicked
    # target=_blank: nova "janela" descartavel repassa a URL ao navegador
    popup = page.createWindow(QWebEnginePage.WebWindowType.WebBrowserTab)
    assert popup.acceptNavigationRequest(QUrl("https://example.com/a"), link, True) is False
    # clique que sairia do WhatsApp na propria aba
    assert page.acceptNavigationRequest(QUrl("https://example.org/b"), link, True) is False
    # esquema perigoso nunca e repassado
    assert account.open_external(QUrl("file:///etc/passwd")) is False
    assert opened == ["https://example.com/a", "https://example.org/b"]
    # navegacao do proprio WhatsApp segue normal
    assert account.is_whatsapp(QUrl("https://web.whatsapp.com/"))


def test_download_is_saved_and_reported(qtbot, tmp_path):
    from PyQt6.QtCore import QUrl

    v = AccountView(0, tmp_path, load=False)
    qtbot.addWidget(v)
    v.download_dir = str(tmp_path / "baixados")
    with qtbot.waitSignal(v.page().loadFinished, timeout=10000):
        v.setHtml("<html><body></body></html>", QUrl("https://web.whatsapp.com/"))
    js = ("const b=new Blob([new Uint8Array([1,2,3])],{type:'image/jpeg'});"
          "const a=document.createElement('a');a.href=URL.createObjectURL(b);"
          "a.download='foto.jpg';document.body.appendChild(a);a.click();")
    with qtbot.waitSignal(v.downloadFinished, timeout=10000) as sig:
        v.page().runJavaScript(js)
    path, ok = sig.args
    assert ok is True
    assert path == str(tmp_path / "baixados" / "foto.jpg")
    assert (tmp_path / "baixados" / "foto.jpg").read_bytes() == b"\x01\x02\x03"


def test_main_window_shows_saved_notice(qtbot, tmp_path):
    w = MainWindow(tmp_path, panel=QWidget(), load=False)
    qtbot.addWidget(w)
    w.accounts[1].downloadFinished.emit("/home/x/Downloads/foto.jpg", True)
    assert w.statusBar().currentMessage() == "Salvo em /home/x/Downloads/foto.jpg"
    w.accounts[0].downloadFinished.emit("/home/x/Downloads/video.mp4", False)
    assert w.statusBar().currentMessage() == "Não foi possível salvar video.mp4"
