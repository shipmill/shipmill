"""#2921, spec 158: an issue's `## Check` section, its check markers (check-failed, check-waiting,
check-after, spec 042 and spec 133), its triage verdicts' `Revisit on:` lines (spec 061) and the
postponed-label rule (#1766) are facts, `model.ItemFacts`, that the triage rule reads with no
text, and give the readings the node's text gives (VERIFY_DUE, WITH_PERSON, CHECK_FAILED, BLOCKED
on a check-after, POSTPONED, REVISIT, NEW, TRIAGED, NEEDS_PR), before and after a round trip
through the item cache's row. A hold's state and close time come from the hold's own facts, read
through `model.ItemSource`, and match the states the issue's relation nodes gave"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain import author, reference
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item, item_marks, item_rules
from shipmill.domain.items import kind as items_kind
from shipmill.domain.items import source as items_source
from shipmill.domain.marks import codec, thread_marks
from shipmill.domain.marks import verdicts as marks_verdicts
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.thread_marks import CheckKind, CheckMark
from shipmill.forge import item_facts, triage_facts
from shipmill.store.codec import encode

from . import threads, triage_rules, verdicts
from .test_s158_triage_facts import BOT, OPENED, REPO, T0, round_trip, said
from .test_s158_triage_holds import CLOSED_EARLY, CLOSED_LATE, held, related
from .test_s158_triage_holds import NODES as HOLD_NODES

CHECK = "Fixes the parser\n\n## Check\n\nRun the parser on the sample"
NOW = T0 + dt.timedelta(hours=2)
STABLE = (T0 + dt.timedelta(hours=1), "v1.2.0")  # a stable tag after every verdict
FAILED = threads.check_failed("The sample still breaks")
WAITING = threads.check_waiting()
VERIFIED = threads.verified("Checked")


def after(at: str) -> str:
    return threads.check_after(at, "The deploy lands then")


def unreadable(at: str) -> str:
    """A check-after pair whose time doesn't parse, spelled by hand: malformed, never a check (D7)"""
    return marked(f"Check after {at}.\n<!-- shipmill:check state=after after={at} -->\nThe deploy lands then")


def parent(*comments: dict[str, Any], body: str = CHECK) -> dict[str, Any]:
    """A triaged parent with a ## Check whose two sub-issues closed, the later at CLOSED_LATE
    (minute 30): its check comments count after that"""
    children = (related(4, "CLOSED", CLOSED_EARLY), related(5, "CLOSED", CLOSED_LATE))
    return read_check(held(*comments, body=body, children=children))


def read_check(node: dict[str, Any]) -> dict[str, Any]:
    """node whose body the App read as check=yes where the body has a `## Check` section (spec
    160), the section alone counting for nothing"""
    if "## Check" in node["body"]:
        for comment in node["comments"]["nodes"]:
            if comment.get("databaseId") == 9000 + node["number"]:
                comment["body"] = threads.reading(None, OPENED, repo="o/r", check="yes")
    return node


def facts_of(node: dict[str, Any], bot: str | None) -> item.ItemFacts:
    """node's facts as the read without --bot-login extracts them, the rule applying trust, its
    body's check among them: a body's reading counts by who may write it, which the rule reads for
    bot (D-62, spec 160, S-160-18)"""
    return item_facts.issue_facts(node, REPO)


def postponed(*comments: dict[str, Any], labels: tuple[str, ...] = ("postponed",)) -> dict[str, Any]:
    """An untriaged issue with its labels, its comments oldest first"""
    node = held(*comments, triaged=False)
    node["labels"] = {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in labels]}
    return node


POSTPONE = verdicts.verdict("postponed", ". After the parser rewrite")
REVISIT_ON = verdicts.postponed(". After the parser rewrite", "src/shipmill/parser.py", "docs/**")
# spec 160: a prose line is no revisit key, so the postpone reads as one naming no paths
REVISIT_BAD = f"{POSTPONE}\n\nRevisit on: the parser, once it lands"
PLAN = verdicts.filed("#8, #9")

