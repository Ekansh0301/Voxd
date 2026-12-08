# Setting up TARS

TARS needs some one-time setup because Ubuntu on Wayland (rightly) doesn't let
an app read keys, take screenshots, type, or move other windows without asking.
Each step below says what it gives TARS and how to undo it.

**Needs:** Ubuntu 26.04 (GNOME 50, Wayland), an NVIDIA GPU with 4 GB or more,
its driver, the CUDA 12 toolkit (`nvcc`, only to build llama.cpp; TARS brings its own
CUDA 12 libraries, so the system can move to CUDA 13 later), Python 3.11, cmake, git, and about
9 GB of disk. Models and binaries go to `~/.local/share/tars/`, never into the repo.

## 1. Models, llama.cpp and the Python environment

```bash
git clone https://github.com/Ekansh0301/Voxd.git tars && cd tars
bash scripts/setup.sh           # llama.cpp (CUDA, Pascal/MMQ kernels), llama-swap, models (~4.5 GB), .venv
bash scripts/gen_llama_swap.sh  # writes ~/.config/tars/llama-swap.yaml
```

`setup.sh` is safe to re-run and resumes interrupted downloads. `--bench-models` also
fetches the candidates the benchmarks compare (~6 GB; TARS doesn't use them). It builds
llama.cpp with the MMQ kernel path, which prefills about 3× faster on GTX 16-series
cards than the default build. TARS starts the model server (llama-swap) itself;
you don't need to run it.

**Avatar:** Live2D's licence requires you to download two files yourself: the
[Cubism SDK for Web](https://www.live2d.com/en/sdk/download/web/) and the
[Mao sample](https://www.live2d.com/en/learn/sample/). Put both zips in `~/Downloads`;
`setup.sh` unpacks them and builds the avatar (`python -m tars.ui.live2d.build`).
None of Live2D's files enter this repo. Without them, run TARS with `--no-avatar`.

## 2. The `tars` command and app icon

```bash
bash scripts/install_launcher.sh   # ~/.local/bin/tars and the TARS entry in the app grid
```

## 3. Push-to-talk (Right Ctrl)

```bash
sudo bash scripts/install_pttd.sh  # read it first
```

A small sandboxed system service, `tars-pttd`, watches only the Right Ctrl key and
reports "down", "up" or "cancelled": nothing about any other key. That's why you
don't need to join the `input` group, which would let every program read every
keystroke. Without it, `tars --ptt stdin` uses Enter in the terminal instead.
Remove: `sudo systemctl disable --now tars-pttd.socket`.

## 4. Window focus: the TARS GNOME extension

```bash
bash scripts/install_gnome_extension.sh   # then log out and back in once
```

Lets TARS list your windows and bring one to the front, and nothing else. Wayland
gives apps no other way to do that, and TARS needs it to type into the right app,
sync Super Productivity, or bring a window forward before typing.
Remove: `gnome-extensions disable tars-windows@tars.local`.

## 5. Screenshots (for apps that hide their contents)

GNOME 50 only shows its "Allow screenshot?" prompt to the app in front, and TARS
has no window of its own, so grant it once by hand:

```bash
busctl --user call org.freedesktop.impl.portal.PermissionStore /org/freedesktop/impl/portal/PermissionStore org.freedesktop.impl.portal.PermissionStore SetPermission sbssas screenshot true screenshot org.tars.TARS 1 yes
```

It applies to TARS's own app id (`org.tars.TARS`) only; Flameshot and other apps
are unaffected. Revoke: the same command with `DeletePermission sss screenshot screenshot org.tars.TARS`.
To make TARS drop it after every capture instead, set `screen.keep_screenshot_permission: false`.

## 6. Keyboard and mouse

```bash
.venv/bin/python -m tars.perception.keyboard   # GNOME asks once: allow remote interaction
```

Approve the dialog. GNOME remembers it through a restore token kept in
`~/.local/share/tars/remote-desktop.token` (readable only by you), and shows a
remote-control icon in the top bar whenever TARS is using it.
Revoke: delete that file.

## 7. Your Firefox

Start Firefox from the **Firefox (TARS)** entry (TARS also starts it itself when it
needs to). It's your normal profile with remote control switched on for
localhost only; the address bar shows stripes while it is. If ordinary Firefox is
already open, TARS asks you to close it first. The launcher sets
`remote.prefs.recommended = false` in your profile, so remote control doesn't switch
on Firefox's test settings (password saving off, popup blocker off...).

## 8. VS Code (optional)

```bash
bash scripts/install_vscode_extension.sh   # reload open VS Code windows afterwards
```

A ~100-line extension that lets TARS read, never change, the active file, the
Problems list and recent integrated-terminal output, over a socket only you can
open. Remove: `code --uninstall-extension tars.tars-bridge`.

## 9. App-specific bits

- **Accessibility:** `gsettings set org.gnome.desktop.interface toolkit-accessibility true`
  so Firefox, Electron and Qt apps expose their buttons and text to TARS (GTK apps
  always do). Undo: the same with `false`.
- **Super Productivity:** Settings → Misc → *Enable local REST API* (for reminders
  and "what's my next task").
- **Audacious:** nothing to set up. TARS drives it with its own `audtool` command and plays only
  what is in its playlists (here on the external `1TB` drive; TARS says so if it isn't plugged in).
  Playlist names that are short codes get spoken names in `config/apps.yaml` (`audacious:` →
  `playlists:`): edit them there. Pause, next and previous use Audacious's MPRIS plugin (on by default).
- **Microphone:** at 100% input volume the built-in mic clips, which garbles speech
  recognition; TARS warns at startup if it does. `wpctl set-volume @DEFAULT_AUDIO_SOURCE@ 45%`.

## 10. Your profile (optional)

For filling forms, and so TARS can keep your details out of anything it sends to a
web AI, write `~/.config/tars/profile.yaml` yourself:

```yaml
name: Your Name
email: you@example.com
phone: "+91 98765 43210"
roll_number: "2021xxxxx"
college: Your College
```

Never put passwords there; TARS won't type them anyway.

## Check it works

```bash
tars                       # hold Right Ctrl and say "what time is it?", or type in the box
.venv/bin/python -m pytest # unit tests
```

See [USAGE.md](USAGE.md) for what to say, and [TROUBLESHOOTING.md](TROUBLESHOOTING.md)
if something doesn't respond.
