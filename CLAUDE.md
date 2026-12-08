# CLAUDE.md: TARS project handover

Read this first. It is written for a Claude Code session that has **no access to earlier
conversations or memory**. It records what the project is, how the user wants to work,
the rules that must not be broken, how the system is built, what is done, and what comes
next. Last updated 2026-12-08.

The repo folder is `~/Downloads/flash-copilot` (the name is historical; renaming it would
break `.venv`, the `tars` launcher and the app entries, so leave it). GitHub:
`https://github.com/Ekansh0301/Voxd` (public; the repo name is also historical).

---

## 1. What we are building

**TARS** (named after the robot in *Interstellar*) is a fully local, hands-free desktop
agent for the user's own laptop. You hold **Right Ctrl** and talk (or type in a small box);
TARS hears you, reads the screen through real UI structure (accessibility trees, the
browser DOM, the terminal, VS Code), works out the steps, operates apps and the user's
logged-in Firefox, and answers out loud through a **Live2D avatar** with subtitles. It asks
before anything risky. Everything runs on the laptop.

The user's goal (2026-09-30): a laptop they can use hands-free, with an agent that really
operates the machine, multi-step, within **4 GB of VRAM**. Judge every change by whether it
moves toward that: a reliable multi-step agent loop, real screen understanding and control,
a good voice/avatar experience, all inside the hardware budget.

It replaced a v1 prototype ("Flash Copilot" / "Vox": Ollama + Piper + a PyQt orb). v1 was
removed from the tree on 2026-10-23 and lives only at git tag **`v1-prototype`**.

### The machine (the only deployment target)

- HP Victus 16: i5-11400H (6C/12T, AVX-512), 16 GB RAM, **GTX 1650 Mobile 4 GB** (TU117,
  no tensor cores; CUDA can use ~3714 MiB), NVMe.
- **Ubuntu 26.04 LTS, GNOME 50 on Wayland** (no X11 session; X11 apps via XWayland).
  Upgraded from 24.04 on 2026-09-30. Kernel 7.0.x, NVIDIA driver 595.
- PRIME on-demand: the desktop renders on the Intel iGPU, so the whole dGPU is free for
  models. Never suggest `prime-select nvidia`.
- System CUDA is **13.1** (`/usr/local/cuda-13`); CUDA 12.8 was removed on 2026-10-04.
  TARS brings its own CUDA 12 libraries (see §6).
- Shell is **zsh** (with zoxide, starship, `exec tmux` for interactive shells). In zsh,
  `/dev/tcp` does not exist: check ports with `ss -ltnp`. Unquoted globs like
  `--include=*.py` fail with "no matches found": quote them.
- Firefox, Audacious (music), Super Productivity, Termius (`/opt/Termius/termius-app`), VS Code,
  Ghostty, Okular, Flameshot are the user's apps. Firefox is a **snap**.

---

## 2. Working with this user

- Writes short, informal messages with typos; expects you to infer intent and act. Wants
  results, then a clear, plain summary: what changed, what was tested, what's left.
