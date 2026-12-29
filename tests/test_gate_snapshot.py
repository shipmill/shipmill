"""Spec 103, Part 2, the gate's side: a walk that launches a session writes snapshot.json, what
it read, before the session starts, and the session's prompt names it for its first read"""

import shlex
from pathlib import Path

import pytest

from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.gate.watch_snapshot import printed, snapshot_rows
from shipmill.policy.requires import running

from .prompt_text import details_line
from .test_gate_walk import PRS, REPO

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

# The details line's command at the gate's own version, as a tick that read no plugin names it (spec 148)
WATCH_COMMAND = ["uvx", f"shipmill=={running()}", "state", "watch"]
WATCH_LINE = shlex.join(WATCH_COMMAND)


NEW = Finding("ISSUES", REPO, "NEW #12", True, (), "triage", impact=((12, 2),))
PLANS = Finding("PLANS", REPO, "PLAN_DUE G-1", True, (), "/shipmill:product-intake romamo/demo")
OLD_HEADER = "Rerun watch_state.py for the details"


def test_s103_12_the_rows_are_each_tiers_then_the_sweeps_each_once() -> None:
    waiting = Finding("NEEDS_DECISION", REPO, "#5", False, (), "answer #5")
    stalled = Finding("BOT_STALLED", "release.yml", "due", True, (), "run it")
    # a walk's rows hold the sweep's of the tiers it read; tiers 3 and 4 both print NEEDS_DECISION
    rows = snapshot_rows([waiting, PRS, waiting, stalled, NEW], [stalled, PLANS])
    assert rows == [printed(waiting), printed(PRS), printed(NEW), printed(stalled), printed(PLANS)]


def test_s103_12_a_row_reads_as_watch_state_json_printed_it() -> None:
    assert printed(PRS) == {
        "state": "PRS_OPEN",
        "subject": REPO,
        "detail": "#3",
        "agent": False,
        "fix": None,
        "heads": {"3": "a" * 40},
    }
    # a tier 4 or 6 read prints every ISSUES row's impact, an empty one too (spec 086)
    assert printed(Finding("ISSUES", REPO, "NEW #1", True, (), "t"))["impact"] == []
    assert "impact" not in printed(PLANS) and "expedite" not in printed(NEW)
    assert printed(Finding("ISSUES", REPO, "NEW #1", True, (), "t", expedite=True))["expedite"] is True


def test_s103_13_a_path_a_shell_would_split_is_quoted() -> None:
    line = details_line(REPO, Path("/Users/a b/demo/.git/shipmill/snapshot.json"))
    assert line.startswith(f"Run {WATCH_LINE} {REPO} --snapshot '/Users/a b/demo/.git/shipmill/snapshot.json' for the")
    assert OLD_HEADER not in details_line(REPO, None)


def command(text: str) -> str:
    """The prompt's --snapshot command, from `state watch`'s to the last argument before "for the details" """
    (line,) = [line for line in text.splitlines() if line.startswith(f"Run {WATCH_LINE} ")]
    found, sep, _ = line.removeprefix("Run ").partition(" for the details")
    assert sep, line
    return found


def test_s103_13_the_line_names_the_snapshots_flags_each_quoted() -> None:
    flags = ["--role", "maintainer=amy", "--trusted-only", "--bot-login", "shipmill-romamo[bot]"]
    line = details_line(REPO, Path("/w/demo/.git/shipmill/snapshot.json"), flags)
    assert line.startswith(
        f"Run {WATCH_LINE} {REPO} --snapshot /w/demo/.git/shipmill/snapshot.json --role maintainer=amy"
        " --trusted-only --bot-login 'shipmill-romamo[bot]' for the details: "
    )
    argv = shlex.split(command(line))
    assert argv == [*WATCH_COMMAND, REPO, "--snapshot", "/w/demo/.git/shipmill/snapshot.json", *flags]
    # none when the read carries none
    assert (
        command(details_line(REPO, Path("/w/snapshot.json"), [])) == f"{WATCH_LINE} {REPO} --snapshot /w/snapshot.json"
    )


def test_s103_13_the_line_names_the_gates_repo_shell_quoted() -> None:
    # #2124: watch_state.py takes the repo as its first, required positional; each gate's own
    for repo in ("romamo/demo", "acme/other-repo", "o/a b"):
        argv = shlex.split(command(details_line(repo, Path("/w/snapshot.json"), ["--trusted-only"])))
        assert argv == [*WATCH_COMMAND, repo, "--snapshot", "/w/snapshot.json", "--trusted-only"]
    assert "'o/a b'" in details_line("o/a b", Path("/w/snapshot.json"))
    assert "Rerun watch_state.py" not in details_line(REPO, Path("/w/snapshot.json"))
    # the line without a snapshot names the repo too
    assert details_line(REPO, None).startswith(f"Run {WATCH_LINE} {REPO} for the details. ")
