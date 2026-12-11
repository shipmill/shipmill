"""Spec 133, #2615: a ## Check that can run only after a time it names reads BLOCKED
`check waits until <time>` on a trusted check-after comment, and VERIFY_DUE once that time
passed; without gh or the network"""

import datetime as dt
import json
import re
from pathlib import Path
from types import ModuleType
from typing import Any

from .test_parent_check import (
    BOT,
    BUILT,
    FAILED,
    HOLD_CLOSES,
    HOLD_STATES,
    PROGRESS,
    REPO,
    VERIFIED,
    WAITED,
    both_closed,
    built,
    held,
    parent,
    part,
    parted,
    ts,
    waiting,
)
from .test_parent_check_docs import TRIAGE, doc, flat, marker, section
from .test_triage_human import by, node, run_script, said
from .test_triage_state import first_page
from .test_triage_state_projects import part_of, started_pair

__all__ = ["ts"]  # the module fixture

UTC = dt.UTC
POSTED = "2026-09-06T12:00:00Z"  # after both children's closes (2026-09-03, 2026-09-04)
UNTIL = "2026-09-20T06:16:00Z"
BEFORE = dt.datetime(2026, 9, 10, tzinfo=UTC)  # earlier than UNTIL
AFTER = dt.datetime(2026, 9, 21, tzinfo=UTC)  # later than UNTIL
FAR = "2099-01-01T00:00:00Z"  # later than any run of the script
DUE = f"{PROGRESS}: run its ## Check"


def after(at: str = POSTED, until: str = UNTIL, **who: Any) -> dict[str, Any]:
    """The check-after comment a session posts for a time the check names (spec 133)"""
    first = f"<!-- shipmill:check-after {until} -->"
    return said(f"{first}\nThe check needs the release out for 14 days.", at, **who)


def classify(ts: ModuleType, item: dict[str, Any], now: dt.datetime = BEFORE) -> tuple[str, str]:
    verdict: tuple[str, str] = ts.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT, {}, now=now)
    return verdict


def test_s133_1_a_counting_check_after_comment_with_a_future_time_reads_blocked(ts: ModuleType, tmp_path: Path) -> None:
    for comment in (after(), after(**by("maria", "OWNER")), after(**by("ana", "MEMBER"))):
        assert classify(ts, parent(both_closed(), [comment])) == ("BLOCKED", f"check waits until {UNTIL} {PROGRESS}")
    assert "BLOCKED" not in ts.ACTION
    # the real run: BLOCKED, and no action, so it exits 0
    proc = run_script(tmp_path, first_page([parent(both_closed(), [after(until=FAR)])]))
    assert proc.returncode == 0, proc.stderr
    rows = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [(r["state"], r["note"]) for r in rows] == [("BLOCKED", f"check waits until {FAR} {PROGRESS}")]


def test_s133_2_once_its_time_passed_it_reads_as_without_the_comment(ts: ModuleType, tmp_path: Path) -> None:
    item = parent(both_closed(), [after()])
    assert classify(ts, item, AFTER) == ("VERIFY_DUE", DUE)
    assert classify(ts, item, dt.datetime(2026, 9, 20, 6, 16, tzinfo=UTC)) == ("VERIFY_DUE", DUE)  # now or earlier
    # a trusted check-failed comment after the check-after comment: CHECK_FAILED, whatever the time
    later = "2026-09-22T10:00:00Z"
    failed = said(f"{FAILED}\nNo `colour`.", later)
    for now in (BEFORE, AFTER):
        assert classify(ts, parent(both_closed(), [after(), failed]), now) == (
            "CHECK_FAILED",
            f"check failed {later} {PROGRESS}",
        )
    # one before it was answered by the check-after comment: VERIFY_DUE once its time passed
    early = said(f"{FAILED}\nNo `colour`.", "2026-09-05T10:00:00Z")
    assert classify(ts, parent(both_closed(), [early, after()]), BEFORE)[0] == "BLOCKED"
    assert classify(ts, parent(both_closed(), [early, after()]), AFTER) == ("VERIFY_DUE", DUE)
    # the real run with a past time: VERIFY_DUE, an action
    proc = run_script(tmp_path, first_page([parent(both_closed(), [after(until="2026-01-01T00:00:00Z")])]))
    assert proc.returncode == 1, proc.stderr
    assert [json.loads(line)["state"] for line in proc.stdout.splitlines()] == ["VERIFY_DUE"]


