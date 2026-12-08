"""The Live2D avatar page, shown in a Qt web view. Only loaded when the avatar has been built
(`tars avatar build`) and PyQt6-WebEngine is installed; otherwise the built-in orb is used.

The page is served through a private tars:// scheme instead of file:// (whose URLs Chromium's
fetch() refuses), so no network port is opened for it:
  tars://app/...     the built avatar app  (~/.local/share/tars/avatar/app)
  tars://avatar/...  Cubism Core + model    (~/.local/share/tars/avatar)
"""

import mimetypes
import sys
from pathlib import Path
from urllib.parse import quote

from PyQt6.QtCore import QBuffer, QByteArray, Qt, QUrl
from PyQt6.QtGui import QColor
from PyQt6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestJob,
    QWebEngineUrlScheme,
    QWebEngineUrlSchemeHandler,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView

from tars.ui.assets import SCHEME, resolve_asset


def register_scheme():
    """Must run before QApplication exists."""
    s = QWebEngineUrlScheme(SCHEME)
    s.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    F = QWebEngineUrlScheme.Flag
    s.setFlags(F.SecureScheme | F.LocalAccessAllowed | F.CorsEnabled | F.FetchApiAllowed)
    QWebEngineUrlScheme.registerScheme(s)


class FileScheme(QWebEngineUrlSchemeHandler):
    """Serves files under ROOTS; anything outside them is refused."""

    def requestStarted(self, job: QWebEngineUrlRequestJob | None):
        if job is None:
            return
        url = job.requestUrl()
        path = resolve_asset(url.host(), url.path())
        if path is None:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        buf = QBuffer(parent=job)
        buf.setData(QByteArray(path.read_bytes()))
        job.reply(mime.encode(), buf)


class Page(QWebEnginePage):
    """Prints page console messages with their source location."""

    def javaScriptConsoleMessage(self, level, message, line, source):
        print(
            f"js [{Path(QUrl(source).path()).name}:{line}] {message}", file=sys.stderr, flush=True
        )


def make_view(ws_url: str, width: int, height: int, zoom: float, y: float) -> QWebEngineView:
    """The transparent web view with the avatar page loaded (needs a QApplication)."""
    handler = FileScheme()
    profile = QWebEngineProfile.defaultProfile()
    assert profile is not None
    profile.installUrlSchemeHandler(SCHEME, handler)
    view = QWebEngineView()
    view._scheme_handler = handler  # type: ignore[attr-defined]  # keep it alive
    view.setPage(Page(view))
    view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    page, s = view.page(), view.settings()
    assert page is not None and s is not None
    page.setBackgroundColor(QColor(0, 0, 0, 0))
    s.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
    s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
    view.setFixedSize(width, height)
    view.load(QUrl(f"tars://app/index.html?ws={quote(ws_url, safe='')}&zoom={zoom}&y={y}"))
    return view
