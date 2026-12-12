"""
Keyboard input on Wayland through the xdg-desktop-portal RemoteDesktop API,
under TARS's own app id (org.tars.TARS).

The first session shows GNOME's "Allow remote interaction" dialog; the portal
then returns a restore token (persist_mode 2 = until revoked), kept 0600 in
~/.local/share/tars, so later sessions start without asking. While a session is
open GNOME shows its remote-control indicator in the top bar.

Keys are sent as X keysyms; Mutter picks the keycode and adds Shift for
capitals and symbols itself.
"""

import asyncio
import contextlib
import os
import secrets

from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
from jeepney.io.asyncio import DBusRouter, open_dbus_router

from tars import TARS_HOME
from tars.perception.screenshot import APP_ID, REGISTRY, _ensure_desktop_file

TOKEN_FILE = TARS_HOME / "remote-desktop.token"
DESKTOP = "/org/freedesktop/portal/desktop"
RD = DBusAddress(DESKTOP, "org.freedesktop.portal.Desktop", "org.freedesktop.portal.RemoteDesktop")
KEYBOARD = 1
POINTER = 2
BUTTONS = {"left": 0x110, "right": 0x111, "middle": 0x112}  # evdev BTN_*

SPECIAL = {
    "plus": 0x2B, "comma": 0x2C, "minus": 0x2D, "period": 0x2E, "kp_enter": 0xFF8D,
    "numpadenter": 0xFF8D,
    "enter": 0xFF0D, "return": 0xFF0D, "tab": 0xFF09, "escape": 0xFF1B, "esc": 0xFF1B,
    "backspace": 0xFF08, "delete": 0xFFFF, "space": 0x20, "home": 0xFF50, "end": 0xFF57,
    "left": 0xFF51, "up": 0xFF52, "right": 0xFF53, "down": 0xFF54,
    "arrowleft": 0xFF51, "arrowup": 0xFF52, "arrowright": 0xFF53, "arrowdown": 0xFF54,
    "pageup": 0xFF55, "pagedown": 0xFF56, "insert": 0xFF63, "menu": 0xFF67,
    "ctrl": 0xFFE3, "control": 0xFFE3, "shift": 0xFFE1, "alt": 0xFFE9, "super": 0xFFEB,
    "meta": 0xFFEB, "win": 0xFFEB,
    **{f"f{i}": 0xFFBE + i - 1 for i in range(1, 13)},
}  # fmt: skip


class InputError(Exception):
    pass


def keysym(ch: str) -> int:
    if ch == "\n":
        return SPECIAL["enter"]
    if ch == "\t":
        return SPECIAL["tab"]
    cp = ord(ch)
    return cp if 0x20 <= cp <= 0x7E or 0xA0 <= cp <= 0xFF else 0x01000000 + cp


def parse_combo(combo: str) -> list[int]:
    """'ctrl+shift+t' -> [Control_L, Shift_L, t]; 'Enter' -> [Return]."""
    keys = []
    spelled = combo.replace(" ", "")
    last_plus = spelled.endswith("+") and len(spelled) > 1  # "ctrl++" presses the + key
    parts = (spelled[:-1] if last_plus else spelled).split("+")
    if last_plus:
        parts[-1:] = [p for p in (parts[-1], "plus") if p]
    for part in parts:
        low = part.lower()
        if low in SPECIAL:
            keys.append(SPECIAL[low])
        elif len(part) == 1:
            keys.append(keysym(low))
        else:
            raise InputError(f"unknown key {part!r}")
    if not keys:
        raise InputError("no key given")
    return keys


