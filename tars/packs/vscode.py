"""VS Code: open a folder or file, optionally at a line. (Reading the editor is in screen_context.)"""

from tars.agent.policy import check_read, resolve
from tars.agent.tools import Context, Registry, Tier, obj
from tars.tools.apps import AppRegistry, launch
from tars.tools.files import missing

NAME = "vscode"
BINARIES = ["code"]
APPS = {
    "vscode": {
        "aliases": ["vs code", "vscode", "code", "visual studio code", "editor"],
        "purpose": "Coding. Open folders and files (at a line), review and fix code.",
        "launch": ["code"],
        "access": "full",
    }
}


def vscode_open(ctx: Context, path: str, line: int | None = None) -> str:
    p = resolve(path, ctx.home)
    check_read(p, ctx.home)
    if not p.exists():
        return missing(p, ctx)
    code = AppRegistry().apps.get("vscode")
    extra = ["-g", f"{p}:{line}"] if line and p.is_file() else [str(p)]
    launch(ctx, code, extra)
    return f"opened {p.name} in VS Code" + (f" at line {line}" if line else "")


def register(reg: Registry):
    reg.tool("vscode_open", "Open a folder or file in VS Code, optionally at a line.",
             obj(["path"], path={"type": "string", "description": "path; relative paths start in the home folder"},
                 line={"type": "integer"}), tier=Tier.T1, speak="Opening VS Code")(vscode_open)  # fmt: skip
