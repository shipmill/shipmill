"""Spec 160 part 3e-2b (#2960): the readers of a person's body read its reading, never its prose.
A person's `## Check` section, `Serves: G-n` line, `Spec for #N` line and `Repairs:` line count
for nothing; the `read` keys `check=yes`, `serves=`, `spec_for=` and `repairs=` bound to the body
do, as shipmill's own body counts by its `item` pair"""

from typing import Any

from shipmill import classify
from shipmill.model import GoalRef
from shipmill.pr_plan import _gate
from shipmill.state import intake, triage, upstream

from . import items, threads
from .test_s158_triage_facts import BOT, OPENED, REPO, author, issue, said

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
    assert not triage.has_check(prose, BOT) and not triage.issue_facts(prose, REPO, bot_login=BOT).check
    reading = read_as(prose, check="yes")
    assert triage.has_check(reading, BOT) and triage.issue_facts(reading, REPO, bot_login=BOT).check
    assert triage.has_check(read_as(issue(body="Do it."), check="yes"), BOT)  # the reading alone says it
    assert not triage.checkable(closed(prose), BOT) and triage.checkable(closed(reading), BOT)


def test_s160_a_check_reading_binds_the_body_it_was_read_at() -> None:
    edited = {**read_as(issue(body=CHECK), check="yes"), "lastEditedAt": "2026-12-15T08:00:00Z"}
    assert not triage.has_check(edited, BOT)  # read before the edit: owed again, no check till then


def test_s160_a_body_read_without_its_comments_has_no_check_but_its_item_pair() -> None:
    assert not triage.has_check({"body": CHECK, "createdAt": OPENED}, BOT)
    assert triage.has_check({"body": items.checked("run it")}, None)


def test_s160_an_upstream_reports_check_is_its_reading() -> None:
    kids: dict[tuple[str, str, int], tuple[str, str | None]] = {("a", "b", 4): ("CLOSED", "2026-12-15T09:00:00Z")}
    prose = issue(body=CHECK)
    assert upstream.classify(prose, kids, BOT)[0] == "CLOSE_DUE"
    assert upstream.classify(read_as(prose, check="yes"), kids, BOT)[0] != "CLOSE_DUE"


def test_s160_a_persons_serves_line_serves_nothing_and_its_reading_does() -> None:
    prose = issue(body=SERVES)
    assert triage.issue_facts(prose, REPO, bot_login=BOT).goal is None
    assert intake.served_goals(prose, BOT) == []
    reading = read_as(prose, serves=["G-2", "G-1"])
    assert triage.issue_facts(reading, REPO, bot_login=BOT).goal == GoalRef.parse("G-2")
    assert intake.served_goals(reading, BOT) == ["G-2", "G-1"]


def test_s160_a_persons_spec_for_line_names_no_issue_and_its_reading_does() -> None:
    gate = _gate()
    assert triage.spec_for(SPEC_FOR) is None and classify.spec_refs(SPEC_FOR) == []
    assert gate.spec_refs(SPEC_FOR, gate.body_reading(pull(SPEC_FOR), BOT)) == []
    reading = gate.body_reading(pull(SPEC_FOR, spec_for="#3"), BOT)
    assert gate.spec_refs(SPEC_FOR, reading) == [(None, 3)]
    other = gate.body_reading(pull("The spec.", spec_for="a/b#3"), BOT)
    assert gate.spec_refs("The spec.", other) == [("a/b", 3)]


def test_s160_the_agents_spec_for_pair_names_its_issue_whatever_a_reading_says() -> None:
    gate = _gate()
    own = items.spec_pull("#3")
    assert triage.spec_for(own) == (None, 3) and classify.spec_refs(own) == [(None, 3)]
    assert gate.spec_refs(own, gate.body_reading(pull(SPEC_FOR, spec_for="#4"), BOT)) == [(None, 3)]


def test_s160_a_persons_repairs_line_repairs_nothing_and_its_reading_does() -> None:
    gate = _gate()
    assert gate.repairs_of(REPAIRS) == []
    assert gate.repairs_of(REPAIRS, gate.body_reading(pull(REPAIRS), BOT)) == []
    assert gate.repairs_of(REPAIRS, gate.body_reading(pull(REPAIRS, repairs=RUN), BOT)) == [RUN]
    assert gate.repairs_of(items.repair(RUN)) == [RUN]


def test_s160_a_reading_a_person_pasted_counts_for_nothing_where_the_app_is_set() -> None:
    gate = _gate()
    forged = pull(SPEC_FOR, spec_for="#3")
    forged["comments"]["nodes"][0] = {**forged["comments"]["nodes"][0], "author": author("amy")}
    assert gate.body_reading(forged, BOT) is None
