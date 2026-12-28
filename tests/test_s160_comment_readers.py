"""Spec 160 part 3e (#2960): product intake's comment readers read a maintainer's typed answer only
through the reading a session recorded of it (section 3's `read` keys, with part 3e's E0 keys
`answer=continue|stop`, `goal=`, `new_goal=yes` and `why=`), never its prose (section 4: intake's
`ACCEPT_WORD`, `DECLINE`, `HOLD`, `HOLD_DATE`, `ANSWER_BY`, `PROPOSE` and the stop and accept
lines retired from the readers). For each reader, the typed comment alone counts for nothing, and
the same comment with its reading counts as the reading says. S-160-21 (intake's plan state reads
no body), S-160-25 (a plan's answer from `read answer=` readings) and S-160-31 (intake reads a
typed and a relayed answer alike)"""

import datetime as dt
import json
from typing import Any, cast

from shipmill import item_facts
from shipmill.domain import reference
from shipmill.domain.items import (
    intake_answers,
    intake_rows,
    item_marks,
    item_rules,
    item_text,
    plan_answers,
    plan_rule,
    readings,
    triage_text,
)
from shipmill.domain.items import item as items_item
from shipmill.domain.marks import codec
from shipmill.forge import watch_reads

from . import plans, threads
from .text_rules import label_kept

REPO = "o/r"
BOT = "shipmill-app[bot]"
MARKER = "Triage:"
MAINTAINERS = frozenset({"amy"})


def at(hour: int, day: int = 1) -> str:
    return f"2026-10-{day:02d}T{hour:02d}:00:00Z"


def said(body: str, hour: int, *, author: str = "amy", association: str = "OWNER") -> dict[str, Any]:
    """A comment as GraphQL gives it; a Bot's login without `[bot]`"""
    bot = author.endswith("[bot]")
    return {
        "body": body,
        "createdAt": at(hour),
        "lastEditedAt": None,
        "author": {"__typename": "Bot" if bot else "User", "login": author.removesuffix("[bot]")},
        "authorAssociation": association,
    }


def item(*comments: dict[str, Any], body: str = "", labels: tuple[str, ...] = (), **fields: Any) -> dict[str, Any]:
    return {
        "number": 5,
        "title": "Item 5",
        "url": f"https://github.com/{REPO}/issues/5",
        "state": "OPEN",
        "stateReason": None,
        "createdAt": at(9),
        "lastEditedAt": None,
        "closedAt": None,
        "body": body,
        "author": {"__typename": "Bot", "login": "shipmill-app"},
        "authorAssociation": "NONE",
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in labels]},
        "comments": {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": list(comments)},
        **fields,
    }


def read(node: dict[str, Any], index: int, **keys: object) -> dict[str, Any]:
    """node with its comment at index read by the App's session with keys"""
    return threads.read_comments(node, BOT, {index: keys}, repo=REPO)


def plan(*comments: dict[str, Any]) -> dict[str, Any]:
    return item(*comments, body=plans.body(work=("W-1 feature: A", "W-2 fix: B")), labels=("goal-plan",))


def test_s160_25_a_typed_plan_answer_counts_only_through_its_reading() -> None:
    typed = plan(said("accept W-1", 11))
    assert plan_answers.plan_answer(typed, BOT, MAINTAINERS) is None
    answered = plan_answers.plan_answer(read(typed, 0, answer="accept", works=["W-1"]), BOT, MAINTAINERS)
    assert answered is not None and (answered.kind, answered.works) == ("accept", ("W-1",))
    # the reading decides, whatever the text says
    other = plan_answers.plan_answer(read(typed, 0, answer="decline", why="not now"), BOT, MAINTAINERS)
    assert other is not None and (other.kind, other.reason) == ("decline", "not now")


def answer_date(node: dict[str, Any], since: dt.datetime) -> dt.date:
    return plan_rule.answer_day(plan_answers.said_of(node, BOT, MAINTAINERS), since)


def test_s160_25_a_typed_answer_by_sets_its_date_only_through_its_reading() -> None:
    typed = plan(said("answer by 2026-10-30", 11))
    since = dt.datetime(2026, 10, 1, 9, tzinfo=dt.UTC)
    assert answer_date(typed, since) == dt.date(2026, 10, 8)
    dated = read(typed, 0, answer_by="2026-10-30")
    assert answer_date(dated, since) == dt.date(2026, 10, 30)


