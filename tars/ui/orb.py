"""The built-in avatar: a small animated orb that shows what TARS is doing.

It needs nothing but Qt (no model files and no web engine), so every install has a face. The
Live2D character (docs/AVATAR.md) replaces it when you build that.
"""

import math
import time

from PyQt6.QtCore import QPointF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import QWidget

COLORS = {
    "idle": "#8a9bb8", "listening": "#4aa3ff", "thinking": "#f5b942", "speaking": "#53d38b",
    "error": "#ff5d5d", "confirming": "#b48cff", "offline": "#555a66",
}  # fmt: skip
TEXT = {
    "idle": "ready", "listening": "listening…", "thinking": "thinking…", "speaking": "speaking",
    "error": "something went wrong", "confirming": "say yes or no", "offline": "not connected",
}  # fmt: skip


class OrbWidget(QWidget):
    """Breathes when idle, rings out while listening, spins while thinking, pulses with the voice."""

    def __init__(self, width: int = 320, height: int = 200):
        super().__init__()
        self.setFixedSize(width, height)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.state, self.note, self.mouth = "offline", "", 0.0
        self._shown_mouth = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self.update)
        self._timer.start()

    def set_state(self, state: str, note: str = "") -> None:
        self.state, self.note = state if state in COLORS else "idle", note
        if self.state not in ("speaking", "confirming"):
            self.mouth = 0.0
        self.update()

    def set_mouth(self, level: float) -> None:
        self.mouth = max(0.0, min(1.0, level)) if self.state in ("speaking", "confirming") else 0.0

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = time.monotonic()
        self._shown_mouth += (self.mouth - self._shown_mouth) * 0.35  # smooth the 30 Hz levels
        base = QColor(COLORS.get(self.state, COLORS["idle"]))
        centre = QPointF(self.width() / 2, self.height() / 2 - 14)
        radius = 46 * (1 + 0.035 * math.sin(t * 1.6))  # breathing
        if self.state == "speaking":
            radius *= 1 + 0.25 * self._shown_mouth
        # glow
        glow = QRadialGradient(centre, radius * 2.1)
        c0, c1 = QColor(base), QColor(base)
        c0.setAlpha(110)
        c1.setAlpha(0)
        glow.setColorAt(0.35, c0)
        glow.setColorAt(1, c1)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(centre, radius * 2.1, radius * 2.1)
        # body
        body = QRadialGradient(
            QPointF(centre.x() - radius * 0.3, centre.y() - radius * 0.35), radius * 1.4
        )
        body.setColorAt(0, base.lighter(165))
        body.setColorAt(1, base.darker(135))
        p.setBrush(body)
        p.drawEllipse(centre, radius, radius)
        # what it is doing
        ring = QColor(base)
        if self.state == "listening":
            for k in range(2):  # rings spreading outwards
                phase = (t * 0.9 + k * 0.5) % 1.0
                ring.setAlpha(int(170 * (1 - phase)))
                p.setPen(QPen(ring, 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(centre, radius * (1.1 + 0.9 * phase), radius * (1.1 + 0.9 * phase))
        elif self.state == "thinking":
            ring.setAlpha(220)
            p.setPen(QPen(ring, 3, cap=Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            r = radius * 1.35
            p.drawArc(int(centre.x() - r), int(centre.y() - r), int(2 * r), int(2 * r),
                      int(-t * 300 * 16) % (360 * 16), 100 * 16)  # fmt: skip
        elif self.state == "confirming":
            ring.setAlpha(int(120 + 100 * math.sin(t * 4) ** 2))
            p.setPen(QPen(ring, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(centre, radius * 1.3, radius * 1.3)
        # the state, as the Live2D page's pill does
        font = QFont()
        font.setPointSize(10)
        p.setFont(font)
        label = TEXT.get(self.state, self.state) + (f": {self.note}" if self.note else "")
        box = self.rect().adjusted(8, self.height() - 34, -8, -8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 22, 30, 185))
        text_w = min(box.width(), p.fontMetrics().horizontalAdvance(label) + 24)
        pill = box.adjusted((box.width() - text_w) // 2, 0, -(box.width() - text_w) // 2, 0)
        p.drawRoundedRect(pill, 13, 13)
        p.setPen(QColor(242, 244, 248))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter,
                   p.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, pill.width() - 16))  # fmt: skip
        p.end()
