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
#   2. installs the assistant itself with pipx, for your user only;
#   3. runs `tars setup`, which downloads the models and asks before each remaining step.
# Options:  --dry-run   --yes (don't ask)   TARS_VERSION=v0.3.0 (default: the latest release)
set -euo pipefail

REPO="Ekansh0301/tars"
DRY=0
YES=0
for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY=1 ;;
        --yes | -y) YES=1 ;;
        -h | --help) sed -n '2,15p' "$0"; exit 0 ;;
        *) echo "unknown option: $arg" >&2; exit 2 ;;
    esac
done

say() { printf '\n==> %s\n' "$*"; }
run() { # show a command, and run it unless this is a dry run
    printf '    $ %s\n' "$*"
    [[ $DRY -eq 1 ]] || "$@"
}
ask() { # ask a yes/no question on the terminal, even when this script is piped in
    [[ $YES -eq 1 || $DRY -eq 1 ]] && return 0
    local reply
    read -r -p "$1 [y/N] " reply </dev/tty || return 1
    [[ "$reply" =~ ^[Yy] ]]
}

say "Checking this computer"
. /etc/os-release
echo "    $PRETTY_NAME, session: ${XDG_SESSION_TYPE:-unknown}, desktop: ${XDG_CURRENT_DESKTOP:-unknown}"
if [[ "${ID:-}" != "ubuntu" || ! "${VERSION_ID:-}" =~ ^(24\.04|26\.04)$ ]]; then
    echo "    TARS is tested on Ubuntu 24.04 and 26.04. This isn't one of them, so it may not work."
    ask "    Continue anyway?" || exit 1
fi
[[ "${XDG_CURRENT_DESKTOP:-}" == *GNOME* ]] || echo "    TARS needs the GNOME desktop for window control; other desktops aren't supported."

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
    echo "    release: $(basename "$WHL_URL")"
else
    echo "    no release found: installing the programs by name and the code from git (the main branch)."
fi

say "Step 1 of 3: the system part (needs sudo)"
echo "    installs the programs TARS uses (bubblewrap, tmux, tesseract, audio libraries, Node.js...),"
echo "    the GNOME window extension, and the launcher. It does not start any service."
if ask "    Install it?"; then
    if [[ -n "$DEB_URL" ]]; then
        run curl -fsSL "$DEB_URL" -o "$WORK/$(basename "$DEB_URL")"
        if [[ -n "$SUMS_URL" ]]; then
            run curl -fsSL "$SUMS_URL" -o "$WORK/SHA256SUMS"
            [[ $DRY -eq 1 ]] || (cd "$WORK" && grep "$(basename "$DEB_URL")" SHA256SUMS | sha256sum -c -)
        fi
        run sudo apt-get update
        run sudo apt-get install -y "$WORK/$(basename "$DEB_URL")"
    else
        run sudo apt-get update
        run sudo apt-get install -y python3 python3-venv pipx bubblewrap tmux tesseract-ocr poppler-utils \
            wireplumber libnotify-bin libglib2.0-bin patch nodejs npm libportaudio2 libxcb-cursor0 libxkbcommon-x11-0 git
    fi
else
    echo "    skipped (TARS will tell you what is missing: tars doctor)"
fi

say "Step 2 of 3: the assistant (for your user only; no sudo)"
command -v pipx >/dev/null || [[ $DRY -eq 1 ]] || { echo "    pipx isn't installed; run: sudo apt install pipx" >&2; exit 1; }
if [[ -n "$WHL_URL" ]]; then
    run curl -fsSL "$WHL_URL" -o "$WORK/$(basename "$WHL_URL")"
    if [[ -n "$SUMS_URL" ]]; then
        [[ -f "$WORK/SHA256SUMS" ]] || run curl -fsSL "$SUMS_URL" -o "$WORK/SHA256SUMS"
        [[ $DRY -eq 1 ]] || (cd "$WORK" && grep "$(basename "$WHL_URL")" SHA256SUMS | sha256sum -c -)
    fi
    run pipx install --force "$WORK/$(basename "$WHL_URL")"
else
    run pipx install --force "git+https://github.com/$REPO"
fi
run pipx ensurepath

say "Step 3 of 3: setup (downloads the models and asks before each step)"
if ask "    Run 'tars setup' now?"; then
    if [[ $DRY -eq 1 ]]; then
        echo "    \$ tars setup --dry-run"
    else
        PATH="$HOME/.local/bin:$PATH" tars setup
    fi
else
    echo "    later, run:  tars setup"
fi

say "Done"
echo "    Open a new terminal (so the PATH is updated), run: tars doctor, then: tars"
