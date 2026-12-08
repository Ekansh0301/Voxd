# The avatar

TARS's window shows a face, a step list (what it is doing, live), subtitles (what it heard and what it
says), a text box, and a top-bar menu (type a message, show or hide, stop, quit). Drag the window with the
left mouse button.

## The built-in orb (the default)

A small animated orb that needs nothing but Qt: no download, no web engine. It breathes when idle,
rings outwards while listening, spins while thinking, pulses with its own voice while speaking, turns
violet when it needs a yes or no, and red on an error. Every install has it.

## The Live2D character (optional)

For a drawn character with lip-sync, use Live2D's Cubism SDK. Live2D's licence says **you download
their files yourself and accept their terms**, so none of them is in this repository or in a TARS
download:

1. Download the **Cubism SDK for Web** (https://www.live2d.com/en/sdk/download/web/) and the **Mao sample
   model** (https://www.live2d.com/en/learn/sample/) into `~/Downloads`.
2. Install the web engine the character page needs, then build:

   ```bash
   pipx inject tars-agent PyQt6-WebEngine     # or: pip install 'tars-agent[avatar]'
   tars avatar build                          # needs Node.js and npm (installed by the system package)
   tars avatar status
   ```

TARS uses the character automatically when it is built. To go back to the orb for one run:
`tars --orb`, or set `voice: {avatar_style: orb}` in your `tars.yaml` to always use it. To remove the character, delete
`~/.local/share/tars/avatar`.

Any other Live2D model works the same way: put it in `~/.local/share/tars/avatar/models/` and change the
model name in `tars/ui/live2d/build.py`. The terms of each model are the model author's.
