"""Spec 160 part 3e-2b (#2960): the readers of a person's body read its reading, never its prose.
A person's `## Check` section, `Serves: G-n` line, `Spec for #N` line and `Repairs:` line count
for nothing; the `read` keys `check=yes`, `serves=`, `spec_for=` and `repairs=` bound to the body
do, as shipmill's own body counts by its `item` pair"""

from typing import Any

from shipmill import item_facts, item_marks
from shipmill.domain.items import closed_rules, intake_answers, item_rules, item_text, upstream_reports
from shipmill.domain.items.pull_text import spec_refs
from shipmill.domain.items.upstream_reports import Child
from shipmill.model import GoalRef
from shipmill.ops import spec_approval
from shipmill.ops.gate_thread import body_reading
from shipmill.pr_plan import _gate
from shipmill.state import triage

from . import items, threads, triage_rules
from . import test_s158_triage_closed as closes
from .test_s158_triage_facts import BOT, OPENED, REPO, author, issue, said
from .test_triage_state import FakeGitHub, backward, first_page

HERE = "/".join(REPO)
RUN = "https://github.com/o/r/actions/runs/42"
CHECK = "Do it.\n\n## Check\n\nrun it"
SERVES = "Do it.\n\nServes: G-1"
SPEC_FOR = "Spec for #3\n\nThe spec."
REPAIRS = f"Fix the build.\n\nRepairs: {RUN}"


def read_as(node: dict[str, Any], **keys: Any) -> dict[str, Any]:
    """The node with its readings comment (issue()'s last comment, which reads its body as holding
    nothing) replaced by one whose reading of the body holds keys"""
    nodes = node["comments"]["nodes"]
    readings = {**nodes[-1], "body": threads.reading(None, OPENED, repo=HERE, **keys)}
    return {**node, "comments": {**node["comments"], "nodes": [*nodes[:-1], readings]}}


def closed(node: dict[str, Any]) -> dict[str, Any]:
    """The node closed as completed, a person's item, as the closed issues' read gives it"""
    events = {"nodes": [{"createdAt": "2026-12-15T09:00:00Z", "actor": author("amy"), "closer": None}]}
    labels = {"nodes": [{"name": "human"}]}
    return {**node, "state": "CLOSED", "stateReason": "COMPLETED", "labels": labels, "timelineItems": events}


def pull(body: str, **keys: Any) -> dict[str, Any]:
    """A person's pull request's thread as pr_gate.py reads it, its body's reading holding keys"""
    readings = {**said(threads.reading(None, OPENED, repo=HERE, **keys), BOT, "NONE", 59), "databaseId": 900}
    return {
        "body": body,
        "createdAt": OPENED,
        "lastEditedAt": None,
        "author": author("amy"),
        "authorAssociation": "OWNER",
        "comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": [readings]},
    }


def test_s160_a_persons_check_section_is_no_check_and_its_reading_is() -> None:
    prose = issue(body=CHECK)
    assert not item_rules.has_check(prose, BOT) and not item_marks.check_of(item_facts.issue_facts(prose, REPO), BOT)
    reading = read_as(prose, check="yes")
    assert item_rules.has_check(reading, BOT) and item_marks.check_of(item_facts.issue_facts(reading, REPO), BOT)
    assert item_rules.has_check(read_as(issue(body="Do it."), check="yes"), BOT)  # the reading alone says it
    assert not closed_rules.checkable(closed(prose), BOT) and closed_rules.checkable(closed(reading), BOT)


def test_s160_a_check_reading_binds_the_body_it_was_read_at() -> None:
    edited = {**read_as(issue(body=CHECK), check="yes"), "lastEditedAt": "2026-12-15T08:00:00Z"}
    assert not item_rules.has_check(edited, BOT)  # read before the edit: owed again, no check till then


def test_s160_a_body_read_without_its_comments_has_no_check_but_its_item_pair() -> None:
    assert not item_rules.has_check({"body": CHECK, "createdAt": OPENED}, BOT)
    assert item_rules.has_check({"body": items.checked("run it")}, None)


def test_s160_an_upstream_reports_check_is_its_reading() -> None:
    kids = {("a", "b", 4): Child("CLOSED", "2026-12-15T09:00:00Z")}
    prose = issue(body=CHECK)
    assert upstream_reports.classify(prose, kids, BOT)[0] == "CLOSE_DUE"
    assert upstream_reports.classify(read_as(prose, check="yes"), kids, BOT)[0] != "CLOSE_DUE"


def test_s160_a_persons_serves_line_serves_nothing_and_its_reading_does() -> None:
    prose = issue(body=SERVES)
    assert item_marks.goal_of(item_facts.issue_facts(prose, REPO, bot_login=BOT), BOT) is None
    assert intake_answers.served_goals(prose, BOT) == []
    reading = read_as(prose, serves=["G-2", "G-1"])
    assert item_marks.goal_of(item_facts.issue_facts(reading, REPO, bot_login=BOT), BOT) == GoalRef.parse("G-2")
    assert intake_answers.served_goals(reading, BOT) == ["G-2", "G-1"]


def test_s160_a_persons_spec_for_line_names_no_issue_and_its_reading_does() -> None:
    assert item_text.spec_for(SPEC_FOR) is None and spec_approval.spec_refs(SPEC_FOR) == []
    assert spec_refs(SPEC_FOR, body_reading(pull(SPEC_FOR), BOT)) == []
    reading = body_reading(pull(SPEC_FOR, spec_for="#3"), BOT)
    assert spec_refs(SPEC_FOR, reading) == [(None, 3)]
    other = body_reading(pull("The spec.", spec_for="a/b#3"), BOT)
    assert spec_refs("The spec.", other) == [("a/b", 3)]


