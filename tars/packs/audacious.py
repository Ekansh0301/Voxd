"""
Music in Audacious, driven with its own `audtool` command: no clicks, no screenshots.

  "play Believer" / "death bed by Powfu"  search the songs of every playlist, jump to the best match
  "play my workout playlist"                the playlist whose name (or an alias in your apps.yaml) fits
  "play some music"                       resume
  pause / next / previous                 media_control (Audacious's MPRIS plugin)

`audtool` only talks to a running Audacious, so it is started when needed. Your songs live in
Audacious's playlists (often on an external drive): when the drive isn't plugged in, TARS says so
instead of reporting a song that never started. Playlists with short names can get spoken names in
your apps.yaml: `apps: audacious: playlists: {Rock_songs: [rock, my rock]}`.
"""

import asyncio
import contextlib
import difflib
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from tars.agent.tools import Context, Registry, Tier, obj

NAME = "audacious"
BINARIES = ["audacious"]
APPS = {
    "audacious": {
        "aliases": ["audacious", "music", "music player", "player"],
        "purpose": 'Music. "Play <song>" or "play my <name> playlist" means play it in Audacious.',
        "launch": ["audacious"],
        "access": "full",
        "handles": [".mp3", ".flac", ".ogg", ".opus", ".m4a", ".wav"],
        "notes": "Driven with its own `audtool` command (no clicks). Pause, next, previous: MPRIS.",
    }
}
ANY_SONG = {"", "music", "some music", "a song", "some song", "something", "songs", "anything"}
GENERIC = {"my", "the", "a", "an", "playlist", "playlists", "songs", "song", "music", "tracks",
           "track", "please", "some", "play"}  # fmt: skip
START_SECONDS = 20  # Audacious takes a few seconds to open
CHECK_SECONDS = 6  # how long a song gets to start before we call it failed
ROW = re.compile(r"^\s*(\d+) \| (.*?)\s+\| (?:\d+:)*\d+\s*$")  # "  3 | Artist - Title | 4:15"


@dataclass
class Playlist:
    number: int  # audtool's 1-based number
    name: str
    songs: list[tuple[int, str]]  # (position, "Artist - Title")


