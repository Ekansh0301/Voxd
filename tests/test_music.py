import asyncio

import pytest

from tars.agent.tools import Context
from tars.packs import audacious as music

LISTS = [
    ("Rock_songs", [("Imagine Dragons - Believer", "/m/E/believer.mp3"),
                 ("A-Wall - Loverboy", "/m/E/loverboy.mp3"),
                 ("Imagine Dragons - Believer (Remix)", "/m/E/believer2.mp3")]),
    ("Trip_songs", [("Powfu - death bed (coffee for your head)", "/m/Ph/deathbed.mp3"),
                  ("Abhishek Dubey - Be With Me", "/m/Ph/bewithme.mp3")]),
    ("Jazz_songs", [("A.R. Rahman - Raanjhanaa", "/m/H/raanjhanaa.mp3")]),
]  # fmt: skip
ALIASES = {"rock_songs": ["rock"], "jazz_songs": ["jazz", "swing"],
           "trip_songs": ["trip", "road trip"]}  # fmt: skip


class FakeAudacious:
    """What `audtool` printed in tests against a real Audacious 4.5."""

    def __init__(self, files_exist=True, shuffle=False, running=True):
        self.running, self.shuffle = running, shuffle
        self.files_exist = files_exist
        self.current, self.pos, self.status = 1, 1, "stopped"
        self.calls: list[tuple] = []

    def playlist(self):
        return LISTS[self.current - 1]

    async def __call__(self, *args, timeout=8):
        self.calls.append(args)
        cmd, rest = args[0], args[1:]
        if not self.running:
            return 1, "audtool: audacious server is not running!"
        if cmd == "version":
            return 0, "Audacious 4.5.1"
        if cmd == "number-of-playlists":
            return 0, str(len(LISTS))
        if cmd == "current-playlist":
            return 0, str(self.current)
        if cmd == "set-current-playlist":
            self.current = int(rest[0])
            return 0, ""
        if cmd == "current-playlist-name":
            return 0, self.playlist()[0]
        if cmd == "playlist-display":
            songs = self.playlist()[1]
            rows = [f"{i:4d} | {t:<60} | 4:15" for i, (t, _) in enumerate(songs, 1)]
            return 0, f"{len(songs)} tracks.\n" + "\n".join(rows) + "\nTotal length: 9:00"
        if cmd == "playlist-song-filename":
            return 0, self.playlist()[1][int(rest[0]) - 1][1]
        if cmd == "playlist-shuffle-status":
            return (0 if self.shuffle else 1), ""
        if cmd == "playlist-jump":
            self.pos = int(rest[0])
            return 0, ""
        if cmd == "playback-play":
            if self.files_exist:
                self.status = "playing"
            return 0, ""
        if cmd == "playback-stop":
            self.status = "stopped"
            return 0, ""
        if cmd == "playback-status":
            return 0, self.status
        if cmd == "current-song":
            return 0, self.playlist()[1][self.pos - 1][0] if self.status == "playing" else ""
        raise AssertionError(f"unexpected audtool call {args}")


@pytest.fixture
def aud(monkeypatch):
    fake = FakeAudacious()
    monkeypatch.setattr(music, "_aud", fake)
    monkeypatch.setattr(music, "CHECK_SECONDS", 1)
    monkeypatch.setattr(music.os.path, "exists", lambda p: fake.files_exist)
    monkeypatch.setattr(music, "_aliases", lambda: ALIASES)

    async def no_sleep(_s):
        pass

    monkeypatch.setattr(music.asyncio, "sleep", no_sleep)
    return fake


def play(**kw):
    return asyncio.run(music.play_music(Context(desktop=True), **kw))


def lists():
    return asyncio.run(music.library())


def test_library_reads_every_playlist_and_restores_the_open_one(aud):
    aud.current = 2
    found = lists()
    assert [(p.name, len(p.songs)) for p in found] == [
        ("Rock_songs", 3),
        ("Trip_songs", 2),
        ("Jazz_songs", 1),
    ]
    assert found[1].songs[0] == (1, "Powfu - death bed (coffee for your head)")
    assert aud.current == 2  # the window stays on the playlist the user had open


