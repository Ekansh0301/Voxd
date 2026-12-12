"""
Window list and focus through the "TARS windows" GNOME Shell extension
(tars/data/gnome-extension, D-Bus org.tars.Windows). Wayland gives apps no other
way to focus another app's window.
"""

import difflib
import json
from dataclasses import dataclass

from jeepney import DBusAddress, new_method_call
from jeepney.io.asyncio import open_dbus_router

WINDOWS = DBusAddress("/org/tars/Windows", "org.tars.Windows", "org.tars.Windows")


class NoExtension(Exception):
    pass


@dataclass
class Window:
    id: int
    title: str
    app: str  # desktop file id, e.g. "audacious.desktop"
    wm_class: str
    pid: int
    focused: bool
    minimized: bool
    x: int
    y: int
    width: int
    height: int
    workspace: int

    @property
    def label(self) -> str:
        app = self.app.removesuffix(".desktop") or self.wm_class
        return f"{app}: {self.title}" if self.title else app


async def _call(method: str, sig: str | None = None, body: tuple = ()):
    async with open_dbus_router(bus="SESSION") as router:
        msg = (
            new_method_call(WINDOWS, method, sig, body) if sig else new_method_call(WINDOWS, method)
        )
        reply = await router.send_and_get_reply(msg)
    if reply.header.message_type.name == "error":
        raise NoExtension(
            "the TARS windows GNOME extension isn't running "
            "(run `tars setup`, then log out and back in once)"
        )
    return reply.body


async def list_windows() -> list[Window]:
    (raw,) = await _call("List")
    return [Window(**w) for w in json.loads(raw)]


async def activate(win: Window) -> bool:
    (ok,) = await _call("Activate", "t", (win.id,))
    return bool(ok)


# What people call an app vs. what its window reports ("vs code" is app "code").
WINDOW_ALIASES = {"vscode": "code", "visualstudiocode": "code", "files": "nautilus",
                  "calculator": "gnome-calculator"}  # fmt: skip
TERMINALS = ("ghostty", "gnome-terminal", "kgx", "gnome.console", "ptyxis", "konsole", "xfce4-terminal", "kitty",
             "alacritty", "wezterm", "tilix", "terminator", "xterm")  # fmt: skip


def find(query: str, wins: list[Window]) -> Window | None:
    """Best window for 'audacious', 'super productivity', 'firefox outlook', ..."""
    q = query.lower().strip()
    squash = q.replace(" ", "")
    if squash in WINDOW_ALIASES:
        q = squash = WINDOW_ALIASES[squash]
    if squash == "terminal":  # whichever terminal program is open, the focused one first
        terms = [w for w in wins if any(t in f"{w.app} {w.wm_class}".lower() for t in TERMINALS)]
        if terms:
            return sorted(terms, key=lambda w: not w.focused)[0]

    def keys(w: Window) -> str:
        return f"{w.app} {w.wm_class} {w.title}".lower()

    exact = [w for w in wins if q in keys(w) or squash in keys(w).replace(" ", "")]
    if exact:  # prefer the app-name match over a title mention, then the focused one
        exact.sort(
            key=lambda w: (
                squash not in (w.app + w.wm_class).lower().replace(" ", ""),
                not w.focused,
            )
        )
        return exact[0]
    names = {w.label.lower(): w for w in wins}
    close = difflib.get_close_matches(q, list(names), n=2, cutoff=0.7)
    if len(close) == 2:  # two about equally close: a guess could type into the wrong window
        a, b = (difflib.SequenceMatcher(None, q, c).ratio() for c in close)
        if a - b < 0.05:
            return None
    return names[close[0]] if close else None
