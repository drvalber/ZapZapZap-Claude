"""Ponte Python <-> bridge.js. Chamadas assincronas por id (runJavaScript nao espera Promises)."""
import itertools
import json
import logging
import time
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QEventLoop, QObject, QTimer
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineScript

log = logging.getLogger(__name__)

BRIDGE_JS = Path(__file__).with_name("bridge.js")
POLL_MS = 40
# Operações que percorrem a lista lateral inteira (listUnread, titleCount, openChat, markUnread).
SCAN_TIMEOUT_MS = 60000
_ids = itertools.count(1)


class BridgeError(Exception):
    pass


class WABridge(QObject):
    def __init__(self, page: QWebEnginePage):
        super().__init__(page)
        self._page = page
        script = QWebEngineScript()
        script.setName("zapzap-claude-bridge")
        script.setSourceCode(BRIDGE_JS.read_text(encoding="utf-8"))
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        page.scripts().insert(script)

    def call(
        self,
        fn: str,
        *args: Any,
        callback: Callable[[Any], None],
        errback: Callable[[BridgeError], None] | None = None,
        timeout_ms: int = 15000,
    ) -> None:
        """Chama window.__zzc[fn](*args); entrega o resultado em callback (erros em errback)."""
        call_id = f"c{next(_ids)}"
        script = (
            "(function(){var R=(window.__zzc_results=window.__zzc_results||{});"
            "var P=(window.__zzc_pending=window.__zzc_pending||{});"
            f"var id={json.dumps(call_id)};P[id]=1;"
            f"Promise.resolve().then(function(){{return window.__zzc[{json.dumps(fn)}]"
            f"(...{json.dumps(list(args))});}})"
            ".then(function(v){if(P[id])R[id]={ok:true,v:JSON.stringify(v===undefined?null:v)};},"
            "function(e){if(P[id])R[id]={ok:false,e:String(e)};});})()"
        )
        self._page.runJavaScript(script)
        poll = (
            f"(function(){{var R=window.__zzc_results||{{}};var r=R[{json.dumps(call_id)}];"
            f"if(r){{delete R[{json.dumps(call_id)}];delete window.__zzc_pending[{json.dumps(call_id)}];}}"
            "return r||null;})()"
        )
        timer = QTimer(self)
        deadline = time.monotonic() + timeout_ms / 1000
        state = {"done": False}

        def finish(err: BridgeError | None, value: Any = None) -> None:
            state["done"] = True
            timer.stop()
            timer.deleteLater()
            if err is None:
                callback(value)
            elif errback is not None:
                errback(err)
            else:
                log.error("bridge.%s falhou: %s", fn, err)

        def on_result(r: Any) -> None:
            if state["done"] or r is None:
                return
            if r.get("ok"):
                finish(None, json.loads(r["v"]))
            else:
                finish(BridgeError(f"{fn}: {r.get('e')}"))

        def tick() -> None:
            if state["done"]:
                return
            if time.monotonic() >= deadline:
                # descarta resultados tardios dessa chamada
                self._page.runJavaScript(
                    f"(function(){{var id={json.dumps(call_id)};"
                    "if(window.__zzc_pending)delete window.__zzc_pending[id];"
                    "if(window.__zzc_results)delete window.__zzc_results[id];})()"
                )
                finish(BridgeError(f"{fn}: timeout"))
                return
            self._page.runJavaScript(poll, on_result)

        timer.timeout.connect(tick)
        timer.start(POLL_MS)

    def wait(self, fn: str, *args: Any, timeout_ms: int = 15000) -> Any:
        """Versao bloqueante (QEventLoop) de call(). Levanta BridgeError em erro JS ou timeout."""
        loop = QEventLoop()
        box: dict[str, Any] = {}

        def ok(v: Any) -> None:
            box["v"] = v
            loop.quit()

        def err(e: BridgeError) -> None:
            box["e"] = e
            loop.quit()

        self.call(fn, *args, callback=ok, errback=err, timeout_ms=timeout_ms)
        if not box:
            loop.exec()
        if "e" in box:
            raise box["e"]
        return box["v"]
