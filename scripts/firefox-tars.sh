#!/usr/bin/env bash
# Kept so existing launchers keep working: the real script ships inside the package.
exec "$(dirname "$(readlink -f "$0")")/../tars/data/firefox-tars.sh" "$@"
