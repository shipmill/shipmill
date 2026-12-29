"""Spec 171's slice 23: the plain text writes of `shipmill gh`. Every case of `text_runs` runs on the
branch as `shipmill gh` runs it, and is held to what the last release did with it"""

import contextlib
import io
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.leaks import LeakRefused
from shipmill.ops.refusal import Refused

from .gh_main import main
from .test_s171_replay import CLI
from .text_runs import KEPT, runs, said, words, world

RELEASED = json.loads(KEPT.read_text(encoding="utf-8"))["runs"]

CHANGED = {
    "#3310, a question rewritten": "QUESTION_BY_OPERATION",
    "#3229, completed after wont-fix": "VERDICT_BY_OPERATION: gh issue close is refused: romamo/demo#10",
    "#3229, no reason after wont-fix": "VERDICT_BY_OPERATION: gh issue close is refused: romamo/demo#10",
    "#3316, a verdict dropped": "VERDICT_BY_OPERATION",
    "#3316, a wait dropped": "WRITER_BY_OPERATION",
    "edit two bodies at once": "gh issue edit names 7 9: ",  # refused as before, in one wording for every edit
    "a token": "(romamo/demo, checked as public)",  # refused as before; the leak check's words changed since 0.409.0
}
"""The cases that end otherwise than the release's did, each refused before the write, with what its
refusal says"""


def branch(args: list[str], folder: Path, broken: bool) -> dict[str, Any]:
    """The branch's exit code, what it printed on each stream, and the writes gh was given"""
    here = world(folder)
    if broken:
        here.fail(0)
    out, err = io.StringIO(), io.StringIO()

    def feed(argv: Sequence[str], env: Mapping[str, str], stdin: bytes) -> int:
        code, _ = tee(argv, env, stdin)
        return code

    def tee(argv: Sequence[str], env: Mapping[str, str], stdin: bytes | None) -> tuple[int, str]:
        done = here.replay.gh(list(argv[1:]), env, None if stdin is None else stdin.decode("utf-8"))
        out.write(done.stdout)
        err.write(done.stderr)
        return done.returncode, done.stdout

    def capture(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        done = here.replay.gh(list(argv[1:]), env, None)
        err.write(done.stderr)
        return done.returncode, done.stdout

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(
                ["--repo", str(here.root), "gh", *words(args, folder)],
                environ={"PATH": str(here.replay.install(folder / "gh"))},
                home=here.home,
                stdin=io.StringIO("From stdin\n"),
                gh_runner=lambda argv, env: tee(argv, env, None)[0],
                gh_capture=capture,
                gh_feed=feed,
                gh_tee=tee,
            )
        except ShipmillError as exc:  # as `cli.run` prints it
            code = 2
            lines = exc.lines() if isinstance(exc, Refused) else [exc if isinstance(exc, LeakRefused) else str(exc)]
            for line in lines:
                print(line if isinstance(exc, LeakRefused) else f"shipmill: {line}", file=sys.stderr)
    return {
        "code": code,
        "out": said(out.getvalue(), folder),
        "err": said(err.getvalue(), folder),
        "writes": here.replay.sent(),
        "unknown": here.replay.state["unknown"],
    }


def unversioned(value: Any) -> Any:
    """value with no version in the CLI's form, which each release writes with its own"""
    if isinstance(value, str):
        return CLI.sub("shipmill", value)
    if isinstance(value, list):
        return [unversioned(one) for one in value]
    return {name: unversioned(one) for name, one in value.items()} if isinstance(value, dict) else value


# proves: S-171-38, S-171-39
@pytest.mark.parametrize(("name", "args", "broken"), runs(), ids=[name for name, _, _ in runs()])
def test_s171_39_a_text_write_does_what_the_release_did(
    tmp_path: Path, name: str, args: list[str], broken: bool
) -> None:
    now, was = unversioned(branch(args, tmp_path, broken)), unversioned(RELEASED[name])
    if name in CHANGED:
        assert now != was, f"{name} is named as changed and isn't"
        assert (now["code"], now["writes"]) == (2, []) and CHANGED[name] in now["err"]
    else:
        assert now == was


def test_s171_39_the_recording_holds_every_case() -> None:
    assert set(RELEASED) == {name for name, _, _ in runs()} and set(CHANGED) <= set(RELEASED)
