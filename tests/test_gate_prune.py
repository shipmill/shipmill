"""`shipmill gate` prunes the repository's landed worktrees (spec 002, S-002-15 and S-002-16)
after its decision, when a prune is due, and a prune that fails never fails the tick (spec
045); each test runs the gate from a detached linked gate checkout, as tmp/shipmill-gate is
in shipmill-setup, with the real judge and prune"""

import dataclasses
import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill.commands.status import host_checks, report
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import Action, PruneDue, PruneRecord, PruneRun
from shipmill.domain.gate.worktrees import Judged, TreeVerdict
from shipmill.ops.host_checks import Verdict as StatusVerdict
from shipmill.policy.agents import AgentsConfig, read_agents
from shipmill.policy.table import Table
from shipmill.store.gate_records import PRUNE, load_prune, save_prune

from .test_factory import fake_host, run_checks, tree
from .test_status_picture import facts
from .test_status_picture import gate as status_gate
from .test_worktrees import CHANGELOG, Checkout, run
from .tick_parts import Decision, prune_step, tick_lines, tick_record

REPO = "romamo/demo"
DONE = ".claude/worktrees/done"
GATE = "tmp/shipmill-gate"


@pytest.fixture
def repo(tmp_path: Path) -> Checkout:
    """A main checkout whose origin's path ends in romamo/demo.git, so the gate's origin
    check passes, with the gate's detached checkout and one landed worktree beside it"""
    origin = tmp_path / "romamo" / "demo.git"
    run("git", "init", "-q", "--bare", "-b", "main", str(origin))
    root = tmp_path / "work"
    run("git", "clone", "-q", str(origin), str(root))
    c = Checkout(root)
    c.git().run("checkout", "-q", "-b", "main")
    c.commit(root, {"CHANGELOG.md": CHANGELOG, "app.py": "VALUE = 1\n"}, "Start")
    c.push_main()
    c.add(GATE, "--detach")
    c.add(DONE, "-b", "feat/done")
    return c


def agents(**keys: object) -> AgentsConfig:
    return read_agents(Table({"agents": {"prompt": "/t", **keys}}, "x").table("agents"))


def test_s045_5_prune_hours_defaults_to_6_and_accepts_0_to_168() -> None:
    assert agents().prune_hours == 6
    assert (agents(prune_hours=0).prune_hours, agents(prune_hours=168).prune_hours) == (0, 168)


@pytest.mark.parametrize("value", [-1, 169, "6", 1.5, True])
def test_s045_5_the_config_refuses_a_prune_hours_that_is_not_an_integer_from_0_to_168(value: object) -> None:
    with pytest.raises(ShipmillError, match="prune_hours"):
        agents(prune_hours=value)


NOW = dt.datetime(2026, 10, 27, 9, 0, tzinfo=dt.UTC)


def test_s045_8_prune_json_records_each_attempt_and_the_first_failure(tmp_path: Path) -> None:
    path = tmp_path / PRUNE
    removed = tree("tmp/wt-x", TreeVerdict.REMOVED, None, 30)

    def works(now: dt.datetime, dry_run: bool) -> list[Judged]:
        return [removed, removed]

    def fails(now: dt.datetime, dry_run: bool) -> list[Judged]:
        raise ShipmillError("gh api graphql -F failed: possible nodes\nmore")

    hour = dt.timedelta(hours=1)
    assert prune_step(path, lambda: 0, fails, NOW, False)[0] == PruneRun(
        True, "gh api graphql -F failed: possible nodes"
    )
    first = json.loads(path.read_text(encoding="utf-8"))
    assert first == {
        "at": NOW.isoformat(),
        "ok": False,
        "error": "gh api graphql -F failed: possible nodes",
        "failing_since": NOW.isoformat(),
        "removed": 0,
    }
    prune_step(path, lambda: 0, fails, NOW + hour, False)
    assert load_prune(path) == PruneRecord(NOW + hour, False, "gh api graphql -F failed: possible nodes", NOW, 0)
    run, pruned = prune_step(path, lambda: 0, works, NOW + 2 * hour, False)
    assert (run, len(pruned)) == (PruneRun(True), 2)
    assert load_prune(path) == PruneRecord(NOW + 2 * hour, True, None, None, 2)
    prune_step(path, lambda: 0, fails, NOW + 3 * hour, False)
    assert load_prune(path) == PruneRecord(
        NOW + 3 * hour, False, "gh api graphql -F failed: possible nodes", NOW + 3 * hour, 0
    )