def test_s160_the_agents_spec_for_pair_names_its_issue_whatever_a_reading_says() -> None:
    own = items.spec_pull("#3")
    assert item_text.spec_for(own) == (None, 3) and spec_approval.spec_refs(own) == [(None, 3)]
    assert spec_refs(own, body_reading(pull(SPEC_FOR, spec_for="#4"), BOT)) == [(None, 3)]


def test_s160_a_persons_repairs_line_repairs_nothing_and_its_reading_does() -> None:
    gate = _gate()
    assert gate.repairs_of(REPAIRS) == []
    assert gate.repairs_of(REPAIRS, body_reading(pull(REPAIRS), BOT)) == []
    assert gate.repairs_of(REPAIRS, body_reading(pull(REPAIRS, repairs=RUN), BOT)) == [RUN]
    assert gate.repairs_of(items.repair(RUN)) == [RUN]


def test_s160_a_reading_a_person_pasted_counts_for_nothing_where_the_app_is_set() -> None:
    forged = pull(SPEC_FOR, spec_for="#3")
    forged["comments"]["nodes"][0] = {**forged["comments"]["nodes"][0], "author": author("amy")}
    assert body_reading(forged, BOT) is None


# #3018 F-1: the readings comment, written at triage's first read, most often lies before the close
# and outside the closed read's comments(last: 5); the fetch reads back to it


def fetched_close(full: dict[str, Any], *older: list[dict[str, Any]]) -> tuple[dict[str, Any], list[Any]]:
    """The closed node as fetch completes it from the first query's last five comments of full,
    those five the newest page and each of older the page before, newest first; and the calls"""
    window = {**full, "comments": {"nodes": full["comments"]["nodes"][-5:]}}
    pages: dict[tuple[str, int | None, str | None], dict[str, Any]] = {
        ("QUERY", None, None): first_page([], closed_nodes=[window]),
        ("COMMENTS_PAGE", 7, None): {
            "issue": {"comments": backward(window["comments"]["nodes"], "c0" if older else None)}
        },
    }
    for i, nodes in enumerate(older):
        cursor = f"c{i + 1}" if i + 1 < len(older) else None
        pages[("COMMENTS_PAGE", 7, f"c{i}")] = {"issue": {"comments": backward(nodes, cursor)}}
    gh = FakeGitHub(triage, pages)
    return triage_rules.fetch("o/r", 20, run=gh)["closed"]["nodes"][0], gh.calls


def chatter(*minutes: int) -> list[dict[str, Any]]:
    return [said(f"+1 ({m})", "eve", "NONE", m) for m in minutes]


def test_3018_a_reading_past_the_last_five_comments_still_owes_the_check() -> None:
    for labels, closer, line in (
        (("human",), None, ("VERIFY_CLOSED", "closed by @amy: run its ## Check")),  # spec 017
        ((), closes.PULL, ("VERIFY_CLOSED", "closed by #8: run its ## Check")),  # D-76
    ):
        full = closes.closed(*chatter(10, 11, 12, 40, 41), labels=labels, closer=closer)  # its reading at minute 1
        assert closes.classify(full, BOT) == line
        reading, *rest = full["comments"]["nodes"]
        assert closed_rules.closed_comments_due({**full, "comments": {"nodes": rest}})
        found, calls = fetched_close(full, [reading])
        assert calls[-1] == ("COMMENTS_PAGE", 7, "c0")  # back past the close, to the readings comment
        assert closes.classify(found, BOT) == line


def test_3018_with_no_reading_the_fetch_reads_back_once_and_owes_no_check() -> None:
    full = closes.closed(*chatter(10, 11, 12, 40, 41), labels=("human",))
    full["comments"]["nodes"] = full["comments"]["nodes"][1:]  # no readings comment at all
    found, calls = fetched_close(full, chatter(2, 3))
    assert calls == [("QUERY", None, None), ("COMMENTS_PAGE", 7, None), ("COMMENTS_PAGE", 7, "c0")]
    assert closes.classify(found, BOT) is None
    # fewer than five hold every comment there is: nothing to read back
    few = {**full, "comments": {"nodes": full["comments"]["nodes"][:3]}}
    assert not closed_rules.reading_due(few)


# #3018 F-2: an outsider's copy of the readings pair stops no read back to shipmill's own


def spoof(minute: int) -> dict[str, Any]:
    """eve's comment (NONE) holding a copy of a readings comment that reads the body check=yes"""
    return said(threads.reading(None, OPENED, repo=HERE, check="yes"), "eve", "NONE", minute)


def test_3018_an_outsiders_readings_pair_stops_no_read_back() -> None:
    for labels, closer, line in (
        (("human",), None, ("VERIFY_CLOSED", "closed by @amy: run its ## Check")),
        ((), closes.PULL, ("VERIFY_CLOSED", "closed by #8: run its ## Check")),  # D-76
    ):
        # among the last five: the read still goes back to the App's reading
        full = closes.closed(*chatter(10, 11, 12, 40), spoof(42), labels=labels, closer=closer)
        reading = full["comments"]["nodes"][0]
        assert not closed_rules.shipmills_reading(spoof(42)) and closed_rules.shipmills_reading(reading)
        found, calls = fetched_close(full, [reading])
        assert calls[-1] == ("COMMENTS_PAGE", 7, "c0") and closes.classify(found, BOT) == line
        # on a page newer than the App's reading: the read passes it
        full = closes.closed(spoof(5), *chatter(10, 11, 40, 41, 42), labels=labels, closer=closer)
        reading, copied = full["comments"]["nodes"][:2]
        found, calls = fetched_close(full, [copied], [reading])
        assert calls[-1] == ("COMMENTS_PAGE", 7, "c1") and closes.classify(found, BOT) == line