def test_s160_21_a_typed_plan_decline_gives_its_reason_only_through_its_reading() -> None:
    closed = {"state": "CLOSED", "stateReason": "NOT_PLANNED", "closedAt": at(11, 1)}
    typed = {**plan(said("decline: not this quarter", 10)), **closed}
    assert intake_answers.decline_reason(typed, BOT) is None
    assert intake_answers.decline_reason(read(typed, 0, answer="decline", why="not this quarter"), BOT) == (
        "not this quarter"
    )
    # a reading of anything but a decline gives no reason
    assert intake_answers.decline_reason(read(typed, 0, answer="edit"), BOT) is None


def test_s160_21_a_typed_propose_asks_by_name_only_through_its_reading() -> None:
    held = said("held", 10, author=BOT, association="NONE")
    typed = item(held, said("propose", 11))
    assert not intake_rows.asked_by_name(typed, held, BOT)
    assert intake_rows.asked_by_name(read(typed, 1, answer="propose"), held, BOT)


def test_s160_31_a_typed_stop_stops_only_through_its_reading() -> None:
    typed = item(said("stop: the outcome moved to #9", 11), labels=("project",))
    assert intake_answers.stop_reason(typed, BOT, MAINTAINERS) is None
    stopped = read(typed, 0, answer="stop", why="the outcome moved to #9")
    assert intake_answers.stop_reason(stopped, BOT, MAINTAINERS) == "the outcome moved to #9"
    # a newer read reply that is no stop lifts it; an unread one changes nothing
    lifted = threads.read_comments(
        item(said("stop: not now", 11), said("continue", 12), said("stop: again", 13)),
        BOT,
        {0: {"answer": "stop", "why": "not now"}, 1: {"answer": "continue"}},
        repo=REPO,
    )
    assert intake_answers.stop_reason(lifted, BOT, MAINTAINERS) is None


def test_s160_31_a_typed_accept_names_its_goal_only_through_its_reading() -> None:
    typed = item(said("accept G-15", 11), labels=("opportunity",))
    assert intake_answers.accept_named(typed, BOT, MAINTAINERS) is None
    assert intake_answers.accept_named(read(typed, 0, answer="accept", goal="G-15"), BOT, MAINTAINERS) == "G-15"
    new = read(item(said("accept new goal", 11)), 0, answer="accept", new_goal="yes")
    assert intake_answers.accept_named(new, BOT, MAINTAINERS) == intake_answers.NEW_GOAL


def test_s160_31_a_typed_opportunity_decline_gives_its_reason_only_through_its_reading() -> None:
    closed = {"state": "CLOSED", "stateReason": "NOT_PLANNED", "closedAt": at(11)}
    typed = {**item(said("Out of scope (D-6).", 10), labels=("opportunity",)), **closed}
    assert intake_rows.opportunity_state(typed, "planned", BOT) == (
        "NO_REASON",
        "closed as not planned with no comment",
    )
    declined = read(typed, 0, answer="decline", why="Out of scope (D-6).", reason="N-1")
    assert intake_rows.opportunity_state(declined, "planned", BOT) == ("DECLINED", "Out of scope (D-6). (N-1)")


def test_s160_6_a_reading_by_anyone_but_the_app_binds_nothing() -> None:
    """Where the App is set, only its readings count: a maintainer's own readings comment reads
    their typed accept for nothing"""
    typed = plan(said("accept", 11))
    by_hand = threads.read_comments(typed, "amy", {0: {"answer": "accept"}}, repo=REPO)
    assert plan_answers.plan_answer(by_hand, BOT, MAINTAINERS) is None


# -- part 3e-2c-2: triage's readers of a veto, a done report and an answer to a question ----------
#
# Section 4 retires `VETO`, the done report's first word and the reply's text as answer readers: a
# person's veto, done report and direct answer to a needs-decision question count through their
# reading's `veto=yes`, `done=yes`, and `question=` with its `option=` (or `own=yes`), never their
# text (S-160-21), and the retro takes an answer's option from that reading or a relay, never from
# the question's text (S-160-32)

OWNERS = ("o", "r")
ASKED = 8_000_500  # the question's databaseId, as threads.read_comments numbers item 5's first comment
DECIDED_AT = dt.datetime(2026, 10, 1, 10, tzinfo=dt.UTC)


def facts_of(node: dict[str, Any], repo: tuple[str, str], marker: str, bot: str) -> items_item.ItemFacts:
    """The triage read's facts of node, read with no timeline"""
    from .test_triage_state import forward

    return item_facts.issue_facts({**node, "timelineItems": forward([])}, repo, marker, bot)


def by_app(body: str, hour: int) -> dict[str, Any]:
    return said(body, hour, author=BOT, association="NONE")


