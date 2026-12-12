"""
What the agent may run and touch, decided in code (never by the model).

Shell: refused outright / read-only (T0, sandboxed) / needs approval (T2).
Paths: secrets are never readable; writes stay inside the home folder.
"""

import fnmatch
import re
import shlex
import shutil
from pathlib import Path

from tars.agent.tools import Denied, Tier

# Read-only programs that are safe to run without asking (inside the sandbox).
READ_ONLY = {
    "ls", "cat", "head", "tail", "wc", "grep", "egrep", "fgrep", "rg", "find", "stat", "du",
    "df", "free", "uptime", "date", "whoami", "id", "hostname", "uname", "which", "type",
    "file", "nproc", "lscpu", "lsblk", "lsusb", "lspci", "nvidia-smi", "ps", "pwd", "echo",
    "tree", "sort", "uniq", "cut", "tr", "awk", "basename", "dirname", "realpath", "env",
    "printenv", "locale", "sensors", "upower", "ip", "ss", "journalctl", "systemctl", "git",
    "python3", "python", "node", "pip", "pip3", "dpkg", "apt", "ollama", "md5sum", "sha256sum",
    "column", "less", "more", "jq", "cal", "diff", "cmp", "seq",
    # code checkers (read-only unless told to fix; see _read_only)
    "pylint", "flake8", "mypy", "pyright", "ruff", "black", "eslint", "shellcheck", "pyflakes",
    "pycodestyle",
}  # fmt: skip
# `python -m <module>` that only reads code
PY_MODULES_READ_ONLY = {
    "pylint",
    "mypy",
    "flake8",
    "pyflakes",
    "pycodestyle",
    "py_compile",
    "ruff",
    "black",
}
# Read-only only with these first arguments (or flags).
SUBCOMMANDS = {
    "git": {"status", "log", "diff", "show", "branch", "remote", "rev-parse", "describe", "tag", "blame", "--version", "version"},
    "systemctl": {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-timers",
                  "list-unit-files", "show", "cat"},
    "pip": {"list", "show", "freeze", "--version"},
    "pip3": {"list", "show", "freeze", "--version"},
    "apt": {"list", "show", "search", "policy"},
    "dpkg": {"-l", "-L", "-s", "--list", "--status"},
    "ollama": {"list", "ps", "show"},
    "python3": {"--version", "-V"},
    "python": {"--version", "-V"},
    "node": {"--version", "-v"},
    "ip": {"addr", "a", "link", "route", "r"},
}  # fmt: skip
# Flags that may come before the subcommand (`systemctl --user stop x` is `stop`, not `--user`).
GLOBAL_FLAGS = {
    "systemctl": {"--user", "--system", "--no-pager", "--no-legend", "--full", "-l", "--all", "-a"},
    "git": {"--no-pager", "-P"},
    "ip": {"-br", "-brief", "-c", "-color", "-4", "-6", "-s", "-d", "-j"},
}
# `git branch x`, `git tag v1`, `git remote add` change the repo; these flags or arguments are
# what make them listings only.
GIT_LISTING_FLAGS = {
    "-a",
    "-r",
    "-v",
    "-vv",
    "--list",
    "-l",
    "--show-current",
    "--contains",
    "--merged",
    "--no-merged",
    "--points-at",
    "--sort",
    "-n",
    "--format",
}
GIT_MUTATING_FLAGS = {
    "-d",
    "-D",
    "--delete",
    "-m",
    "-M",
    "--move",
    "-c",
    "-C",
    "--copy",
    "-f",
    "--force",
    "-u",
    "--set-upstream-to",
    "--unset-upstream",
    "-s",
    "-S",
    "--edit-description",
    "--sign",
    "--annotate",
}
IP_SHOW_VERBS = {"show", "list", "ls", "sh", "get"}
FORBIDDEN_FLAGS = {"find": {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint"}}
NEVER = {"sudo", "su", "doas", "pkexec", "mkfs", "fdisk", "parted", "wipefs", "shred", "chroot"}
NEVER_PATTERNS = [
    r"\brm\s+(-\w*\s+)*(/|~|\$HOME)(\s|$)",  # rm -rf / or ~
    r"\bdd\b.*\bof=/dev/",
    r">\s*/dev/(sd|nvme|mmcblk)",
    r"(curl|wget)[^|]*\|\s*(ba|z)?sh\b",  # pipe-to-shell
    r":\(\)\s*\{.*\};\s*:",  # fork bomb
    r"\bchmod\s+(-\w+\s+)*[0-7]*777\s+/",
]
SHELL_CONTROL = re.compile(r"[;&`]|\$\(|\|\||>|<|\n")

SECRETS = [
    ".ssh", ".gnupg", ".password-store", ".local/share/keyrings", ".mozilla", ".aws",
    ".kube", ".docker/config.json", ".netrc", ".git-credentials", ".config/google-chrome",
    ".config/chromium", ".config/BraveSoftware", ".config/gh/hosts.yml", ".pki",
    "snap/firefox/common/.mozilla", ".config/Termius", "snap/termius-app", ".npmrc", ".pypirc",
    ".bash_history", ".zsh_history", ".local/share/tars/remote-desktop.token",
]  # fmt: skip
SECRET_NAMES = ["id_rsa*", "id_ed25519*", "*.pem", "*.key", ".env", ".env.*", "*.kdbx"]


DELETERS = {"rm", "rmdir", "unlink", "shred", "srm", "wipe"}
TRASH_HINT = (
    "TARS doesn't delete permanently: use trash_path (moves it to the Trash, so it can be undone)"
)


def _command_words(cmd: str) -> list[list[str]]:
    """argv of each command in a pipeline / list (a | b; c && d), env assignments dropped.
    Operators inside quotes ("a;b") don't split."""
    lexer = shlex.shlex(cmd, posix=True, punctuation_chars=";&|\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    segments: list[list[str]] = [[]]
    try:
        for tok in lexer:
            if set(tok) <= set(";&|\n"):
                segments.append([])
            else:
                segments[-1].append(tok)
    except ValueError:
        pass  # an unbalanced quote: classify_command has already refused it
    out = []
    for words in segments:
        while words and (
            "=" in words[0].split("/")[0] or words[0] in ("env", "nohup", "nice", "time", "command")
        ):
            words = words[1:]
        if words:
            out.append(words)
    return out


SYSTEM_BINS = {"/usr/bin", "/bin", "/usr/local/bin", "/usr/sbin", "/sbin"}  # root-owned
ENTER_KEYS = {"enter", "return", "kp_enter", "numpadenter", "numpad_enter", "kpenter"}
SEND_MODIFIERS = {"ctrl", "control", "meta", "cmd", "command", "super", "alt", "option"}


def is_send_combo(combo: str) -> bool:
    """Enter or Return held with Ctrl, Alt, Meta or Super, in any order or spelling: sends in most chats."""
    parts = [p for p in re.split(r"\+(?=.)", combo.lower().replace(" ", "")) if p]
    return bool(parts) and parts[-1] in ENTER_KEYS and bool(SEND_MODIFIERS & set(parts[:-1]))


def is_plain_enter(key: str) -> bool:
    return key.lower().replace(" ", "") in ENTER_KEYS


WRAPPERS = {"xargs", "timeout", "nice", "ionice", "nohup", "env", "command", "time", "stdbuf",
            "setsid", "watch", "busybox", "exec", "builtin"}  # fmt: skip
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}


def _deletes(argv: list[str], depth: int = 0) -> bool:
    """Would this command delete for good? Looks through wrappers (xargs rm, timeout 5 rm, sh -c
    'rm x', find -exec rm) so a deleter can't hide behind another program."""
    if not argv or depth > 4:
        return False
    prog = Path(argv[0]).name
    if prog in DELETERS:
        return True
    if prog == "git" and "clean" in argv and any(a.startswith("-") and "f" in a for a in argv):
        return True
    if prog == "find":
        if "-delete" in argv:
            return True
        return any(
            a in ("-exec", "-execdir", "-ok", "-okdir") and _deletes(argv[i + 1 :], depth + 1)
            for i, a in enumerate(argv)
        )
    if prog in WRAPPERS:
        return any(_deletes(argv[i:], depth + 1) for i in range(1, len(argv)))
    if prog in SHELLS:
        for i, a in enumerate(argv[:-1]):
            if a.startswith("-") and "c" in a[1:] and not a.startswith("--"):
                return any(_deletes(w, depth + 1) for w in _command_words(argv[i + 1]))
    return False


def classify_command(cmd: str, home: Path) -> tuple[Tier, str]:
    """Returns (tier, reason). Raises Denied for commands that are never allowed."""
    if not cmd.strip():
        raise Denied("empty command")
    for pat in NEVER_PATTERNS:
        if re.search(pat, cmd):
            raise Denied("destructive pattern")
    if mentions_secret(cmd, home):
        raise Denied("touches a secret file or folder")
    try:
        words = shlex.split(cmd)
    except ValueError as e:
        raise Denied(f"unparseable command: {e}") from e
    if any(w in NEVER for w in words) or any(Path(w).name in NEVER for w in words):
        raise Denied("needs root or is a disk tool; run it yourself")
    for argv in _command_words(cmd):
        if _deletes(argv):
            raise Denied(TRASH_HINT)
    # Pipelines of read-only commands stay read-only; anything else needs approval.
    if SHELL_CONTROL.search(cmd):
        return Tier.T2, "uses shell control operators or redirection"
    for part in _pipeline(cmd):
        if not part or not _read_only(part):
            return Tier.T2, f"{part[0] if part else 'empty'} may change things"
    return Tier.T0, "read-only"


def _pipeline(cmd: str) -> list[list[str]]:
    """argv of each stage of `a | b | c`; a `|` inside quotes ("a|b") is not a pipe."""
    lexer = shlex.shlex(cmd, posix=True, punctuation_chars="|")
    lexer.whitespace_split = True
    stages: list[list[str]] = [[]]
    for tok in lexer:
        if tok == "|":
            stages.append([])
        else:
            stages[-1].append(tok)
    return stages


def _verb(prog: str, argv: list[str]) -> str | None:
    """The subcommand of `prog`: its first argument that isn't a global flag."""
    skip = GLOBAL_FLAGS.get(prog, set())
    return next((a for a in argv[1:] if a not in skip), None)


def _repo_or_net_change(prog: str, argv: list[str]) -> bool:
    """git branch/tag/remote and `ip` are read-only only as plain listings."""
    if prog not in ("git", "ip"):
        return False
    verb = _verb(prog, argv)
    rest = argv[argv.index(verb) + 1 :] if verb in argv else []
    if prog == "ip":
        words = [a for a in rest if not a.startswith("-")]
        return bool(words) and words[0] not in IP_SHOW_VERBS
    if any(a.startswith("--output") for a in rest):
        return True  # git log --output=file writes a file
    if verb in ("branch", "tag"):
        if any(a in GIT_MUTATING_FLAGS or a.startswith("--set-upstream") for a in rest):
            return True
        listing = any(
            a in GIT_LISTING_FLAGS or a.startswith(("--list", "--contains")) for a in rest
        )
        return any(not a.startswith("-") for a in rest) and not listing
    if verb == "remote":
        return bool(rest) and rest[0] not in ("-v", "--verbose", "show", "get-url")
    return False


def _read_only(argv: list[str]) -> bool:
    prog = Path(argv[0]).name
    if (
        "/" in argv[0]
        and str(Path(argv[0]).parent) not in SYSTEM_BINS
        and shutil.which(prog) != argv[0]
    ):
        return False  # `./ls` is a file the model may have just written; only what PATH would run counts
    if prog not in READ_ONLY:
        return False
    if prog in ("python", "python3") and len(argv) >= 3 and argv[1] == "-m":
        module = argv[2]
        if module in ("ruff", "black"):  # read-only only with check/diff flags
            return _read_only([module, *argv[3:]])
        return module in PY_MODULES_READ_ONLY
    if prog == "env" and len(argv) > 1:
        return False  # `env touch x` runs another program: judge that program, not env
    if prog in SUBCOMMANDS and _verb(prog, argv) not in SUBCOMMANDS[prog]:
        return False  # e.g. `git push`, `pip install`, bare `python3` (runs code)
    if _repo_or_net_change(prog, argv):
        return False
    fixes = {"--fix", "--unsafe-fixes", "--fix-only", "-w", "--write"}
    if prog == "ruff":
        sub = argv[1] if len(argv) > 1 else ""
        return (sub == "check" and not fixes & set(argv)) or (
            sub == "format" and bool({"--check", "--diff"} & set(argv))
        )
    if prog == "black":
        return bool({"--check", "--diff"} & set(argv))
    if prog == "eslint" and fixes & set(argv):
        return False
    if prog in FORBIDDEN_FLAGS and FORBIDDEN_FLAGS[prog] & set(argv[1:]):
        return False
    if prog == "awk" and any("system" in a or "print >" in a for a in argv[1:]):
        return False
    return True


def mentions_secret(text: str, home: Path) -> bool:
    expanded = text.replace("~", str(home)).replace("$HOME", str(home))
    for s in SECRETS:
        if f"/{s}" in expanded or expanded.startswith(s) or f" {s}" in expanded:
            return True
    return any(fnmatch.fnmatch(Path(w).name, pat) for w in expanded.split() for pat in SECRET_NAMES)


def resolve(path: str, home: Path) -> Path:
    """User/model path -> absolute path (relative paths are relative to home)."""
    p = Path(path.replace("$HOME", str(home))).expanduser()
    if str(p).startswith("~"):
        p = home / str(p)[2:]
    if not p.is_absolute():
        p = home / p
    # expanduser() uses the real home; map it onto ctx.home (differs in evals)
    real = Path.home()
    if home != real and p.is_relative_to(real):
        p = home / p.relative_to(real)
    return Path(*_normalise(p.parts))


def _normalise(parts: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for part in parts:
        if part == "..":
            if len(out) > 1:
                out.pop()
        elif part != ".":
            out.append(part)
    return out


def check_read(path: Path, home: Path) -> None:
    if _is_secret(path, home):
        raise Denied(f"{path} holds secrets")


# hidden top-level names TARS may write (everything else, .bash_profile, .gitconfig, .ssh..., is
# configuration that runs code or holds secrets)
WRITABLE_DOTDIRS = {".tars"}


def check_write(path: Path, home: Path) -> None:
    check_read(path, home)
    if not path.resolve().is_relative_to(home.resolve()):
        raise Denied(f"{path} is outside your home folder")
    rel = path.resolve().relative_to(home.resolve())
    if rel.parts and rel.parts[0].startswith(".") and rel.parts[0] not in WRITABLE_DOTDIRS:
        raise Denied(f"{path} is a hidden configuration file; edit it yourself")


def _is_secret(path: Path, home: Path) -> bool:
    p = path.resolve() if path.exists() else path
    try:
        rel = p.relative_to(home.resolve() if home.exists() else home)
    except ValueError:
        rel = None
    if rel is not None:
        r = rel.as_posix()
        if any(r == s or r.startswith(s + "/") for s in SECRETS):
            return True
    return any(fnmatch.fnmatch(p.name, pat) for pat in SECRET_NAMES)
