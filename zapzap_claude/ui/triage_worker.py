"""Roda a triagem (subprocesso do Claude) fora da thread da interface.

Só a função de triagem roda aqui; nenhuma chamada à ponte do WhatsApp (QtWebEngine não é thread-safe).
"""
from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from zapzap_claude.claude_client import ClaudeError


class TriageSignals(QObject):
    done = pyqtSignal(object)  # list[TriageItem]
    failed = pyqtSignal(str)


class TriageJob(QRunnable):
    def __init__(self, fn, *args):
        super().__init__()
        self.signals = TriageSignals()  # criado na thread da interface: entrega via fila de eventos
        self._fn, self._args = fn, args

    def run(self) -> None:
        try:
            result = self._fn(*self._args)
        except ClaudeError as e:
            self.signals.failed.emit(str(e))
        except Exception as e:  # noqa: BLE001 - qualquer falha vira mensagem, sem conteúdo de conversa
            self.signals.failed.emit(f"erro inesperado na triagem ({type(e).__name__})")
        else:
            self.signals.done.emit(result)