def decided(*comments: dict[str, Any]) -> dict[str, Any]:
    """An item labelled decided, the App's decided comment first, then comments"""
    from . import questions

    return item(by_app(questions.decided("triage-verdict", DECIDED_AT, to="amy"), 10), *comments, labels=("decided",))


def asked(*comments: dict[str, Any]) -> dict[str, Any]:
    """An item labelled needs-decision, the App's question first (databaseId ASKED), then comments"""
    from . import questions

    question = {**by_app(questions.question(to="amy"), 10), "databaseId": ASKED}
    return item(question, *comments, labels=("needs-decision",))


def test_s160_21_a_typed_veto_vetoes_only_through_its_reading() -> None:
    typed = decided(said("veto: keep it open", 11))
    assert item_rules.vetoed(item_rules.comment_tuples(typed, BOT), BOT, frozenset()) is None
    assert triage_text.gated(typed, BOT, False) is None
    vetoed = read(typed, 1, veto="yes")
    assert item_rules.vetoed(item_rules.comment_tuples(vetoed, BOT), BOT, frozenset()) == "amy"
    assert triage_text.gated(vetoed, BOT, False) == ("VETOED", "vetoed by @amy")
    # the reading decides, whatever the text says
    quiet = read(decided(said("I am fine with it", 11)), 1, veto="yes")
    assert triage_text.gated(quiet, BOT, False) == ("VETOED", "vetoed by @amy")


def test_s160_21_the_facts_read_a_veto_only_through_its_reading() -> None:
    typed = decided(said("veto: keep it open", 11))
    assert item_rules.gate_rule(facts_of(typed, OWNERS, MARKER, BOT), BOT, False) is None
    vetoed = facts_of(read(typed, 1, veto="yes"), OWNERS, MARKER, BOT)
    assert item_rules.gate_rule(vetoed, BOT, False) == ("VETOED", "vetoed by @amy")


def test_s160_21_a_typed_reply_answers_a_question_only_through_its_reading() -> None:
    typed = asked(said("1", 11))
    assert triage_text.waits_on_decision(item_rules.comment_tuples(typed, BOT), BOT)
    assert triage_text.gated(typed, BOT, False) == ("NEEDS_DECISION", "waits on a reply")
    facts = facts_of(typed, OWNERS, MARKER, BOT)
    assert item_rules.gate_rule(facts, BOT, False) == ("NEEDS_DECISION", "waits on a reply")
    for keys in (
        {"question": codec.CommentRef(ASKED), "option": 1},
        {"question": codec.CommentRef(ASKED), "own": "yes"},
    ):
        answered = read(typed, 1, **keys)
        assert not triage_text.waits_on_decision(item_rules.comment_tuples(answered, BOT), BOT)
        assert triage_text.gated(answered, BOT, False) == ("DECIDED", "answered by @amy")
        facts = facts_of(answered, OWNERS, MARKER, BOT)
        assert item_rules.gate_rule(facts, BOT, False) == ("DECIDED", "answered by @amy")
    # a reading of something else answers nothing
    held = read(typed, 1, holds=(reference.ItemRef(REPO, 12),))
    assert triage_text.waits_on_decision(item_rules.comment_tuples(held, BOT), BOT)


def test_s160_21_a_typed_done_reports_only_through_its_reading() -> None:
    typed = item(said("done, see #12", 11), assignees={"nodes": [{"login": "amy"}]})
    assert item_rules.person_text(typed, OWNERS, BOT).done == ()
    assert item_text.person_facts(facts_of(typed, OWNERS, MARKER, BOT), BOT, None).done == ()
    reported = read(typed, 0, done="yes")
    assert item_rules.person_text(reported, OWNERS, BOT).done == ((1, "amy"),)  # the readings comment is first
    facts = facts_of(reported, OWNERS, MARKER, BOT)
    assert item_text.person_facts(facts, BOT, None).done == ((1, "amy"),)