class Keyboard:
    """async with Keyboard() as kb: await kb.type("12*7"); await kb.combo("Enter")"""

    def __init__(self):
        self._router_cm = None
        self.router: DBusRouter | None = None
        self.session: str = ""
        self.devices = 0
        self._held_keys: set[int] = set()  # released on exit, even when a stop cancels mid-press
        self._held_buttons: set[int] = set()

    async def __aenter__(self) -> "Keyboard":
        _ensure_desktop_file()
        self._router_cm = open_dbus_router(bus="SESSION")
        self.router = await self._router_cm.__aenter__()
        try:
            reply = await self.router.send_and_get_reply(
                new_method_call(REGISTRY, "Register", "sa{sv}", (APP_ID, {}))
            )
            if reply.header.message_type.name == "error":
                raise InputError(f"couldn't register TARS with the portal: {reply.body}")
            await self._start()
        except BaseException:
            await self.__aexit__(None, None, None)
            raise
        return self

    async def __aexit__(self, *exc):
        await self.release_all()
        if self.router and self.session:
            session = DBusAddress(self.session, "org.freedesktop.portal.Desktop",
                                  "org.freedesktop.portal.Session")  # fmt: skip
            try:
                await self.router.send_and_get_reply(new_method_call(session, "Close"))
            except Exception:
                pass
        if self._router_cm:
            await self._router_cm.__aexit__(*exc)

    async def _request(self, method: str, sig: str, args: tuple, timeout: float = 60) -> dict:
        """Call a portal method that answers with a Request.Response signal."""
        assert self.router is not None
        token = "tars" + secrets.token_hex(6)
        sender = self.router.unique_name.lstrip(":").replace(".", "_")
        handle = f"{DESKTOP}/request/{sender}/{token}"
        rule = MatchRule(type="signal", interface="org.freedesktop.portal.Request",
                         member="Response", path=handle)  # fmt: skip
        await self.router.send_and_get_reply(message_bus.AddMatch(rule))
        options = args[-1] | {"handle_token": ("s", token)}
        with self.router.filter(rule) as responses:
            reply = await self.router.send_and_get_reply(
                new_method_call(RD, method, sig, (*args[:-1], options))
            )
            if reply.header.message_type.name == "error":
                raise InputError(f"{method}: {reply.body}")
            try:
                signal = await asyncio.wait_for(responses.get(), timeout)
            except TimeoutError as e:
                raise InputError(f"no answer from the portal ({method})") from e
        code, results = signal.body
        if code == 1:
            raise InputError("remote interaction was refused")
        if code != 0:
            raise InputError(
                f"the portal failed ({method}, code {code}); GNOME may need the dialog "
                "answered: run `python -m tars.perception.keyboard` once"
            )
        return dict(results)

    async def _start(self) -> None:
        res = await self._request("CreateSession", "a{sv}",
                                  ({"session_handle_token": ("s", "tars" + secrets.token_hex(4))},))  # fmt: skip
        self.session = res["session_handle"][1]
        opts: dict[str, tuple[str, object]] = {
            "types": ("u", KEYBOARD | POINTER),
            "persist_mode": ("u", 2),
        }
        if TOKEN_FILE.exists():
            opts["restore_token"] = ("s", TOKEN_FILE.read_text().strip())
        await self._request("SelectDevices", "oa{sv}", (self.session, opts))
        res = await self._request("Start", "osa{sv}", (self.session, "", {}), timeout=120)
        self.devices = res.get("devices", ("u", 0))[1]
        if not self.devices & KEYBOARD:
            raise InputError("keyboard access wasn't granted")
        if "restore_token" in res:  # a fresh one every time; the old one is spent
            TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(res["restore_token"][1])

    async def release_all(self) -> None:
        """Let go of anything still held (a stop can land between press and release)."""
        if not (self.router and self.session):
            return
        for sym in list(self._held_keys):
            with contextlib.suppress(Exception):
                await self.router.send_and_get_reply(
                    new_method_call(
                        RD, "NotifyKeyboardKeysym", "oa{sv}iu", (self.session, {}, sym, 0)
                    )
                )
        for btn in list(self._held_buttons):
            with contextlib.suppress(Exception):
                await self.router.send_and_get_reply(
                    new_method_call(
                        RD, "NotifyPointerButton", "oa{sv}iu", (self.session, {}, btn, 0)
                    )
                )
        self._held_keys.clear()
        self._held_buttons.clear()

    async def _key(self, sym: int, pressed: bool) -> None:
        (self._held_keys.add if pressed else self._held_keys.discard)(sym)
        assert self.router is not None
        await self.router.send_and_get_reply(
            new_method_call(RD, "NotifyKeyboardKeysym", "oa{sv}iu",
                            (self.session, {}, sym, 1 if pressed else 0))
        )  # fmt: skip

    async def tap(self, syms: list[int]) -> None:
        """Press keys in order, release in reverse (a chord like Ctrl+S)."""
        for s in syms:
            await self._key(s, True)
        await asyncio.sleep(0.01)
        for s in reversed(syms):
            await self._key(s, False)
        await asyncio.sleep(0.01)

    async def _pointer(self, method: str, sig: str, args: tuple) -> None:
        assert self.router is not None
        if not self.devices & POINTER:
            raise InputError(
                "pointer access wasn't granted; run `python -m tars.perception.keyboard`"
            )
        await self.router.send_and_get_reply(
            new_method_call(RD, method, "oa{sv}" + sig, (self.session, {}, *args))
        )

    async def move_to(self, x: float, y: float) -> None:
        """Absolute position (logical screen pixels) from relative motion: push the
        pointer into the top-left corner, where it stops, then move by (x, y).
        Virtual pointers get no acceleration, so this lands exactly."""
        await self._pointer("NotifyPointerMotion", "dd", (-100000.0, -100000.0))
        await asyncio.sleep(0.02)
        await self._pointer("NotifyPointerMotion", "dd", (float(x), float(y)))
        await asyncio.sleep(0.03)

    async def click(self, x: float, y: float, button: str = "left", double: bool = False) -> None:
        await self.move_to(x, y)
        for _ in range(2 if double else 1):
            self._held_buttons.add(BUTTONS[button])
            await self._pointer("NotifyPointerButton", "iu", (BUTTONS[button], 1))
            await asyncio.sleep(0.04)
            await self._pointer("NotifyPointerButton", "iu", (BUTTONS[button], 0))
            self._held_buttons.discard(BUTTONS[button])
            await asyncio.sleep(0.06)

    async def combo(self, combo: str) -> None:
        await self.tap(parse_combo(combo))

    async def type(self, text: str, delay: float = 0.008) -> None:
        for ch in text:
            await self.tap([keysym(ch)])
            await asyncio.sleep(delay)


if __name__ == "__main__":  # one-time approval: python -m tars.perception.keyboard

    async def _main():
        async with Keyboard() as kb:
            await kb.tap([SPECIAL["shift"]])  # harmless: a lone Shift press
        print(
            f"granted and remembered: keyboard {'yes' if kb.devices & KEYBOARD else 'no'}, "
            f"pointer {'yes' if kb.devices & POINTER else 'no'}"
        )

    asyncio.run(_main())
