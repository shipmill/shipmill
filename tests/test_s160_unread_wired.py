"""Spec 160 part 3e-1 (#2960): UNREAD and MARKER_MALFORMED wired into the triage read, the gate's
hands and `pr_gate.py` (S-160-13, S-160-14). A trusted person's text with no reading bound to it
holds its item as UNREAD, held by the agent, which the walk hands to github-issue-triage before
any other tier 6 state; a person's hold ranks above it; a malformed marker line of shipmill's own
is MARKER_MALFORMED; D-62's App check decides which text is shipmill's own (S-160-6)"""

import datetime as dt
from pathlib import Path
from typing import Any

from shipmill.domain.gate import walk_order
from shipmill.domain.items import holder, item_rules, readings, triage_rows, walk
from shipmill.domain.items import state as items_state
from shipmill.domain.items.clause import UNHELD
from shipmill.domain.marks.codec import CommentRef
from shipmill.forge import item_facts

from . import test_pr_gate as gate
from . import threads, triage_rules, verdicts
from .test_s158_triage_facts import BOT, QUESTION, REPO, author, issue, said

RETRY = dt.timedelta(hours=4)
NOW = dt.datetime(2026, 12, 16, 12, tzinfo=dt.UTC)
HERE = "/".join(REPO)
AT = "2026-12-15T09:05:00Z"  # said()'s createdAt at minute 5


def comment(body: str, who: str, association: str, id: int, minute: int = 0) -> dict[str, Any]:
    return {**said(body, who, association, minute), "databaseId": id, "lastEditedAt": None}


def agent(body: str, id: int, minute: int = 0) -> dict[str, Any]:
    return comment(body, BOT, "NONE", id, minute)


def reading(of: int, edited: str, id: int, **keys: Any) -> dict[str, Any]:
    return agent(threads.reading(of, edited, repo=HERE, **keys), id, 30)


def triaged(*comments: dict[str, Any], labels: tuple[str, ...] = ()) -> dict[str, Any]:
    """An issue the App opened (a bot's body is owed nothing) with an implement verdict first"""
    first = agent(verdicts.verdict("implement", repo=HERE), 1)
    return issue(first, *comments, labels=labels, by=author(BOT, bot=True), association="NONE")


def read(node: dict[str, Any], bot_login: str | None = BOT) -> items_state.Triaged:
    facts = item_facts.issue_facts(node, REPO)
    rules = item_rules.TriageRules(item_rules.Setup(bot_login=bot_login), triage_rules.Answers(), RETRY)
    return walk.derive([facts], walk.GateRecord(), NOW, rules)[1][facts.ref]


# -- the triage read (S-160-13, S-160-22, S-160-23) ------------------------------------------------


def test_s160_13_a_maintainers_unread_comment_holds_the_item_unread_for_the_agent() -> None:
    assert read(triaged()).state == "NEEDS_PR"
    found = read(triaged(comment("Please also cover the CLI.", "amy", "OWNER", 31, 5)))
    assert (found.state, found.held_by) == (items_state.UNREAD, holder.Holder.AGENT)
    assert found.note == "unread: @amy's comment 31 of 2026-12-15"
    assert (found.row, found.tier) == (item_rules.ISSUES_ROW, 6)


def test_s160_22_the_same_item_with_its_reading_reads_as_before() -> None:
    said_it = comment("Please also cover the CLI.", "amy", "OWNER", 31, 5)
    assert read(triaged(said_it, reading(31, AT, 40))).state == "NEEDS_PR"
    edited = {**said_it, "lastEditedAt": "2026-12-15T11:00:00Z"}  # edited since: owed again
    assert read(triaged(edited, reading(31, AT, 40))).state == items_state.UNREAD


def test_s160_23_a_typed_hold_holds_nothing_until_read_and_then_holds() -> None:
    typed = comment("This waits on #12, the parser lands first.", "amy", "OWNER", 31, 5)
    assert read(triaged(typed)).state == items_state.UNREAD
    held = read(triaged(typed, reading(31, AT, 40, holds=("#12",))))
    assert (held.state, held.note) == ("BLOCKED", "o/r#12:unknown")


def test_s160_14_a_malformed_pair_of_shipmills_own_is_marker_malformed() -> None:
    broken = agent(threads.waits_on("o/r#12", "x", repo=HERE).replace("item=#12", "item=#12 item=#13"), 32, 5)
    found = read(triaged(broken))
    assert (found.state, found.held_by) == (items_state.MARKER_MALFORMED, holder.Holder.AGENT)
    assert found.note is not None and found.note.startswith("marker malformed: comment 32 line ")


