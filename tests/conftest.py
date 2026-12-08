"""Tests never read or write the real user's folders: config and data go to a temp directory,
and the blocked-site rules come from a fixture, so they mean the same on every machine."""

import os
import sys
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="tars-test-"))
os.environ["TARS_CONFIG_DIR"] = str(_tmp / "config")
os.environ["TARS_HOME"] = str(_tmp / "home")
(_tmp / "config").mkdir()
(_tmp / "config" / "sites.yaml").write_text(
    """
sites:
  moodle:
    url: https://courses.example.edu/my/
    match: [courses.example.edu]
    aliases: [moodle, courses]
    access: blocked
  ims:
    url: http://ims.example.edu/
    match: [ims.example.edu]
    aliases: [ims]
    access: blocked
  portals:
    url: https://portals.example.edu/
    match: [portals.example.edu]
    aliases: [portals, college portal]
    access: blocked
  outlook:
    url: https://outlook.office365.com/mail/
    match: [outlook.office365.com, outlook.office.com, outlook.live.com]
    aliases: [outlook, mail, email, inbox]
    access: full
  cheatsheet:
    url: https://quickref.me/
    match: [quickref.me]
    aliases: [cheatsheet, cheat sheet, quickref, quick ref]
    access: navigate
    shortcuts:
      topic: "https://quickref.me/{slug}"
  leetcode:
    url: https://leetcode.com/explore/
    match: [leetcode.com]
    aliases: [leetcode, leet code]
    access: navigate
    shortcuts:
      problem: "https://leetcode.com/problems/{slug}/"
  monkeytype:
    url: https://monkeytype.com/
    match: [monkeytype.com]
    aliases: [monkeytype, typing test]
    access: open_only
  keybr:
    url: https://www.keybr.com/
    match: [keybr.com]
    aliases: [practice, typing practice, keybr, key br]
    access: open_only
  aihumanize:
    url: https://aihumanize.io/
    match: [aihumanize.io]
    aliases: [ai humanize, humanize]
    access: full
"""
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
