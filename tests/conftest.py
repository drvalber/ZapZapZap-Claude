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


@pytest.fixture
def bridge(qtbot):
    view = QWebEngineView()
    page = QWebEnginePage(view)
    view.setPage(page)
    qtbot.addWidget(view)
    b = WABridge(page)  # injeta bridge.js antes do carregamento
    b.wait_js = _make_wait_js(page)
    with qtbot.waitSignal(page.loadFinished, timeout=15000):
        view.load(QUrl.fromLocalFile(str(FIXTURE)))
    yield b