def test_s133_3_an_outsiders_an_early_or_an_ended_check_after_comment_changes_nothing(ts: ModuleType) -> None:
    later = "2026-09-07T10:00:00Z"
    ended = [
        said(f"{FAILED}\nNo `colour`.", later, **by("maria", "OWNER")),
        said(f"{VERIFIED}\nThe API returned `colour`.", later, **by("maria", "OWNER")),
        waiting(at=later),
    ]
    for others in (
        [after(**by("someone", "CONTRIBUTOR"))],  # an outsider's never counts (D-16)
        [after(**by("someone", "NONE"))],
        [after(at="2026-09-03T12:00:00Z")],  # before the newest close, #3's
        *([after(), end] for end in ended),
    ):
        without = [c for c in others if not c["body"].startswith("<!-- shipmill:check-after")]
        for now in (BEFORE, AFTER):
            assert classify(ts, parent(both_closed(), others), now) == classify(
                ts, parent(both_closed(), without), now
            ), others
    # a child that closes after it moves the newest close past it
    fixed = [*both_closed(), node("o/r#4", "CLOSED", later)]
    assert classify(ts, parent(fixed, [after()]))[0] == "VERIFY_DUE"
    # of several that count, the newest
    newer = "2026-09-30T00:00:00Z"
    assert classify(ts, parent(both_closed(), [after(), after(at=later, until=newer)]), AFTER) == (
        "BLOCKED",
        f"check waits until {newer} {PROGRESS}",
    )
    assert classify(ts, parent(both_closed(), [after(until=newer), after(at=later)]), AFTER) == ("VERIFY_DUE", DUE)


def test_s133_4_an_issue_whose_own_pr_merged_and_a_projects_check_issue_wait_too(ts: ModuleType) -> None:
    # #1671: no sub-issue, its own pull request merged (#31 with the newest hold, 2026-09-04)
    own = built([after()])
    reads = [
        ts.classify_open(own, "Triage:", "postponed", HOLD_STATES, None, REPO, BOT, HOLD_CLOSES, now=now)
        for now in (BEFORE, AFTER)
    ]
    assert reads == [("BLOCKED", f"check waits until {UNTIL} {BUILT}"), ("VERIFY_DUE", f"{BUILT}: run its ## Check")]
    assert held(ts, built()) == ("VERIFY_DUE", f"{BUILT}: run its ## Check")  # as before without it
    # a Part of #1 pull request alone
    part_only = parted([part(21)], [after()])
    assert classify(ts, part_only) == ("BLOCKED", f"check waits until {UNTIL} #21:merged(part)")
    # #1802: a started project's check issue, once the head's PR merged (2026-11-28)
    head, check = started_pair(part_of(80, "MERGED", "2026-11-28T10:00:00Z"))
    check["comments"]["nodes"].append(after(at="2026-11-29T10:00:00Z", until="2026-12-05T00:00:00Z"))
    started = ts.started_projects([head, check], REPO, BOT)[50]
    project = [
        ts.classify_open(check, "Triage:", "postponed", {}, None, REPO, BOT, started=started, now=now)
        for now in (dt.datetime(2026, 12, 1, tzinfo=UTC), dt.datetime(2026, 12, 6, tzinfo=UTC))
    ]
    assert project == [
        ("BLOCKED", "check waits until 2026-12-05T00:00:00Z project #7"),
        ("VERIFY_DUE", "project #7: run its ## Check"),
    ]