def test_s045_8_a_malformed_prune_json_is_the_prunes_error_and_stays(tmp_path: Path) -> None:
    path = tmp_path / PRUNE
    path.write_text('{"at": "2026-10-27T09:00:00+00:00", "ok": true}\n', encoding="utf-8")

    def unused(now: dt.datetime, dry_run: bool) -> list[Judged]:
        raise AssertionError("a prune.json it can't read runs no prune")

    run, pruned = prune_step(path, lambda: 0, unused, NOW, False)
    assert (run.ran, pruned) == (False, ()) and run.error is not None and "delete it to start over" in run.error
    assert path.read_text(encoding="utf-8").startswith('{"at"')
    with pytest.raises(ValueError, match="ok must go with"):
        PruneRecord(NOW, True, "boom", None, 0)


def test_s045_9_a_dry_run_whose_prune_is_not_due_judges_nothing_and_says_when_it_is_due(tmp_path: Path) -> None:
    """#763: the injected judge raises, so a not-due dry run that judged would fail here"""
    path = tmp_path / PRUNE
    save_prune(path, PruneRecord(NOW, True, None, None, 0))
    written = path.read_text(encoding="utf-8")

    def unused(now: dt.datetime, dry_run: bool) -> list[Judged]:
        raise AssertionError("a dry run whose prune isn't due judges nothing")

    run, pruned = prune_step(path, lambda: 6, unused, NOW + dt.timedelta(hours=5, minutes=59), True)
    at = NOW + dt.timedelta(hours=6)
    assert (run, pruned) == (PruneRun(False, due=PruneDue(False, at)), ())
    assert path.read_text(encoding="utf-8") == written
    decision = Decision(Action.QUIET, "nothing needs an agent", (), prune=run)
    assert tick_lines(decision, None, (), pruned, dry_run=True)[1:] == ["  prune due at 2026-10-27T15:00+00:00"]
    record = json.loads(json.dumps(tick_record(decision, None, (), pruned, dry_run=True)))
    assert (record["prune"], record["pruned"]) == (
        {"ran": False, "error": None, "due": False, "at": at.isoformat()},
        [],
    )
    path.write_text('{"at": "2026-10-27T09:00:00+00:00"}\n', encoding="utf-8")  # malformed: the prune's error
    broken, _ = prune_step(path, lambda: 6, unused, NOW, True)
    assert broken.error is not None and "delete it to start over" in broken.error and not broken.ran


FAILING = PruneRecord(NOW, False, "gh pr list failed: HTTP 502", NOW - dt.timedelta(hours=12), 0)


def test_s045_10_factory_prints_a_prune_line_after_worktrees() -> None:
    def line(record: PruneRecord | None) -> tuple[bool, list[str]]:
        found = run_checks(dataclasses.replace(fake_host(), prune=lambda: record))
        assert [c.check for c in found][-2:] == ["worktrees", "prune"]
        return found[-1].ok, found[-1].lines()

    assert line(None) == (True, ["  prune          never ran here"])
    assert line(PruneRecord(NOW, True, None, None, 3)) == (
        True,
        ["  prune          last ran 2026-10-27T09:00+00:00, removed 3"],
    )
    assert line(FAILING) == (
        False,
        [
            "  prune          failing since 2026-10-26T21:00+00:00: gh pr list failed: HTTP 502",
            "                 fix: shipmill worktrees --prune",
        ],
    )

    def unreadable() -> PruneRecord | None:
        raise ShipmillError("/x/prune.json is malformed (expected exactly at, error); delete it to start over\nmore")

    (check,) = [c for c in run_checks(dataclasses.replace(fake_host(), prune=unreadable)) if c.check == "prune"]
    assert check.lines() == [
        "  prune          ERROR: /x/prune.json is malformed (expected exactly at, error); delete it to start over"
    ]


def test_s045_11_a_failing_prune_counts_on_the_factory_line_and_keeps_the_verdict() -> None:
    clean, failing = facts(), facts(gate=status_gate(prune=FAILING))
    assert "  factory        OK" in report(clean).text(REPO).splitlines()
    text = report(failing).text(REPO).splitlines()
    assert (
        "  factory        1 problem(s): prune failing since 2026-10-26T21:00+00:00: gh pr list failed: HTTP 502;"
        " shipmill factory"
    ) in text
    assert "                 fix: shipmill worktrees --prune" not in text  # no reason of the verdict's
    assert report(failing).verdict is report(clean).verdict is not StatusVerdict.STUCK
    assert report(failing).reasons == report(clean).reasons
    assert [c.check for c in host_checks(failing)][-1] == "prune"
