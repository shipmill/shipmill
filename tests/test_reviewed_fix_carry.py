"""Spec 167 (D-221): an accepted scope answer lifts the files: line of a file its head touched, at
a later head a review fix or a conflict-resolving merge of main made, once that head's independent
review passes, and the head waits for that review instead of asking (S-167-1 to S-167-4), end to
end through pr_gate.py with test_pr_gate.py's stand-in gh"""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from . import gate_command as gate
from . import questions
from . import reviews as records
from .test_allowed_files import outside, verdict
from .test_pr_gate import (
    BOT,
    asked,
    at,
    checkout,
    classify_as,
    comment,
    committed,
    git,
    headed,
    recorded,
    review,
    run_gate,
    thread,
)

AGENTS = '[agents]\nprompt = "/t"\n'
ALLOWED = "src/a.py"
SHARED = "src/shared.py"
BASE = "x = 1\ny = 2\n"
OURS = BASE + "z = 3\n"  # the pull request's change to SHARED, outside #12's allowance, at the answered head
FIXED = BASE + "z = 4\n"  # a review fix to it
MAINS = BASE + "w = 4\n"  # main's change since, in conflict with OURS
RESOLVED = BASE + "w = 4\nz = 3  # after w\n"  # the conflict resolved, our line reworded beside main's


def answered_at(tmp_path: Path, mains: dict[str, str] | None = None, base: dict[str, str] | None = None) -> Path:
    """A checkout whose main holds SHARED (and base's files), on branch feat a commit of ALLOWED
    and OURS, the answered head; with mains, main's commit of mains after it, fetched"""
    work = checkout(tmp_path, {SHARED: BASE, **(base or {})})
    for where in (work, tmp_path / "origin"):
        git(where, "config", "user.email", "t@example.com")
        git(where, "config", "user.name", "t")
    git(work, "switch", "-q", "-c", "feat", "origin/main")
    committed(work, {ALLOWED: "a = 1\n", SHARED: OURS}, "Change")
    if mains is not None:
        committed(tmp_path / "origin", {**mains, "NOTES.txt": "moved on\n"}, "Base moves")
        git(work, "fetch", "-q", "origin")
    return work


def head_of(work: Path) -> str:
    return git(work, "rev-parse", "HEAD").strip()


def merged_main(work: Path, resolved: str) -> str:
    """Main merged into the pull request's branch, its conflict in SHARED resolved as resolved"""
    proc = subprocess.run(["git", "merge", "--no-edit", "origin/main"], cwd=work, capture_output=True, text=True)
    assert proc.returncode == 1 and "CONFLICT" in proc.stdout, proc.stdout + proc.stderr
    (work / SHARED).write_text(resolved)
    git(work, "add", "-A")
    git(work, "commit", "-q", "--no-edit")
    return head_of(work)


def scope_question(answered: str, zone: str | None = "scope") -> dict[str, Any]:
    """The App's question asked at answered, its needs-decision marker naming zone"""
    if zone is None:
        return asked(head=answered)
    return {**asked(head=answered), "body": questions.question(zone=zone, head=answered)}


def gated(
    tmp_path: Path,
    work: Path,
    answered: str,
    head: str,
    reviews: list[dict[str, Any]] | None = None,
    zone: str | None = "scope",
    sessions: bool = True,
    flags: tuple[str, ...] = (),
    **kw: Any,
) -> tuple[int, list[str]]:
    """The gate on #7 at head, the App's pull request fixing #12, which allows ALLOWED; its question
    asked at answered in zone and answered 1; reviews (default: the bot's merge record of head by a
    session that pushed none of its commits); without sessions, its last commit names none"""
    files = tuple(git(work, "diff", "--name-only", "origin/main...HEAD").split())
    data = headed(head, ((answered, at(10, 30)), (head, at(13))), body="Fixes #12", files=files)
    if not sessions:
        data["commits"][-1]["messageBody"] = ""
    proc = run_gate(
        tmp_path,
        work,
        {7: data},
        "--bot-login",
        BOT,
        *flags,
        issues={12: thread(verdict(ALLOWED))},
        threads={7: thread(scope_question(answered, zone), comment("1", at(12)))},
        permissions={"romamo": "admin"},
        reviews={7: [recorded("merge", commit=head)] if reviews is None else reviews},
        **kw,
    )
    assert f" head={head} " in proc.stdout, proc.stdout + proc.stderr
    if "--json" in flags:
        return proc.returncode, [proc.stdout]
    return proc.returncode, proc.stdout.splitlines()[1:]


