"""Deleters can't hide behind wrappers, and a path-named program isn't judged by its basename."""

from pathlib import Path

import pytest

from tars.agent.policy import classify_command
from tars.agent.tools import Denied, Tier

HOME = Path("/home/u")


@pytest.mark.parametrize(
    "cmd",
    [
        "rm x",
        "/bin/rm x",
        "xargs rm",
        "ls | xargs -n1 rm",
        "timeout 5 rm x",
        "sh -c 'rm x'",
        "bash -lc 'ls; rm x'",
        "find . -exec rm {} ;",
        "find . -name a -execdir rm {} +",
        "nohup rm x",
        "env FOO=1 rm x",
    ],
)
def test_deleters_are_refused_however_wrapped(cmd):
    with pytest.raises(Denied):
        classify_command(cmd, HOME)


@pytest.mark.parametrize("cmd", ["./ls", "/tmp/x/git status", "./python3 -V"])
def test_path_named_programs_need_approval(cmd):
    assert classify_command(cmd, HOME)[0] == Tier.T2


@pytest.mark.parametrize("cmd", ["ls -la", "grep -r rm .", "git status", "echo rm"])
def test_plain_reads_are_still_free(cmd):
    assert classify_command(cmd, HOME)[0] == Tier.T0
