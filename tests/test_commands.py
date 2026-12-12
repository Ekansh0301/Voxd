import pytest
import yaml  # type: ignore[import-untyped]

from tars.voice.commands import apply, parse, words_to_number


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Humor 40%.", ("humor", 40)),
        ("TARS, set your humor setting to forty percent", ("humor", 40)),
        ("humour to seventy-five", ("humor", 75)),
        ("Honesty setting 90 percent", ("honesty", 90)),
        ("set honesty to a hundred", ("honesty", 100)),
        ("Verbosity high please", ("verbosity", "high")),
    ],
)
def test_parses_settings(text, expected):
    assert parse(text) == expected


@pytest.mark.parametrize(
    "text",
    ["what's your humor setting?", "tell me something funny", "humor 150%", "I like honesty"],
)
def test_ignores_questions_and_out_of_range(text):
    assert parse(text) is None


@pytest.mark.parametrize("w,n", [("40", 40), ("forty five", 45), ("zero", 0), ("a hundred", 100)])
def test_words_to_number(w, n):
    assert words_to_number(w) == n


def test_apply_updates_and_persists(tmp_path):
    cfg = {"personality": {"humor": 60}}
    user = tmp_path / "tars.yaml"
    user.write_text("user_name: Sam\n")
    assert apply(cfg, "humor", 40, user) == "Humor setting 40 percent."
    assert cfg["personality"]["humor"] == 40
    saved = yaml.safe_load(user.read_text())
    assert saved == {"user_name": "Sam", "personality": {"humor": 40}}


@pytest.mark.parametrize(
    "text,expected",
    [("Yes.", True), ("Yeah go ahead", True), ("Do it", True), ("Okay sure", True),
     ("No.", False), ("No, don't", False), ("Wait, not yet", False), ("Yes, actually no", False),
     ("What is it doing?", None), ("", None)],
)  # fmt: skip
def test_parse_yes_no(text, expected):
    from tars.voice.commands import parse_yes_no

    assert parse_yes_no(text) is expected


@pytest.mark.parametrize(
    "text",
    ["Ha.", "ha ha", "go away", "Go back", "Do something else", "please use firefox instead", "Right",
     "Yeah, nahi", "uh", "hmm", "it", "go", "do", "the", "what is it doing", "I think so maybe later",
     "yes but use the other one", "okay wait", "yes send it to everyone in my contacts"],
)  # fmt: skip
def test_a_cough_a_laugh_or_a_correction_never_approves(text):
    """An approval is a safety gate: only an unmistakable short yes may pass it."""
    from tars.voice.commands import parse_yes_no

    assert parse_yes_no(text) is not True


@pytest.mark.parametrize(
    "text",
    ["Yes", "yes.", "Yes please", "go ahead", "Go ahead!", "do it", "Yeah go ahead", "okay sure", "Sure thing",
     "haan", "yes, of course", "Confirm", "sounds good", "absolutely"],
)  # fmt: skip
def test_real_yeses_still_approve(text):
    from tars.voice.commands import parse_yes_no

    assert parse_yes_no(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "No.",
        "no, don't",
        "not yet",
        "wait",
        "stop",
        "nope",
        "yes actually no",
        "yeah nahi",
        "cancel that",
    ],
)
def test_noes_are_noes(text):
    from tars.voice.commands import parse_yes_no

    assert parse_yes_no(text) is False
