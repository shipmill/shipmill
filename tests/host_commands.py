"""`history` and `states` run as the runner runs them, on a host each test makes up: its home, its
environment, the moment, and how `--follow` waits. Neither reads this host's own gate or pauses"""

import datetime as dt
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from pathlib import Path

from shipmill.commands import Words, history, states

from .moved_commands import Ran, Run, moved

NO_HOME = Path("/nonexistent/home")
HOST = "mac-a"
"""The name `states` reads this host by"""


def ran(
    argv: Sequence[str],
    home: Path = NO_HOME,
    environ: Mapping[str, str] | None = None,
    now: dt.datetime | None = None,
    loaded: Callable[[str], bool] | None = None,
    pace: history.Pace | None = None,
    tty: bool = True,
) -> Ran:
    """argv through the runner; an environ left out names no state folder of the test's, so
    `history` then reads the home's"""
    moment = dt.datetime.now(dt.UTC) if now is None else now
    asked = loaded or (lambda repo: True)
    here = history.Here(home, environ or {}, moment, asked, pace or history.Pace())
    there = states.Here(home, moment, HOST)
    commands: dict[Words, Run] = {
        ("history",): partial(history.run, here=here),
        ("states",): partial(states.run, here=there),
    }
    return moved(commands, argv, tty=tty)


def main(
    argv: Sequence[str],
    home: Path = NO_HOME,
    environ: Mapping[str, str] | None = None,
    now: dt.datetime | None = None,
    loaded: Callable[[str], bool] | None = None,
    pace: history.Pace | None = None,
) -> int:
    """argv on a terminal, what it printed on stdout, and its exit code"""
    done = ran(argv, home, environ, now, loaded, pace)
    sys.stdout.write(done.out)
    assert done.err == ""
    return done.code


def refused(
    argv: Sequence[str],
    home: Path = NO_HOME,
    environ: Mapping[str, str] | None = None,
    now: dt.datetime | None = None,
    pace: history.Pace | None = None,
) -> str:
    """The message of the one refusal argv exits 2 with; the last line, when a stream printed first"""
    done = ran(argv, home, environ, now, pace=pace)
    assert done.code == 2, done
    *_, last = done.out.splitlines()
    record = json.loads(last)
    assert record["ok"] is False
    [found] = record["refusals"]
    message = found["message"]
    assert isinstance(message, str)
    return message
