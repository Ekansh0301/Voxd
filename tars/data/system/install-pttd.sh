#!/usr/bin/env bash
# Install (or remove) tars-pttd, the push-to-talk key watcher. Run it yourself:
#
#   sudo TARS_PKG=<the tars package folder> bash install-pttd.sh                 # Right Ctrl
#   sudo TARS_PKG=... bash install-pttd.sh KEY_RIGHTCTRL,BTN_SIDE   # + mouse side button
#   sudo TARS_PKG=... bash install-pttd.sh --uninstall
# (`tars setup` runs this for you, after showing what it does.)
#
# What it does: copies tars/voice/pttd.py to a root-owned path (so nothing in
# your home folder can swap the code that sees keyboard input), installs a
# hardened systemd service + socket, and starts it. It does NOT add you to the
# `input` group. Read tars/voice/pttd.py and tars/data/system/tars-pttd.* first.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then echo "run with sudo"; exit 1; fi
# From the Python package (TARS_PKG), or from the tars-system .deb (TARS_PTTD and TARS_SYS).
PKG="${TARS_PKG:-}"
SYS="${TARS_SYS:-${PKG:+$PKG/data/system}}"
PTTD="${TARS_PTTD:-${PKG:+$PKG/voice/pttd.py}}"
UNITS=/etc/systemd/system

if [[ "${1:-}" == "--uninstall" ]]; then  # needs no user name: the package removal runs it too
    systemctl disable --now tars-pttd.socket tars-pttd.service 2>/dev/null || true
    rm -f "$UNITS/tars-pttd.socket" "$UNITS/tars-pttd.service" /usr/local/lib/tars/tars-pttd.py
    rmdir /usr/local/lib/tars 2>/dev/null || true
    systemctl daemon-reload
    echo "tars-pttd removed"
    exit 0
fi
USER_NAME="${SUDO_USER:?run via sudo from your own account}"

[[ -n "$SYS" && -n "$PTTD" ]] || { echo "set TARS_PKG (or TARS_SYS and TARS_PTTD)"; exit 1; }
TRIGGER="${1:-KEY_RIGHTCTRL}"
[[ "$TRIGGER" =~ ^[A-Z0-9_,]+$ ]] || { echo "bad trigger: $TRIGGER"; exit 1; }

install -D -o root -g root -m 0755 "$PTTD" /usr/local/lib/tars/tars-pttd.py
sed "s|@USER@|$USER_NAME|g" "$SYS/tars-pttd.socket.in" > "$UNITS/tars-pttd.socket"
sed "s|@TRIGGER@|$TRIGGER|g" "$SYS/tars-pttd.service.in" > "$UNITS/tars-pttd.service"
systemctl daemon-reload
systemctl enable --now tars-pttd.socket
systemctl restart tars-pttd.service 2>/dev/null || true
echo "tars-pttd installed (trigger: $TRIGGER). Socket: /run/tars-pttd.sock (owner $USER_NAME)."
echo "Test:  python3 -c \"import socket; s=socket.socket(socket.AF_UNIX); s.connect('/run/tars-pttd.sock'); [print(l) for l in s.makefile()]\""
