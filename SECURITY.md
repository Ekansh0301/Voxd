# Security policy

## Reporting a vulnerability

Please report it **privately**, not in a public issue: use the **Report a vulnerability** button on this
repository's *Security* tab (GitHub private vulnerability reporting). Say what you found, how to
reproduce it, and what it lets someone do. You'll get an answer as soon as a maintainer can read it; please
give us time to fix it before you publish.

## What TARS is, in security terms

TARS is a program that can **see your screen, type, click, run commands and use your logged-in browser**,
driven by a small language model that reads text from pages, files and mail. That is a lot of power, so
the design assumes the model *will* sometimes be wrong or be talked into things, and puts the limits in code.

### What it protects, and how

| Risk | Defence |
|---|---|
| The model does something destructive | Permission tiers in code (`tars/agent/policy.py`, `tools.py`); T2 and T3 actions ask first; shell commands are classified with `shlex` and run in a bubblewrap sandbox (read-only, no network, unless approved) |
| Text from a page, file or mail tries to give it orders | Tool output is labelled as data; an action nobody asked for, taken right after reading outside text, is asked with a "careful, you didn't ask for this" warning |
| It leaks secrets | It never reads `~/.ssh`, keyrings, Firefox profiles, Termius settings or `.env` files (hidden even inside the sandbox) and never types passwords or card, OTP or ID numbers |
| It sends something you didn't mean | Send, submit, pay, post and delete always ask; Ctrl+Enter and closing shortcuts ask |
| It sends your details to a web AI | Names, emails, phone and ID numbers are replaced by placeholders before sending and restored after |
| Permanent data loss | Deleting goes to the Trash; `rm` and friends are refused (also behind wrappers such as `xargs` or `sh -c`); edits keep a backup |
| It controls the computer when you don't expect it | A tap of Right Ctrl stops everything; an orange border shows whenever it clicks or types |
| Another program abuses TARS's access | Permissions are granted to TARS's own app id only; the avatar bus needs a per-run token; the VS Code sockets are private to your user; the Firefox remote port is localhost-only (see the limits below) |

### What is trusted

- **You**, at the keyboard and the microphone. Anything a person at your computer can say, TARS will try.
  It doesn't identify voices.
- **Your own settings** in `~/.config/tars/`, including packs you write (they are your code and run with
  your rights).
- **The release you installed.** `install.sh` and the release files carry SHA-256 checksums.
- The `tars-pttd` service (the only root-run part): it reads input devices, reports only
  "Right Ctrl down / up / cancelled" over a socket only your user can open, and runs sandboxed
  (`tars/data/system/tars-pttd.service.in`). Read `tars/voice/pttd.py`: it is short.

### Known limits

- A 4-billion-parameter model sometimes follows planted text (about 1 in 11 in our injection test). The
  approval question is the backstop, so don't approve something you didn't ask for.
- Anyone with access to your unlocked session can talk to TARS.
- Firefox (TARS) listens for remote control on localhost only, but any program running as your user can use it
  while it is open, and it is your logged-in browser.
- A shell command you approve runs with network access and is not subject to your blocked sites.
- Reminder alarms and other background timers run as your user without a prompt.
- Web AIs (`ask_ai`) are third parties: redaction removes what it recognises, not everything.

## Supported versions

The latest release. Fixes are not backported.
