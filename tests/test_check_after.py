"""Spec 133, #2615: a ## Check that can run only after a time it names reads BLOCKED
`check waits until <time>` on a trusted check-after comment, and VERIFY_DUE once that time
passed; without gh or the network"""

import datetime as dt
import json
import re
import time
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.items import triage_patch, triage_rows
from shipmill.domain.marks import thread_marks
from shipmill.domain.marks.agent_marker import marked

from . import threads, triage_rules, verdicts
from .test_parent_check import (
    BOT,
    BUILT,
    CHECK,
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
from .test_parent_check_docs import TRIAGE, doc, flat, section
from .test_triage_human import by, node, run_script, said
from .test_triage_patch import Forge, by_app, issue, rows, stamp
from .test_triage_state import first_page
from .test_triage_state_projects import part_of, started_pair

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

__all__ = ["ts"]  # the module fixture

UTC = dt.UTC
POSTED = "2026-09-06T12:00:00Z"  # after both children's closes (2026-09-03, 2026-09-04)
UNTIL = "2026-09-20T06:16:00Z"
BEFORE = dt.datetime(2026, 9, 10, tzinfo=UTC)  # earlier than UNTIL
AFTER = dt.datetime(2026, 9, 21, tzinfo=UTC)  # later than UNTIL
FAR = "2099-01-01T00:00:00Z"  # later than any run of the script
DUE = f"{PROGRESS}: run its ## Check"
AFTER_MARK = thread_marks.CheckMark(thread_marks.CheckKind.AFTER, dt.datetime(2026, 9, 20, 6, 16, tzinfo=UTC))


def after(at: str = POSTED, until: str = UNTIL, **who: Any) -> dict[str, Any]:
    """The check-after comment a session posts for a time the check names (spec 133)"""
    return said(threads.check_after(until, "The check needs the release out for 14 days."), at, **who)


def classify(item: dict[str, Any], now: dt.datetime = BEFORE) -> tuple[str, str]:
    verdict: tuple[str, str] = triage_rules.classify_open(
        item, "Triage:", "postponed", {}, None, REPO, BOT, {}, now=now
    )
    return verdict


def test_s133_1_a_counting_check_after_comment_with_a_future_time_reads_blocked(tmp_path: Path) -> None:
    for comment in (after(), after(**by("maria", "OWNER")), after(**by("ana", "MEMBER"))):
        assert classify(parent(both_closed(), [comment])) == ("BLOCKED", f"check waits until {UNTIL} {PROGRESS}")
    assert "BLOCKED" not in triage_rows.ACTION
    # the real run: BLOCKED, and no action, so it exits 0
    proc = run_script(tmp_path, first_page([parent(both_closed(), [after(until=FAR)])]))
    assert proc.returncode == 0, proc.stderr
    rows = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [(r["state"], r["note"]) for r in rows] == [("BLOCKED", f"check waits until {FAR} {PROGRESS}")]


def test_s133_2_once_its_time_passed_it_reads_as_without_the_comment(tmp_path: Path) -> None:
    item = parent(both_closed(), [after()])
    assert classify(item, AFTER) == ("VERIFY_DUE", DUE)
    assert classify(item, dt.datetime(2026, 9, 20, 6, 16, tzinfo=UTC)) == ("VERIFY_DUE", DUE)  # now or earlier
    # a trusted check-failed comment after the check-after comment: CHECK_FAILED, whatever the time
    later = "2026-09-22T10:00:00Z"
    failed = said(f"{FAILED}\nNo `colour`.", later)
    for now in (BEFORE, AFTER):
        assert classify(parent(both_closed(), [after(), failed]), now) == (
            "CHECK_FAILED",
            f"check failed {later} {PROGRESS}",
        )
    # one before it was answered by the check-after comment: VERIFY_DUE once its time passed
    early = said(f"{FAILED}\nNo `colour`.", "2026-09-05T10:00:00Z")
    assert classify(parent(both_closed(), [early, after()]), BEFORE)[0] == "BLOCKED"
    assert classify(parent(both_closed(), [early, after()]), AFTER) == ("VERIFY_DUE", DUE)
    # the real run with a past time: VERIFY_DUE, an action
    proc = run_script(tmp_path, first_page([parent(both_closed(), [after(until="2026-01-01T00:00:00Z")])]))
    assert proc.returncode == 1, proc.stderr
    assert [json.loads(line)["state"] for line in proc.stdout.splitlines()] == ["VERIFY_DUE"]


def test_s133_3_an_outsiders_an_early_or_an_ended_check_after_comment_changes_nothing() -> None:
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
        without = [c for c in others if thread_marks.check(c["body"]) != AFTER_MARK]
        for now in (BEFORE, AFTER):
            assert classify(parent(both_closed(), others), now) == classify(parent(both_closed(), without), now), others
    # a child that closes after it moves the newest close past it
    fixed = [*both_closed(), node("o/r#4", "CLOSED", later)]
    assert classify(parent(fixed, [after()]))[0] == "VERIFY_DUE"
    # of several that count, the newest
    newer = "2026-09-30T00:00:00Z"
    assert classify(parent(both_closed(), [after(), after(at=later, until=newer)]), AFTER) == (
        "BLOCKED",
        f"check waits until {newer} {PROGRESS}",
    )
    assert classify(parent(both_closed(), [after(until=newer), after(at=later)]), AFTER) == ("VERIFY_DUE", DUE)


def test_s133_4_an_issue_whose_own_pr_merged_and_a_projects_check_issue_wait_too() -> None:
    # #1671: no sub-issue, its own pull request merged (#31 with the newest hold, 2026-09-04)
    own = built([after()])
    reads = [
        triage_rules.classify_open(own, "Triage:", "postponed", HOLD_STATES, None, REPO, BOT, HOLD_CLOSES, now=now)
        for now in (BEFORE, AFTER)
    ]
    assert reads == [("BLOCKED", f"check waits until {UNTIL} {BUILT}"), ("VERIFY_DUE", f"{BUILT}: run its ## Check")]
    assert held(built()) == ("VERIFY_DUE", f"{BUILT}: run its ## Check")  # as before without it
    # a Part of #1 pull request alone
    part_only = parted([part(21)], [after()])
    assert classify(part_only) == ("BLOCKED", f"check waits until {UNTIL} #21:merged(part)")
    # #1802: a started project's check issue, once the head's PR merged (2026-11-28)
    head, check = started_pair(part_of(80, "MERGED", "2026-11-28T10:00:00Z"))
    check["comments"]["nodes"].append(after(at="2026-11-29T10:00:00Z", until="2026-12-05T00:00:00Z"))
    started = triage_rules.started_projects([head, check], REPO, BOT)[50]
    project = [
        triage_rules.classify_open(check, "Triage:", "postponed", {}, None, REPO, BOT, started=started, now=now)
        for now in (dt.datetime(2026, 12, 1, tzinfo=UTC), dt.datetime(2026, 12, 6, tzinfo=UTC))
    ]
    assert project == [
        ("BLOCKED", "check waits until 2026-12-05T00:00:00Z project #7"),
        ("VERIFY_DUE", "project #7: run its ## Check"),
    ]


def test_s133_5_a_counting_check_waiting_comment_reads_with_person_first() -> None:
    person = ("WITH_PERSON", f"check waiting on @maria since {WAITED} {PROGRESS}")
    assert classify(parent(both_closed(), [waiting()])) == person
    for comments in ([waiting(), after(at="2026-09-07T10:00:00Z")], [after(at="2026-09-05T10:00:00Z"), waiting()]):
        for now in (BEFORE, AFTER):
            assert classify(parent(both_closed(), comments), now) == person


def test_s133_6_an_unreadable_time_is_a_malformed_pair_and_no_check() -> None:
    # spec 160 part 3d, D7: a check pair whose time doesn't parse, or state=after with none, is
    # malformed and no check; a legacy check-after line is not read (D-199). Either way the parent
    # reads as without it, with no note of its own
    for pair in (
        "Check after 2026-09-20.\n<!-- shipmill:check state=after after=2026-09-20 -->",  # a date alone
        "Check after 2026-09-20 06:16.\n<!-- shipmill:check state=after after=2026-09-20T06:16Z -->",  # no seconds
        "Check after 2026-13-40.\n<!-- shipmill:check state=after after=2026-13-40T06:16:00Z -->",  # no such time
        "Check after.\n<!-- shipmill:check state=after -->",  # no time at all
        "<!-- shipmill:check-after 2026-09-20T06:16:00Z -->",  # the legacy spelling
    ):
        comment = said(marked(f"{pair}\nThe check needs the release out for 14 days."), POSTED)
        assert classify(parent(both_closed(), [comment])) == ("VERIFY_DUE", DUE), pair
        assert thread_marks.check(comment["body"]) is None, pair
    # a readable one after a malformed one counts
    bad = said(marked("Check after soon.\n<!-- shipmill:check state=after after=soon -->\nSoon."), POSTED)
    assert classify(parent(both_closed(), [bad, after(at="2026-09-07T10:00:00Z")]))[0] == "BLOCKED"
    # D18: a person's hand-typed pair, with no agent marker, counts for nothing
    typed = said(threads.check_after(UNTIL, "By hand.", signed=False), POSTED, **by("maria", "OWNER"))
    assert classify(parent(both_closed(), [typed])) == ("VERIFY_DUE", DUE)


def test_s133_9_the_skill_says_when_to_post_a_check_after_comment() -> None:
    check_after = "`shipmill marker render check state=after after=<YYYY-MM-DDTHH:MM:SSZ>`"  # spec 160 part 3d
    rubric = flat(section(doc(TRIAGE / "references" / "triage-rubric.md"), "## A parent's check"))
    assert f"opening with the pair {check_after} prints" in rubric
    outcome = rubric.split("**The check can't run before a time it names**", 1)[1].split("- **", 1)[0]
    assert (
        "post the check-after comment with that time ([comments.md](comments.md), A parent's check), and nothing else"
        in outcome
    )
    assert "only for a time the check names and the session worked out" in outcome and "never a guess" in outcome
    assert "| BLOCKED |" in rubric and "`check waits until <YYYY-MM-DDTHH:MM:SSZ>`" in rubric
    assert "check-after unreadable" not in rubric and "MARKER_MALFORMED" in rubric  # D7
    comments = section(doc(TRIAGE / "references" / "comments.md"), "## A parent's check")
    blocks = re.findall(r"```markdown\n(.*?)```", comments, re.DOTALL)
    [template] = [b for b in blocks if b.startswith("{check pair: state=after")]
    assert template.splitlines()[0] == "{check pair: state=after after={YYYY-MM-DDTHH:MM:SSZ}}"
    text = flat(comments)
    assert "only for a time the check names and the session worked out" in text and "never a guess" in text
    assert "`shipmill gh issue comment <n> --body-file <file>`" in text
    skill = doc(TRIAGE / "references" / "flags.md")
    [line] = [
        x for x in skill.splitlines() if x.startswith("- **VERIFY_DUE, CHECK_FAILED, VERIFY_CLOSED on a parent**")
    ]
    assert f"opening with the pair {check_after} prints" in line
    assert "only for a time the check names and the session worked out" in line and "never a guess" in line


FLAGS = ("--bot-login", BOT)  # the same on every read, so a patched read reads by number


def checked_forge(tmp_path: Path) -> Forge:
    """One fake forge (spec 103's --patch tests'): #1, a parent with a ## Check triaged by the
    bot, whose children #2 and #3 closed two days ago"""
    moment = dt.datetime.now(UTC).replace(microsecond=0)
    closes = [stamp(moment - dt.timedelta(days=2, hours=h)) for h in (1, 0)]
    triaged = said(verdicts.verdict("implement", ", a feature issue of S-042"), stamp(moment - dt.timedelta(days=3)))
    checked = by_app(issue(1, CHECK, [triaged]), BOT, check="yes")  # its ## Check read (spec 160)
    checked["updatedAt"] = closes[1]
    checked["subIssues"]["nodes"] = [node("o/r#2", "CLOSED", closes[0]), node("o/r#3", "CLOSED", closes[1])]
    children = {
        n: {**issue(n), "state": "CLOSED", "closedAt": at, "updatedAt": at}
        for n, at in zip((2, 3), closes, strict=True)
    }
    return Forge(
        tmp_path,
        {
            "issues": {str(n): i for n, i in {1: checked, **children}.items()},
            "pulls": {},
            "tags": [["v1.0.0", closes[0]]],
            "milestones": [[1, "M1"]],
            "decided": [],
        },
    )


def lines(proc: Any) -> dict[int, dict[str, Any]]:
    return {r["number"]: r for r in map(json.loads, proc.stdout.splitlines())}


def test_s133_7_patch_keeps_a_check_after_reading_due_at_its_time(tmp_path: Path) -> None:
    waits = f"check waits until {UNTIL} {PROGRESS}"
    assert triage_patch.check_after_due("BLOCKED", waits) == UNTIL
    assert triage_patch.check_after_due("BLOCKED", f"check waits until {UNTIL}") == UNTIL
    # no other reading gets one: the same issue once its time passed, a check waiting on a
    # person, a failed check, a BLOCKED reading on its holds
    for state, note in (
        ("VERIFY_DUE", DUE),
        ("WITH_PERSON", f"check waiting on @maria since {WAITED} {PROGRESS}"),
        ("CHECK_FAILED", f"check failed {POSTED} {PROGRESS}"),
        ("BLOCKED", "children 1/2 closed o/r#2:open(child) o/r#3:closed(child)"),
        ("BLOCKED", "check waits until 2026-09-20 soon"),
        ("VERIFY_DUE", waits),
    ):
        assert triage_patch.check_after_due(state, note) is None, (state, note)
    # the earliest of it, a veto window's end and parked_at
    window, parked = "2026-09-18T00:00:00Z", "2026-09-25T00:00:00Z"
    assert triage_patch.kept_due([None, None, UNTIL]) == UNTIL
    assert triage_patch.kept_due([window, None, UNTIL]) == window
    assert triage_patch.kept_due([None, parked, UNTIL]) == UNTIL
    assert triage_patch.kept_due([None, None, None]) is None
    # a patched read at that time, with the issue unchanged since, reads it again; a second before, not
    row = {"number": 1, "state": "BLOCKED", "title": "x", "note": waits, "links": [2, 3], "due": UNTIL}
    row["updated"] = POSTED
    at = dt.datetime(2026, 9, 20, 6, 16, tzinfo=UTC)
    stored = triage_patch.Stored([], {1: row}, "inputs", at, at - dt.timedelta(minutes=10))
    unchanged = triage_patch.Changed({1: ("OPEN", POSTED)}, set())
    assert triage_patch.plan_reread(stored, unchanged, at) == ({1}, set())
    assert triage_patch.plan_reread(stored, unchanged, at - dt.timedelta(seconds=1)) == (set(), set())
    # the real --patch run keeps the time as the reading's due, and prints no due
    forge = checked_forge(tmp_path)
    forge.data["issues"]["1"]["comments"]["nodes"].append(after(at=stamp(dt.datetime.now(UTC)), until=FAR))
    read = lines(forge.run(*FLAGS))
    assert (read[1]["state"], read[1]["note"]) == ("BLOCKED", f"check waits until {FAR} {PROGRESS}")
    assert "due" not in read[1]
    assert forge.stored()["triage"]["1"]["due"] == FAR


def test_s133_8_one_forge_reads_verify_due_blocked_then_verify_due_once_the_time_passes(tmp_path: Path) -> None:
    forge = checked_forge(tmp_path)
    first = forge.run(*FLAGS)  # no snapshot.json yet: every open issue
    assert forge.read("full") == [[1]]
    assert (lines(first)[1]["state"], lines(first)[1]["note"]) == ("VERIFY_DUE", DUE)
    # the bot's check-after comment, for a time a few seconds ahead: triage_state.py reads the
    # wall clock, with no clock of its own to set
    moment = dt.datetime.now(UTC).replace(microsecond=0)
    until = moment + dt.timedelta(seconds=6)
    forge.data["issues"]["1"]["comments"]["nodes"].append(after(at=stamp(moment), until=stamp(until)))
    forge.update(1, updatedAt=stamp(moment))
    blocked = forge.run(*FLAGS)
    assert forge.read("numbered") == [[1]]
    assert lines(blocked)[1]["note"] == f"check waits until {stamp(until)} {PROGRESS}"
    assert rows(blocked) == {1: "BLOCKED"} and blocked.returncode == 0
    assert forge.stored()["triage"]["1"]["due"] == stamp(until)
    written = json.dumps(forge.data, sort_keys=True)
    time.sleep(max(0.0, (until - dt.datetime.now(UTC)).total_seconds()) + 0.2)
    again = forge.run(*FLAGS)  # nothing written to the forge since the last read
    assert json.dumps(forge.data, sort_keys=True) == written
    assert forge.read("changed") == [[]] and forge.read("numbered") == [[1]]  # its due passed
    assert (lines(again)[1]["state"], lines(again)[1]["note"]) == ("VERIFY_DUE", DUE)
    assert again.returncode == 1
