"""
The avatar window: a transparent, always-on-top Live2D overlay.

    TARS_WS=ws://127.0.0.1:8765/?token=... .venv/bin/python -m tars.ui

Normally started by `python -m tars.voice`. Runs under XWayland, because
GNOME's Wayland compositor doesn't let native apps stay on top or choose
their position. Drag it with the left mouse button; right-click for options.
Under the avatar: subtitles (what you said, what TARS is saying) and a box to
type to TARS instead of talking. A TARS icon in the top bar has the same menu.

The face is a built-in animated orb, or the Live2D character when that has been built
(tars/ui/live2d_view.py; docs/AVATAR.md).
"""

import argparse
import os
import signal
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "xcb")  # XWayland: always-on-top + positioning

import json

from PyQt6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPen
from PyQt6.QtWebSockets import QWebSocket
from PyQt6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QMenu,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from tars.ui.assets import ROOTS, live2d_built, resolve_asset  # noqa: F401  (resolve_asset: tests)
from tars.ui.orb import OrbWidget

try:  # the Live2D page needs PyQt6-WebEngine, which is an optional extra
    from tars.ui import live2d_view
except ImportError:
    live2d_view = None  # type: ignore[assignment]

WINDOW_FLAGS = (
    Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
    | Qt.WindowType.Tool  # no taskbar entry
)


class ControlBorder(QWidget):
    """Shown while TARS drives the mouse/keyboard: a frame around the screen and a note
    on how to stop it. Ignores the mouse and never takes focus."""

    COLOR = QColor(255, 159, 67)
    TEXT = "TARS is in control  ·  tap Right Ctrl to stop"

    def __init__(self, screen):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.X11BypassWindowManagerHint  # above everything, never focused
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setGeometry(screen.geometry())

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(self.COLOR, 6))
        p.drawRect(self.rect().adjusted(3, 3, -3, -3))
        font = QFont()
        font.setPointSize(10)
        font.setBold(True)
        p.setFont(font)
        tw = p.fontMetrics().horizontalAdvance(self.TEXT) + 28
        box = self.rect().adjusted((self.width() - tw) // 2, 6, -(self.width() - tw) // 2, 0)
        box.setHeight(26)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.COLOR)
        p.drawRoundedRect(box, 13, 13)
        p.setPen(QColor(20, 20, 30))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.TEXT)


class DragFilter(QObject):
    """Left-drag anywhere moves the window; clicks still reach the page."""

    def __init__(self, window):
        super().__init__()
        self.window, self.offset = window, None

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
            self.offset = ev.globalPosition().toPoint() - self.window.frameGeometry().topLeft()
        elif t == QEvent.Type.MouseMove and self.offset is not None:
            self.window.move(ev.globalPosition().toPoint() - self.offset)
        elif t == QEvent.Type.MouseButtonRelease:
            self.offset = None
        return False


