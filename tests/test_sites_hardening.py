"""Blocked sites stay blocked however the address is spelled."""

import pytest

from tars.sites import SiteRegistry


@pytest.fixture
def reg(tmp_path):
    f = tmp_path / "sites.yaml"
    f.write_text(
        "sites:\n  bad:\n    url: https://blocked.example.edu\n    access: blocked\n"
        "    match: [blocked.example.edu]\n"
        "  adm:\n    url: https://ok.example.org/Admin\n    access: blocked\n"
        "    match: [ok.example.org/Admin]\n"
    )
    return SiteRegistry(f)


BLOCKED = [
    "https://blocked.example.edu/",
    "https://blocked.example.edu./",
    "https://blocked.example.edu\\@allowed.com",
    "https://blocked%2eexample.edu",
    "https://blocked.example。edu",
    "https://ｂlocked.example.edu",
    "//blocked.example.edu",
    "https://blocked.example.edu ",
    "view-source:https://blocked.example.edu/",
    "blob:https://blocked.example.edu/x",
    "https://ok.example.org/Admin/x",
    "https://ok.example.org/%41dmin",
    "https://ok.example.org/a/../Admin",
]
NOT_WEB = [
    "file:///home/u/.ssh/id_rsa",
    "data:text/html,hi",
    "http://127.0.0.1:8090/",
    "http://2130706433/",
    "http://0x7f000001/",
    "http://localhost:8765/",
    "http://[::1]/",
    "http://192.168.1.1/",
]


@pytest.mark.parametrize("url", BLOCKED + NOT_WEB)
def test_denied(reg, url):
    assert not reg.check(url, "read").allowed


@pytest.mark.parametrize(
    "url", ["https://ok.example.org/Administrator", "https://example.com/", "http://8.8.8.8/"]
)
def test_still_allowed(reg, url):
    assert reg.check(url, "read").allowed
