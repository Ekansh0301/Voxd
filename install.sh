#!/usr/bin/env bash
# Install TARS on Ubuntu 24.04 or 26.04 (GNOME). Read it first; it asks before every step that
# needs sudo, and `--dry-run` shows what it would do without doing it.
#
#   curl -fsSL https://raw.githubusercontent.com/Ekansh0301/tars/main/install.sh -o install.sh
#   less install.sh && bash install.sh
#
# What it does:
#   1. installs the system part, tars-system (the programs TARS uses, the window extension, the
#      launcher), from the latest release, with its checksum checked;
#   2. makes sure there is a Python TARS runs on (3.11 to 3.13), and installs the assistant itself
#      with pipx, for your user only;
#   3. runs `tars setup`, which downloads the models and asks before each remaining step.
# Options:  --dry-run   --yes (don't ask)   TARS_VERSION=v0.3.0 (default: the latest release)
set -euo pipefail

REPO="Ekansh0301/tars"
DRY="${DRY:-0}"
YES="${YES:-0}"

log() { printf '%s\n' "$*" >&2; }
say() { printf '\n==> %s\n' "$*" >&2; }
run() { # show a command, and run it unless this is a dry run (its output goes to stderr)
    printf '    $ %s\n' "$*" >&2
    [[ $DRY -eq 1 ]] || "$@" >&2
}
ask() { # ask a yes/no question on the terminal, even when this script is piped in
    [[ $YES -eq 1 || $DRY -eq 1 ]] && return 0
    local reply
    read -r -p "$1 [y/N] " reply </dev/tty || return 1
    [[ "$reply" =~ ^[Yy] ]]
}

# TARS runs on Python 3.11 to 3.13: the voice library doesn't install on 3.14, which is all that stock
# Ubuntu 26.04 has. So pipx is told which Python to use, and if there is none, one is fetched.
SUPPORTED_PYTHONS=(python3.12 python3.13 python3.11)
pick_python() { # the first supported Python on this computer that can make virtual environments
    local p
    for p in "${SUPPORTED_PYTHONS[@]}"; do
        if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import venv, ensurepip' >/dev/null 2>&1; then
            echo "$p"
            return 0
        fi
    done
    return 1
}
ensure_python() { # prints a Python TARS can use; fetches Python 3.12 with uv (no sudo) if there is none
    local py
    if py="$(pick_python)"; then
        echo "$py"
        return 0
    fi
    log "    No Python 3.11, 3.12 or 3.13 here (the default python3 is $(python3 -c 'import sys; print(sys.version.split()[0])' 2>/dev/null || echo missing))."
    log "    TARS can fetch Python 3.12 for itself with uv: about 40 MB into your home folder, no sudo."
    ask "    Do that?" || return 1
    export PATH="$HOME/.local/bin:$PATH"
    command -v uv >/dev/null 2>&1 || run pipx install uv
    run uv python install 3.12
    if [[ $DRY -eq 1 ]]; then
        echo python3.12
    else
        uv python find 3.12
    fi
}
[[ "${TARS_INSTALL_SOURCE_ONLY:-}" == 1 ]] && return 0 2>/dev/null || true # for tests: stop after the definitions

for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY=1 ;;
        --yes | -y) YES=1 ;;
        -h | --help) sed -n '2,15p' "$0"; exit 0 ;;
        *) echo "unknown option: $arg" >&2; exit 2 ;;
    esac
done

say "Checking this computer"
. /etc/os-release
log "    $PRETTY_NAME, session: ${XDG_SESSION_TYPE:-unknown}, desktop: ${XDG_CURRENT_DESKTOP:-unknown}"
if [[ "${ID:-}" != "ubuntu" || ! "${VERSION_ID:-}" =~ ^(24\.04|26\.04)$ ]]; then
    log "    TARS is tested on Ubuntu 24.04 and 26.04. This isn't one of them, so it may not work."
    ask "    Continue anyway?" || exit 1
fi
[[ "${XDG_CURRENT_DESKTOP:-}" == *GNOME* ]] || log "    TARS needs the GNOME desktop for window control; other desktops aren't supported."

VERSION="${TARS_VERSION:-latest}"
API="https://api.github.com/repos/$REPO/releases/latest"
[[ "$VERSION" == latest ]] || API="https://api.github.com/repos/$REPO/releases/tags/$VERSION"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