@pytest.mark.parametrize("query,title", [
    ("Believer", "Imagine Dragons - Believer"),  # the plain title beats the remix
    ("death bed by powfu", "Powfu - death bed (coffee for your head)"),
    ("raanjhana", "A.R. Rahman - Raanjhanaa"),  # a speech slip
    ("loverboy by a wall", "A-Wall - Loverboy"),
    ("be with me", "Abhishek Dubey - Be With Me"),
])  # fmt: skip
def test_find_song(aud, query, title):
    assert music.find_song(query, lists())[2] == title


def test_unknown_song_is_not_found(aud):
    assert music.find_song("bohemian rhapsody", lists()) is None
    assert music.find_song("the", lists()) is None


@pytest.mark.parametrize("query,name", [
    ("rock", "Rock_songs"), ("my rock songs playlist", "Rock_songs"), ("jazz", "Jazz_songs"),
    ("swing", "Jazz_songs"), ("road trip", "Trip_songs"), ("trip songs", "Trip_songs"),
    ("Jazz songs", "Jazz_songs"), ("rock_songs", "Rock_songs"),
])  # fmt: skip
def test_find_playlist(aud, query, name):
    assert music.find_playlist(query, lists(), ALIASES).name == name


@pytest.mark.parametrize("query", ["rocket", "tripod", "liked songs", "hip hop"])
def test_prefixes_and_unknown_names_do_not_match(aud, query):
    # "rocket" starts with "rock" but is not it: no guessing
    assert music.find_playlist(query, lists(), ALIASES) is None


def test_plays_a_song_by_jumping_then_playing(aud):
    out = play(song="death bed by Powfu")
    assert out == "playing Powfu - death bed (coffee for your head) from Trip_songs"
    assert ("set-current-playlist", "2") in aud.calls and ("playlist-jump", "1") in aud.calls
    assert aud.calls.index(("playlist-jump", "1")) < aud.calls.index(("playback-play",))


def test_song_whose_file_is_missing_names_the_drive(aud):
    aud.files_exist = False
    out = play(song="Believer")
    assert out.startswith("error") and "drive" in out and "playback-play" not in str(aud.calls)


def test_song_that_never_starts_is_not_reported_as_playing(aud, monkeypatch):
    # the file exists but Audacious stays stopped (a codec problem, say)
    monkeypatch.setattr(music.os.path, "exists", lambda p: True)
    aud.files_exist = False
    out = play(song="Believer")
    assert out.startswith("error") and "didn't start" in out


def test_song_outside_the_library_is_refused(aud):
    out = play(song="bohemian rhapsody")
    assert out.startswith("error") and "isn't in" in out and "Rock_songs" in out


def test_playlist_starts_at_the_top_unless_shuffled(aud):
    assert play(playlist="road trip").startswith("playing")
    assert aud.current == 2 and ("playlist-jump", "1") in aud.calls


def test_shuffled_playlist_lets_audacious_pick(aud):
    aud.shuffle = True
    assert play(playlist="rock songs").startswith("playing")
    assert not any(c[0] == "playlist-jump" for c in aud.calls)


def test_unknown_playlist_lists_the_real_ones(aud):
    out = play(playlist="metal")
    assert out.startswith("error") and "Rock_songs, Trip_songs, Jazz_songs" in out


def test_resume_only_plays_when_not_already_playing(aud):
    aud.status = "playing"
    assert play(song="some music").startswith("already playing")
    assert ("playback-play",) not in aud.calls
    aud.status = "paused"
    assert play().startswith("resumed") and ("playback-play",) in aud.calls


def test_starts_audacious_when_it_is_closed(aud, monkeypatch):
    aud.running = False
    started = []

    def popen(argv, **kw):
        started.append(argv)
        aud.running = True

    monkeypatch.setattr(music.subprocess, "Popen", popen)
    monkeypatch.setattr(music.shutil, "which", lambda n: "/usr/bin/" + n)
    assert play(song="loverboy").startswith("playing") and started == [["audacious"]]


def test_dry_run_touches_nothing(aud):
    ctx = Context(desktop=False)
    assert "dry run" in asyncio.run(music.play_music(ctx, song="anything at all"))
    assert asyncio.run(music.play_music(ctx)).startswith("resumed")
    assert aud.calls == [] and ctx.actions == [
        "audacious play 'anything at all'",
        "audacious resume",
    ]