async def _aud(*args: str, timeout: float = 8) -> tuple[int, str]:
    """(exit code, output) of `audtool args`."""
    if not shutil.which("audtool"):
        return 127, "audtool is not installed"
    proc = await asyncio.create_subprocess_exec(
        "audtool", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except (asyncio.CancelledError, TimeoutError) as e:  # stopped, or hung: don't leave it
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        if isinstance(e, asyncio.CancelledError):
            raise
        return 124, "audtool timed out"
    return proc.returncode or 0, out.decode("utf-8", errors="replace").strip()


async def _ensure_running() -> str | None:
    """None when Audacious answers (starting it if needed), else why not."""
    if (await _aud("version"))[0] == 0:
        return None
    if not shutil.which("audacious"):
        return "Audacious isn't installed"
    subprocess.Popen(["audacious"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)  # fmt: skip
    for _ in range(START_SECONDS * 2):
        await asyncio.sleep(0.5)
        if (await _aud("version"))[0] == 0:
            return None
    return "Audacious didn't start"


async def library() -> list[Playlist]:
    """Every playlist with its songs, read from the running Audacious."""
    _, count = await _aud("number-of-playlists")
    _, original = await _aud("current-playlist")
    found: list[Playlist] = []
    try:
        for n in range(1, int(count) + 1):
            await _aud("set-current-playlist", str(n))
            _, name = await _aud("current-playlist-name")
            _, shown = await _aud("playlist-display", timeout=20)
            songs = [(int(m.group(1)), m.group(2).strip()) for ln in shown.splitlines()
                     if (m := ROW.match(ln))]  # fmt: skip
            found.append(Playlist(n, name, songs))
    finally:  # leave the window on the playlist the user had open
        if original.isdigit():
            await _aud("set-current-playlist", original)
    return found


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", re.sub(r"\(.*?\)|\[.*?\]", " ", text.lower()))


def _near(word: str, words: list[str]) -> bool:
    """In the list, or a close spelling of something in it (speech slips: 'bleever')."""
    return word in words or (len(word) > 3 and any(
        difflib.SequenceMatcher(None, word, w).ratio() >= 0.85 for w in words))  # fmt: skip


def find_song(query: str, playlists: list[Playlist]) -> tuple[Playlist, int, str] | None:
    """Best (playlist, position, title) for 'song', 'song by artist' or 'artist'."""
    title_q, _, artist_q = query.lower().partition(" by ")
    want = [w for w in _words(title_q) + _words(artist_q) if w not in GENERIC]
    best: tuple[tuple[float, int], tuple[Playlist, int, str]] | None = None
    for pl in playlists:
        for pos, text in pl.songs:
            have = _words(text)
            cover = sum(_near(w, have) for w in want) / len(want) if want else 0.0
            if cover >= 0.75 and (best is None or (cover, -len(have)) > best[0]):
                best = ((cover, -len(have)), (pl, pos, text))  # a closer, shorter title wins
    return best[1] if best else None


def _word_score(w: str, k: str) -> int:
    """3 = same word, 2 = a close spelling (speech slips), 0 = different."""
    if w == k:
        return 3
    return 2 if len(w) > 3 and difflib.SequenceMatcher(None, w, k).ratio() >= 0.85 else 0


def find_playlist(name: str, playlists: list[Playlist],
                  aliases: dict[str, list[str]] | None = None) -> Playlist | None:  # fmt: skip
    """'my road trip playlist' -> Trip_songs, if 'road trip' is one of its aliases.

    A playlist is named by its own name or by an alias phrase; a phrase counts only when every
    word of it was said, so 'road' alone doesn't pick the 'road trip' playlist. Prefixes
    don't count ('rock' is not 'rocket')."""
    want = [w for w in _words(name) if w not in GENERIC]
    best: tuple[int, Playlist] | None = None
    for pl in playlists:
        phrases = [_words(pl.name.replace("_", " "))] + [
            _words(a) for a in (aliases or {}).get(pl.name.lower(), [])
        ]
        for phrase in phrases:
            phrase = [k for k in phrase if k not in GENERIC]
            scores = [max((_word_score(w, k) for w in want), default=0) for k in phrase]
            if phrase and all(scores) and (best is None or sum(scores) > best[0]):
                best = (sum(scores), pl)
    return best[1] if best else None


async def now_playing() -> tuple[str, bool]:
    """(what Audacious shows as the current song, is it playing)."""
    _, status = await _aud("playback-status")
    _, song = await _aud("current-song")
    return song, status == "playing"


async def _wait_playing() -> tuple[str, bool]:
    song, playing = "", False
    for _ in range(CHECK_SECONDS):
        song, playing = await now_playing()
        if playing and song:
            break
        await asyncio.sleep(1)
    return song, playing


def _aliases() -> dict[str, list[str]]:
    from tars.tools.apps import AppRegistry

    app = AppRegistry().apps.get("audacious")
    return {k.lower(): v for k, v in (app.playlists if app else {}).items()}


async def _start(song: str, where: str) -> str:
    """After a jump or a playlist change: play, then check that it really started."""
    if not (await now_playing())[1]:
        await _aud("playback-play")
    got, playing = await _wait_playing()
    if not playing or not got:
        return (f"error: Audacious didn't start playing {song or where!r}. Don't retry; tell the "
                "user")  # fmt: skip
    return f"playing {got} from {where}"


async def play_music(ctx: Context, song: str = "", playlist: str = "") -> str:
    wanted = playlist or song
    if song and not playlist and _words(song) and all(w in GENERIC for w in _words(song)):
        wanted = ""  # "some music", "a song"
    if wanted.strip().lower() in ANY_SONG:
        ctx.actions.append("audacious resume")
        if not ctx.desktop:
            return "resumed Audacious (dry run)"
        if why := await _ensure_running():
            return f"error: {why}"
        title, playing = await now_playing()
        if playing:
            return f"already playing {title}"
        await _aud("playback-play")
        title, playing = await _wait_playing()
        return (f"resumed Audacious: {title}" if playing else
                "error: Audacious has nothing to resume; ask for a song or a playlist")  # fmt: skip
    ctx.actions.append(f"audacious {'playlist' if playlist else 'play'} {wanted!r}")
    if not ctx.desktop:
        return f"playing {wanted!r} in Audacious (dry run)"
    if why := await _ensure_running():
        return f"error: {why}"
    lists = await library()
    if not any(p.songs for p in lists):
        return "error: Audacious has no songs in its playlists"

    if playlist:
        pl = find_playlist(playlist, lists, _aliases())
        if pl is None:
            names = ", ".join(p.name for p in lists)
            return f"error: no playlist matches {playlist!r}; Audacious has: {names}"
        await _aud("set-current-playlist", str(pl.number))
        if (await _aud("playlist-shuffle-status"))[0] != 0:  # not shuffled: start at the top
            await _aud("playlist-jump", "1")
        elif (await now_playing())[1]:
            await _aud("playback-stop")  # so the shuffled start below picks a song of this list
        return await _start("", f"the playlist {pl.name}")

    hit = find_song(song, lists)
    if hit is None:
        return (f"error: {song!r} isn't in the user's Audacious playlists "
                f"({', '.join(p.name for p in lists)}); TARS plays only what is there")  # fmt: skip
    pl, pos, text = hit
    await _aud("set-current-playlist", str(pl.number))
    _, path = await _aud("playlist-song-filename", str(pos))
    if path.startswith("/") and not os.path.exists(path):
        return (f"error: {text} is in the {pl.name} playlist but its file isn't there "
                f"({Path(path).parent}). Is the drive it lives on plugged in? Tell the user")  # fmt: skip
    await _aud("playlist-jump", str(pos))
    return await _start(text, pl.name)


def register(reg: Registry):
    reg.tool(
        "play_music",
        "Play music in Audacious: a song ('Believer', 'death bed by Powfu') or one of the user's "
        "playlists ('workout', 'jazz'). Both empty = resume. Pause/next/previous: media_control.",
        obj([], song={"type": "string"}, playlist={"type": "string"}),
        tier=Tier.T1,
        speak="Playing",
    )(play_music)