# Every path of the ## Check, the check markers, the postpone and the verdict, each as the node's
# text reads it
NODES: dict[str, dict[str, Any]] = {
    "a parent whose sub-issues closed": parent(),
    "a check waiting on a person it names": parent(said(threads.check_waiting("Over to `@bob`", who="bob"), minute=40)),
    "a check waiting on its author": parent(said(WAITING, "bob", "MEMBER", 40)),
    "a check waiting from before the close": parent(
        said(threads.check_waiting("Over to `@bob`", who="bob"), minute=10)
    ),
    "a check waiting, then verified": parent(said(WAITING, minute=40), said(VERIFIED, BOT, "NONE", 50)),
    "a check failed after the close": parent(said(FAILED, minute=40)),
    "a check failed by an outsider": parent(said(FAILED, "eve", "NONE", 40)),
    "the bot's check failed": parent(said(FAILED, BOT, "NONE", 40)),
    "a check after a later time": parent(said(after("2026-12-16T00:00:00Z"), BOT, "NONE", 40)),
    "a check after a time passed": parent(said(after("2026-12-15T10:00:00Z"), minute=40)),
    "a check after a time that can't be read": parent(said(unreadable("tomorrow"), minute=40)),
    "a check after no such time": parent(said(unreadable("2026-13-40T25:00:00Z"), minute=40)),
    "a check after, then failed": parent(said(after("2026-12-16T00:00:00Z"), minute=40), said(FAILED, minute=50)),
    "a check after, then one unreadable": parent(
        said(after("2026-12-16T00:00:00Z"), minute=40), said(unreadable("soon"), minute=50)
    ),
    "a parent without a ## Check": parent(said(FAILED, minute=40), body="Fixes the parser"),
    "a ## Check in a quote of a heading": parent(body="Fixes the parser\n\n### Check\n"),
    "postponed by the owner": postponed(said(POSTPONE, minute=1)),
    "postponed with a Revisit on line": postponed(said(REVISIT_ON, minute=1)),
    "postponed with an unreadable Revisit on line": postponed(said(REVISIT_BAD, minute=1)),
    "postponed, a Revisit on line in a fence": postponed(said(f"{POSTPONE}\n\n```\nRevisit on: x\n```", minute=1)),
    "postponed by an outsider's verdict": postponed(said(POSTPONE, "eve", "NONE", 1)),
    "labelled postponed with no verdict": postponed(said("Any news?", "eve", "NONE", 1)),
    "postponed by the bot": postponed(said(f"{POSTPONE}\n\n<!-- shipmill:agent -->", BOT, "NONE", 1)),
    "postponed, then decided again": postponed(said(REVISIT_BAD, minute=1), said(POSTPONE, minute=2)),
    "a goal's plan": postponed(said(PLAN, minute=1), labels=("goal-plan",)),
    "a plan verdict without the plan label": postponed(said(PLAN, minute=1), labels=()),
    "a won't fix verdict": postponed(said(verdicts.wont_fix("N-2"), minute=1), labels=()),
    "an implement verdict": postponed(said(verdicts.verdict("implement", serves=("G-2",)), minute=1), labels=()),
    "an implement verdict, then a duplicate": postponed(
        said(verdicts.verdict("implement", "."), minute=1),
        said(verdicts.verdict("duplicate", " of #3"), minute=2),
        labels=(),
    ),
}
STABLES = (None, STABLE)


def classify(
    node: dict[str, Any],
    bot: str | None,
    stable: tuple[dt.datetime, str] | None,
    checks_by: item_rules.Checks | None = None,
    held_by: item_rules.Holds | None = None,
) -> tuple[str, str]:
    native = item_rules.native_holds(node)
    states = {r: s for r, (_, s, _) in native.items()}
    closes = {r: c for r, (_, _, c) in native.items() if c is not None}
    return triage_rules.classify_open(
        node,
        "Triage:",
        "postponed",
        states,
        stable,
        REPO,
        bot,
        closes,
        now=NOW,
        held_by=held_by,
        checks_by=checks_by,
    )


def relations(facts: item.ItemFacts, node: dict[str, Any]) -> dict[reference.ItemRef, tuple[str, str | None]]:
    return item_rules.relation_reads(facts, triage_facts.RelationNodes(node, T0), item_rules.HOLD_AGE)


@pytest.mark.parametrize("name", sorted(NODES))
def test_the_checks_read_from_the_facts_as_from_the_text(tmp_path: Path, name: str) -> None:
    node = NODES[name]
    for bot in (None, BOT):
        facts = facts_of(node, bot)
        kept = round_trip(tmp_path / "shipmill" / str(bot), facts)
        assert kept == facts
        text = item_rules.checks_text(node, bot)
        assert item_rules.checks_facts(facts, bot) == text, bot
        assert item_rules.checks_facts(kept, bot) == text, bot


