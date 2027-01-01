"""#2857: under `[autonomy] land = "propose"`, a pull request labelled shipmill-ready is a person's merge
(PRS_PARKED's TO_MERGE, S-061-11) only when the merge gate wouldn't read it UNREVIEWED (S-055-13,
S-118-11): for an agent's code pull request, a review record covering its head that names a writer.
Otherwise the watch lists it in PRS_OPEN, so a session reviews and records it, and `shipmill status`
no longer tells the maintainer to merge what `shipmill gh pr merge` refuses. The watch asks the gate's
own check (`state_watch.review_owed`, the gate's reads and its review step `ops.gate_review.owed`), here
with a stand-in gh passed in"""

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import state_watch
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.status_report import StatusVerdict, TakenBy, Work, WorkKind
from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.items.item import MergeState
from shipmill.domain.reference import ItemRef
from shipmill.ops import gate_review
from shipmill.ops.status_report import Pull, Row, report

from . import reviews, watch_out
from .status_said import steps
from .test_status_picture import REPO as STATUS_REPO
from .test_status_picture import URL, facts

REPO = "o/r"
BOT = "shipmill-demo[bot]"
HEAD = "a" * 40
OLDER = "b" * 40
AUTHOR = "author-1"  # the session that pushed the pull request's commit (spec 118)


def listed(number: int, *labels: str, author: str = "app/shipmill-demo") -> dict[str, Any]:
    """One open pull request as `gh pr list --json` prints it, with what it depends on"""
    return {
        "number": number,
        "isDraft": False,
        "isCrossRepository": False,
        "labels": [{"name": label} for label in labels],
        "headRefOid": HEAD,
        "assignees": [],
        "author": {"login": author, "is_bot": author.startswith("app/")},
        "depends": [],
    }


def viewed(author: str = "app/shipmill-demo", body: str = "Fixes #7") -> dict[str, Any]:
    """The pull request as the merge gate's `gh pr view` reads it (`forge.gate_pulls.FIELDS`): one code file"""
    return {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "baseRefName": "main",
        "headRefOid": HEAD,
        "statusCheckRollup": [],
        "author": {"login": author, "is_bot": author.startswith("app/")},
        "body": body,
        "files": [{"path": "src/app.py"}],
        "changedFiles": 1,
        "commits": [],
        "title": "Change the app",
        "updatedAt": "2026-12-01T10:00:00Z",
    }


def record(commit: str = HEAD, writer: str | None = reviews.WRITER) -> dict[str, Any]:
    """The App's merge record, as `GET pulls/<n>/reviews` lists it, by session writer (None: naming none)"""
    return {
        "user": {"login": BOT, "type": "Bot"},
        "author_association": "NONE",
        "state": "COMMENTED",
        "body": reviews.body("merge", writer=writer),
        "commit_id": commit,
    }


class Gh:
    """A stand-in gh for the merge gate's reads: each pull request's view, reviews, and commits by
    number, and every call it answered"""

    def __init__(self, views: dict[int, dict[str, Any]], records: dict[int, list[dict[str, Any]]]) -> None:
        self.views = views
        self.records = records
        self.calls: list[list[str]] = []

    def __call__(self, words: list[str], env: dict[str, str] | None) -> subprocess.CompletedProcess[str]:
        self.calls.append(words)
        out = self.answer(words[1:])
        return subprocess.CompletedProcess(words, 0, out, "")

    def answer(self, args: list[str]) -> str:
        if args[:2] == ["pr", "view"]:
            return json.dumps(self.views[int(args[2])])
        path = next((a for a in args if a.startswith("repos/")), "")
        number = int(path.split("/pulls/")[1].split("/")[0]) if "/pulls/" in path else 0
        if "/reviews?" in path:
            return "".join(json.dumps(r) + "\n" for r in self.records[number])
        if "/commits?" in path:
            message = f"Change the app\n\nShipmill-Session: {AUTHOR}"
            return json.dumps({"sha": "c" * 40, "message": message, "parents": 1}) + "\n"
        raise AssertionError(f"unexpected gh call: {args}")


