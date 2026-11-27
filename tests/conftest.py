import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")

import pytest
from PyQt6.QtCore import QEventLoop, QTimer, QUrl
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView

from zapzap_claude.wa.bridge import WABridge

FIXTURE = Path(__file__).parent / "fixtures" / "wa_fixture.html"


def _make_wait_js(page):
    def wait_js(expr: str, timeout_ms: int = 5000):
        """Helper de teste: avalia JS sincrono arbitrario na pagina (fora da API de producao)."""
        loop = QEventLoop()
        box = {}

        def done(value):
            box["v"] = value
            loop.quit()

        page.runJavaScript(expr, done)
        QTimer.singleShot(timeout_ms, loop.quit)
        loop.exec()
        assert "v" in box, "wait_js timeout"
        return box["v"]

    return wait_js


def _make_bridge(qtbot, query: str = ""):
    view = QWebEngineView()
    page = QWebEnginePage(view)
    view.setPage(page)
    qtbot.addWidget(view)
    b = WABridge(page)  # injeta bridge.js antes do carregamento
    b.view = view  # mantem a view viva
    view.resize(900, 600)
    view.show()  # sem pagina visivel o Chromium nao dispara eventos de scroll
    b.wait_js = _make_wait_js(page)
    url = QUrl.fromLocalFile(str(FIXTURE))
    url.setQuery(query)
    with qtbot.waitSignal(page.loadFinished, timeout=15000):
        view.load(url)
    return b


@pytest.fixture
def bridge(qtbot):
    return _make_bridge(qtbot)


@pytest.fixture
def bridge_dup(qtbot):
    """Fixture com dois contatos homonimos nao lidos ('Carlos')."""
    return _make_bridge(qtbot, "dup")


@pytest.fixture
def bridge_async(qtbot):
    """Fixture em que as mensagens antigas ficam no DOM por 300ms depois de trocar o cabecalho."""
    return _make_bridge(qtbot, "async")


@pytest.fixture
def bridge_novo(qtbot):
    """Fixture no formato atual do WhatsApp Web (svg title, data-testid, grupo sem icone)."""
    return _make_bridge(qtbot, "novo")
