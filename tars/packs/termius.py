"""Termius (SSH client): "connect to <host>" clicks that saved host in its Hosts list.

Termius is an Electron app, started with accessibility on so its buttons can be read. TARS never
types passwords; it only opens the host card you already saved.
"""

import asyncio
import difflib
import re

from tars.agent.tools import Context, Registry, Tier, obj
from tars.packs import first_found
from tars.perception.atspi import Atspi, Node
from tars.tools.apps import AppRegistry, launch

NAME = "termius"
BINARIES = ["termius-app", "/opt/Termius/termius-app"]
_exe = first_found(*BINARIES) or "termius-app"
APPS = {
    "termius": {
        "aliases": ["termius", "ssh"],
        "purpose": 'SSH client. "Connect to <host>" means open that saved host in Termius.',
        "launch": [_exe, "--force-renderer-accessibility"],
        "access": "full",
        "notes": "Electron; started with accessibility on so TARS can read its hosts. No passwords.",
    }
}


def _walk(n: Node):
    yield n
    for c in n.children:
        yield from _walk(c)


async def _termius_hosts(a: Atspi) -> dict[str, Node]:
    """Host cards in Termius's Hosts list: {'web1': <button 'Web1 ssh, user'>}."""
    hosts: dict[str, Node] = {}
    for app, w in await a.windows():
        if "termius" in app.lower() and w.name == "Termius":
            for n in _walk(await a.tree(w, max_nodes=1500, max_depth=40)):
                if n.role == "button" and " ssh" in n.name:
                    hosts[n.name.split(" ssh")[0].strip().lower()] = n
    return hosts


async def termius_connect(ctx: Context, host: str) -> str:
    app = AppRegistry().apps.get("termius")
    ctx.actions.append(f"termius connect {host}")
    if not ctx.desktop:
        return f"connecting to {host} in Termius (dry run)"
    async with Atspi() as a:
        hosts = await _termius_hosts(a)
        if not hosts:
            launch(ctx, app)
            for _ in range(20):  # Termius takes a few seconds to show its host list
                await asyncio.sleep(1)
                if hosts := await _termius_hosts(a):
                    break
        if not hosts:
            return "error: Termius opened but its host list isn't showing; read_screen to see why"
        want = host.lower().strip()
        match = [h for h in hosts if h.lower() == want] or [
            h  # a near match only when the digits agree: "web3" must not open "web1"
            for h in difflib.get_close_matches(want, list(hosts), n=1, cutoff=0.8)
            if re.findall(r"\d+", h) == re.findall(r"\d+", want)
        ]
        if not match:
            return f"error: no host {host!r} in Termius; it has: {', '.join(hosts)}"
        result = await a.click(hosts[match[0]])
    return f"{result} (Termius; read_screen to confirm the session opened)"


def register(reg: Registry):
    reg.tool("termius_connect", "Open Termius and connect to one of the user's saved hosts (e.g. web1, db).",
             obj(["host"], host={"type": "string"}), tier=Tier.T1, speak="Connecting")(termius_connect)  # fmt: skip
