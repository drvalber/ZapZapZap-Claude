from pathlib import Path

from PyQt6.QtCore import QCoreApplication, QStandardPaths

APP_NAME = "ZapZapClaude"


def data_dir() -> Path:
    if not QCoreApplication.applicationName():
        QCoreApplication.setApplicationName(APP_NAME)
    loc = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    path = Path(loc)
    path.mkdir(parents=True, exist_ok=True)
    return path
