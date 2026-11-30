"""Uma conta do WhatsApp Web: perfil persistente isolado + ponte JS."""
import sys
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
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


EXTERNAL_SCHEMES = {"http", "https", "mailto", "tel"}


def open_external(url: QUrl) -> bool:
    """Abre o link no navegador padrao do sistema (so esquemas seguros)."""
    if url.scheme().lower() not in EXTERNAL_SCHEMES:
        return False
    return QDesktopServices.openUrl(url)


def is_whatsapp(url: QUrl) -> bool:
    host = url.host().lower()
    return host == "whatsapp.com" or host.endswith(".whatsapp.com")


class _ExternalLinkPage(QWebEnginePage):
    """Pagina descartavel para links com target=_blank: em vez de abrir uma
    janela nova (que o app nao tem), manda a URL para o navegador do sistema."""

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if not url.isEmpty() and url.scheme() != "about":
            open_external(url)
            self.deleteLater()
        return False


class AccountPage(QWebEnginePage):
    def __init__(self, profile: QWebEngineProfile, parent=None):
        super().__init__(profile, parent)
        self.permissionRequested.connect(self._on_permission)

    def createWindow(self, _type):
        return _ExternalLinkPage(self.profile(), self)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        # link clicado que sairia do WhatsApp: abre fora, a aba continua no WhatsApp
        if (
            is_main_frame
            and nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
            and not is_whatsapp(url)
        ):
            open_external(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def _on_permission(self, perm: QWebEnginePermission) -> None:
        if (
            perm.permissionType() == QWebEnginePermission.PermissionType.Notifications
            and perm.origin().host() == "web.whatsapp.com"
        ):
            perm.grant()


class AccountView(QWebEngineView):
    downloadFinished = pyqtSignal(str, bool)  # caminho do arquivo, salvou?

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
        self.download_dir = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation
        )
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

    def _on_download(self, req: QWebEngineDownloadRequest) -> None:
        req.setDownloadDirectory(self.download_dir)
        req.isFinishedChanged.connect(lambda: self._download_done(req))
        req.accept()

    def _download_done(self, req: QWebEngineDownloadRequest) -> None:
        if not req.isFinished():
            return
        ok = req.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted
        path = str(Path(req.downloadDirectory()) / req.downloadFileName())
        self.downloadFinished.emit(path, ok)