def owed(gh: Gh, checkout: Path) -> Callable[[int], bool]:
    """The watch's unreviewed read through the gate's own check, on gh"""
    return lambda number: bool(state_watch.review_owed(number, REPO, BOT, str(checkout), execute=gh))


def test_2857_the_gates_check_reads_an_agents_pr_without_a_record_naming_a_writer_at_its_head(
    tmp_path: Path,
) -> None:
    gh = Gh(
        {7: viewed(), 8: viewed(), 9: viewed(), 10: viewed()},
        {7: [record(writer=None)], 8: [record(OLDER)], 9: [], 10: [record()]},
    )
    for number in (7, 8, 9):  # no writer, an older head, no record at all
        assert state_watch.review_owed(number, REPO, BOT, str(tmp_path), execute=gh) != "", number
    assert state_watch.review_owed(10, REPO, BOT, str(tmp_path), execute=gh) == ""


def test_2857_a_persons_pr_needs_no_record_and_its_reviews_are_not_read(tmp_path: Path) -> None:
    gh = Gh({4: viewed(author="amy", body="A fix by hand")}, {})
    assert state_watch.review_owed(4, REPO, BOT, str(tmp_path), execute=gh) == ""
    assert [c[1:3] for c in gh.calls] == [["pr", "view"]]  # one read: the pull request itself


def test_3956_the_watch_owes_the_review_the_gate_owes_on_a_persons_pr_a_session_pushed_to(tmp_path: Path) -> None:
    """D-239: the watch reads the gate's own review step, so a Dependabot pull request a session pushed a
    commit to reads UNREVIEWED here as `script pr-gate` reads it (#3956), not TO_MERGE"""
    pushed = viewed(author="app/dependabot", body="Bumps urllib3 from 2.2.1 to 2.2.2.")
    pushed["commits"] = [{"messageHeadline": "Fix the tests", "messageBody": f"Shipmill-Session: {AUTHOR}"}]
    gh = Gh({5: pushed}, {5: []})
    assert state_watch.review_owed(5, REPO, BOT, str(tmp_path), execute=gh).startswith("no review of aaaaaaa")


def test_2857_the_review_step_the_gate_and_the_watch_share_owes_nothing_for_a_persons_or_docs_alone() -> None:
    """`ops.gate_review.owed`, which `script pr-gate`'s review and `state_watch.review_owed` both ask: a
    person's reads neither its files nor its reviews, documentation alone reads no review, else the head's"""
    asked: list[str] = []

    def docs(answer: bool) -> Callable[[], bool]:
        def read() -> bool:
            asked.append("files")
            return answer

        return read

    def listed_reviews() -> list[Any]:
        asked.append("reviews")
        return []

    at_head = gate_review.HeadReview(7, HEAD, BOT, lambda commit: False, lambda: ())
    assert gate_review.owed(False, docs(False), at_head, listed_reviews) == "" and asked == []
    assert gate_review.owed(True, docs(True), at_head, listed_reviews) == "" and asked == ["files"]
    assert gate_review.owed(True, docs(False), at_head, listed_reviews).startswith("no review of aaaaaaa")
    assert asked == ["files", "files", "reviews"]
    assert gate_review.by_agent(BOT, BOT, False) and not gate_review.by_agent("amy", BOT, False)
    assert gate_review.by_agent("amy", None, True) and not gate_review.by_agent(BOT, None, False)


def rows_of(prs: list[dict[str, Any]], land: str | None, unreviewed: Callable[[int], bool]) -> list[tuple[str, str]]:
    found = watch_out.intake(REPO, 0, "", prs, lambda n: [], bot_login=BOT, land=land, unreviewed=unreviewed)
    return [(r.state, r.detail) for r in found]