def test_s160_21_the_veto_windows_count_a_veto_only_through_its_reading() -> None:
    from shipmill.domain.release import veto
    from shipmill.domain.release.hub_items import IssueComment

    from . import questions

    later = DECIDED_AT + dt.timedelta(hours=1)
    decision = IssueComment("amy", False, "OWNER", DECIDED_AT, questions.decided("triage-verdict", DECIDED_AT), 1)
    typed = IssueComment("amy", False, "OWNER", later, "veto: keep it open", 2)
    stamp = later.strftime("%Y-%m-%dT%H:%M:%SZ")
    reading = IssueComment("amy", False, "OWNER", later, threads.reading(2, stamp, repo=REPO, veto=True), 3)
    trust = veto.Trust(cast(veto.AppIds, None), None)  # an OWNER is trusted with no App asked
    now = DECIDED_AT + dt.timedelta(days=30)  # the window's until is long past
    # spec 160 section 1: a trusted typed veto no reading covers yet holds as unread, never releases
    [waiting] = veto.windows("#5", [decision, typed], now, trust)
    assert waiting.unread and not waiting.vetoed
    [window] = veto.windows("#5", [decision, typed, reading], now, trust)
    assert window.vetoed
    other = IssueComment("amy", False, "OWNER", later, threads.reading(2, stamp, repo=REPO, done=True), 3)
    assert veto.windows("#5", [decision, typed, other], now, trust) == []


def test_s160_32_the_retro_counts_a_persons_answer_by_its_reading() -> None:
    """A person's direct answer counts by its reading's option: option 1 takes the recommended
    option, another option is `other`, own=yes takes none, and a typed reply alone is no answer"""
    from shipmill.domain.measures import thread_answers as retro

    bots = frozenset({BOT})
    for keys, said_as in (({"option": 1}, "1"), ({"option": 2}, "2"), ({"own": "yes"}, "")):
        node = read(asked(said("1", 11)), 1, question=codec.CommentRef(ASKED), **keys)
        comments = node["comments"]["nodes"]
        found = retro.answer_at(comments[2:], bots, MAINTAINERS, str(ASKED), read=retro.readings_of(comments, bots))
        assert found == (0, said_as) and retro.takes(said_as) is (said_as == "1")
    typed = asked(said("1", 11))["comments"]["nodes"]
    assert retro.answer_at(typed[1:], bots, MAINTAINERS, str(ASKED), read=retro.readings_of(typed, bots)) is None
    # a reading naming another question answers this one not (#2625)
    other = read(asked(said("1", 11)), 1, question=codec.CommentRef(ASKED + 1), option=1)["comments"]["nodes"]
    assert retro.answer_at(other[2:], bots, MAINTAINERS, str(ASKED), read=retro.readings_of(other, bots)) is None


def test_s160_21_the_label_rule_reads_a_reply_only_through_its_reading() -> None:
    typed = asked(said("1", 11))
    comments = item_rules.comment_tuples(typed, BOT)
    assert "nothing answers it" in str(label_kept(comments, BOT))
    answered = item_rules.comment_tuples(read(typed, 1, question=codec.CommentRef(ASKED), option=1), BOT)
    assert label_kept(answered, BOT) is None


def test_s160_21_a_rest_read_binds_a_reading_by_its_update_time() -> None:
    """watch_reads.rest_comments reads REST's comments as GraphQL's nodes: a comment updated since it
    was posted binds the reading of its update time, and only that one"""
    edited = "2026-10-01T12:00:00Z"

    def row(login: str, association: str, body: str, number: int, updated: str, kind: str = "User") -> str:
        return json.dumps([login, association, body, number, at(11), updated, kind])

    veto_row = row("amy", "OWNER", "veto: keep it open", 2, edited)
    for stamp, vetoes in ((edited, True), (at(11), False)):
        readings_row = row(BOT, "NONE", threads.reading(2, stamp, repo=REPO, veto=True), 3, at(11), "Bot")
        comments = watch_reads.rest_comments("\n".join([readings_row, veto_row]), BOT)
        assert item_rules.vetoes(comments[1], BOT) is vetoes


def test_s160_21_a_closed_decided_items_typed_veto_holds_until_read() -> None:
    """Spec 160 section 1: a closed item no UNREAD reads, so a trusted person's typed veto after
    its decided marker that no reading covers yet gets the VETOED row that starts a session to
    read it, read without its databaseId too; its reading says whether it is a veto"""
    unread = ("VETOED", "closed, @amy's comment unread, maybe a veto")
    typed = decided(said("veto: keep it open", 11))
    assert (
        triage_text.closed_vetoed(
            item_rules.comment_tuples(typed, BOT),
            readings.node_unread(typed["comments"]["nodes"], item_marks.HOME, BOT),
            BOT,
        )
        == unread
    )
    numbered = decided({**said("veto: keep it open", 11), "databaseId": 77})
    assert (
        triage_text.closed_vetoed(
            item_rules.comment_tuples(numbered, BOT),
            readings.node_unread(numbered["comments"]["nodes"], item_marks.HOME, BOT),
            BOT,
        )
        == unread
    )
    assert triage_text.closed_vetoed(
        item_rules.comment_tuples(read(typed, 1, veto="yes"), BOT),
        readings.node_unread(read(typed, 1, veto="yes")["comments"]["nodes"], item_marks.HOME, BOT),
        BOT,
    ) == ("VETOED", "closed, vetoed by @amy")
    assert (
        triage_text.closed_vetoed(
            item_rules.comment_tuples(read(typed, 1, done="yes"), BOT),
            readings.node_unread(read(typed, 1, done="yes")["comments"]["nodes"], item_marks.HOME, BOT),
            BOT,
        )
        is None
    )
    # an outsider's typed veto is owed no reading and holds nothing
    assert (
        triage_text.closed_vetoed(
            item_rules.comment_tuples(decided(said("veto", 11, author="eve", association="NONE")), BOT),
            readings.node_unread(
                decided(said("veto", 11, author="eve", association="NONE"))["comments"]["nodes"], item_marks.HOME, BOT
            ),
            BOT,
        )
        is None
    )


