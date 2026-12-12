"""#2085: a hand whose session ended ok (its `ended` in handed.json, #2093) and whose subject
is unchanged since the hand reads as GATE_IDLE in the watch before retry_hours, so `shipmill
queue`, `status --summary` and `status --item` place it under needs attention as an idle
subject (#1981's wording), never as "the gate takes it up on a coming tick". A hand whose
session still runs keeps that reading; one whose subject changed since, or whose session
ended error, is not idle. The gate's walk is untouched (D-87)"""

import datetime as dt
import importlib.util
import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.autonomy import Autonomy, AutonomyPolicy
from shipmill.item_status import Holder
from shipmill.queue import queue
from shipmill.status import Facts, Issue, Pull, Row
from shipmill.status_summary import Holder as Line
from shipmill.status_summary import split
from shipmill.walk import HANDED, End, Hand, Handed, Head
from tests.test_status_item import GATE_TURN, NONE, whos
from tests.test_status_picture import REPO, facts
from tests.test_watch_gate_idle import FAKE_GH, SCRIPT, Host, idle, rows

UTC = dt.timezone.utc  # noqa: UP017 (the script runs under 3.10 too)
AT = dt.datetime(2026, 12, 3, 9, 5, 37, tzinfo=UTC)  # the hand, as on romamo/ydtb
NOW = AT + dt.timedelta(hours=1)  # well within retry_hours (24)
SESSION = "ed3fe4e3-00a4-4665-a8b1-197c2aef15d7"
SHA, MOVED = "a" * 40, "b" * 40
BEFORE, AFTER = AT - dt.timedelta(hours=2), AT + dt.timedelta(minutes=1)
HANDS = {
    "ISSUES NEEDS_PR #35": Hand(SESSION, AT, ended=End.OK),  # ended ok, untouched: idle
    "ISSUES NEEDS_PR #36": Hand(SESSION, AT),  # its session still runs: a coming tick
    "ISSUES NEEDS_PR #37": Hand(SESSION, AT, ended=End.OK),  # written on since: not idle
    "ISSUES NEEDS_PR #38": Hand(SESSION, AT, ended=End.ERROR, errors=1, until=AT + dt.timedelta(minutes=15)),
    "ISSUES NEEDS_PR #39": Hand(SESSION, AT, ended=End.OK),  # GitHub answers null: reads changed
    "PRS_OPEN #40": Hand(SESSION, AT, Head(SHA, "SUCCESS"), ended=End.OK),  # its head moved: not idle
    "PRS_OPEN #41": Hand(SESSION, AT, Head(SHA, "SUCCESS"), ended=End.OK),  # untouched: idle
    "PRS_OPEN #42": Hand(SESSION, AT, Head(SHA, "PENDING"), ended=End.OK),  # its checks ended: not idle
}


def node(
    updated: dt.datetime, head: str | None = None, rollup: str | None = None, mergeable: str = "MERGEABLE"
) -> dict[str, object]:
    found: dict[str, object] = {"updatedAt": updated.isoformat().replace("+00:00", "Z")}
    if head is not None:
        commits = [{"commit": {"statusCheckRollup": None if rollup is None else {"state": rollup}}}]
        found |= {"headRefOid": head, "mergeable": mergeable, "commits": {"nodes": commits}}
    return found