@pytest.mark.parametrize("name", sorted(NODES))
def test_the_triage_rule_reads_the_facts_checks_as_the_texts(tmp_path: Path, name: str) -> None:
    node = NODES[name]
    for bot in (None, BOT):
        kept = round_trip(tmp_path / "shipmill" / str(bot), facts_of(node, bot))
        holds = item_rules.holds_facts(kept, bot, relations(kept, node))
        for stable in STABLES:
            text = classify(node, bot, stable)
            assert classify(node, bot, stable, item_rules.checks_facts(kept, bot)) == text, (bot, stable)
            assert classify(node, bot, stable, item_rules.checks_facts(kept, bot), holds) == text, (bot, stable)


def test_the_fixtures_reach_every_state_the_checks_decide() -> None:
    found = {classify(node, bot, stable)[0] for node in NODES.values() for bot in (None, BOT) for stable in STABLES}
    assert found >= {
        "VERIFY_DUE",
        "WITH_PERSON",
        "CHECK_FAILED",
        "BLOCKED",
        "POSTPONED",
        "REVISIT",
        "NEW",
        "TRIAGED",
        "NEEDS_PR",
    }


def test_the_facts_readings_name_what_the_text_named() -> None:
    def read(name: str, stable: tuple[dt.datetime, str] | None = None) -> tuple[str, str]:
        node = NODES[name]
        facts = facts_of(node, BOT)
        return classify(node, BOT, stable, item_rules.checks_facts(facts, BOT))

    children = "children 2/2 closed o/r#4:closed(child) o/r#5:closed(child)"
    assert read("a check waiting on a person it names") == (
        "WITH_PERSON",
        f"check waiting on @bob since 2026-12-15T09:40:00Z {children}",
    )
    assert read("a check failed after the close") == ("CHECK_FAILED", f"check failed 2026-12-15T09:40:00Z {children}")
    assert read("a check after a later time") == ("BLOCKED", f"check waits until 2026-12-16T00:00:00Z {children}")
    # D7: a check pair whose time doesn't parse is malformed and no check, with no note of its own
    assert read("a check after a time that can't be read") == ("VERIFY_DUE", f"{children}: run its ## Check")
    assert read("a check after, then one unreadable") == (
        "BLOCKED",
        f"check waits until 2026-12-16T00:00:00Z {children}",
    )
    assert read("postponed with a Revisit on line") == ("POSTPONED", "waits on src/shipmill/parser.py, docs/**")
    assert read("postponed with an unreadable Revisit on line") == ("POSTPONED", "")
    assert read("postponed by the owner", STABLE) == ("REVISIT", "postponed before v1.2.0")


BOB_WAITS = threads.check_waiting("Over to `@bob`", who="bob")
CHECK_WAITS = (
    "WITH_PERSON",
    "check waiting on @bob since 2026-12-15T09:40:00Z children 2/2 closed o/r#4:closed(child) o/r#5:closed(child)",
)


def held_state(*comments: dict[str, Any]) -> tuple[str, str]:
    """A parent's state with its ## Check waiting on @bob since minute 40, its unread texts read last"""
    node = parent(said(BOB_WAITS, BOT, "NONE", 40), *comments)
    facts = facts_of(node, BOT)
    return item_rules.prose_held(classify(node, BOT, None, item_rules.checks_facts(facts, BOT)), facts, BOT, None)


@pytest.mark.parametrize("association", ["OWNER", "MEMBER", "COLLABORATOR"])
def test_3812_a_trusted_reply_to_a_waiting_check_is_read_before_the_wait(association: str) -> None:
    reply = {**said("Checked, close it", "bob", association, 50), "databaseId": 77}
    state, note = held_state(reply)
    assert state == "UNREAD" and "@bob's comment 77" in note


def test_3812_a_waiting_check_nobody_trusted_replied_to_still_waits() -> None:
    assert held_state() == CHECK_WAITS
    for association in ("NONE", "CONTRIBUTOR"):
        assert held_state({**said("Checked, close it", "eve", association, 50), "databaseId": 77}) == CHECK_WAITS


