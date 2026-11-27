import sys

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QApplication

from zapzap_claude.paths import APP_NAME, data_dir
from zapzap_claude.ui.main_window import MainWindow  # importa QtWebEngine antes do QApplication
from zapzap_claude.ui.panel import Panel


def main() -> int:
    QCoreApplication.setOrganizationName("")
    QCoreApplication.setApplicationName(APP_NAME)
    app = QApplication(sys.argv)
    base = data_dir()
    window = MainWindow(base)
    window.set_panel(Panel(base, [a.bridge for a in window.accounts], show_account=window.show_account))
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