def carried(answered: str, head: str) -> str:
    return (
        f"  accepted: answer carried over from {answered[:7]}: no file beyond the answered ones, "
        f"and the review of {head[:7]} passed"
    )


def differs(answered: str) -> str:
    return f"  needs-decision: answered at {answered[:7]}, and the change differs since"


def changed(path: str, answered: str) -> str:
    return f"{outside(path)}, and changed since the answer at {answered[:7]}"


# S-167-1


def test_s167_1_a_review_fix_to_an_answered_file_keeps_the_scope_answer(tmp_path: Path) -> None:
    work = answered_at(tmp_path)
    answered = head_of(work)
    head = committed(work, {SHARED: FIXED}, "Fix what the review found")
    code, lines = gated(tmp_path, work, answered, head)
    assert code == 0, lines
    assert lines == [carried(answered, head)]


def test_s167_1_a_merge_of_main_resolving_a_conflict_in_an_answered_file_keeps_it(tmp_path: Path) -> None:
    work = answered_at(tmp_path, mains={SHARED: MAINS})
    answered = head_of(work)
    head = merged_main(work, RESOLVED)
    code, lines = gated(tmp_path, work, answered, head)
    assert code == 0, lines
    assert lines == [carried(answered, head)]


# S-167-2


def test_s167_2_a_file_the_answered_head_didnt_touch_asks_again(tmp_path: Path) -> None:
    work = answered_at(tmp_path)
    answered = head_of(work)
    head = committed(work, {SHARED: FIXED, "src/new.py": "n = 1\n"}, "Fix and add a file")
    code, lines = gated(tmp_path, work, answered, head)
    assert code == gate.NEEDS_DECISION, lines
    assert lines == [differs(answered), changed("src/new.py", answered)]


@pytest.mark.parametrize("zone", ["security", "accepted-spec", None])
def test_s167_2_an_answer_in_another_zone_lifts_nothing_by_the_rule(tmp_path: Path, zone: str | None) -> None:
    work = answered_at(tmp_path)
    answered = head_of(work)
    head = committed(work, {SHARED: FIXED}, "Fix what the review found")
    code, lines = gated(tmp_path, work, answered, head, zone=zone)
    assert code == gate.NEEDS_DECISION, lines
    assert lines == [differs(answered), changed(SHARED, answered)]


@pytest.mark.parametrize(
    "reviews",
    [
        pytest.param("refuse", id="a refusing record"),
        pytest.param("unconfirmed", id="a refusing record naming no confirmed count"),
    ],
)
def test_s167_2_a_refusing_review_of_the_judged_head_asks_again(tmp_path: Path, reviews: str) -> None:
    work = answered_at(tmp_path)
    answered = head_of(work)
    head = committed(work, {SHARED: FIXED}, "Fix what the review found")
    record = recorded("refuse", commit=head)  # no findings pair: its count unconfirmed (S-075-7)
    if reviews == "refuse":
        record = review(records.body("refuse", counts=(2, 1, 0)), head, BOT, "COMMENTED", "NONE", "Bot")
    code, lines = gated(tmp_path, work, answered, head, reviews=[record])
    assert code == gate.NEEDS_DECISION, lines
    assert lines == [differs(answered), changed(SHARED, answered)]


# S-167-4