def test_s160_21_a_trusted_reply_carrying_a_pasted_agent_line_is_read_before_the_wait() -> None:
    """D-62: where the App is set, a trusted person's comment that carries the agent line is the
    person's text, owed a reading as readings.checked reads it, so it may answer the question"""
    pasted = {**said("1\n\n<!-- shipmill:agent -->", 11), "databaseId": 77}
    facts = facts_of(asked(pasted), OWNERS, MARKER, BOT)
    assert item_rules.answer_unread(("NEEDS_DECISION", "waits on a reply"), facts, BOT)


def test_s160_11_an_untrusted_assignees_reading_counts_for_no_veto_hold_or_answer() -> None:
    """Spec 160 section 1 (#3034): a reading bound to an outside assignee's comment counts for
    `done=yes` alone: its `veto=yes`, `holds=` or `question=` with `option=` counts for nothing in
    triage, the veto windows, pr_gate and intake, since the binding drops every other key"""
    from shipmill.domain.release import veto
    from shipmill.domain.release.hub_items import IssueComment
    from shipmill.ops import gate_vetoes

    from . import questions

    eve = {"author": "eve", "association": "NONE"}
    assignee = {"assignees": {"nodes": [{"login": "eve"}]}}
    vetoing = read({**decided(said("veto", 11, **eve)), **assignee}, 1, veto="yes", done="yes")
    bound = item_rules.comment_tuples(vetoing, BOT)[-1].read
    assert bound is not None and set(bound.values) == {"of", "edited", "v", "done"}
    assert item_rules.vetoed(item_rules.comment_tuples(vetoing, BOT), BOT, frozenset()) is None
    assert (
        triage_text.closed_vetoed(
            item_rules.comment_tuples(vetoing, BOT),
            readings.node_unread(vetoing["comments"]["nodes"], item_marks.HOME, BOT),
            BOT,
        )
        is None
    )
    thread = {**vetoing, "closingIssuesReferences": {"nodes": []}, "repository": {"nameWithOwner": REPO}}
    assert gate_vetoes.vetoes_of(5, thread, {}, (), BOT, frozenset()) == ()
    holding = read({**item(said("waiting on #12", 11, **eve)), **assignee}, 0, holds=(reference.ItemRef(REPO, 12),))
    assert item_rules.trusted_holds(holding, OWNERS, BOT) == {}
    keys = {"question": codec.CommentRef(ASKED), "option": 1}
    answered = read({**asked(said("1", 11, **eve)), **assignee}, 1, **keys)
    assert triage_text.waits_on_decision(item_rules.comment_tuples(answered, BOT), BOT)
    assert item_rules.gate_rule(facts_of(answered, OWNERS, MARKER, BOT), BOT, False) == (
        "NEEDS_DECISION",
        "waits on a reply",
    )
    later = DECIDED_AT + dt.timedelta(hours=1)
    stamp = later.strftime("%Y-%m-%dT%H:%M:%SZ")
    decision = IssueComment("amy", False, "OWNER", DECIDED_AT, questions.decided("triage-verdict", DECIDED_AT), 1)
    typed = IssueComment("eve", False, "NONE", later, "veto: keep it open", 2)
    reading = IssueComment("amy", False, "OWNER", later, threads.reading(2, stamp, repo=REPO, veto=True), 3)
    trust = veto.Trust(cast(veto.AppIds, None), None)
    assert veto.windows("#5", [decision, typed, reading], DECIDED_AT + dt.timedelta(days=30), trust) == []
    planned = read({**plan(said("accept W-1", 11, **eve)), **assignee}, 0, answer="accept", works=["W-1"])
    assert plan_answers.plan_answer(planned, BOT, MAINTAINERS) is None