def test_2857_under_propose_a_ready_pr_the_gate_reads_unreviewed_is_prs_open_not_to_merge(tmp_path: Path) -> None:
    prs = [
        listed(7, "shipmill-ready"),  # its record names no writer
        listed(8, "shipmill-ready"),  # its record covers an older head
        listed(10, "shipmill-ready"),  # a record naming a writer at its head
        listed(4, "shipmill-ready", author="amy"),  # a person's
        listed(3),  # not labelled
    ]
    gh = Gh(
        {7: viewed(), 8: viewed(), 10: viewed(), 4: viewed(author="amy", body="By hand")},
        {7: [record(writer=None)], 8: [record(OLDER)], 10: [record()]},
    )
    assert rows_of(prs, "propose", owed(gh, tmp_path)) == [
        ("PRS_OPEN", "#7 #8 #3"),
        ("PRS_PARKED", "TO_MERGE #4 #10"),
    ]
    viewed_prs = sorted(int(c[3]) for c in gh.calls if c[1:3] == ["pr", "view"])
    assert viewed_prs == [4, 7, 8, 10]  # the labelled ones alone: #3 costs no read


@pytest.mark.parametrize("land", ["act", "observe", None])
def test_2857_at_every_other_level_nothing_changes_and_nothing_is_read(tmp_path: Path, land: str | None) -> None:
    gh = Gh({}, {})
    prs = [listed(7, "shipmill-ready"), listed(3)]
    assert rows_of(prs, land, owed(gh, tmp_path)) == [("PRS_OPEN", "#7 #3")]
    assert gh.calls == []


def test_2857_the_watch_asks_the_gates_check_for_its_repo_and_bot_and_refuses_what_it_cant_judge(
    tmp_path: Path,
) -> None:
    w = watch_out.watch(tmp_path / "work", repo=REPO, bot_login=BOT)
    asked: list[tuple[int, str, str | None, str]] = []

    def check(number: int, repo: str, bot_login: str | None, checkout: str) -> str:
        asked.append((number, repo, bot_login, checkout))
        return "no review of aaaaaaa on record" if number == 7 else ""

    unreviewed = state_watch.gate_review(w, check)
    assert (unreviewed(7), unreviewed(10)) == (True, False)
    assert asked == [(7, REPO, BOT, str(w.root)), (10, REPO, BOT, str(w.root))]

    def stops(number: int, repo: str, bot_login: str | None, checkout: str) -> str:
        raise GateError("origin/main is not in the checkout")

    def fails(number: int, repo: str, bot_login: str | None, checkout: str) -> str:
        raise GateError("gh failed for #7: HTTP 502")

    for failing in (stops, fails):
        with pytest.raises(WatchRefused, match="review read of #7"):
            state_watch.gate_review(w, failing)(7)


def test_2857_status_reads_a_ready_pr_the_watch_lists_open_as_the_gates_work_not_yours_to_merge() -> None:
    pulls = [Pull(409, False, MergeState.CLEAN, "main", ready=True), Pull(408, False, MergeState.CLEAN, "main")]
    done = report(facts(Row("PRS_OPEN", STATUS_REPO, "#408 #409", False, named=(408, 409)), pulls=pulls))
    assert (done.verdict, steps(done)) == (StatusVerdict.READY, [])
    to_land = [Work(ItemRef(STATUS_REPO, n), None, WorkKind.LAND, TakenBy.GATE) for n in (408, 409)]
    assert list(done.next.items) == to_land
    # the one the watch lists TO_MERGE is still yours
    parked = Row("PRS_PARKED", STATUS_REPO, "TO_MERGE #409", False, to_merge=(409,))
    done = report(facts(Row("PRS_OPEN", STATUS_REPO, "#408", False, named=(408,)), parked, pulls=pulls))
    assert steps(done) == [("merge", f"{STATUS_REPO}#409", f"merge it once you have read it: {URL}/pull/409")]
    assert list(done.next.items) == to_land[:1]
