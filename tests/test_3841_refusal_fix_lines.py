"""#3841: a refusal a command prints as lines keeps its `shipmill: <CODE>: <message>` line byte for
byte, with its fix, who takes the next step when it isn't the caller, and what a partial failure
already wrote under it (spec 143)"""

import io
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from shipmill import ops
from shipmill.commands import Command, Found
from shipmill.commands.entry import execute, said
from shipmill.domain.items.change import Labelled
from shipmill.domain.reference import ItemRef
from shipmill.ops import Code, Next, Refusal, Refused, refuse
from shipmill.ops.done import Done
from shipmill.policy.gate_job import JobFiles
from shipmill.policy.table import Invalid
from shipmill.store.gate_job import parse_job

MESSAGE = "a pull request is opened by pr open"
FIX = "uvx shipmill==0.1.0 pr open --title <title>"


def test_3841_a_refusal_prints_its_fix_under_its_line() -> None:
    assert said(refuse(Code.PULL_REQUEST_BY_OPERATION, MESSAGE, FIX)) == [
        f"shipmill: PULL_REQUEST_BY_OPERATION: {MESSAGE}",
        f"shipmill: fix: {FIX}",
    ]


def test_3841_a_refusal_without_a_fix_prints_its_line_alone() -> None:
    assert said(refuse(Code.FAILED, "gh: HTTP 502")) == ["shipmill: FAILED: gh: HTTP 502"]


def test_3841_a_fix_the_message_already_holds_is_not_printed_twice() -> None:
    message = f"{MESSAGE}; run `{FIX}`"
    assert said(refuse(Code.PULL_REQUEST_BY_OPERATION, message, FIX)) == [
        f"shipmill: PULL_REQUEST_BY_OPERATION: {message}"
    ]


def test_3841_next_is_printed_when_the_step_is_not_the_callers() -> None:
    refused = Refused(
        [
            Refusal(Code.NOT_MAINTAINER, "amy is no maintainer", None, Next.MAINTAINER),
            Refusal(Code.NO_OPEN_QUESTION, "#12 asks nothing", "uvx shipmill==0.1.0 decision note 12", Next.YOU),
            Refusal(Code.GATE_QUEUED, "a gate takes it", None, Next.GATE),
        ]
    )
    assert said(refused) == [
        "shipmill: NOT_MAINTAINER: amy is no maintainer",
        "shipmill: next: maintainer",
        "shipmill: NO_OPEN_QUESTION: #12 asks nothing",
        "shipmill: fix: uvx shipmill==0.1.0 decision note 12",
        "shipmill: GATE_QUEUED: a gate takes it",
        "shipmill: next: gate",
    ]


def test_3841_a_fix_of_several_lines_prints_each_as_a_fix_line() -> None:
    lines = said(refuse(Code.BAD_ARGUMENTS, "two steps", "first\nsecond"))
    assert lines == ["shipmill: BAD_ARGUMENTS: two steps", "shipmill: fix: first", "shipmill: fix: second"]


def test_3841_a_partial_failure_names_each_write_it_made() -> None:
    ref = ItemRef("owner/repo", 7)
    partial = ops.Partial(
        refuse(Code.FAILED, "gh: HTTP 502", "run it again"), Done(touched=(ref,), wrote=(Labelled(ref),))
    )
    assert said(partial) == [
        "shipmill: FAILED: gh: HTTP 502",
        "shipmill: fix: run it again",
        "shipmill: written: https://github.com/owner/repo/issues/7",
    ]


def test_3841_invalid_keeps_its_one_fix_line() -> None:
    assert said(Invalid("bad key", "set it")) == ["shipmill: bad key", "shipmill: fix: set it"]


def test_3841_the_gate_log_s_last_line_is_the_refusal_not_its_told_lines() -> None:
    told = said(refuse(Code.FAILED, "gh: HTTP 502", "run it again", Next.GATE))
    log = "\n".join(["QUIET: nothing to do", *told, "shipmill: fix: second"]) + "\n"
    job = parse_job({}, None, log, None, JobFiles(Path("p"), Path("l"), 501))
    assert (job.last, job.failed) == ("shipmill: FAILED: gh: HTTP 502", True)


def test_3841_a_command_whose_errors_are_lines_prints_them_on_err() -> None:
    def run(args: Sequence[str]) -> object:
        raise refuse(Code.PULL_REQUEST_BY_OPERATION, MESSAGE, FIX, Next.MAINTAINER)

    module = cast(Command, SimpleNamespace(run=run, ERRORS_AS_LINES=True))
    out, err = io.StringIO(), io.StringIO()
    code = execute(Found(("thing",), "thing", ()), out, err, load=lambda name: module)
    assert (code, out.getvalue()) == (2, "")
    assert err.getvalue().splitlines() == [
        f"shipmill: PULL_REQUEST_BY_OPERATION: {MESSAGE}",
        f"shipmill: fix: {FIX}",
        "shipmill: next: maintainer",
    ]