# GitHub's answer for the ended hands' subjects, by alias
ANSWER = {
    "data": {
        "repository": {
            "h35": node(BEFORE),
            "h37": node(AFTER),
            "h39": None,
            "h40": node(BEFORE, MOVED, "SUCCESS"),
            "h41": node(BEFORE, SHA, "SUCCESS"),
            "h42": node(BEFORE, SHA, "FAILURE"),
        }
    }
}
IDLE = ["ISSUES NEEDS_PR #35", "PRS_OPEN #41"]
# as gh prints it, exiting 1: GitHub adds a NOT_FOUND error to the null for a gone subject
NOT_FOUND = {"type": "NOT_FOUND", "path": ["repository", "h39"], "message": "Could not resolve to an issue"}
GH_ANSWER = {**ANSWER, "errors": [NOT_FOUND]}


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    spec = importlib.util.spec_from_file_location("watch_state_ended_hand", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def saved(tmp_path: Path) -> Path:
    path = tmp_path / HANDED
    Handed(HANDS).save(path)
    return path


def answer(seen: list[list[str]]) -> Callable[[list[str]], str]:
    def read(cmd: list[str]) -> str:
        seen.append(cmd)
        return json.dumps(ANSWER)

    return read


def test_2085_only_the_ended_ok_hands_are_read_in_one_query(ws: ModuleType, tmp_path: Path) -> None:
    path = saved(tmp_path)
    assert ws.ended_subjects(path) == [35, 37, 39, 40, 41, 42]  # not the running one, nor the error end
    seen: list[list[str]] = []
    reads = ws.subject_reads(REPO, ws.ended_subjects(path), answer(seen))
    assert len(seen) == 1 and seen[0][:3] == ["gh", "api", "graphql"]
    assert sorted(reads) == [35, 37, 40, 41, 42]  # #39's null is left out: it reads changed
    assert ws.subject_reads(REPO, [], answer(seen)) == {} and len(seen) == 1  # no hand, no query


def test_2085_an_ended_hand_with_an_unchanged_subject_is_gate_idle_before_retry_hours(
    ws: ModuleType, tmp_path: Path
) -> None:
    path = saved(tmp_path)
    reads = ws.subject_reads(REPO, ws.ended_subjects(path), answer([]))
    found = ws.idle_rows(path, NOW, reads=reads)
    assert [r.subject for r in found] == IDLE
    assert {r.state for r in found} == {"GATE_IDLE"} and not any(r.json()["agent"] or r.action for r in found)
    assert found[0].detail == (
        f"idle since 2026-12-03 09:05 UTC (60 min ago): session {SESSION} wrote nothing on it; waits for a change"
    )
    assert ws.idle_rows(path, NOW) == []  # no read of the subjects, no ended hand read as idle


def test_2085_an_ended_wake_hand_reads_as_spec_092_words_it(ws: ModuleType, tmp_path: Path) -> None:
    """S-092-14: the hand of the one more session idle_days hands carries wake; ended ok with its
    subject unchanged, it is never handed on time again, so its row names no such time"""
    path = tmp_path / HANDED
    Handed({"ISSUES NEEDS_PR #35": Hand(SESSION, AT, ended=End.OK, wake=True)}).save(path)
    found = ws.idle_rows(path, NOW, 3, reads=ws.subject_reads(REPO, ws.ended_subjects(path), answer([])))
    assert [r.detail for r in found] == [
        f"idle since 2026-12-03 09:05 UTC (60 min ago): session {SESSION}, handed it after 3 d idle,"
        " wrote nothing on it; waits for a change"
    ]


def views(ws: ModuleType, tmp_path: Path) -> Facts:
    """The facts status and queue read: the gate's rows for #35 to #42 and the watch's
    GATE_IDLE rows from the saved hands"""
    path = saved(tmp_path)
    watched = ws.idle_rows(path, NOW, reads=ws.subject_reads(REPO, ws.ended_subjects(path), answer([])))
    gate_rows = [Row("ISSUES", REPO, "NEEDS_PR #35 #36 #37 #39", True), Row("PRS_OPEN", REPO, "#40 #41 #42", False)]
    printed = [r.json() for r in watched]  # as `shipmill status` reads the watch's --json lines
    idle_rows = [Row(r["state"], r["subject"], r["detail"], r["agent"], r["fix"]) for r in printed]
    return facts(
        *gate_rows,
        *idle_rows,
        issues=[Issue(n, "NEEDS_PR") for n in (35, 36, 37, 39)],
        pulls=[Pull(n, False, "CLEAN", "main") for n in (40, 41, 42)],
        autonomy=AutonomyPolicy(land=Autonomy.ACT),
    )


WROTE_NOTHING = "the gate handed it to a session that wrote nothing on it; it waits for a change"


def test_2085_status_item_reads_the_ended_hand_as_idle_and_the_running_one_as_a_coming_tick(
    ws: ModuleType, tmp_path: Path
) -> None:
    found = views(ws, tmp_path)
    for n in (35, 41):
        assert whos(found, n)[-1][0] == WROTE_NOTHING, n
        assert GATE_TURN not in whos(found, n)
    for n in (36, 37, 39, 40, 42):
        assert GATE_TURN in whos(found, n), n
        assert WROTE_NOTHING not in [why for why, _ in whos(found, n)]


def test_2085_status_summary_and_queue_place_the_ended_hand_under_needs_attention(
    ws: ModuleType, tmp_path: Path
) -> None:
    found = views(ws, tmp_path)
    summary = split(found, lambda _: NONE, None)
    assert summary.issues[Line.ATTENTION] == (35,) and summary.pulls[Line.ATTENTION] == (41,)
    assert summary.issues[Line.AGENT] == (36, 37, 39) and summary.pulls[Line.AGENT] == (40, 42)
    listed = queue(found, lambda _: NONE, None)
    placed = {i.number: i.holder for i in listed.items}
    assert placed == {**dict.fromkeys((35, 41), Holder.ATTENTION), **dict.fromkeys((36, 37, 39, 40, 42), Holder.AGENT)}
    text = listed.text()
    assert "needs attention: none" not in text
    assert f"    #35 issue: {WROTE_NOTHING} (clears: a new comment, push, or label on it)" in text
    assert "    #36 issue: the gate takes it up on a coming tick, in its tier order" in text
    # S-094-8: status --item and queue agree
    for item in listed.items:
        assert whos(found, item.number)[-1][0] == item.why, item.number


SUBJECTS_GH = FAKE_GH.replace(
    'if args[:2] == ["repo", "view"]:',
    'if args[:2] == ["api", "graphql"] and any("issueOrPullRequest(" in a for a in args):\n'
    f"    print(json.dumps({GH_ANSWER!r}))\n"
    "    sys.exit(1)\n"
    'elif args[:2] == ["repo", "view"]:',
)


def test_2085_the_full_report_lists_the_ended_hands_with_unchanged_subjects(tmp_path: Path) -> None:
    host = Host(tmp_path)
    (tmp_path / "fakes" / "gh").write_text(SUBJECTS_GH.replace("{python}", sys.executable), encoding="utf-8")
    host.handed({k: h.record() for k, h in HANDS.items()})
    for flags in ([], ["--no-host"]):
        assert [r["subject"] for r in idle(rows(host.watch(*flags)))] == IDLE, flags


# -- #2608 (D-168): a pull request that conflicts with its base prints no GATE_IDLE row

# an ended hand of #41 (#2085's early reading), an old walk's idle mark on pull request #43,
# and an idle issue #44, which has no mergeable state
CONFLICT_HANDS = {
    "PRS_OPEN #41": HANDS["PRS_OPEN #41"],
    "PRS_OPEN #43": Hand(SESSION, AT, Head(SHA, "SUCCESS"), idle=True),
    "ISSUES NEEDS_PR #44": Hand(SESSION, AT, idle=True),
}


def merge_answer(state: str) -> dict[str, object]:
    pulls = {f"h{n}": node(BEFORE, SHA, "SUCCESS", state) for n in (41, 43)}
    return {"data": {"repository": pulls}}


@pytest.mark.parametrize(
    ("state", "listed"),
    [
        ("CONFLICTING", ["ISSUES NEEDS_PR #44"]),
        ("MERGEABLE", ["ISSUES NEEDS_PR #44", "PRS_OPEN #41", "PRS_OPEN #43"]),
        ("UNKNOWN", ["ISSUES NEEDS_PR #44", "PRS_OPEN #41", "PRS_OPEN #43"]),  # not computed yet: no conflict
    ],
)
def test_2608_a_conflicting_pull_request_prints_no_gate_idle_row(
    ws: ModuleType, tmp_path: Path, state: str, listed: list[str]
) -> None:
    path = tmp_path / HANDED
    Handed(CONFLICT_HANDS).save(path)
    assert ws.read_subjects(path) == [41, 43]  # the issue's idle hand is never read
    seen: list[list[str]] = []

    def read(cmd: list[str]) -> str:
        seen.append(cmd)
        return json.dumps(merge_answer(state))

    reads = ws.subject_reads(REPO, ws.read_subjects(path), read)
    assert len(seen) == 1 and "mergeable" in seen[0][4]  # the same one query reads it
    assert sorted(r.subject for r in ws.idle_rows(path, NOW, reads=reads)) == listed


def test_2608_the_full_report_prints_no_gate_idle_row_for_a_conflicting_pull_request(tmp_path: Path) -> None:
    host = Host(tmp_path)
    conflicts = FAKE_GH.replace(
        'if args[:2] == ["repo", "view"]:',
        'if args[:2] == ["api", "graphql"] and any("issueOrPullRequest(" in a for a in args):\n'
        f"    print(json.dumps({merge_answer('CONFLICTING')!r}))\n"
        'elif args[:2] == ["repo", "view"]:',
    )
    (tmp_path / "fakes" / "gh").write_text(conflicts.replace("{python}", sys.executable), encoding="utf-8")
    host.handed({k: h.record() for k, h in CONFLICT_HANDS.items()})
    for flags in ([], ["--no-host"]):
        assert [r["subject"] for r in idle(rows(host.watch(*flags)))] == ["ISSUES NEEDS_PR #44"], flags
