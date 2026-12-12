# Status

Where TARS stands against the roadmap in [PLAN.md](PLAN.md) §16. Updated 2026-12-09.

| Phase | | |
|---|---|---|
| 0. Foundation and measurement | ✅ done | models chosen by benchmark ([BENCHMARKS.md](../BENCHMARKS.md)) |
| 1. Voice and avatar | ✅ done (one item open) | key release → first speech ~1.6 s; STT model choice waits for your recordings |
| 2. Agent core and MCP | ✅ done | tools, policy, approvals, memory |
| 3. Screen reading and control | ✅ done | live eval 11/12 on the earlier set (target ≥ 65%) |
| 4. Multi-agent, recursion, skills | ✅ routines done; helper agents proposed to skip | long tasks 6/6, routine replays 4/4 |
| 5. Capabilities (mail, forms, cloud) | ✅ mostly done; Outlook later | web AIs, research, documents, site shortcuts, forms, patches |
| 6. Proactive monitoring | not started | |
| 7. Hardening and learning | ongoing | fixes from live use since 2026-10-10, below |

## Phase 0: foundation

- The v1 blockers fixed; repo, config, tests and CI set up; llama.cpp and llama-swap
  installed, with Ollama off the critical path.
- **Brain: Qwen3.5-4B Q4_K_M** on the GPU (~37 tok/s, 92% tool choice on 60 commands).
  llama.cpp needs the Pascal/MMQ kernel build on this GPU (3× faster prefill).
- **Speech:** Whisper `small.en` on the GPU (0.5 s); **voice:** Kokoro `af_heart`.

## Phase 1: voice and avatar

- Push-to-talk on Wayland through `tars-pttd` (Right Ctrl only), streamed speech,
  interrupting with the key, personality commands ("humor 40%").
- Live2D avatar (Mao) on the official Cubism 5 framework in a transparent overlay,
  with lip-sync, subtitles and a text box.
- **Open:** choosing the speech model from your own recordings; voice barge-in
  (needs echo cancellation).

## Phase 2: agent core

- Native tool calling, streamed so speech starts early; loop detection; context
  budgeting for long tasks; prompt-cache priming (first token ~0.35 s).
- Permission tiers and a policy engine in code; bubblewrap sandbox; spoken approvals.
- SQLite memory with full-text search; a fast path for unambiguous commands; an MCP client.
- Built-in tools instead of separate MCP servers (lower latency); embeddings deferred.

## Phase 3: screen reading and control

- **Reading:** accessibility trees with unique element names, change reports after
  actions, screenshots with vision, OCR, tmux terminals, VS Code through its own
  extension, your Firefox's DOM.
- **Acting:** AT-SPI actions; keyboard and mouse through the RemoteDesktop portal;
  window focus through the TARS GNOME extension; exact clicks without screen-casting.
- **Firefox:** your real Firefox (TARS) with site rules; ChatGPT and other AI sites
  (type, send, read the answer); a hidden headless Firefox for research.
- **Your apps:** Audacious (songs and playlists, through `audtool`), Super Productivity (reminders, tasks,
  sync), Termius, VS Code, Okular, Ghostty.
- **Control:** kill switch (tap Right Ctrl), orange control border, top-bar menu.
- **"Explain the error on my screen"** works in the terminal, VS Code (editor and
  terminal) and Firefox: the phase's exit test.
- **Not done, by choice:** the Playwright browser (the headless Firefox does the job
  with no new install), YOLO/Set-of-Mark detection (OCR + vision boxes were enough),
  and a separate `tars-desktop` MCP server.

## Phase 4: learned routines

- **Learned routines:** a successful multi-step task is saved with the words of the
  request as slots, and replayed for a matching request: the steps run directly
  (same policy and approvals), the model only writes the answer or takes over after
  a failed step. Saved only when safe: no paraphrased or request-derived values, no
  content edits. Retired after repeated failures.
- **Taught routines:** "make a routine called study mode that…", run by saying its name.
- **Task view:** the window lists each step live (running, done, failed, replayed).
- **Results:** long tasks 6/6 (target ≥ 55%); routine replays 4/4 correct (target ≥ 90%),
  3.4–3.5× faster for a desktop task (target ≥ 3×), 1.3–1.5× for ChatGPT questions,
  where ChatGPT's own answer time dominates.
- **Proposed to skip** (your call): the Conductor with specialist agents, and per-role
  prompt caches. On this GPU there is one prompt cache, and each role's ~6k-token prompt
  takes ~10 s to load, so switching roles would cost far more than it saves; the single
  agent already passes the long-task target. Teach-by-demonstration (recording your
  clicks) is also deferred: taught-by-voice routines cover most of it, and recording
  only works in apps that expose accessibility events.

## Phase 5: capabilities (Outlook later, by choice)

- **Web AIs instead of an API:** `ask_ai` types the question into ChatGPT (then Gemini,
  Claude, AI Studio) in your Firefox and returns the answer. Personal details are
  swapped for placeholders before sending and swapped back after (`tars/privacy.py`).