def test_3812_a_reply_already_read_leaves_the_check_waiting() -> None:
    reply = {**said("I look at it on Monday", "bob", "OWNER", 50), "databaseId": 77}
    reading = said(threads.reading(77, reply["createdAt"], repo="o/r"), BOT, "NONE", 51)
    assert held_state(reply, reading) == CHECK_WAITS


def test_3812_a_reply_to_an_earlier_waiting_check_does_not_answer_the_newest() -> None:
    """As with a person's newest hand-off: what came before the check that waits now is no reply to it"""
    reply = {**said("Not yet", "bob", "OWNER", 45), "databaseId": 77}
    assert held_state(reply, said(BOB_WAITS, BOT, "NONE", 50))[0] == "WITH_PERSON"


def test_the_facts_carry_the_checks_as_markers() -> None:
    facts = facts_of(NODES["a check waiting on a person it names"], BOT)
    assert item_marks.check_of(facts, BOT)
    assert thread_marks.check_of(facts.comments[1].opening) == CheckMark(CheckKind.WAITING, who="bob")
    late = thread_marks.check_of(item_facts.issue_facts(NODES["a check after a later time"], REPO).comments[1].opening)
    assert late == CheckMark(CheckKind.AFTER, dt.datetime(2026, 12, 16, tzinfo=dt.UTC))
    unread = item_facts.issue_facts(NODES["a check after no such time"], REPO).comments[1]
    assert unread.opening is None and len(unread.malformed) == 1
    verdict = marks_verdicts.of(
        item_facts.issue_facts(NODES["postponed with a Revisit on line"], REPO).comments[0].opening
    )
    assert verdict is not None and verdict.revisit == ("src/shipmill/parser.py", "docs/**")
    bad = marks_verdicts.of(
        item_facts.issue_facts(NODES["postponed with an unreadable Revisit on line"], REPO).comments[0].opening
    )
    assert bad is not None and bad.revisit == ()
    plan = marks_verdicts.of(item_facts.issue_facts(NODES["a goal's plan"], REPO).comments[0].opening)
    assert plan is not None and plan.plan and plan.word == "plan"
    assert not item_marks.check_of(item_facts.issue_facts(NODES["a parent without a ## Check"], REPO), BOT)


def test_the_facts_hold_no_text_of_a_check_or_a_verdict() -> None:
    node = parent(
        said(f"{WAITING}\nOver to @bob for the sample", minute=40),
        said(FAILED, minute=41),
        said(REVISIT_BAD, minute=42),
    )
    row = encode(item_facts.issue_facts(node, REPO), T0).row
    stored = json.dumps(row)
    for text in ("sample", "parser", "Over to", "still breaks", "once it lands", "Check", "check-"):
        assert text not in stored, text


# each fixture that names a related item, by the state and close time the read gives it; the others name none
HOLD_READS = {
    "another repo's relation": {reference.ItemRef("X/Lib", 3): ("OPEN", None)},
    "blocked by an issue closed after it": {reference.ItemRef("o/r", 4): ("CLOSED", CLOSED_LATE)},
    "blocked by an issue closed as not planned": {reference.ItemRef("o/r", 4): ("NOT_PLANNED", CLOSED_LATE)},
    "blocked by an issue closed before the verdict": {reference.ItemRef("o/r", 4): ("CLOSED", CLOSED_EARLY)},
    "blocked by an open issue": {reference.ItemRef("o/r", 5): ("OPEN", None)},
    "a sub-issue also blocking": {reference.ItemRef("o/r", 5): ("OPEN", None)},
    "a sub-issue open, one closed": {
        reference.ItemRef("o/r", 4): ("CLOSED", CLOSED_EARLY),
        reference.ItemRef("o/r", 5): ("OPEN", None),
    },
    "named three ways": {reference.ItemRef("O/R", 5): ("OPEN", None)},
    "the agent's hold, linked by the forge": {reference.ItemRef("o/r", 9): ("OPEN", None)},
}


@pytest.mark.parametrize("name", sorted(HOLD_NODES))
def test_a_holds_state_reads_from_its_own_facts(tmp_path: Path, name: str) -> None:
    node = HOLD_NODES[name]
    facts = item_facts.issue_facts(node, REPO)
    kept = round_trip(tmp_path / "shipmill", facts)
    assert relations(facts, node) == relations(kept, node) == HOLD_READS.get(name, {})


