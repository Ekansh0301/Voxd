# Installing TARS

TARS needs a few permissions an app doesn't have by default on Ubuntu (reading one key, looking at the
screen, typing and clicking for you, listing windows), because Wayland rightly doesn't give them away.
`tars setup` asks for each one, says what it does, and every step below says how to undo it.

**Needs:** Ubuntu 24.04 or 26.04 with the GNOME desktop (Wayland; X11 works as best effort), about 6 GB of
disk for the models, 4 GB of free RAM, a microphone and speakers, Firefox. An NVIDIA GPU with 4 GB or more
is best; without one TARS runs a smaller model on the CPU (slower, less accurate).

## The quick way

```bash
curl -fsSL https://raw.githubusercontent.com/Ekansh0301/tars/main/install.sh -o install.sh
less install.sh
bash install.sh            # or: bash install.sh --dry-run   to see everything first
```

Then `tars doctor` (what is missing, with the fix for each) and `tars` to start.

## The same, by hand

```bash
# 1. the system part: the programs TARS uses, the GNOME extension, the launcher (needs sudo)
sudo apt install ./tars-system_*_all.deb          # from the release page; it pulls every dependency

# 2. the assistant, for your user only. TARS runs on Python 3.11 to 3.13, but stock Ubuntu 26.04 has
#    only 3.14, so get one without sudo (skip these two lines if you already have python3.12):
pipx install uv && uv python install 3.12
pipx install --python "$(uv python find 3.12)" ./tars_agent-*.whl     # from the same release

# 3. everything else, step by step, asking before each
tars setup --dry-run                               # what it would do; changes nothing
tars setup
```

Without the `.deb`, `tars setup` installs the packages by name and the extension for your user. A file
from a release is checked against `SHA256SUMS` by `install.sh`; do the same by hand with `sha256sum -c`.

## What `tars setup` does

Each step is skipped if it is already done, so it is safe to run again. `tars setup --only models` runs
just the named steps.

| Step | What it does | Changes the system? | Undo |
|---|---|---|---|
| `apt` | installs the programs TARS uses (sandbox, OCR, audio libraries, Node.js for the Firefox driver...) | yes (sudo) | `sudo apt remove <package>` |
| `gpu-libs` | NVIDIA GPUs only: CUDA 12 libraries into TARS's own Python environment, so the system CUDA version doesn't matter | no | `pipx uninstall tars-agent` |
| `server` | downloads a pinned llama.cpp build for your hardware (CUDA, Vulkan or CPU) into `~/.local/share/tars/opt` | no | delete that folder |
| `swap` | downloads llama-swap, which gives TARS one local model address | no | same |
| `models` | downloads the language model, speech recognition and the voice (sizes shown first; resumable, checksummed) | no | delete `~/.local/share/tars/models` |
| `server-config` | writes `~/.config/tars/llama-swap.yaml` for your hardware profile, never over an existing one | no | delete the file |
| `key-service` | installs `tars-pttd`, a small sandboxed service. It reads key events from your keyboards (that is what the system lets it do) but reports only Right Ctrl down, up, or cancelled (another key was pressed meanwhile), over a socket only you can open. It does not add you to the `input` group; no other key leaves the process. Read `tars/voice/pttd.py` first | yes (sudo) | `sudo systemctl disable --now tars-pttd.socket` |
| `extension` | installs the GNOME extension that lists windows and focuses one, nothing else (log out and in once) | yes | `gnome-extensions disable tars-windows@tars.local` |
| `launcher` | adds TARS and "Firefox (TARS)" to the application grid | no | delete the two `.desktop` files it names |
| `accessibility` | turns on GNOME's accessibility setting, which is how apps expose their buttons and text | yes (a setting) | `gsettings set org.gnome.desktop.interface toolkit-accessibility false` |
| `screenshots` | allows screenshots for **TARS only** (its own app id `org.tars.TARS`; no other app) | yes | `busctl --user call org.freedesktop.impl.portal.PermissionStore /org/freedesktop/impl/portal/PermissionStore org.freedesktop.impl.portal.PermissionStore DeletePermission sss screenshot screenshot org.tars.TARS` |
| `keyboard` | GNOME asks once whether TARS may type and click for you (an icon shows in the top bar while it does) | yes | delete `~/.local/share/tars/remote-desktop.token` |
| `vscode` | optional: a read-only extension that shows TARS the open file and its errors | no | `code --uninstall-extension tars.tars-bridge` |

Everything lives in two folders, `~/.local/share/tars/` (models, programs, databases, logs) and
`~/.config/tars/` (your settings). Remove them to remove TARS's data.

## Your Firefox

Start Firefox from the **Firefox (TARS)** launcher (TARS also starts it when it needs to). It is your
normal profile with remote control switched on for this computer only; the address bar shows stripes
while it is on. If ordinary Firefox is already open, TARS asks to restart it and your tabs come back. The
launcher sets `remote.prefs.recommended = false`, so remote control never switches on Firefox's test
settings (password saving off, popup blocker off).

## Optional pieces

- **Super Productivity:** Settings → Misc → *Enable local REST API*, for reminders and "what's my next
  task?".
- **Audacious, Termius, VS Code:** nothing to set up; their packs load when the app is installed
  ([APPS.md](APPS.md)).
- **The Live2D avatar** instead of the built-in orb: [AVATAR.md](AVATAR.md).
- **Your profile**, for filling forms and for keeping your details out of what TARS sends to a web AI:
  write `~/.config/tars/profile.yaml` yourself.

  ```yaml
  name: Your Name
  email: you@example.com
  phone: "+1 555 0100"
  roll_number: "12345"      # any id field you use on forms
  college: Your School
  ```

  Never put passwords there; TARS won't type them anyway.
- **Microphone level:** at 100% input volume most laptop microphones clip, which garbles speech
  recognition; `tars doctor` warns about it. `wpctl set-volume @DEFAULT_AUDIO_SOURCE@ 45%`.
- **GTX 16-series cards (1650, 1660):** llama.cpp's ready-made CUDA build reads prompts about 3× slower on
  them. If that matters, `scripts/build-llama-mmq.sh` builds the faster variant (needs the CUDA 12 toolkit).

## Update and uninstall

```bash
pipx upgrade tars-agent && tars doctor          # the program
sudo apt install ./tars-system_<new>_all.deb    # the system part, from a newer release
tars uninstall --dry-run     # what it would remove: key service, extension, launchers, permissions
tars uninstall --purge       # also your models, databases and settings (asks; cannot be undone)
pipx uninstall tars-agent; sudo apt remove tars-system
```

## If something doesn't work

Run `tars doctor`; it names the problem and the command that fixes it. Then
[TROUBLESHOOTING.md](TROUBLESHOOTING.md).