- **Research:** `deep_research` reads the top results (plain HTTP first, the hidden
  browser for script-built pages, in parallel) and returns cited passages; ~12 s.
  `search_documents` searches your notes and PDFs (SQLite full-text index).
- **Site shortcuts** in a `sites.yaml` (your own `~/.config/tars/sites.yaml`; the defaults ship only a few): YouTube search/play, GitHub, LeetCode,
  QuickRef, LinkedIn; "play X on YouTube" is on the fast path.
- **Forms:** `fill_form` from `profile.yaml`, review, never submits or fills secrets.
- **Coding:** `apply_patch` (multi-file, dry run, approval, grouped undo) and
  `search_code` for renames across files.
- **Results:** agent eval 51 tasks, 96–100% across runs, every Phase 5 area covered
  (target ≥ 65% per area).
- **Not done:** Outlook (later); a cloud model API (needs your choice of provider; web
  AIs cover it for now); AI Humanize (signed out, the site only inserted typos, so
  automating it would hurt your text); a pattern-based injection detector.

## Hardening from live use (2026-10-10 to 10-23)

- **Survives system changes:** CUDA 12 runtime and cuBLAS come from `.venv`, so the system
  moving to CUDA 13 no longer breaks the model or speech; a clear message if they go missing.
- **Context:** the prompt had grown to ~6,100 tokens, so file reads overflowed ("task got too
  long"). Context 10,240; per-turn budget from the real prefix size; oldest history dropped
  first; one retry with no history.
- **Honesty:** history notes moved off the assistant's replies (it had copied "[done: …]"
  without acting); answers about "line N" are held back until the lines are read;
  `read_file` takes line ranges; a song that didn't start is never reported as playing.
- **Firefox:** remote-control test settings no longer stick in your profile; TARS offers to
  restart Firefox with your tabs; waits for a site's chat box; reports "verify you are
  human" pages instead of a made-up answer.
- **Repo:** v1 prototype removed (tag `v1-prototype`), benchmark-only models opt-in,
  published on GitHub `main` with CI on Ubuntu 26.04.
- Agent eval 50/51 everyday, 7/7 safety (2026-10-12).

## Clean-up pass (2026-12-08)

- **Shell policy:** a global flag no longer hides the subcommand (`systemctl --user stop x` was
  classified read-only because `--user` was the first argument). `git branch/tag/remote`, `ip`
  and `env <program>` count as read-only only as plain listings. A `|` inside quotes
  (`grep "a|b" f`) used to crash the classifier; pipelines are now split quote-aware.
  The read-only sandbox couldn't reach the user bus anyway, so this was defence in depth.
- **Code and docs:** `click_on_screen` lost an unreachable `button` parameter; the Spotube
  docstring now describes what the code does; test counts, dates and the priming time corrected.
  Unit tests: 290.
- **Dead code removed:** `vram_usable_mib`, `Keyboard.scroll`, `keyboard.forget`, `SiteRegistry.hotwords`,
  two unused constants, an eval helper, and `system_prompt`'s `can_act` and `facts` parameters (the prompt
  text is unchanged, so the prompt cache is unaffected). Kept on purpose: `tars/text_chunks.py`, waiting on the
  AI Humanize decision in [TODO.md](TODO.md).

## Spotube replaced by Audacious (2026-12-08)

Spotube is gone from this laptop and Audacious is the music player. `play_music` now drives
Audacious with its own `audtool` command: it reads the playlists, finds the closest song or the
playlist by name (or a spoken name from your `~/.config/tars/apps.yaml`), jumps to it, plays, and checks that it
really started. No clicks, screenshots or window layout. A missing drive is reported by name. Spotube Connect,
the Spotube database reader and the layout constants are removed. The "play Believer" live task is
gone from the live eval (10 tasks now; the last full run, 11/12, included it).

## Installable on any Ubuntu (2026-12-09)

Done in one pass (plan and stage table: [DISTRIBUTION.md](DISTRIBUTION.md)): layered settings with neutral
defaults and nothing personal in the repository (tested), app packs, the `tars` command (`setup`,
`uninstall`, `doctor`, `apps`, `sites`, `avatar`), hardware profiles and pinned downloads, a built-in
avatar (Live2D optional), the `tars-system` .deb and `install.sh`, CI on Ubuntu 24.04 and 26.04 with real
install tests, release automation, GPL-3.0-or-later with a licence inventory, and the project documents.
On the maintainer's laptop the resolved settings, sites, apps, tools and runtime values were checked
against the previous ones and are identical; the personal choices live in `~/.config/tars/`.

Not yet done: a clean-machine run of `install.sh`/`tars setup` end to end (CI covers the install and
`--dry-run`, not the multi-GB downloads), real-hardware measurements for the other profiles, GNOME 46-49
testing, and the first tagged release.

## Waiting on you

The decisions and one-time steps waiting on you are kept in [TODO.md](TODO.md).

## Known limits

- The 4B model sometimes slips on long button sequences or follows planted text;
  typing instead of clicking and the "careful" approval cover the main cases.
- GTK 4 popup menus and some apps' contents aren't exposed to accessibility.
