"""`leaks check` and `leaks push` run as the runner runs them, on a host each test makes up: its home,
which holds the private file, its environment, the gh that reads a visibility, and stdin. Neither
reads this host's own private file (#3352)"""

import json
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from pathlib import Path

from shipmill.commands import Words, leaks_check, leaks_push
from shipmill.commands.leaks_check import Here

from .moved_commands import Ran, Run, moved

type Gh = Callable[[Sequence[str], Mapping[str, str]], tuple[int, str]]
"""gh's argv and env in, its exit code and stdout out"""


def public(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
    return 0, "public\n"


def ran(
    argv: Sequence[str],
    home: Path,
    environ: Mapping[str, str],
    gh: Gh = public,
    stdin: Callable[[], bytes] = bytes,
    tty: bool = True,
) -> Ran:
    """`shipmill leaks argv` through the runner, on a terminal unless tty is False"""
    here = Here(home, environ, lambda argv, env: (*gh(argv, env), ""), stdin)
    commands: dict[Words, Run] = {
        ("leaks", "check"): partial(leaks_check.run, here=here),
        ("leaks", "push"): partial(leaks_push.run, here=here),
    }
    done = moved(commands, ["leaks", *argv], tty=tty)
    assert done.err == ""
    return done


def found(done: Ran) -> list[str]:
    """The lines of a refusal with findings: exit 2, and no failure's JSON"""
    assert done.code == 2
    assert not done.out.startswith("{"), done.out
    return done.out.splitlines()


def failed(done: Ran) -> str:
    """The message of a check that couldn't run: exit 2, `ok` false, never a finding"""
    assert done.code == 2
    answer = json.loads(done.out)
    assert answer["ok"] is False
    [refusal] = answer["refusals"]
    message = refusal["message"]
    assert isinstance(message, str)
    return message