say "Finding the release"
RELEASE_JSON="$(curl -fsSL "$API" 2>/dev/null || true)"
asset() { # the download URL of the release file whose name matches $1
    python3 -c '
import json, re, sys
try:
    data = json.loads(sys.stdin.read())
except ValueError:
    sys.exit(0)
for a in data.get("assets", []):
    if re.fullmatch(sys.argv[1], a["name"]):
        print(a["browser_download_url"])
        break' "$1" <<<"$RELEASE_JSON"
}
DEB_URL="$(asset 'tars-system_.*_all\.deb')"
WHL_URL="$(asset 'tars_agent-.*\.whl')"
SUMS_URL="$(asset 'SHA256SUMS')"

if [[ -n "$DEB_URL" && -n "$WHL_URL" ]]; then
    log "    release: $(basename "$WHL_URL")"
    if [[ -z "$SUMS_URL" ]]; then
        log "    this release has no SHA256SUMS file, so its downloads can't be checked: stopping."
        exit 1
    fi
else
    if [[ "$VERSION" != latest ]]; then
        log "    release $VERSION wasn't found (a typo, or GitHub's rate limit: try again in a while): stopping."
        exit 1
    fi
    log "    no release found (GitHub may be limiting requests). The alternative is the programs by name and"
    log "    the code from git (the main branch): newer than any release, and not checked against a checksum."
    ask "    Install that instead?" || exit 1
fi

say "Step 1 of 3: the system part (needs sudo)"
log "    installs the programs TARS uses (bubblewrap, tmux, tesseract, audio libraries, Node.js...),"
log "    the GNOME window extension, and the launcher. It does not start any service."
if ask "    Install it?"; then
    if [[ -n "$DEB_URL" ]]; then
        run curl -fsSL "$DEB_URL" -o "$WORK/$(basename "$DEB_URL")"
        if [[ -n "$SUMS_URL" ]]; then
            run curl -fsSL "$SUMS_URL" -o "$WORK/SHA256SUMS"
            [[ $DRY -eq 1 ]] || (cd "$WORK" && grep "$(basename "$DEB_URL")" SHA256SUMS | sha256sum -c - >&2)
        fi
        run sudo apt-get update
        run sudo apt-get install -y "$WORK/$(basename "$DEB_URL")"
    else
        run sudo apt-get update
        run sudo apt-get install -y python3 python3-venv pipx bubblewrap tmux tesseract-ocr poppler-utils \
            wireplumber libnotify-bin libglib2.0-bin patch nodejs npm libportaudio2 libxcb-cursor0 libxkbcommon-x11-0 git
    fi
else
    log "    skipped (TARS will tell you what is missing: tars doctor)"
fi

say "Step 2 of 3: the assistant (for your user only; no sudo)"
command -v pipx >/dev/null || [[ $DRY -eq 1 ]] || { log "    pipx isn't installed; run: sudo apt install pipx"; exit 1; }
PY="$(ensure_python)" || { log "    can't continue without a supported Python"; exit 1; }
log "    using $PY"
if [[ -n "$WHL_URL" ]]; then
    run curl -fsSL "$WHL_URL" -o "$WORK/$(basename "$WHL_URL")"
    if [[ -n "$SUMS_URL" ]]; then
        [[ -f "$WORK/SHA256SUMS" ]] || run curl -fsSL "$SUMS_URL" -o "$WORK/SHA256SUMS"
        [[ $DRY -eq 1 ]] || (cd "$WORK" && grep "$(basename "$WHL_URL")" SHA256SUMS | sha256sum -c - >&2)
    fi
    run pipx install --python "$PY" --force "$WORK/$(basename "$WHL_URL")"
else
    run pipx install --python "$PY" --force "git+https://github.com/$REPO"
fi
run pipx ensurepath

say "Step 3 of 3: setup (downloads the models and asks before each step)"
if ask "    Run 'tars setup' now?"; then
    if [[ $DRY -eq 1 ]]; then
        log "    \$ tars setup --dry-run"
    else
        PATH="$HOME/.local/bin:$PATH" tars setup
    fi
else
    log "    later, run:  tars setup"
fi

say "Done"
log "    Open a new terminal (so the PATH is updated), run: tars doctor, then: tars"
