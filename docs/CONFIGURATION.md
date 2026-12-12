# Configuration

TARS ships neutral defaults. Everything that is yours (sites, apps, speech words, your name) lives in
your own folder and is laid over them, so updating TARS never overwrites it and nothing personal is ever
part of the program.

| Where | What |
|---|---|
| `~/.config/tars/` | your settings (`TARS_CONFIG_DIR` moves it; `XDG_CONFIG_HOME` is followed) |
| `~/.local/share/tars/` | models, programs, databases, logs, the avatar (`TARS_HOME` moves it) |
| `tars/data/` inside the program | the defaults; don't edit them, write your own file instead |

## How the layers combine

For each file, TARS reads its default and then your file of the same name. Dictionaries merge key by key,
so you write only what you add or change; a list or a single value in your file replaces the default.

```yaml
# ~/.config/tars/tars.yaml
user_name: Sam                  # how TARS addresses you
personality: {humor: 40}        # only this key changes; honesty and verbosity keep their defaults
voice:
  stt:
    hotwords: [TARS, Kubernetes, my-project]   # a list replaces the default, so write all of it
```

Files you can write: `tars.yaml` (below), `sites.yaml` (below), `apps.yaml` ([APPS.md](APPS.md)),
`mcp.json` (more tool servers), `profiles.yaml` and `versions.yaml` (hardware profiles and pinned
downloads), `profile.yaml` (your details, for forms; [SETUP.md](SETUP.md)), and `packs/*.py`
([APPS.md](APPS.md)). `tars doctor` reports the folder, your sites, the packs and your profile file.

## Settings (`tars.yaml`)

| Key | Meaning |
|---|---|
| `user_name`, `assistant_name` | how TARS speaks to you, and what it calls itself |
| `personality.humor` / `honesty` / `verbosity` | 0-100, 0-100, low / medium / high; also changeable by voice ("humor 40%") |
| `profile` | `auto`, or a hardware profile: `nvidia-4gb`, `nvidia-8gb`, `vulkan`, `cpu` |
| `llm.context` | the model's context window in tokens; `auto` takes the profile's |
| `voice.stt.model` / `device` / `compute_type` | `auto` takes the profile's; or name your own |
| `voice.stt.hotwords` | words speech recognition should favour: names it would mishear. Keep it short |
| `voice.tts.voice` | the Kokoro voice (`af_heart`, `bm_george`...) |
| `voice.avatar` / `voice.avatar_style` | show the avatar window; `auto` (Live2D when built, else the orb) or `orb` |
| `terminal` | the terminal TARS opens (`ghostty`, `gnome-terminal`...); empty = your system's default |
| `packs` | `name: false` switches an app pack off, `name: true` forces it on |
| `screen.keep_screenshot_permission` | keep TARS's screenshot permission between captures |

## Sites (`sites.yaml`)

Every browser action TARS takes is checked against these rules first, so this is where you decide what it
may touch. Each site has an `access` level:

| `access` | TARS may |
|---|---|
| `full` | read the page and act on it (click, type, fill); sending, submitting and posting still ask you |
| `navigate` | open, read and click links; never type into fields or submit (the default for unlisted sites) |
| `open_only` | open or focus the site, nothing else |
| `blocked` | never open, read, screenshot or act on it; tabs on it are hidden from TARS |

```bash
tars sites list
tars sites block intranet.example.org        # blocked
tars sites add wiki.example.org --access full --as wiki
tars sites allow github --access navigate    # limit a site TARS ships with
tars sites remove wiki
```

Or write the file yourself; only the sites you add or change:

```yaml
# ~/.config/tars/sites.yaml
sites:
  intranet:
    url: https://intranet.example.org/
    match: [intranet.example.org]      # host, with an optional path prefix; the most specific wins
    aliases: [intranet, work portal]   # what you say out loud
    access: blocked
  github:
    access: navigate                   # change one field of a site TARS ships with
default_access: navigate               # for sites that aren't listed
```

A site can also have `shortcuts` (a URL template with `{q}` or `{slug}`) so "search YouTube for lofi" is one
step; see `tars/data/sites.yaml`. TARS ships a few well-known sites (GitHub, YouTube, ChatGPT, Gemini,
Claude, AI Studio) and blocks nothing.

## Hardware profiles

`tars doctor` shows the profile your machine gets and whether its numbers were measured:

| Profile | For | Model | Context | Speech recognition |
|---|---|---|---|---|
| `nvidia-4gb` | an NVIDIA GPU with 3.5 to 6.5 GB (measured on a 4 GB card) | Qwen3.5-4B + vision | 10,240 | small.en on the GPU |
| `nvidia-8gb` | an NVIDIA GPU with 6.5 GB or more (estimate) | the same, larger context | 16,384 | small.en on the GPU |
| `vulkan` | AMD or Intel Arc with 3.5 GB or more (estimate) | the same | 10,240 | small.en on the CPU |
| `cpu` | no usable GPU (estimate) | Qwen3.5-2B, no screen vision | 8,192 | small.en on the CPU |

Choose one with `profile:` in `tars.yaml` or `tars setup --profile cpu`. Add your own in
`~/.config/tars/profiles.yaml` (the format is in `tars/data/profiles.yaml`). A bigger context needs more
memory; the model's window is shared between the tool list, the conversation and the answer, so more
installed app packs leave less room for a conversation.
