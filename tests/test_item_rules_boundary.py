"""#3114: the item rules are a model module. shipmill.item_rules runs no process and parses no
command line: it loads neither subprocess nor argparse, nor the triage read's script module. The
readers that run gh stay in shipmill.state.triage and fit the protocols the rules take, and input
a rule refuses fails the triage read as its fail did: `error: <message>` on stderr, exit 2."""

import datetime as dt
import io
import json
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Never

import pytest

from shipmill import item_rules
from shipmill.commands import Found, entry
from shipmill.state import triage
from shipmill.views import View

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

LOADED = """
import json, sys
import shipmill.item_rules
print(json.dumps(sorted(m for m in ("subprocess", "argparse", "shipmill.state.triage") if m in sys.modules)))
"""


def test_3114_the_item_rules_load_no_subprocess_argparse_or_triage_script() -> None:
    # a fresh interpreter: this one has loaded subprocess and argparse through other tests
    proc = subprocess.run([sys.executable, "-c", LOADED], capture_output=True, text=True, check=True)
    assert json.loads(proc.stdout) == []


def test_3114_the_triage_reads_readers_fit_the_rules_protocols() -> None:
    # typed so mypy strict checks each reader against its protocol (D-208: passed in by the caller)
    reads: item_rules.RuleAnswers = item_rules.RuleReads(triage.repo_reads(), triage.LiveWork(), lambda name: True)
    held: item_rules.RuleAnswers = triage.Releases()
    live = item_rules.RepoRevisits("o/r", triage.repo_reads(), lambda name: True, True, dt.timedelta(0))
    history: item_rules.DirectionHistoryReads = live
    revisits: item_rules.RevisitReads = live
    ids: item_rules.DirectionIdReads = triage.DirectionIds(lambda: '{"goals": [], "non_goals": []}')
    assert reads.direction("o/r") is None  # no docs/product.md in the checkout
    assert held.stable("o/r") is None
    assert revisits.direction is history
    assert ids.goal_gone("G-1") == "serves G-1, which the direction no longer lists"


def test_3114_a_time_the_rules_refuse_raises_and_does_not_exit() -> None:
    with pytest.raises(item_rules.RulesFailed, match="without a timezone"):
        item_rules.timestamp("2026-01-02T03:04:05")
    assert item_rules.timestamp("2026-01-02T03:04:05Z") == dt.datetime(2026, 1, 2, 3, 4, 5, tzinfo=dt.UTC)


def test_3492_a_rules_refusal_is_the_commands_refusal() -> None:
    """Every moved command refuses with its message and exits 2, one that names no RulesFailed too"""

    class Refusing:
        HELP = "refuses"

        @staticmethod
        def run(argv: Sequence[str]) -> Never:
            item_rules.fail("no time without a timezone")

    out, err = io.StringIO(), io.StringIO()
    code = entry.execute(Found(("roles",), "roles", ()), out, err, lambda name: Refusing, View.of)
    [refusal] = json.loads(out.getvalue())["refusals"]
    assert (code, refusal["code"], refusal["message"]) == (2, "FAILED", "no time without a timezone")
    assert err.getvalue() == ""


def test_3114_the_triage_read_fails_on_it_as_before(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exited, triage.failing():
        item_rules.timestamp("2026-01-02T03:04:05")
    assert exited.value.code == 2
    with pytest.raises(SystemExit) as before:
        triage.timestamp("2026-01-02T03:04:05")  # the triage read's own, which calls fail
    assert before.value.code == 2
    first, second = capsys.readouterr().err.splitlines()
    assert first == second and first.startswith("error: ") and "without a timezone" in first


def test_3114_the_gates_tier_read_fails_on_it_with_exit_2_as_before(tmp_path: Path) -> None:
    """S-148-11: a time the rules refuse in a gate tier read (a comment's createdAt, read by
    comment_tuples) fails the read with exit 2 and the `error:` line, as the triage read's fail
    did, not a traceback and exit 1"""
    from . import watch_out as watch
    from .test_s148_gate_reads_in_process import tier_env
    from .test_watch_tiers import known, pr

    work, env, _ = tier_env(tmp_path)
    said = {"author": {"login": "alice"}, "authorAssociation": "OWNER", "body": "hi", "createdAt": "2026-11-01T10:00"}
    env["FAKE_COMMENTS"] = json.dumps({"5": [said]})
    with pytest.raises(watch.GateReadFailed) as failed:
        watch.gate_read(
            ["o/r", "--repo-dir", str(work), "--json", "--tier", "3"], env, known(prs=[pr(5, "needs-decision")])
        )
    assert failed.value.code == 2
    assert failed.value.stderr.startswith("error: ") and "without a timezone" in failed.value.stderr
    assert "Traceback" not in failed.value.stderr