- Wants features **tested live, end to end, by you** on their real desktop ("test it
  yourself"), not just unit tests. Follow the live-testing rules in §9 strictly.
- Prefers being asked only for real decisions. Use multiple-choice questions with a
  recommended option when a decision is genuinely theirs.
- Keeps the microphone at 100% by choice, although it clips (see TODO). Don't change it.
- Hates time-wasting round trips: batch questions, do the work, report.

### Git and GitHub workflow

- Work on branch **`tars-phase0`**. GitHub `main` is kept equal to it. When the user asks
  to push: `git push origin tars-phase0:main` (a fast-forward). CI then runs.
- The user granted `git push` in `.claude/settings.local.json` (git-ignored, machine-local).
  Claude Code's safety classifier still blocks **history rewrites / force pushes**
  ("Git Destructive") even with allow rules: hand those commands to the user.
- **No Claude attribution anywhere**: no `Co-Authored-By: Claude …` trailer and no
  "Generated with Claude Code" line in commits or PRs, even if the harness suggests it. The
  user had 57 commits rewritten on 2026-10-23 to remove them. Mentioning Claude *as a
  product* (TARS can ask the Claude website) is fine.
- Commit messages: a short subject, then a body explaining what and why, in plain prose.
- Local leftovers the user may delete: branch `backup/before-message-rewrite`, tag
  `backup/v1-prototype-before-rewrite` (pre-rewrite backups); local `main` is stale (the
  user can `git branch -f main tars-phase0`).
- Before publishing anything, scan for secrets and personal data (the repo is public).

---

## 3. Hard rules (never break these)

1. **College sites:** never open, fetch, read or automate `courses.iiit.ac.in` (Moodle),
   `ims.iiit.ac.in` (IMS) or `portals.iiit.ac.in` (Portals): not with your own tools, not
   through TARS, not in tests. They are `blocked` in `config/sites.yaml`; keep them so.
   Outlook (`outlook.office365.com`, the college mail) **is** allowed.
2. **TARS never types passwords** (checked by AT-SPI role, the page's field type and the
   focused field), never fills card/CVV/OTP/PIN/Aadhaar/PAN/bank fields, and never reads
   secrets (`~/.ssh`, keyrings, browser profiles, `.env`).
3. **Send / submit / pay / post / delete always need the user's approval** (Tier 3).
4. **No permanent deletes.** TARS deletes to the Trash (`trash_path`); `rm`, `rmdir`,
   `unlink`, `find -delete`, `git clean -f` are refused by the policy. You too: put files in
   the Trash with `gio trash`, don't `rm` the user's things.
5. **Ask before downloads and before system or settings changes** (gsettings, portal
   permissions, packages, keybindings). The user writes `~/.config/tars/profile.yaml`
   themselves and enters credentials themselves.
6. **Never complete CAPTCHAs / "verify you are human" pages**, and don't build anything to
   evade bot detection. TARS reports them and the user completes them.
7. **Desktop permissions are scoped to TARS's own app id `org.tars.TARS`**, never the empty
   app id `""` (a grant under `""` applies to every non-Flatpak app; it once made Flameshot
   take silent screenshots). Register via `org.freedesktop.host.portal.Registry` first.
   Never revoke the user's grants in tests.
8. **Do not write a pattern-based prompt-injection detector** (an attempt was stopped by a
   safety classifier; the user accepted the existing defences: tool output labelled as
   data, plus the "careful, you didn't ask for this" approval prefix).
9. TARS's spoken replies: plain sentences, **no em dashes**, no markdown (the user asked).

---

## 4. Architecture (details in `docs/ARCHITECTURE.md`)

```
Right Ctrl → tars-pttd (system service, only that key) ─┐
Microphone ─────────────────────────────────────────────┤
                                     tars (python -m tars.voice)
            Whisper small.en (GPU) → agent loop (68 tools, routines, policy, approvals)
                                     → Kokoro af_heart TTS (CPU), sentence-streamed
   agent ⇄ llama-swap :8090 → llama-server: "brain" Qwen3.5-4B Q4_K_M (GPU, ctx 10240,
                               vision projector on CPU) + "scout" Qwen3.5-0.8B (CPU, unused yet)
   voice ⇄ WebSocket 127.0.0.1:8765 (per-run token in env TARS_WS) ⇄ avatar window
            (Qt/XWayland, Live2D, subtitles, steps panel, text box, top-bar icon, control border)
   agent → firefox-devtools-mcp → the user's Firefox started as "Firefox (TARS)" (Marionette :2828)
   agent → a hidden headless Firefox (research, own temp profile, on demand)
   agent → AT-SPI (jeepney/D-Bus), portals (Screenshot, RemoteDesktop keyboard+pointer),
           GNOME extension org.tars.Windows (list/focus windows), VS Code bridge sockets
```

### One turn (`tars/voice/service.py` → `tars/skills/runner.py` → `tars/agent/loop.py`)

1. Key released → Whisper (~0.5 s). A **tap** under 0.45 s is the kill switch instead.
2. A routine the user taught by name ("study mode") runs its stored requests one by one,
   each as a normal turn. Personality commands ("humor 40%", `tars/voice/commands.py`)
   and unambiguous commands (`tars/router.py` fast path: volume, media, time, YouTube
   play…) run without the model.
3. Otherwise: system prompt (`tars/persona.py`) + 68 tool schemas + last 8 turns of history
   + the new message (time stamp and remembered facts go **in the user message** so the
   prefix stays byte-identical for llama.cpp's prompt cache, primed at start-up).
4. A matching **learned routine** (`tars/skills/store.py`) replays its tool calls first;
   the model then only answers or takes over on failure. Successful multi-step turns are
   learned (slots from the request's words; retired after repeated failures).
5. Each tool call passes the **policy** (`tars/agent/policy.py`, tiers in
   `tars/agent/tools.py`): T0 read-only runs; T1 runs and is logged; T2 asks; T3 always
   asks. Shell commands are classified with `shlex` and run in **bubblewrap**.
6. Text streams to TTS sentence by sentence and to subtitles; steps show in the window.
7. History keeps the answer plus a compact note of what was done, **on the user's side**:
   `user_msg + "\n(actions taken for this request: tool(args))"`. (When the note was in
   the assistant's reply, the model copied `[done: …]` instead of acting.)

### Context budget (important; every new tool shrinks it)

- System prompt ~920 tokens + 68 tool schemas ≈ **6,100 tokens** of the 10,240 context.
  `run_turn` computes the remaining budget per turn from the real prefix size
  (`_budget`), and `_fit` shortens older tool results, drops the oldest history, and cuts
  the newest result only as a last resort. A 400 from the server retries once with no
  history. Any tool result is cut to 2,500 characters (`MAX_RESULT_CHARS`).
- VRAM: brain at 10,240 ctx ≈ 3,120 MB + Whisper ≈ 480 MB peak ≈ 3.6 GB of ~3.7 GB.
  12,288 ctx leaves only ~50 MB: too tight. If you add tools, re-measure the prefix
  (`usage.prompt_tokens` of a request with system + tools) and keep descriptions short.

### Perception and action

| Need | How |
|---|---|
| Read desktop apps | AT-SPI tree (`tars/perception/atspi.py`); compact lines with unique names; change diffs after actions |
| Apps that expose nothing (games, canvases) | screenshot → Tesseract OCR / vision bbox (`click_on_screen`), `look_at_screen` |
| Type / keys / click | RemoteDesktop portal (`tars/perception/keyboard.py`), restore token in `~/.local/share/tars/remote-desktop.token`; exact clicks by relative pointer moves from the window's corner |
| Focus a window | GNOME extension `tars-windows@tars.local` (`org.tars.Windows`: List, Activate) |
| "Explain the error on my screen" | `screen_context` (tmux pane, VS Code bridge, Firefox page, AT-SPI, vision) |
| Firefox | `tars/tools/browser.py` wraps firefox-devtools-mcp 0.10.4 (`--connectExisting`) with site rules (`config/sites.yaml`: full / navigate / open_only / blocked) and approvals |
| Research | `web_search` (DuckDuckGo HTML over httpx), `read_page`, `deep_research` (parallel fetch, cited passages) |
| Web AIs | `ask_ai`: ChatGPT → Gemini → Claude → AI Studio in Firefox (TARS); personal details redacted to `[EMAIL1]`-style placeholders and restored (`tars/privacy.py`) |
| Apps | `config/apps.yaml` + app tools: Audacious via `audtool` (`tars/tools/music.py`), Super Productivity REST API :3876 (reminders, tasks, sync), Termius, VS Code, Ghostty/tmux |

---

## 5. Repository map

```
tars/                 the assistant (Python 3.11)
  voice/              __main__ (entry), service (turn loop, approvals, kill switch), stt, tts,
                      audio, chunker, ptt, pttd (the root key watcher), commands, text (spoken
                      text helpers + history notes; kept free of audio imports for CI)
  agent/              loop (agent loop, context budget, guards), policy, tools (registry, tiers)
  tools/              all tools; one module per area (files, shell, screen, keys, locate,
                      vision, context, desktop, apps, music, browser, site_actions, ask_ai,
                      research, documents, forms, code, memory, routines, system)
  perception/         atspi, keyboard (portal), screenshot (portal), windows (extension), vscode
  skills/             store (learned + taught routines, skills.db), runner
  llm/                client (streaming chat), swap (start llama-swap, prime cache), server (benchmarks only)
  mcp/                minimal MCP stdio client + manager (config/mcp.json)
  memory/             SQLite FTS5 facts and turns (memory.db)
  ui/                 avatar window (__main__), bus (WebSocket), live2d/ (build from the user's Cubism SDK)
  persona.py router.py sites.py privacy.py profile.py timeparse.py config.py cuda.py gpu.py
  text_chunks.py      200-word splitter, only used by its test (waiting on the AI Humanize decision)
config/               tars.yaml, sites.yaml, apps.yaml, mcp.json (user overrides in ~/.config/tars/)
deploy/               GNOME extension, VS Code bridge extension, pttd systemd units, .desktop and llama-swap templates
scripts/              setup.sh, gen_llama_swap.sh, install_*.sh, tars (launcher), firefox-tars.sh,
                      firefox_prefs_fix.py, gen_tools_doc.py
tests/                290 unit tests (no GPU, no audio, no desktop needed)
evals/                agent_eval (58 tasks), screen_eval, skill_eval, live_eval (real apps)
bench/                model, STT, TTS benchmarks; on_ac.sh; results/*.json feed docs/BENCHMARKS.md
docs/                 see the table below
```

Outside the repo: `~/.local/share/tars/` (models ~6 GB, `opt/` llama.cpp build + llama-swap
+ geckodriver link, avatar build, memory.db, skills.db, docs.db, logs/, recordings/,
backups/, remote-desktop.token); `~/.config/tars/` (llama-swap.yaml, optional tars.yaml,
profile.yaml once the user writes it).

| Doc | Purpose |
|---|---|
| `README.md` | Overview, quick start, hardware numbers |
| `docs/STATUS.md` | Progress per phase, hardening notes |
| `docs/TODO.md` | **Decisions and to-dos waiting on the user, queued work** (keep it current) |
| `docs/PLAN.md` | Original design and roadmap (§16), Phase 6 Sentinel (§11.6), Outlook flow (§11.5) |
| `docs/ARCHITECTURE.md` | How it's built |
| `docs/SAFETY.md` | Tiers, refusals, permissions and how to revoke them |
| `docs/SETUP.md` | Installing and every permission |
| `docs/USAGE.md` | What to say |
| `docs/TOOLS.md` | **Generated**: `.venv/bin/python scripts/gen_tools_doc.py` after tool changes |
| `docs/TESTING.md` | Suites, latest results |
| `docs/TROUBLESHOOTING.md` | Problems met and fixes |
| `docs/BENCHMARKS.md` | Generated by `bench/report.py` |

---

## 6. Key decisions and why

| Decision | Why |
|---|---|
| Brain **Qwen3.5-4B Q4_K_M** on llama.cpp via llama-swap; native tool calling | 92% tool choice on 60 prompts, ~31–37 tok/s, fits with Whisper; Qwen3.5's hybrid attention keeps KV small. Rejected: IQ4_XS, Qwen3-4B-2507, Qwen3.5-2B (benchmarks) |
| llama.cpp built with `CMAKE_CUDA_ARCHITECTURES=61-virtual;80-virtual`, `GGML_CUDA_FORCE_MMQ=ON` (`build-mmq`) | GTX 16xx has no tensor cores; the sm_75 path prefills ~3× slower (~150 vs ~400–480 tok/s). **CUDA 13 cannot build for 61**, so a rebuild needs a CUDA 12 `nvcc` |
| CUDA 12 runtime, cuBLAS, cuDNN from NVIDIA wheels in `.venv` (`tars/cuda.py` re-execs with `LD_LIBRARY_PATH`; llama-swap config sets it for llama-server) | The system moved to CUDA 13 and broke both llama-server and CTranslate2. TARS exits with a clear message if they're missing |
| STT faster-whisper **small.en** on GPU, int8_float16, short hotword list | ~0.5 s; long hotword lists biased it ("TARS" heard as "WhatsApp"). Final model choice waits for the user's recordings (medium.en, distil-small.en kept for that) |
| TTS **Kokoro v1.0 fp32, voice af_heart**, Piper lessac-medium fallback | Chosen by the user 2026-10-01 |
| Push-to-talk via `tars-pttd` system service watching only Right Ctrl | Wayland gives apps no global keys; joining `input` would expose every keystroke |
| One agent, no helper/specialist agents (proposed; user hasn't overruled) | Switching role prompts costs ~10 s each on this GPU; single agent meets the long-task target |
| Learned + taught routines instead of teach-by-demonstration (deferred) | Replays 3.4× faster for desktop tasks; demonstration only works in apps that report clicks |
| Web AIs (`ask_ai`) instead of a paid cloud API, with redaction | No provider chosen yet (user decision) |
| Firefox (TARS) = the user's own profile launched with `--marionette --remote-debugging-port 9222` (`scripts/firefox-tars.sh`) | Lets TARS use the logged-in browser. The launcher runs `firefox_prefs_fix.py`, which sets `remote.prefs.recommended=false` (otherwise ~100 automation prefs such as password saving off stick in the profile if Firefox is killed) and, when TARS starts Firefox, `browser.sessionstore.resume_session_once` so the user's tabs come back (their profile opens the home page at startup) |
| If normal Firefox is open, `restart_firefox` asks, quits it with Ctrl+Q, relaunches as Firefox (TARS) | User's choice 2026-10-12. If Firefox asks a question while quitting, TARS leaves it to the user |
| `ask_ai` waits up to 25 s for the chat box, detects "verify you are human", rejects link-only "answers" | It used to type before the page loaded and once returned the page URL as the answer |
| `read_file(path, start_line, end_line)`; answers about "line N" are held back until lines are read; ≤3 reads of one file per request | The 4B model guessed line contents and paged whole files |
| Music = **Audacious** (user switched from Spotube, 2026-12-08), driven by `audtool`: read the playlists, fuzzy-match the song, `playlist-jump`, `playback-play`, then verify it plays. Playlists `E_songs` / `H_songs` / `Ph_songs` (English / Hindi / Hindi party songs, on the external `1TB` drive) get spoken names in `config/apps.yaml` | No clicks, so no window layout to break. Only songs in its playlists play; a missing drive is reported. Pause/next/previous: MPRIS |
| Calculator: type the expression (`type_text '12*7' + Enter`) instead of clicking keys | Clicking digit buttons slipped |
| Super Productivity via its local REST API; reminders also as systemd user timers | API accepts title/notes/due time only |
| Screenshot permission granted once by the user via `busctl` under `org.tars.TARS` and kept (`screen.keep_screenshot_permission: true`) | GNOME 50 shows portal dialogs only to the focused app, and TARS has no focused window |
| Flameshot (not TARS) has its own grant `org.flameshot.Flameshot`; the Print keybinding runs it in a systemd scope named `app-gnome-org.flameshot.Flameshot-$$` | GNOME 50 needs a grant per app; user chose "Flameshot only" |
| `toolkit-accessibility` = true | Firefox/Electron/Qt apps expose their trees only then |

---

## 7. Status (2026-11-11)

| Phase (PLAN.md §16) | State |
|---|---|
| 0 Foundation, benchmarks | ✅ |
| 1 Voice and avatar | ✅ (STT model choice waits for the user's recordings) |
| 2 Agent core, MCP, policy, memory | ✅ |
| 3 Screen reading and control | ✅ live eval 11/12 |
| 4 Routines, long tasks | ✅ routines; helper agents proposed to skip |
| 5 Capabilities | ✅ web AIs, research, documents, site shortcuts, forms, patches; **Outlook deferred by the user**; cloud API needs a provider |
| 6 Proactive Sentinel | not started |
| 7 Hardening | ongoing (fixes from live sessions 2026-10-10…23, see STATUS.md) |

Latest numbers: unit tests 290 pass (CI green on GitHub, Ubuntu 26.04 runner); agent eval
50/51 everyday + 7/7 safety (2026-10-12; flaky tasks vary 46–51); screen eval 4/4; live eval
11/12; key release → first speech ~1.6 s; first token ~0.35 s with a warm cache; prompt
priming at start ~15 s.

### Recent history (for orientation)

- 2026-09-30 → 10-02: Phases 0–5 built.
- 10-03: Firefox profile polluted by automation prefs after killed sessions → fixed.
- 10-04: Flameshot permission confusion traced to the Ubuntu upgrade.
- 10-10: setup check: CUDA 12 removed by the user → libs moved into `.venv`.
- 10-12: live session log: "task too long" (context), fake `[done:]` notes, hidden
  Firefox errors, a song reported that never started, line reading → all fixed; Firefox restart offer.
- 10-23: repo tidy (v1 removed, benchmark models opt-in via `setup.sh --bench-models`),
  pushed to GitHub `main`, CI fixed (audio-free tests) and updated (actions v7,
  ubuntu-26.04), Claude co-author trailers removed from history by the user.

---

## 8. What's next

### Waiting on the user (also in `docs/TODO.md`)

Decisions: (1) what to build next: **Outlook drafting or Phase 6**; (2) cloud API provider
or web AIs only; (3) AI Humanize: sign in and retry, or drop; (4) skip helper agents /
defer teach-by-demonstration (proposed); (5) mic level (100% by choice, clips ~16%,
causes mishearings).

To do: write `~/.config/tars/profile.yaml`; **record the 100 voice commands** in
`bench/data/commands.txt` (about 10 minutes: `.venv/bin/python -m bench.record_commands`, then
`bench.stt_bench`; no recordings exist on this machine yet); reload VS Code windows; optionally
delete the backup branch/tag.

To try and report: tap-to-stop; "connect to ada in Termius"; a taught routine; "fill in
this form"; ask ChatGPT with normal Firefox open (restart offer; the full ask-and-read path
is **untested since ChatGPT started showing a Cloudflare check** on 2026-10-12); Audacious
"play Believer" / "play my hindi party playlist" with the `1TB` drive plugged in (live-test only with
the user's OK, it plays music); "explain lines 40 to 45 of …".

### Queued work (in order)

0. **Installable on any Ubuntu** (chosen 2026-12-09; plan in `docs/DISTRIBUTION.md`, 8 stages, stage 1
   = config layering). The user's own setup must keep working throughout: personal sites and apps move
   into `~/.config/tars/` (written by a migration first, with a test that the college sites stay
   blocked), the repo keeps neutral defaults. Outlook is deferred by the user (sensitive).

1. **Outlook web drafting** (PLAN.md §11.5): triage/summarise in the open Outlook tab,
   draft in Outlook's compose box, read back, wait for approval, Send (Tier 3), verify in Sent.
2. **Phase 6 Sentinel** (PLAN.md §11.6): system/journal/notification/CI/battery sources,
   YAML rules, attention manager (do-not-disturb, no speaking in meetings), digests,
   schedules; the 0.8B scout on CPU for triage; TARS as an MCP server.
3. **Phase 7**: one-step installer, backup/restore of memory.db and skills.db, tuning.
4. Leftovers: STT model choice after recordings; voice barge-in (needs echo cancellation);
   cloud API after decision; AI Humanize after decision.

### Known limits

- The 4B model occasionally misreads ambiguous follow-ups ("And YouTube.") or follows
  planted text (~1 in 11 in the injection eval; the approval prefix catches it).
- Audacious plays only songs in its playlists, and only with the `1TB` drive plugged in; GTK 4 popup
  menus aren't in AT-SPI.
- Reminder alarms (systemd user timers) don't survive a reboot.
- After an NVIDIA driver update the first answer takes ~1 min once (PTX JIT, then cached).
- Qt prints "Failed to register with host portal" at start: harmless.

---

## 9. Testing on the user's live machine (rules learned the hard way)

- Close only windows **you** opened, by title (GNOME extension + the app's shortcut). Never
  "the newest process" (that once closed the user's own Ghostty).
- Never `pkill -f` (it matched the agent's own shell). Use exact PIDs or `pgrep -x`. Snap
  apps refuse signals: stop them via their systemd scope from `/proc/<pid>/cgroup`.
- **Never kill Firefox** (or its scope): quit cleanly. Don't cycle Firefox in tests: each
  restart pushes the user's real tabs out of "Restore Previous Session". Run
  `python3 scripts/firefox_prefs_fix.py --check` after browser work.
- A live "pass" can be false: check the **tool result**, not just the model's answer (once
  the model answered "Canberra" itself while `ask_ai` had read nothing).
- Evals use throwaway stores (temp home, temp memory/skills/docs DBs); never write test data
  into `~/.local/share/tars/*.db` or `~/.config/tars/profile.yaml`. Delete test routines.
- Restore state afterwards: volume, paused music, Super Productivity's view, test folders.
- Don't keep screenshots of unrelated windows; crop to the target and delete captures.
- Run evals plugged in (on battery the GPU slows ~7×). Desktop evals open windows, play a
  song and ask ChatGPT: tell the user first.
- Portal permissions: check the PermissionStore after experiments
  (`busctl --user call org.freedesktop.impl.portal.PermissionStore /org/freedesktop/impl/portal/PermissionStore org.freedesktop.impl.portal.PermissionStore Lookup ss screenshot screenshot`
  should show only `org.flameshot.Flameshot` and `org.tars.TARS`).

---

## 10. Commands

```bash
# run TARS (logs to the terminal; from the app icon to ~/.local/share/tars/logs/tars.log)
tars                      # = scripts/tars; options: --no-avatar, --ptt stdin, --save-audio

# checks (CI runs the first four; keep them green)
.venv/bin/ruff check . && .venv/bin/black --check . && .venv/bin/mypy tars bench tests && .venv/bin/python -m pytest

# evals (real model; they need llama-swap: wrap with tars.llm.swap.ensure_llm, see below)
.venv/bin/python -m evals.agent_eval [-k name]     # throwaway home, desktop actions recorded only
.venv/bin/python -m evals.live_eval  [-k name]     # real apps on the user's screen (ask first)
.venv/bin/python -m evals.screen_eval             # "explain the error on my screen", real apps
.venv/bin/python -m evals.skill_eval              # learned routines: learn, then replay

# after changing tools
.venv/bin/python scripts/gen_tools_doc.py          # regenerates docs/TOOLS.md

# setup pieces
bash scripts/setup.sh [--bench-models]   # llama.cpp, llama-swap, models, .venv (+ CUDA 12 wheels)
bash scripts/gen_llama_swap.sh           # writes ~/.config/tars/llama-swap.yaml from deploy/llama-swap.yaml.in
python3 scripts/firefox_prefs_fix.py --check
```

`agent_eval` does not start the model server itself. Run it like this:

```bash
.venv/bin/python -c "
import asyncio
from tars.llm.swap import ensure_llm
from evals import agent_eval
async def run():
    proc = await ensure_llm('http://127.0.0.1:8090/v1')
    try: await agent_eval.main()
    finally:
        if proc: proc.terminate(); proc.wait(10)
asyncio.run(run())"
```

Health check after the user reports "system changes": `nvidia-smi`; `ldd
~/.local/share/tars/opt/bin/llama-server | grep 'not found'` (with the `.venv` NVIDIA lib
dirs on `LD_LIBRARY_PATH`); a GPU Whisper transcription; `systemctl is-active
tars-pttd.socket`; `gnome-extensions info tars-windows@tars.local`; the PermissionStore
lookup above; `gsettings get org.gnome.desktop.interface toolkit-accessibility`; the
Firefox prefs check.

---

## 11. Conventions

- Python 3.11, black (line length 100), ruff, mypy; `# fmt: skip` is used on dense
  one-line registrations and messages. Match the surrounding style: short functions,
  module docstrings explaining the *why*, comments only where something is non-obvious
  (usually a lesson from a real failure, with what happened).
- Tool registration: `reg.tool(name, description, obj([...required], **props), tier=…,
  speak=…)(handler)`; keep descriptions short (every token is in every prompt). Handlers
  get `ctx: Context` first; dry-run when `ctx.desktop` is false.
- Unit tests must not need a GPU, audio (PortAudio is absent in CI), a desktop or the
  network. Keep audio-free helpers out of `tars/voice/service.py` (see `tars/voice/text.py`).
- Name test files by topic, not by incident.
- Docs: plain, direct English; update `STATUS.md`, `TODO.md`, counts in `README.md` /
  `ARCHITECTURE.md`, and regenerate `TOOLS.md` when things change. Check links still resolve.
- Things outside git go to the Trash (`gio trash`), never `rm`.
