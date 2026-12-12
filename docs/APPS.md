# Apps: using and adding yours

TARS can open any app by name and open files in the right one. Beyond that, it can drive some apps
in particular ways (play a song, list tasks, connect to a host). Those are **app packs**: they load
only when the app is installed, so they cost nothing if you don't have it.

## What ships

| Pack | App | What TARS can do | Needs |
|---|---|---|---|
| `audacious` | Audacious | "play Believer", "play my rock playlist", resume; pause/next/previous work with any player | `audtool` (comes with Audacious) |
| `super_productivity` | Super Productivity | reminders, "what's my next task?", sync | its *local REST API* on (Settings → Misc) |
| `termius` | Termius | "connect to web1" (a host you saved) | TARS starts Termius with accessibility switched on (and `tars setup` turns on GNOME's setting) |
| `vscode` | VS Code | open a folder or file at a line | `code` on the PATH |

Without any pack, TARS still opens apps and files, opens a terminal in a folder, sets reminders,
plays, pauses and skips in any media player (MPRIS), and reads and clicks apps through accessibility.

`tars apps list` shows what TARS found and which packs are on. To force one on or off, in
`~/.config/tars/tars.yaml`:

```yaml
packs:
  termius: false      # never load it
  audacious: true     # load it even if TARS can't find the app
```

## Add an app (no code)

Write only the app in `~/.config/tars/apps.yaml` (or run `tars apps add`):

```yaml
apps:
  notes:
    launch: [gnome-text-editor]       # the command, as a list
    aliases: [notes, text editor]     # what you call it out loud
    purpose: Quick notes.             # one line the model sees
    handles: [.md, .txt]              # "open todo.md" uses this app
```

Say "open notes", or "open todo.md". Your file is layered over TARS's own: write only what you add
or change. `disabled: true` hides an app that TARS ships.

### Commands you declare

For things you want to ask for by name, add `commands`. Each one is a command line: TARS runs it
directly (no shell), `{text}` is replaced by what you said, and it **asks you first** unless you
write `ask: false`.

```yaml
apps:
  notes:
    launch: [gnome-text-editor]
    commands:
      new-note: {run: [gnome-text-editor, --new-window], ask: false}
      open-in:  {run: [gnome-text-editor, "{text}"]}
```

"Make a new note in notes" runs `new-note`. When any app has commands, TARS gains one more tool
(`app_command`) that lists them; with none declared, nothing is added to its prompt.

## Add a pack (a little code)

For an app that needs real logic (a REST API, reading its window), write a pack: a Python file in
`~/.config/tars/packs/`.

```python
# ~/.config/tars/packs/notes.py
from tars.agent.tools import Context, Registry, Tier, obj

NAME = "notes"
BINARIES = ["gnome-text-editor"]          # how TARS knows it is installed (names or full paths)
APPS = {"notes": {"launch": ["gnome-text-editor"], "aliases": ["notes"]}}


async def count_notes(ctx: Context, folder: str = "~/Notes") -> str:
    ...                                    # return a short string; errors start with "error:"


def register(reg: Registry):
    reg.tool("count_notes", "How many notes the user has.",
             obj([], folder={"type": "string"}), tier=Tier.T0)(count_notes)
```

Rules that keep TARS reliable:

- **Keep descriptions to one short line.** Every tool is in every prompt, and the model has a small
  context. A pack with many tools makes everything slower for everyone.
- **Pick the tier honestly:** T0 reads, T1 changes something reversible, T2 asks first. Sending,
  paying, posting and deleting are always asked (T3) by the tool itself.
- **Prefer the app's own command line or API over clicking.** It is faster and doesn't break when
  the window moves. `tars/packs/audacious.py` is a worked example.
- A pack that fails to load is skipped with a warning; it can't stop TARS.

The built-in packs in `tars/packs/` are the best reference, and `tests/test_app_packs.py` shows how
to test one without the app installed.
