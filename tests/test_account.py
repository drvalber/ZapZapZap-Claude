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


def test_panel_buttons_fit_at_min_width(qtbot, tmp_path):
    from zapzap_claude.ui.panel import Panel

    class B:
        def wait(self, fn, *a, **k):
            return "ready" if fn == "state" else []

    w = MainWindow(tmp_path, panel=QWidget(), load=False)
    qtbot.addWidget(w)
    p = Panel(tmp_path, [B(), B(), B()])
    w.set_panel(p)
    w.resize(800, 700)  # janela estreita: o painel fica na largura mínima
    w.show()
    qtbot.waitExposed(w)
    p.personal_btn.setText("Desmarcar como pessoal")  # o texto mais longo que o botão assume
    w.set_panel(p)
    qtbot.wait(50)
    for b in (p.triage_btn, p.sequence_btn, p.edit_btn, p.send_btn, p.skip_btn,
              p.move_btn, p.personal_btn, p.urgency_btn):
        assert b.width() >= b.minimumSizeHint().width(), b.text()
        assert b.toolTip()
        assert b.geometry().right() <= p.width(), b.text()


def test_background_accounts_stay_active(qtbot, tmp_path):
    """A triagem lê as 3 contas: as que não estão em tela não podem ficar 'escondidas'
    (o Chromium congela o desenho e desacelera os temporizadores de páginas escondidas)."""
    from PyQt6.QtCore import QUrl

    w = MainWindow(tmp_path, panel=QWidget(), load=False)
    qtbot.addWidget(w)
    w.resize(1200, 800)
    w.show()
    qtbot.waitExposed(w)
    for a in w.accounts:
        with qtbot.waitSignal(a.page().loadFinished, timeout=10000):
            a.setHtml("<html><body>x</body></html>", QUrl("https://web.whatsapp.com/"))
    w.show_account(0)
    qtbot.wait(300)
    for a in w.accounts:
        with qtbot.waitCallback() as cb:
            a.page().runJavaScript("document.visibilityState", cb)
        assert cb.args == ["visible"]
    # a conta escolhida continua sendo a que aparece por cima
    w.show_account(2)
    assert w.tabs.currentWidget() is w.accounts[2]
    assert w.accounts[2].isVisible()


def _play_state(qtbot, v, src):
    """Toca um <audio> com `src` e devolve se ele saiu de pausa (play() tira de pausa na hora)."""
    out = []
    js = f"(function(){{var a=new Audio({src!r}); a.play().catch(function(){{}}); return !a.paused;}})()"
    v.page().runJavaScript(js, out.append)
    qtbot.waitUntil(lambda: bool(out), timeout=5000)
    return out[0]


def _load_blank(qtbot, v):
    from PyQt6.QtCore import QUrl
    from PyQt6.QtWebEngineCore import QWebEngineSettings
    # no teste não há clique do usuário; sem isso o Chromium recusa qualquer play()
    v.page().settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
    with qtbot.waitSignal(v.page().loadFinished, timeout=10000):
        v.setHtml("<html><body></body></html>", QUrl("https://web.whatsapp.com/"))


def test_silenced_account_skips_notification_sound_but_plays_voice_notes(qtbot, tmp_path):
    v = AccountView(0, tmp_path, load=False, silenced=True)
    qtbot.addWidget(v)
    _load_blank(qtbot, v)
    assert _play_state(qtbot, v, "https://web.whatsapp.com/notification.mp3") is False
    assert _play_state(qtbot, v, "blob:https://web.whatsapp.com/abc") is True  # áudio de voz
    v.set_silenced(False)  # vale na hora, sem recarregar
    assert _play_state(qtbot, v, "https://web.whatsapp.com/notification.mp3") is True
    v.set_silenced(True)
    _load_blank(qtbot, v)  # e continua valendo depois de recarregar a página
    assert _play_state(qtbot, v, "https://web.whatsapp.com/notification.mp3") is False


def test_account_with_sound_plays_notification(qtbot, tmp_path):
    v = AccountView(0, tmp_path, load=False)
    qtbot.addWidget(v)
    _load_blank(qtbot, v)
    assert v.silenced is False
    assert _play_state(qtbot, v, "https://web.whatsapp.com/notification.mp3") is True


def test_toggle_silence_from_window_is_saved_and_shown(qtbot, tmp_path):
    w = MainWindow(tmp_path, panel=QWidget(), load=False)
    qtbot.addWidget(w)
    w.toggle_silenced(1)
    assert w.accounts[1].silenced and not w.accounts[0].silenced
    assert w.tabs.tabText(1) == "🔕 Conta 2" and w.tabs.tabText(0) == "Conta 1"
    assert AppConfig(tmp_path).silenced_accounts == [1]
    w2 = MainWindow(tmp_path, panel=QWidget(), load=False)  # reabrir o app mantém
    qtbot.addWidget(w2)
    assert w2.accounts[1].silenced and w2.tabs.tabText(1) == "🔕 Conta 2"
    w2.toggle_silenced(1)
    assert not w2.accounts[1].silenced and w2.tabs.tabText(1) == "Conta 2"
    assert AppConfig(tmp_path).silenced_accounts == []


def test_rename_keeps_silenced_marker(qtbot, tmp_path, monkeypatch):
    w = MainWindow(tmp_path, panel=QWidget(), load=False)
    qtbot.addWidget(w)
    w.toggle_silenced(2)
    seen = []
    monkeypatch.setattr("zapzap_claude.ui.main_window.QInputDialog.getText",
                        lambda *a, **k: seen.append(k.get("text")) or ("Clínica", True))
    w.rename_account(2)
    assert seen == ["Conta 3"]  # o diálogo mostra o nome sem o 🔕
    assert w.tabs.tabText(2) == "🔕 Clínica"
    assert AppConfig(tmp_path).account_names[2] == "Clínica"
