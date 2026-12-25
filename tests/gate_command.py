"""`shipmill script pr-gate` as the merge gate's tests run it: in this process, by its runner and its view,
with the test's own gh, checkout, store and pause"""

import io
import json
import sys
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import TextIO

from shipmill.commands import Found, entry, script_pr__gate
from shipmill.commands.script_pr__gate import Exit, Place
from shipmill.domain.items.verdict import VerdictStore
from shipmill.forge.gate_gh import Execute

READY, FAILED, PENDING = int(Exit.READY), int(Exit.FAILED), int(Exit.PENDING)
BLOCKED, NEEDS_DECISION, REFUSED = int(Exit.BLOCKED), int(Exit.NEEDS_DECISION), int(Exit.REFUSED)
MAINTAINER_ONLY, DRAFT = int(Exit.MAINTAINER_ONLY), int(Exit.DRAFT)
UNREVIEWED, QUEUED = int(Exit.UNREVIEWED), int(Exit.QUEUED)
REFUSAL = 2


def main(
    argv: list[str],
    execute: Execute | None = None,
    cwd: str | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    store: VerdictStore | None = None,
    pause: Callable[[float], None] = time.sleep,
) -> int:
    """The command's exit code. Without --json it prints its text, and a refusal's messages go to err, one a
    line, so a test reads its lines on out alone"""
    out, err = out or sys.stdout, err or sys.stderr
    place = Place(execute, cwd or ".", err, store, pause)
    module = SimpleNamespace(HELP=script_pr__gate.HELP, run=lambda rest: script_pr__gate.run(rest, place))
    as_json = "--json" in argv
    found = Found(("script", "pr-gate"), "script_pr__gate", tuple(argv if as_json else [*argv, "--text"]))
    printed = io.StringIO()
    code = entry.execute(found, printed, err, lambda _: module)
    text = printed.getvalue()
    if as_json or not text.startswith("{"):
        out.write(text)
    else:
        err.writelines(f"pr_gate: {refusal['message']}\n" for refusal in json.loads(text)["refusals"])
    return code
