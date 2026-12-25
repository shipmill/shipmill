"""Spec 171 slice 7: one commit's checks by the typed entry the merge gate and `script base-red` share
(S-171-16), and what `script base-red` prints and refuses (S-171-17)"""

from datetime import UTC, datetime
from typing import Any

import pytest

from shipmill.domain.gate.check_entries import CheckEntry, base_checks, head_entries, newest_checks
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.red_base import BaseState, BlamedMerge, Ran, Suspect, joined, passed, suspects
from shipmill.forge.check_reads import rollup_entries, rollup_entry, run_entry, status_entry
from shipmill.views.script_base__red import merge

RUN = "https://github.com/acme/widget/actions/runs/900"
JOB = f"{RUN}/job/901"


def at(hour: int) -> datetime:
    return datetime(2026, 12, 25, hour, tzinfo=UTC)


def entry(conclusion: str, hour: int, status: str = "COMPLETED", **more: Any) -> CheckEntry:
    return CheckEntry("test", conclusion, status, "suite 1", at(hour), **more)


def test_s171_16_a_rollups_entries_read_as_their_checks() -> None:
    [run, status] = rollup_entries(
        [
            {"name": "test", "status": "IN_PROGRESS", "conclusion": "", "startedAt": "2026-12-25T09:30:00Z"},
            {"context": "deploy", "state": "PENDING", "startedAt": "2026-12-25T09:30:00Z"},
        ]
    )
    assert (run.check.done, run.check.waits, run.red) == (False, "running since 09:30 UTC", False)
    assert (status.check.done, status.check.waits, status.commit_status) == (False, "pending", True)


def test_s171_16_the_zero_time_of_a_queued_run_is_no_start() -> None:
    assert rollup_entry({"name": "test", "status": "QUEUED", "startedAt": "0001-01-01T00:00:00Z"}).started is None


def test_s171_16_a_time_that_is_no_time_is_refused_when_the_entry_is_read() -> None:
    with pytest.raises(GateError, match="a check's startedAt"):
        rollup_entry({"name": "test", "status": "COMPLETED", "startedAt": "yesterday"})


@pytest.mark.parametrize("order", [1, -1], ids=["old first", "new first"])
def test_s171_16_the_later_start_wins_whatever_the_order(order: int) -> None:
    [check] = newest_checks([entry("FAILURE", 8), entry("SUCCESS", 9)][::order])
    assert check.conclusion == "SUCCESS"


def test_s171_16_a_check_reruns_only_after_a_failure() -> None:
    running = entry("", 9, "IN_PROGRESS")
    assert [e.rerunning for e in head_entries([entry("FAILURE", 8), running])] == [True]
    assert [e.rerunning for e in head_entries([entry("FAILURE", 7), entry("SUCCESS", 8), running])] == [False]
    assert [e.rerunning for e in head_entries([running])] == [False]


@pytest.mark.parametrize(
    ("url", "named"),
    [(RUN, True), (JOB, True), (f"{RUN}/job/902", False), (f"{RUN}1", False), ("https://ci.example.com/1", False)],
)
def test_s171_16_a_repairs_url_names_the_run_or_its_job(url: str, named: bool) -> None:
    failed = entry("FAILURE", 8, urls=(JOB,), id=901)
    found = base_checks("main", "a" * 40, [failed], [url])
    line = ("test failed on main@aaaaaaa",)
    assert (found.repairs, found.red) == ((line, ()) if named else ((), line))


def test_s171_16_a_run_or_status_of_another_shape_is_refused() -> None:
    with pytest.raises(GateError, match="a check run on main's head"):
        run_entry({"id": 1, "name": "test", "status": "completed"}, "main")
    with pytest.raises(GateError, match="a commit status on main's head"):
        status_entry({"context": "deploy"}, "main")


@pytest.mark.parametrize(
    ("runs", "read"),
    [
        ([], None),
        ([entry("SUCCESS", 8)], True),
        ([entry("SUCCESS", 8), entry("FAILURE", 9)], False),
        ([entry("SUCCESS", 8), entry("CANCELLED", 9)], None),
        ([entry("FAILURE", 8), entry("", 9, "QUEUED")], None),
    ],
    ids=["none", "green", "newer red", "newer cancelled", "not done"],
)
def test_s171_17_a_commits_runs_read_as_one_check(runs: list[CheckEntry], read: bool | None) -> None:
    assert passed(runs) is read


def test_s171_17_the_suspects_are_those_after_the_last_green_up_to_the_first_red() -> None:
    path = ["e", "d", "c", "b", "a"]
    ran = [Ran(False), Ran(False), Ran(None, RUN), Ran(None)]  # "a" is green
    assert suspects(path, ran) == [Suspect(3, "b", True), Suspect(2, "c", True, (RUN,)), Suspect(1, "d")]


def test_s171_17_a_commit_two_checks_blame_is_one_suspect() -> None:
    first, second = Suspect(1, "d", True, (RUN,)), Suspect(1, "d", False, (RUN, JOB))
    assert joined([first, Suspect(0, "e"), second]) == [Suspect(1, "d", True, (RUN, JOB)), Suspect(0, "e")]


def test_s171_17_a_merges_line_says_why_and_what_to_rerun() -> None:
    assert merge(BlamedMerge("a" * 40, 12, "app[bot]", True, None)) == "candidate: aaaaaaa #12; revertable"
    held = BlamedMerge("a" * 40, None, None, False, "no pull request", True, (RUN,))
    assert merge(held) == (
        f"candidate: aaaaaaa no pull request; not revertable: no pull request; unjudged, rerun: {RUN}"
    )
    assert BaseState.NO_GREEN == "NO_GREEN"
