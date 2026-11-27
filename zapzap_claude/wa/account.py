"""Uma conta do WhatsApp Web: perfil persistente isolado + ponte JS."""
import sys
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QUrl
from PyQt6.QtWebEngineCore import (
    QWebEngineDownloadRequest,
    QWebEnginePage,
    QWebEnginePermission,
    QWebEngineProfile,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView

from zapzap_claude.wa.bridge import WABridge

WHATSAPP_URL = "https://web.whatsapp.com"
_CHROME = "Chrome/131.0.0.0"
_UA = {
    "linux": f"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) {_CHROME} Safari/537.36",
    "darwin": f"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) {_CHROME} Safari/537.36",
    "win32": f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) {_CHROME} Safari/537.36",
}


def user_agent() -> str:
    return _UA.get(sys.platform, _UA["linux"])


class AccountPage(QWebEnginePage):
    def __init__(self, profile: QWebEngineProfile, parent=None):
        super().__init__(profile, parent)
        self.permissionRequested.connect(self._on_permission)

    def _on_permission(self, perm: QWebEnginePermission) -> None:
        if (
            perm.permissionType() == QWebEnginePermission.PermissionType.Notifications
            and perm.origin().host() == "web.whatsapp.com"
        ):
            perm.grant()


class AccountView(QWebEngineView):
    def __init__(self, index: int, base: Path, load: bool = True, url: str = WHATSAPP_URL):
        super().__init__()
        name = f"conta{index + 1}"
        root = Path(base) / "perfis" / name
        (root / "cache").mkdir(parents=True, exist_ok=True)
        self.profile_ = QWebEngineProfile(name, self)
        self.profile_.setPersistentStoragePath(str(root / "storage"))
        self.profile_.setCachePath(str(root / "cache"))
        self.profile_.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
        )
        self.profile_.setHttpUserAgent(user_agent())
        self.profile_.downloadRequested.connect(self._on_download)
        page = AccountPage(self.profile_, self)
        self.setPage(page)
        self.bridge = WABridge(page)
        # O Qt exige que a pagina seja destruida antes do perfil; filhos sao
        # destruidos na ordem de criacao, entao o perfil vai para o fim da lista.
        self.profile_.setParent(None)
        self.profile_.setParent(self)
        if load:
            self.load(QUrl(url))

    @staticmethod
    def _on_download(req: QWebEngineDownloadRequest) -> None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        req.setDownloadDirectory(folder)
        req.accept()
