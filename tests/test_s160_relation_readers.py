"""Spec 160 part 3e-2d (#2960): the relation readers read GitHub's relations and readings, never a
person's prose (S-160-23, its dependency and parent half). A person's `Depends on #N` line, a
`Part of #N` line and a closing keyword's text count for nothing; the blocked-by relation, a
sub-issue, GitHub's closing reference (`willCloseTarget`) and the `read`
keys `depends=` and `part_of=` bound to the body do"""

from typing import Any

from shipmill.domain.items import item_rules, item_text, triage_text
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts

from . import items, threads
from .test_s158_triage_facts import BOT, OPENED, REPO, author, issue, said
from .test_s160_body_readers import read_as

HERE = "/".join(REPO)
DEPENDS = "Do it.\n\nDepends on #12"


def refs(*numbers: int) -> tuple[ItemRef, ...]:
    return tuple(ItemRef(HERE, n) for n in numbers)


def own(body: str) -> dict[str, Any]:
    """An issue whose body shipmill filed, by the App"""
    return issue(by=author(BOT, bot=True), association="NONE", body=items.body(body))


def test_s160_23_a_persons_depends_on_line_holds_nothing_and_its_reading_does() -> None:
    prose = issue(body=DEPENDS)
    facts = item_facts.issue_facts(prose, REPO, bot_login=BOT)
    assert item_rules.recorded_facts(facts, BOT) == [] and facts.waits_on == ()
    assert item_rules.holds_text(prose, REPO, BOT).body == []
    reading = read_as(prose, depends=refs(12))
    facts = item_facts.issue_facts(reading, REPO, bot_login=BOT)
    assert tuple(item_rules.recorded_facts(facts, BOT)) == refs(12) and facts.waits_on == refs(12)
    assert item_rules.holds_text(reading, REPO, BOT).body == [("o", "r", 12)]


def test_s160_23_shipmills_own_depends_on_line_holds_nothing_its_relation_does() -> None:
    facts = item_facts.issue_facts(own(DEPENDS), REPO, bot_login=BOT)
    assert item_rules.recorded_facts(facts, BOT) == [] and facts.waits_on == ()


def test_s160_23_unfilled_and_malformed_depends_are_retired() -> None:
    # spec 160 section 8 (#2960): the states are gone with the lines they read
    assert {"UNFILLED", "MALFORMED_DEPENDS"}.isdisjoint(row.name for row in item_rules.STATES)
    for body in ("Depends on #{B1}", "Depends on #12 once the release is out, and #13"):
        facts = item_facts.issue_facts(issue(body=body), REPO, bot_login=BOT)
        assert item_rules.recorded_facts(facts, BOT) == [] and facts.waits_on == ()
        assert item_rules.holds_text(issue(body=body), REPO, BOT).body == []


def test_s160_a_cycle_runs_through_readings_never_lines() -> None:
    line = issue(labels=("human",), body=DEPENDS)  # a person's item counts as triaged
    assert triage_text.cycle_links(line, REPO, "Triage:", BOT) == []
    assert triage_text.cycle_links(read_as(line, depends=refs(12)), REPO, "Triage:", BOT) == [("o", "r", 12)]


def timeline(source: dict[str, Any], will: bool = False) -> dict[str, Any]:
    """An issue whose timeline cross-references the pull request source"""
    node = {"willCloseTarget": will, "isCrossRepository": False, "source": {"number": 8, "state": "OPEN", **source}}
    return {"number": 7, "timelineItems": {"nodes": [node]}}


def test_s160_a_closing_keywords_text_links_nothing_and_githubs_reference_does() -> None:
    for body in ("Fixes #7", "This fixes #7 mid-line", "Closes #7"):
        assert item_rules.linked_prs(timeline({"body": body, "author": author("amy")}), BOT) == []
    assert item_rules.linked_prs(timeline({"body": "", "author": author("amy")}, will=True), BOT) == [(8, "OPEN", True)]


def test_s160_a_persons_part_of_line_links_nothing_and_its_reading_does() -> None:
    pull = {"body": "Part of #7", "author": author("amy"), "authorAssociation": "OWNER", "createdAt": OPENED}
    assert not item_text.covers_part(pull, 7, BOT)
    assert item_rules.linked_prs(timeline(pull), BOT) == []  # the timeline read binds no reading
    readings_comment = {
        **said(threads.reading(None, OPENED, repo=HERE, part_of=ItemRef(HERE, 7)), BOT),
        "databaseId": 900,
    }
    read = {**pull, "comments": {"nodes": [readings_comment]}}
    assert item_text.covers_part(read, 7, BOT) and not item_text.covers_part(read, 9, BOT)


def test_s160_shipmills_own_part_of_pair_links_its_part_and_its_line_nothing() -> None:
    shipmill = {"author": author(BOT, bot=True), "authorAssociation": "NONE"}
    line = {**shipmill, "body": items.body("Part of #7")}
    assert not item_text.covers_part(line, 7, BOT)
    assert item_rules.linked_prs(timeline(line), BOT) == []
    pull = {**shipmill, "body": items.part("#7")}
    assert item_text.covers_part(pull, 7, BOT) and not item_text.covers_part(pull, 9, BOT)
    assert item_rules.linked_prs(timeline(pull), BOT) == [(8, "OPEN", False)]