def not_yet(reviews: str, answered: str, head: str) -> list[dict[str, Any]]:
    return {
        "pusher": [recorded("merge", commit=head, writer="author-1")],
        "person": [review(commit=head)],
        "answered": [recorded("merge", commit=answered)],
        "none": [],
        "no writer": [recorded("merge", commit=head, writer=None)],
    }[reviews]


ASKING = {"FILE_OUTSIDE", "ZONE_ASK", "ISSUE_QUESTION_OPEN", "APPROVED_SPEC_CHANGED"}


@pytest.mark.parametrize("reviews", ["none", "pusher", "person", "answered", "no writer"])
def test_s167_4_before_the_review_the_head_waits_and_nothing_is_asked(tmp_path: Path, reviews: str) -> None:
    work = answered_at(tmp_path)
    answered = head_of(work)
    head = committed(work, {SHARED: FIXED}, "Fix what the review found")
    given = not_yet(reviews, answered, head)
    code, lines = gated(tmp_path, work, answered, head, reviews=given)
    assert code == gate.UNREVIEWED, lines
    assert len(lines) == 1 and lines[0].startswith("  unreviewed: "), lines
    code, (printed,) = gated(tmp_path, work, answered, head, reviews=given, flags=("--json",))
    assert code == gate.UNREVIEWED, printed
    (pr,) = json.loads(printed)["prs"]
    codes = {r["code"] for r in pr["refusals"]}
    assert codes and not codes & ASKING, pr["refusals"]
    assert not any(line.startswith(("  needs-decision:", "  files:")) for line in pr["lines"]), pr["lines"]


def test_s167_4_a_commit_naming_no_session_waits_too(tmp_path: Path) -> None:
    """D-132's whole check fails on a commit of fewer than two parents without its session line:
    no review passes yet, and none refuses"""
    work = answered_at(tmp_path)
    answered = head_of(work)
    head = committed(work, {SHARED: FIXED}, "Fix what the review found")
    code, lines = gated(tmp_path, work, answered, head, sessions=False)
    assert code == gate.UNREVIEWED, lines
    assert lines == [lines[0]] and lines[0].startswith("  unreviewed: commit "), lines


def test_s167_4_a_file_the_answered_head_didnt_touch_asks_with_every_line(tmp_path: Path) -> None:
    work = answered_at(tmp_path)
    answered = head_of(work)
    head = committed(work, {SHARED: FIXED, "src/new.py": "n = 1\n"}, "Fix and add a file")
    code, lines = gated(tmp_path, work, answered, head, reviews=[])
    assert code == gate.NEEDS_DECISION, lines
    assert sorted(lines) == sorted([differs(answered), changed("src/new.py", answered), changed(SHARED, answered)])


# S-167-3


@pytest.mark.parametrize("zone", ["security", "scope"])
def test_s167_3_a_classify_ask_at_the_judged_head_still_asks(tmp_path: Path, zone: str) -> None:
    ask = {"zone": zone, "level": "ask", "reason": f"{SHARED} needs the maintainer"}
    work = answered_at(tmp_path, base={".github/shipmill.toml": AGENTS})
    classify_as(tmp_path, {7: [ask]})
    answered = head_of(work)
    head = committed(work, {SHARED: FIXED}, "Fix what the review found")
    code, lines = gated(tmp_path, work, answered, head)
    assert code == gate.NEEDS_DECISION, lines
    assert lines == [f"  needs-decision: {zone}: {ask['reason']}", differs(answered)]


def test_s167_2_a_file_renamed_since_the_answer_asks_again(tmp_path: Path) -> None:
    """git reads a rename as a new path the answered head never touched"""
    work = answered_at(tmp_path)
    answered = head_of(work)
    git(work, "mv", SHARED, "src/moved.py")
    head = committed(work, {}, "Rename it")
    code, lines = gated(tmp_path, work, answered, head)
    assert code == gate.NEEDS_DECISION, lines
    assert lines == [differs(answered), changed("src/moved.py", answered)]
