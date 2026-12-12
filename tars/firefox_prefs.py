#!/usr/bin/env python3
"""
Undo Firefox's automation settings in your profile, and stop them coming back.

When Firefox starts with remote control on (the Firefox (TARS) launcher), it switches
on ~100 "recommended" test settings: password saving, the popup blocker, safe browsing
and add-on updates off, a hidden bookmarks bar, dummy sync and update servers... It
undoes them on a clean quit, but if Firefox is killed or crashes they stay in prefs.js,
and from then on Firefox treats them as yours. This removes every setting that still
holds exactly the automation value (keeping a backup of prefs.js), and sets
remote.prefs.recommended = false so remote control never applies them again.

Firefox must be closed (it rewrites prefs.js when it quits).
    python3 -m tars.firefox_prefs           # report and fix
    python3 -m tars.firefox_prefs --check   # report only
    python3 -m tars.firefox_prefs --restore-session   # also: next start restores tabs

--restore-session sets Firefox's own one-time "restore my windows and tabs" flag (what its
Restart uses), for when TARS reopens Firefox after it was closed for TARS's sake.
"""

import configparser
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# Firefox's own file with the list of automation settings: the snap's, or the deb's.
OMNI_CANDIDATES = [Path("/snap/firefox/current/usr/lib/firefox/omni.ja"),
                   Path("/usr/lib/firefox/omni.ja"), Path("/usr/lib/firefox-esr/omni.ja")]  # fmt: skip
OMNI = next((p for p in OMNI_CANDIDATES if p.exists()), OMNI_CANDIDATES[0])
SOURCE = "chrome/remote/content/shared/RecommendedPreferences.sys.mjs"
ROOTS = [Path.home() / "snap/firefox/common/.mozilla/firefox", Path.home() / ".mozilla/firefox"]
OPT_OUT = 'user_pref("remote.prefs.recommended", false);'
RESUME = "browser.sessionstore.resume_session_once"
USER_PREF = re.compile(r'^user_pref\("([^"]+)",\s*(.*)\);$')


def automation_prefs() -> dict:
    # Python's zipfile can't open omni.ja (it's an optimised jar); unzip can.
    src = subprocess.run(["unzip", "-p", str(OMNI), SOURCE], capture_output=True, text=True).stdout
    if "COMMON_PREFERENCES" not in src:
        sys.exit(f"couldn't read the automation settings list from {OMNI}")
    body = src[src.index("COMMON_PREFERENCES") : src.index("export const RecommendedPreferences")]
    prefs = {}
    for k, v in re.findall(r'\[\s*"([^"]+)",\s*([^\]]+?)\s*,?\s*\]', body, re.S):
        try:
            prefs[k] = json.loads(v.strip().rstrip(","))
        except ValueError:
            pass
    return prefs


def profiles() -> list[Path]:
    found = []
    for root in ROOTS:
        ini = configparser.ConfigParser()
        if not ini.read(root / "profiles.ini"):
            continue
        for s in ini.sections():
            if "Path" in ini[s]:
                p = ini[s]["Path"]
                path = root / p if ini[s].get("IsRelative", "1") == "1" else Path(p)
                if (path / "prefs.js").exists():
                    found.append(path)
    return found


def fix(profile: Path, rec: dict, check: bool) -> None:
    prefs_js = profile / "prefs.js"
    lines = prefs_js.read_text().splitlines()
    if OPT_OUT in lines:
        # Remote control can't set them any more, so any matching value now is one
        # Firefox or you set in normal use (e.g. the download panel having been shown).
        print(f"{profile.name}: ok (remote.prefs.recommended is off)")
        return
    keep, stuck = [], []
    for line in lines:
        m = USER_PREF.match(line)
        if m and m.group(1) in rec:
            try:
                same = json.loads(m.group(2)) == rec[m.group(1)]
            except ValueError:
                same = False
            if same:
                stuck.append(m.group(1))
                continue
        keep.append(line)
    print(
        f"{profile.name}: {len(stuck)} automation settings stuck; remote.prefs.recommended not yet off"
    )
    if check:
        return
    backup = profile / f"prefs.js.before-tars-fix-{time.strftime('%Y%m%d-%H%M%S')}"
    backup.write_text(prefs_js.read_text())
    _write(prefs_js, "\n".join(keep + [OPT_OUT]) + "\n")
    print(f"  fixed; the old file is kept as {backup.name}")


def _write(path: Path, text: str) -> None:
    """Replace the file in one step, so a crash can't leave half a prefs.js."""
    tmp = path.with_name(path.name + ".tars-tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def main() -> None:
    check = "--check" in sys.argv
    if (
        not check
        and subprocess.run(["pgrep", "-x", "firefox"], capture_output=True).returncode == 0
    ):
        sys.exit("Firefox is running. Close it (Ctrl+Q), then run this again.")
    rec = automation_prefs()
    for profile in profiles():
        fix(profile, rec, check)
        if "--restore-session" in sys.argv and not check:
            prefs_js = profile / "prefs.js"
            lines = [ln for ln in prefs_js.read_text().splitlines() if RESUME not in ln]
            backup = profile / f"prefs.js.before-tars-restore-{time.strftime('%Y%m%d-%H%M%S')}"
            backup.write_text(prefs_js.read_text())
            _write(prefs_js, "\n".join([*lines, f'user_pref("{RESUME}", true);']) + "\n")


if __name__ == "__main__":
    main()
