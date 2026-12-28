import sys
import traceback

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QApplication, QMessageBox

from zapzap_claude.paths import APP_NAME, data_dir
from zapzap_claude.ui.main_window import MainWindow  # importa QtWebEngine antes do QApplication
from zapzap_claude.ui.panel import Panel


def excepthook(exc_type, exc, tb) -> None:
    """Mostra o erro sem fechar o app. Nunca exibe a mensagem da exceção (pode conter conteúdo)."""
    frames = "".join(f"  {f.filename}:{f.lineno} em {f.name}\n" for f in traceback.extract_tb(tb))
    sys.stderr.write(f"Erro inesperado: {exc_type.__name__}\n{frames}")
    QMessageBox.critical(
        None, "Erro inesperado",
        f"Ocorreu um erro inesperado ({exc_type.__name__}). O aplicativo continua aberto; "
        "confira a conversa no WhatsApp antes de tentar de novo.",
    )


def main() -> int:
    QCoreApplication.setOrganizationName("")
    QCoreApplication.setApplicationName(APP_NAME)
    app = QApplication(sys.argv)
    # identificador da janela (app_id no Wayland): liga a janela ao atalho
    # zapzap-claude.desktop no dock/menu, em vez de aparecer como "python"
    app.setDesktopFileName("zapzap-claude")
    sys.excepthook = excepthook
    base = data_dir()
    window = MainWindow(base)
    window.set_panel(Panel(base, [a.bridge for a in window.accounts], show_account=window.show_account))
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
