import sys

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QApplication

from zapzap_claude.paths import APP_NAME, data_dir
from zapzap_claude.ui.main_window import MainWindow  # importa QtWebEngine antes do QApplication


def main() -> int:
    QCoreApplication.setOrganizationName("")
    QCoreApplication.setApplicationName(APP_NAME)
    app = QApplication(sys.argv)
    window = MainWindow(data_dir())
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
