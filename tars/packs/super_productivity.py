"""
Super Productivity (task manager): reminders, "what's my next task?", and its Sync button.

Tasks go in and out through its Local REST API (Settings → Misc → Enable local REST API; no token).
The API can't set Super Productivity's own alarm, so a reminder also gets a desktop alarm from the
generic reminder in tars/tools/apps.py.
"""

import asyncio
from datetime import datetime

import httpx

from tars.agent.tools import Context, Registry, Tier, obj
from tars.packs import first_found
from tars.timeparse import parse_when
from tars.tools.apps import AppRegistry, launch, schedule_alarm

NAME = "super_productivity"
BINARIES = ["superproductivity", "/opt/Super Productivity/superproductivity"]
SP_API = "http://127.0.0.1:3876"
_exe = first_found(*BINARIES) or "superproductivity"
APPS = {
    "superproductivity": {
        "aliases": ["super productivity", "superproductivity", "todo", "tasks", "reminders"],
        "purpose": 'Tasks and reminders. "Remind me to X at T" adds a task with a reminder.',
        "launch": [_exe, "--force-renderer-accessibility"],
        "access": "full",
        "notes": "Local REST API (Settings > Misc, no token). It can't set an alarm, so TARS adds one.",
    }
}


async def _sp_up() -> bool:
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            return (await client.get(f"{SP_API}/status")).status_code == 200
    except httpx.HTTPError:
        return False


async def _sp_ready(ctx: Context) -> bool:
    if await _sp_up():
        return True
    launch(ctx, AppRegistry().apps.get("superproductivity"))
    for _ in range(30):
        await asyncio.sleep(1)
        if await _sp_up():
            return True
    return False


async def add_reminder(ctx: Context, title: str, when: str = "", notes: str = "") -> str:
    at = parse_when(when) if when else None
    if when and at is None:
        return f"error: couldn't understand the time {when!r}; say e.g. 'tomorrow at 9 am' or 'in 30 minutes'"
    ctx.actions.append(f"reminder {title!r} {at.isoformat() if at else ''}")
    spoken = f" at {at:%a %d %b, %I:%M %p}" if at else ""
    if not ctx.desktop:
        return f"added task {title!r}{spoken} (dry run)"
    if not await _sp_ready(ctx):
        return (
            "error: Super Productivity didn't start, or its local REST API is off (Settings → Misc)"
        )
    task = {
        "title": title,
        "notes": notes,
        **({"dueWithTime": int(at.timestamp() * 1000)} if at else {}),
    }
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(f"{SP_API}/tasks", json=task)
    if r.status_code >= 400 or not r.json().get("ok"):
        return f"error: Super Productivity said {r.status_code}: {r.text[:200]}"
    if at is None:
        return f"added task {title!r} in Super Productivity"
    # The API can't set Super Productivity's own alarm (remindAt), so TARS sets one.
    if not schedule_alarm(at, title):
        return f"added {title!r}{spoken} in Super Productivity, but couldn't set the alarm"
    return f"added {title!r} in Super Productivity{spoken}, with a desktop alarm then"


async def list_tasks(ctx: Context) -> str:
    if not ctx.desktop:
        return "overdue: Return book (due Wed 01 Oct, 10:00 AM)\ntoday: Hisaab\n3 more tasks without a date (dry run)"
    if not await _sp_ready(ctx):
        return (
            "error: Super Productivity didn't start, or its local REST API is off (Settings → Misc)"
        )
    async with httpx.AsyncClient(timeout=10) as client:
        ids = [
            t["id"]
            for t in (await client.get(f"{SP_API}/tasks")).json()["data"]
            if not t.get("isDone")
        ]
        # the list leaves out dates; each task's own record has them
        tasks = [(await client.get(f"{SP_API}/tasks/{i}")).json()["data"] for i in ids]
    now = datetime.now().astimezone()
    today = now.date().isoformat()
    overdue: list[tuple[str, str]] = []
    due_today: list[tuple[str, str]] = []
    upcoming: list[tuple[str, str]] = []
    undated = 0
    for t in tasks:
        title = t.get("title", "?")
        if t.get("dueWithTime"):
            at = datetime.fromtimestamp(t["dueWithTime"] / 1000).astimezone()
            item = (at.isoformat(), f"{title} ({at:%a %d %b, %I:%M %p})")
            (overdue if at < now else due_today if at.date() == now.date() else upcoming).append(
                item
            )
        elif t.get("dueDay"):
            day = t["dueDay"]
            item = (day, f"{title} ({datetime.fromisoformat(day):%a %d %b})")
            (overdue if day < today else due_today if day == today else upcoming).append(item)
        else:
            undated += 1
    lines = []
    for label, items in (("overdue", overdue), ("today", due_today), ("upcoming", upcoming)):
        if items:
            lines.append(f"{label}: " + "; ".join(text for _, text in sorted(items)[:6]))
    lines.append(f"{undated} more open tasks without a date" if undated else "no undated tasks")
    return "\n".join(lines)


async def sync_tasks(ctx: Context) -> str:
    from tars.tools.keys import press_keys

    ctx.actions.append("superproductivity sync")
    if not ctx.desktop:
        return "synced Super Productivity (dry run)"
    if not await _sp_up():
        await _sp_ready(ctx)
        await asyncio.sleep(2)  # window up after the API
    out = await press_keys(ctx, "ctrl+s", window="super productivity")  # its Sync shortcut
    return out.replace("pressed ctrl+s", "pressed Sync (Ctrl+S)")


def register(reg: Registry):
    reg.tool("add_reminder", "Add a task to Super Productivity, optionally with a reminder time "
             "in the user's words ('tomorrow at 9 am', 'in 30 minutes').",
             obj(["title"], title={"type": "string"}, when={"type": "string"}, notes={"type": "string"}),
             tier=Tier.T1)(add_reminder)  # fmt: skip
    reg.tool(
        "sync_tasks", "Sync Super Productivity (its Sync button).", tier=Tier.T1, speak="Syncing"
    )(sync_tasks)
    reg.tool("list_tasks", "The user's open tasks in Super Productivity: overdue, today, upcoming. "
             "Use for 'what's my next task', 'anything overdue?'.", speak="Checking your tasks")(list_tasks)  # fmt: skip
