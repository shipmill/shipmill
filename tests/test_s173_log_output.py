"""Spec 173 choice 8, S-173-25: what the frame gives a command whose output a log keeps, as launchd
keeps `gate`'s for `status`, `factory` and the watch: its own record for `--json`, its lines
everywhere else, and its errors as the lines those readers look for"""

import datetime as dt
import io
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from shipmill import ops
from shipmill.domain.reference import ItemRef
from shipmill.ops import Result
from shipmill.policy.gate_job import JobFiles
from shipmill.store.gate_job import parse_job
from shipmill.views import Exits, View

from .moved_commands import Ran, moved


@dataclass(frozen=True, slots=True)
class Tick(Result):
    failing: bool
    lines: tuple[str, ...]
    record: Mapping[str, object]


VIEW = View(
    Tick,
    text=("lines",),
    exception=lambda tick, asked: list(tick.lines),
    record="record",
    exits=Exits("failing", {True: 2, False: 0}),
)


FILES = JobFiles(Path("gate.plist"), Path("gate.log"), 501)


def tick(*argv: str, tty: bool = False, failing: bool = False, record: Mapping[str, object] | None = None) -> Ran:
    result = Tick("gate", failing, ("QUIET: nothing\tto do", "  #1 a\u200bb"), record or {})
    return moved({("gate",): lambda rest: result}, ["gate", *argv], VIEW, tty=tty)


@pytest.mark.parametrize("tty", [True, False])
def test_s173_25_the_lines_are_printed_as_they_are_on_a_terminal_and_off_one(tty: bool) -> None:
    for argv in ((), ("--text",)):
        assert tick(*argv, tty=tty).out == "QUIET: nothing\tto do\n  #1 a\u200bb\n"


@pytest.mark.parametrize("tty", [True, False])
def test_s173_25_json_is_the_commands_own_record_alone(tty: bool) -> None:
    """No `ok` and no `command`, the keys in the record's order, indented as the old gate printed it"""
    record: dict[str, object] = {"schema": 2, "action": "QUIET", "work": ["é"], "dead": None}
    assert tick("--json", tty=tty, record=record).out == json.dumps(record, indent=2) + "\n"


def test_s173_25_the_exit_code_is_the_outcomes_in_both_forms() -> None:
    for argv in ((), ("--json",)):
        assert (tick(*argv).code, tick(*argv, failing=True).code) == (0, 2)


def test_s173_25_an_error_is_lines_on_stderr_which_the_gates_log_reads_as_a_failed_tick() -> None:
    def fails(rest: Sequence[str]) -> Result:
        raise ops.refuse(ops.Code.FAILED, "the checkout is dirty")

    for argv in ((), ("--json",)):
        ran = moved({("gate",): fails}, ["gate", *argv], VIEW, as_lines=True)
        assert (ran.code, ran.out) == (2, "")
        assert re.fullmatch(r"shipmill: .*the checkout is dirty.*\n", ran.err)
        job = parse_job({}, None, f"QUIET: before\n{ran.err}", dt.datetime.now(dt.UTC), FILES)
        assert job.failed and job.last == ran.err.strip()


def test_s173_25_an_unexpected_failure_is_its_traceback_and_exit_1() -> None:
    def breaks(rest: Sequence[str]) -> Result:
        raise KeyError("lost")

    ran = moved({("gate",): breaks}, ["gate"], VIEW, as_lines=True)
    assert (ran.code, ran.out) == (1, "")
    assert ran.err.startswith("Traceback ") and ran.err.endswith("KeyError: 'lost'\n")


class Closed(io.StringIO):
    """A stdout whose reader is gone"""

    def write(self, text: str) -> int:
        raise BrokenPipeError("the reader is gone")


def test_s173_25_a_stdout_that_takes_nothing_after_a_write_is_its_traceback_and_exit_1() -> None:
    """Never the JSON object other commands name their writes in: no reader of the log knows it"""
    done = ops.Done(touched=(ItemRef.parse("acme/web#7"),))
    effect = ops.Effect(Tick("gate", False, ("LAUNCH: #7",), {}), done)
    ran = moved({("gate",): lambda rest: effect}, ["gate"], VIEW, as_lines=True, out=Closed())
    assert ran.code == 1
    assert ran.err.startswith("Traceback ") and ran.err.endswith("BrokenPipeError: the reader is gone\n")


@pytest.mark.parametrize(
    ("declared", "reason"),
    [
        ({"text": ("lines",), "record": "record"}, "an exception's lines"),
        ({"text": ("lines",), "exception": lambda tick, asked: [], "record": "lost"}, "none of its fields"),
        ({"bare": "failing", "record": "record"}, "an exception's lines"),
        (
            {"text": ("lines",), "exception": lambda tick, asked: [], "record": "record", "stream": True},
            "an exception's lines",
        ),
    ],
)
def test_s173_25_a_record_needs_its_lines_and_a_field_of_the_result(declared: Any, reason: str) -> None:
    with pytest.raises(TypeError, match=reason):
        View(Tick, **declared)