def test_s160_13_an_outsiders_and_another_bots_comment_are_owed_nothing() -> None:
    assert read(triaged(comment("me too", "eve", "NONE", 31, 5))).state == "NEEDS_PR"
    assert read(triaged(comment("bump", "renovate[bot]", "NONE", 32, 5))).state == "NEEDS_PR"


def test_s160_13_a_persons_hold_ranks_above_unread() -> None:
    """The maintainer's hold stays: a needs-decision label with no question waits on them"""
    node = triaged(comment("Let me think.", "amy", "OWNER", 31, 5), labels=("needs-decision",))
    assert read(node).state == "NEEDS_DECISION"


def test_s160_13_an_answer_is_read_before_it_is_decided() -> None:
    answer = comment("--x", "amy", "OWNER", 31, 5)
    node = triaged(agent(QUESTION, 2, 1), answer, labels=("needs-decision",))
    assert read(node).state == items_state.UNREAD
    taken = reading(31, AT, 40, question=CommentRef(2), option=1)
    assert read(triaged(agent(QUESTION, 2, 1), answer, taken, labels=("needs-decision",))).state == "DECIDED"


def test_d62_a_person_who_pastes_the_agent_line_is_owed_a_reading_where_the_app_is_set() -> None:
    pasted = comment("Fine by me.\n\n<!-- shipmill:agent -->", "amy", "OWNER", 31, 5)
    assert read(triaged(pasted)).state == items_state.UNREAD
    texts = readings.item_texts(item_facts.issue_facts(triaged(pasted), REPO), BOT)
    assert [t.own for t in texts if t.of.id == 31] == [False]


def test_s160_13_a_trusted_persons_body_is_owed_a_reading() -> None:
    node = issue(agent(verdicts.verdict("implement", repo=HERE), 1), body="Make the flag work.")
    node["comments"]["nodes"].pop()  # the body's reading issue() adds: here the App read nothing
    found = read(node)
    assert found.state == items_state.UNREAD and found.note is not None and "@amy's body" in found.note


# -- the gate's hands (S-160-13) ---------------------------------------------------------------------


def test_s160_13_the_walk_hands_marker_malformed_and_unread_first_in_tier_6() -> None:
    kinds = walk_order.tiers_from(item_rules.STATES)[6]
    assert kinds[:2] == ("ISSUES MARKER_MALFORMED", "ISSUES UNREAD")
    for state in (items_state.MARKER_MALFORMED, items_state.UNREAD):
        row = item_rules.STATE_ROWS[state]
        assert (row.holder, row.step, row.row) == ("agent", "triage", item_rules.ISSUES_ROW)
        assert state in triage_rows.ACTION and state not in UNHELD


# -- pr_gate.py (S-160-13) ----------------------------------------------------------------------------


def maintainer(body: str, id: int) -> dict[str, Any]:
    return {**gate.comment(body, gate.at(12)), "databaseId": id, "lastEditedAt": None}


def app_reading(of: int, id: int) -> dict[str, Any]:
    body = threads.reading(of, gate.at(12), repo="demo/app")
    return {**gate.comment(body, gate.at(13), gate.APP_AUTHOR["login"], "NONE", True), "databaseId": id}


def test_s160_13_a_ready_pull_request_with_an_unread_maintainers_comment_is_not_merged(tmp_path: Path) -> None:
    pull = gate.pr(body="Fixes #12", login="amy")
    for name in "abc":
        (tmp_path / name).mkdir()
    ready = gate.run_gate(tmp_path / "a", None, {7: pull}).stdout
    assert ready.startswith("#7 READY")
    held = gate.run_gate(
        tmp_path / "b", None, {7: pull}, "--bot-login", gate.BOT, threads={7: gate.thread(maintainer("Wait.", 31))}
    ).stdout
    assert held.startswith("#7 BLOCKED")
    assert "  unread: #7: unread: @romamo's comment 31 of 2026-11-01" in held.splitlines()
    read = gate.thread(maintainer("Wait.", 31), app_reading(31, 32))
    after = gate.run_gate(tmp_path / "c", None, {7: pull}, "--bot-login", gate.BOT, threads={7: read}).stdout
    assert after.startswith("#7 READY")


def test_s160_13_an_unread_comment_on_the_issue_it_closes_holds_it_too(tmp_path: Path) -> None:
    pull = gate.pr(body="Fixes #12", login="amy")
    issue = gate.thread(maintainer("Not this way.", 41))
    found = gate.run_gate(tmp_path, None, {7: pull}, "--bot-login", gate.BOT, issues={12: issue}).stdout
    assert found.startswith("#7 BLOCKED") and "  unread: #12: unread: @romamo's comment 41" in found