def test_a_holds_state_reads_how_it_closed() -> None:
    def closed(kind: items_kind.Kind, how: item.Closed | None) -> item.ItemFacts:
        return item.ItemFacts(reference.ItemRef("o/r", 4), kind, open=False, closed_at=CLOSED_LATE, closed_as=how)

    assert item_rules.hold_state(item.ItemFacts(reference.ItemRef("o/r", 4), items_kind.Kind.PULL)) == ("OPEN", None)
    assert item_rules.hold_state(closed(items_kind.Kind.PULL, item.Closed.MERGED)) == ("MERGED", CLOSED_LATE)
    assert item_rules.hold_state(closed(items_kind.Kind.PULL, item.Closed.UNMERGED)) == ("CLOSED_UNMERGED", CLOSED_LATE)
    assert item_rules.hold_state(closed(items_kind.Kind.ISSUE, item.Closed.NOT_PLANNED)) == ("NOT_PLANNED", CLOSED_LATE)
    assert item_rules.hold_state(closed(items_kind.Kind.ISSUE, item.Closed.DUPLICATE)) == ("CLOSED", CLOSED_LATE)
    assert item_rules.hold_state(closed(items_kind.Kind.ISSUE, None)) == ("CLOSED", CLOSED_LATE)
    with pytest.raises(ShipmillError, match="whether it merged"):
        item_rules.hold_state(closed(items_kind.Kind.PULL, None))


def test_a_pull_requests_facts_say_whether_it_merged(tmp_path: Path) -> None:
    pull = {
        "number": 8,
        "title": "Parse",
        "body": "",
        "state": "CLOSED",
        "closedAt": CLOSED_LATE,
        "updatedAt": CLOSED_LATE,
        "author": {"__typename": "User", "login": "amy"},
        "authorAssociation": "OWNER",
        "labels": {"nodes": []},
        "headRefOid": "a" * 40,
        "baseRefName": "main",
        "isDraft": False,
        "mergeStateStatus": "UNKNOWN",
        "isCrossRepository": False,
        "assignees": {"nodes": []},
        "commits": {"nodes": []},
        "comments": {"nodes": []},
    }
    refused = item_facts.pull_facts(pull, REPO)
    merged = item_facts.pull_facts({**pull, "state": "MERGED"}, REPO)
    assert (refused.closed_as, merged.closed_as) == (item.Closed.UNMERGED, item.Closed.MERGED)
    assert round_trip(tmp_path / "shipmill", merged) == merged
    assert item_rules.hold_state(merged) == ("MERGED", CLOSED_LATE)


def test_a_hold_the_source_cant_read_reads_unknown() -> None:
    node = held(blocked=({k: v for k, v in related(5).items() if k != "state"},))  # read without its state
    facts = item_facts.issue_facts(node, REPO)
    assert relations(facts, node) == {reference.ItemRef("o/r", 5): item_rules.UNREAD_STATE}
    source = triage_facts.RelationNodes(node, T0)
    source.forget([reference.ItemRef("o/r", 5)])
    assert isinstance(
        source.read([reference.ItemRef("o/r", 5)], max_age=item_rules.HOLD_AGE)[reference.ItemRef("o/r", 5)],
        items_source.Unread,
    )
    assert source.listed_at("o/r") is None


def test_the_model_refuses_what_is_no_check_or_close() -> None:
    ref = reference.ItemRef("o/r", 1)
    for bad in (
        lambda: CheckMark(CheckKind.FAILED, after=T0),
        lambda: CheckMark(CheckKind.AFTER, who="bob"),
        lambda: CheckMark(CheckKind.WAITING, who="not a login"),
        lambda: item.Remark(
            author.Author("amy", author.Association.OWNER), T0, marks=(codec.Marker.of("check", "o/r", state="failed"),)
        ),
        lambda: item.ItemFacts(ref, items_kind.Kind.ISSUE, closed_as=item.Closed.COMPLETED),
        lambda: item.ItemFacts(ref, items_kind.Kind.ISSUE, open=False, closed_as=item.Closed.MERGED),
        lambda: item.ItemFacts(ref, items_kind.Kind.PULL, open=False, closed_as=item.Closed.COMPLETED),
    ):
        with pytest.raises(ShipmillError):
            bad()