def test_s133_5_a_counting_check_waiting_comment_reads_with_person_first(ts: ModuleType) -> None:
    person = ("WITH_PERSON", f"check waiting on @maria since {WAITED} {PROGRESS}")
    assert classify(ts, parent(both_closed(), [waiting()])) == person
    for comments in ([waiting(), after(at="2026-09-07T10:00:00Z")], [after(at="2026-09-05T10:00:00Z"), waiting()]):
        for now in (BEFORE, AFTER):
            assert classify(ts, parent(both_closed(), comments), now) == person


def test_s133_6_an_unreadable_time_counts_as_none_and_says_so(ts: ModuleType) -> None:
    for line in (
        "<!-- shipmill:check-after 2026-09-20 -->",  # a date alone
        "<!-- shipmill:check-after 2026-09-20T06:16:00+00:00 -->",  # an offset
        "<!-- shipmill:check-after 2026-09-20T06:16Z -->",  # no seconds
        "<!-- shipmill:check-after 2026-09-20T06:16:00Z soon -->",  # trailing text
        "<!-- shipmill:check-after 2026-09-20T06:16:00Z --> soon",
        "<!-- shipmill:check-after 2026-13-40T06:16:00Z -->",  # no such time
        "<!-- shipmill:check-after -->",
    ):
        comment = said(f"{line}\nThe check needs the release out for 14 days.", POSTED)
        assert classify(ts, parent(both_closed(), [comment])) == ("VERIFY_DUE", f"{DUE}, check-after unreadable"), line
        assert ts.check_after_time(line) is None
    # an outsider's unreadable one says nothing; a readable one after it replaces it
    outsider = said("<!-- shipmill:check-after 2026-09-20 -->\nSoon.", POSTED, **by("someone", "NONE"))
    assert classify(ts, parent(both_closed(), [outsider])) == ("VERIFY_DUE", DUE)
    bad = said("<!-- shipmill:check-after 2026-09-20 -->\nSoon.", POSTED)
    assert classify(ts, parent(both_closed(), [bad, after(at="2026-09-07T10:00:00Z")]))[0] == "BLOCKED"
    assert ts.check_after_time(f"<!-- shipmill:check-after {UNTIL} -->") == dt.datetime(2026, 9, 20, 6, 16, tzinfo=UTC)


def test_s133_9_the_skill_says_when_to_post_a_check_after_comment() -> None:
    check_after = marker("triage_state.py", "CHECK_AFTER_MARKER")
    assert check_after == "<!-- shipmill:check-after"
    rubric = flat(section(doc(TRIAGE / "references" / "triage-rubric.md"), "## A parent's check"))
    assert f"`{check_after} <YYYY-MM-DDTHH:MM:SSZ> -->`" in rubric
    outcome = rubric.split("**The check can't run before a time it names**", 1)[1].split("- **", 1)[0]
    assert (
        "post the check-after comment with that time ([comments.md](comments.md), A parent's check), and nothing else"
        in outcome
    )
    assert "only for a time the check names and the session worked out" in outcome and "never a guess" in outcome
    assert "| BLOCKED |" in rubric and "`check waits until <YYYY-MM-DDTHH:MM:SSZ>`" in rubric
    assert "`check-after unreadable`" in rubric
    comments = section(doc(TRIAGE / "references" / "comments.md"), "## A parent's check")
    blocks = re.findall(r"```markdown\n(.*?)```", comments, re.DOTALL)
    [template] = [b for b in blocks if b.startswith(check_after)]
    assert template.splitlines()[0] == f"{check_after} {{YYYY-MM-DDTHH:MM:SSZ}} -->"
    text = flat(comments)
    assert "only for a time the check names and the session worked out" in text and "never a guess" in text
    assert "`shipmill gh issue comment <n> --body-file <file>`" in text
    skill = doc(TRIAGE / "SKILL.md")
    [line] = [
        x for x in skill.splitlines() if x.startswith("- **VERIFY_DUE, CHECK_FAILED, VERIFY_CLOSED on a parent**")
    ]
    assert f"`{check_after} <YYYY-MM-DDTHH:MM:SSZ> -->`" in line
    assert "only for a time the check names and the session worked out" in line and "never a guess" in line