def main():
    # Ctrl+C in the terminal reaches this child too; exit quietly (TARS shuts it down anyway).
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--ws",
        default=os.environ.get("TARS_WS"),
        help="avatar bus URL (with token); default $TARS_WS",
    )
    ap.add_argument("--size", default="320x420", help="window WIDTHxHEIGHT")
    ap.add_argument("--zoom", type=float, default=2.2, help="1 = full body; larger = closer")
    ap.add_argument("--y", type=float, default=-1.1, help="vertical offset of the model")
    ap.add_argument(
        "--orb", action="store_true", help="use the built-in orb even if Live2D is built"
    )
    ap.add_argument("--snapshot", help="testing: save PNGs of the window to this prefix")
    ap.add_argument("--snapshot-at", default="6,9,12,15", help="seconds after start")
    args = ap.parse_args()
    if not args.ws:
        sys.exit("no avatar bus: start TARS with `tars` (or pass --ws)")
    use_live2d = live2d_view is not None and live2d_built() and not args.orb
    if use_live2d:
        live2d_view.register_scheme()
    app = QApplication(sys.argv)
    app.setApplicationName("TARS")
    app.setDesktopFileName("org.tars.TARS")  # GNOME shows TARS's icon for its windows
    w, h = (int(x) for x in args.size.split("x"))
    if use_live2d:
        view = live2d_view.make_view(args.ws, w, h, args.zoom, args.y)
    else:
        view = OrbWidget(w, 200)  # no model to show: the built-in orb
    view.setWindowTitle("TARS")

    # The window: avatar, then subtitles, then the text box.
    win = QWidget()
    win.setWindowTitle("TARS")
    win.setWindowFlags(WINDOW_FLAGS)
    win.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    layout = QVBoxLayout(win)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    layout.addWidget(view)
    tasks = QLabel()  # the steps of the current task, live
    tasks.setTextFormat(Qt.TextFormat.RichText)
    tasks.setFixedWidth(w)
    tasks.setStyleSheet(
        "QLabel { background: rgba(14, 18, 32, 200); color: #c9d1e3; border-radius: 10px;"
        " padding: 6px 10px; font-size: 12px; }"
    )
    tasks.hide()
    layout.addWidget(tasks)
    caption = QLabel()
    caption.setWordWrap(True)
    caption.setTextFormat(Qt.TextFormat.RichText)
    caption.setFixedWidth(w)
    caption.setStyleSheet(
        "QLabel { background: rgba(14, 18, 32, 215); color: #f2f4f8; border-radius: 10px;"
        " padding: 7px 10px; font-size: 13px; }"
    )
    caption.hide()
    layout.addWidget(caption)
    entry = QLineEdit()
    entry.setPlaceholderText("Type to TARS…  (Enter to send)")
    entry.setFixedWidth(w - 50)
    entry.setStyleSheet(
        "QLineEdit { background: rgba(14, 18, 32, 215); color: #f2f4f8; border: 1px solid #3a4560;"
        " border-radius: 10px; padding: 6px 10px; font-size: 13px; }"
    )
    layout.addWidget(entry, alignment=Qt.AlignmentFlag.AlignHCenter)

    def fit():
        """Resize to the caption, growing upward: the bottom edge stays put."""
        bottom = win.geometry().bottom()
        win.adjustSize()
        win.move(win.x(), bottom - win.height() + 1)

    def place():
        win.adjustSize()
        geo = app.primaryScreen().availableGeometry()
        win.move(QPoint(geo.right() - win.width() - 24, geo.bottom() - win.height() - 24))

    border = ControlBorder(app.primaryScreen())

    # Talking to TARS over the same token-protected bus the page uses.
    sock = QWebSocket()
    lines = {"you": "", "tars": ""}
    hide_timer = QTimer(singleShot=True, interval=8000)
    hide_timer.timeout.connect(lambda: (caption.hide(), fit()))

    def show_caption():
        def esc(t: str) -> str:
            return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        parts = []
        if lines["you"]:
            parts.append(f"<span style='color:#9aa6bf'>You: {esc(lines['you'])}</span>")
        if lines["tars"]:
            parts.append(f"<b>TARS:</b> {esc(lines['tars'][-400:])}")
        caption.setText("<br>".join(parts))
        caption.setVisible(bool(parts))
        hide_timer.stop()
        fit()

    steps: list[tuple[str, str, bool]] = []  # (label, status, replayed)
    ICON = {"running": "⏳", "done": "✓", "failed": "✗"}

    def show_steps():
        def esc(t: str) -> str:
            return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        rows = [
            f"<span style='color:{'#ff8a8a' if st == 'failed' else '#9fe0a8' if st == 'done' else '#f2f4f8'}'>"
            f"{ICON[st]}</span> {'↻ ' if rep else ''}{esc(label)}"
            for label, st, rep in steps[-6:]
        ]
        tasks.setText("<br>".join(rows))
        tasks.setVisible(bool(rows))
        fit()

    def on_step(msg: dict):
        label, status = msg.get("label", ""), msg.get("status", "running")
        if status != "running" and steps and steps[-1][0] == label and steps[-1][1] == "running":
            steps[-1] = (label, status, bool(msg.get("replayed")))
        else:
            steps.append((label, status, bool(msg.get("replayed"))))
        show_steps()

    def clear_steps():
        steps.clear()
        tasks.hide()
        fit()

    def on_message(raw: str):
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            return
        if msg.get("type") == "step":
            steps_timer.stop()  # a new turn started: the old turn's timer mustn't wipe its steps
            on_step(msg)
            return
        if msg.get("type") == "steps_end":
            steps_timer.start()  # a moment to see how it went
            return
        if msg.get("type") == "subtitle":
            who = msg.get("who")
            if who == "you":
                lines["you"], lines["tars"] = msg.get("text", ""), ""
            elif who == "tars":
                lines["tars"] = msg.get("text", "")
            show_caption()
        elif msg.get("type") == "control":
            border.setVisible(bool(msg.get("on")))
        elif msg.get("type") == "mouth" and isinstance(view, OrbWidget):
            view.set_mouth(float(msg.get("v", 0)))
        elif msg.get("type") == "state":
            state = msg.get("state", "")
            if isinstance(view, OrbWidget):
                view.set_state(state, msg.get("note", ""))
            tray.setToolTip(f"TARS: {state}")
            if state == "idle" and caption.isVisible():
                hide_timer.start()  # fade out a while after it finishes talking

    steps_timer = QTimer()
    steps_timer.setSingleShot(True)
    steps_timer.setInterval(4000)
    steps_timer.timeout.connect(clear_steps)

    def on_disconnected():  # the service is gone: no stale state, no "in control" border
        border.setVisible(False)
        if isinstance(view, OrbWidget):
            view.set_state("offline", "")
        tray.setToolTip("TARS: not running")

    sock.disconnected.connect(on_disconnected)
    sock.textMessageReceived.connect(on_message)
    sock.open(QUrl(args.ws))

    def send(msg: dict):
        sock.sendTextMessage(json.dumps(msg))

    def submit():
        text = entry.text().strip()
        if text:
            send({"type": "text", "text": text})
            entry.clear()

    entry.returnPressed.connect(submit)

    def type_message():
        win.show()
        win.raise_()
        win.activateWindow()
        entry.setFocus()

    def toggle_avatar():
        win.setVisible(not win.isVisible())

    def quit_tars():
        send({"type": "quit"})  # TARS stops; it also closes this window
        QTimer.singleShot(1500, app.quit)

    icon = QIcon(str(Path(__file__).with_name("icon.svg")))
    app.setWindowIcon(icon)
    menu = QMenu()
    menu.addActions(
        [
            QAction("Type a message", menu, triggered=type_message),
            QAction("Show / hide avatar", menu, triggered=toggle_avatar),
        ]
    )
    menu.addAction(
        QAction("Stop what TARS is doing", menu, triggered=lambda: send({"type": "stop"}))
    )
    menu.addSeparator()
    menu.addAction(QAction("Quit TARS", menu, triggered=quit_tars))
    tray = QSystemTrayIcon(icon)
    tray.setToolTip("TARS")
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: (
            toggle_avatar() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
        )
    )
    tray.show()  # top bar (Ubuntu's AppIndicator extension)
    view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    view.customContextMenuRequested.connect(lambda pos: menu.exec(view.mapToGlobal(pos)))

    if args.snapshot:
        times = [float(t) for t in args.snapshot_at.split(",")]
        for i, t in enumerate(times):
            QTimer.singleShot(
                int(t * 1000), lambda i=i: win.grab().save(f"{args.snapshot}-{i}.png")
            )
        QTimer.singleShot(int(times[-1] * 1000) + 500, app.quit)

    place()
    win.show()
    drag = DragFilter(win)
    # The page renders into a child widget that only exists after loading starts.
    if use_live2d:
        view.loadFinished.connect(
            lambda _ok: view.focusProxy() and view.focusProxy().installEventFilter(drag)
        )
    else:
        view.installEventFilter(drag)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
