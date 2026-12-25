"""Spec 160 part 3e-2 (#2960): the readers stop reading a person's prose. D-62's App check sits in
the extraction, so a person who pastes the agent line counts for nothing as shipmill in every
reader; `items show` names an unknown marker of shipmill's own alone (S-160-2); intake reads a
relay by its keys (S-160-24, S-160-31, S-160-32);
`doctor` warns of an open upgrade or permission issue no reader reads (#3010); pr_gate holds a
pull request whose thread it read only in part"""

import ast
import datetime as dt
from pathlib import Path
from typing import Any

from shipmill import doctor, marker_text
from shipmill import question_family as qf
from shipmill import verdicts as verdict_marks
from shipmill.agent_marker import marked
from shipmill.domain.items import intake_answers, item_rules
from shipmill.forge import item_facts
from shipmill.github import Issue
from shipmill.model import CommentRef
from shipmill.ops import item_answer
from shipmill.state import intake

from . import source_tree, threads, verdicts
from . import test_pr_gate as gate
from .test_s158_triage_facts import BOT, REPO, author, issue, said

HERE = "/".join(REPO)
MAINTAINERS = frozenset({"amy"})
PASTED = "<!-- shipmill:agent -->"


def comment(body: str, who: str, association: str, id: int, minute: int = 0) -> dict[str, Any]:
    return {**said(body, who, association, minute), "databaseId": id, "lastEditedAt": None}


def app(body: str, id: int, minute: int = 0) -> dict[str, Any]:
    return comment(body, BOT, "NONE", id, minute)


def stamp(minute: int) -> str:
    return (dt.datetime(2026, 12, 15, 9, tzinfo=dt.UTC) + dt.timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:%SZ")


def relay(minute: int, id: int, **keys: Any) -> dict[str, Any]:
    return app(marked(qf.relay_pair(HERE, by="amy", **keys) + "\n\nRelayed by Claude Code."), id, minute)


def node(*comments: dict[str, Any], **fields: Any) -> dict[str, Any]:
    found = issue(*comments, by=author(BOT, bot=True), association="NONE")
    found["url"] = f"https://github.com/{HERE}/issues/7"
    return {**found, **fields}


# -- D-62 in the extraction ---------------------------------------------------------------------------


def test_d62_a_pasted_verdict_counts_for_nothing_where_the_app_is_set() -> None:
    pasted = comment(verdicts.verdict("implement", repo=HERE), "amy", "OWNER", 31, 5)
    facts = item_facts.issue_facts(node(pasted), REPO, bot_login=BOT)
    mine = next(c for c in facts.comments if c.id == 31)
    assert (mine.agent, mine.opening, mine.marks) == (False, None, ())
    as_person = next(c for c in item_facts.issue_facts(node(pasted), REPO).comments if c.id == 31)
    assert (
        as_person.agent and verdict_marks.of(as_person.opening) is not None
    )  # where shipmill writes as a person, D-16 decides
    by_app = app(verdicts.verdict("implement", repo=HERE), 32, 5)
    assert next(c for c in item_facts.issue_facts(node(by_app), REPO, bot_login=BOT).comments if c.id == 32).agent


def test_d62_a_pasted_waits_on_or_readings_pair_holds_nothing_where_the_app_is_set() -> None:
    hold = comment(threads.waits_on("o/r#12", repo=HERE), "amy", "OWNER", 31, 5)
    assert item_rules.hold_refs(node(hold), REPO, None) == {("o", "r", 12): 0}
    assert item_rules.hold_refs(node(hold), REPO, BOT) == {}
    typed = comment("Waits on #12.", "amy", "OWNER", 31, 5)
    forged = comment(threads.reading(31, stamp(5), repo=HERE, holds=("#12",)), "amy", "OWNER", 40, 30)
    assert item_rules.hold_refs(node(typed, forged), REPO, BOT) == {}
    read = app(threads.reading(31, stamp(5), repo=HERE, holds=("#12",)), 40, 30)
    assert item_rules.hold_refs(node(typed, read), REPO, BOT) == {("o", "r", 12): 0}


def test_d62_a_body_by_a_person_who_pastes_the_agent_line_is_a_persons_body() -> None:
    body = item_facts.body_facts(
        {"body": f"Do it.\n{PASTED}", "createdAt": stamp(0), **said("", "amy", "OWNER")}, REPO, BOT
    )
    assert body is not None and not body.own and body.marks == ()


# -- S-160-2: items show names an unknown marker of shipmill's own alone ---------------------------------


NEWER = marked("Something newer.\n<!-- shipmill:newer-kind size=3 -->")


def test_s160_2_items_show_names_an_unknown_kind_on_the_app_s_text_alone() -> None:
    by_app = item_facts.issue_facts(node(app(NEWER, 31, 5)), REPO, bot_login=BOT)
    assert item_answer.unknown(by_app, BOT) == ("comment 31 line 2: unknown marker kind newer-kind",)
    pasted = item_facts.issue_facts(node(comment(NEWER, "amy", "OWNER", 32, 5)), REPO)  # a reader with no App
    assert item_answer.unknown(pasted) == ("comment 32 line 2: unknown marker kind newer-kind",)
    assert item_answer.unknown(pasted, BOT) == ()  # the cache's row, read where the App is set


# -- S-160-31, S-160-24: intake reads a relay by its keys, a person's answer by its reading --------------


def test_s160_31_a_relayed_decline_gives_its_reason_key() -> None:
    closed = node(relay(5, 31, answer="decline", reason="N-2"), closedAt=stamp(10), state="CLOSED")
    assert intake.decline_reason(closed, "Triage:", BOT) == "N-2"


def test_s160_31_a_relayed_stop_gives_its_reason_key_and_another_answer_lifts_it() -> None:
    stop = relay(5, 31, answer="stop", reason="out of budget")
    assert intake.stop_reason(node(stop), BOT, "Triage:", MAINTAINERS) == "out of budget"
    go_on = relay(6, 32, answer="continue")
    assert intake.stop_reason(node(stop, go_on), BOT, "Triage:", MAINTAINERS) is None
    other = relay(5, 31, answer="stop", reason="out of budget") | {"author": author("someone[bot]", bot=True)}
    assert intake.stop_reason(node(other), BOT, "Triage:", MAINTAINERS) is None


def test_s160_31_a_relayed_accept_names_its_goal_key() -> None:
    accepted = node(relay(5, 31, answer="accept", goal="G-2"))
    assert intake_answers.accept_named(accepted, BOT, MAINTAINERS) == "G-2"
    new = node(relay(5, 31, answer="accept", new_goal=True))
    assert intake_answers.accept_named(new, BOT, MAINTAINERS) == intake.NEW_GOAL


def _called(name: str, *skip: str) -> list[str]:
    found = []
    for path in source_tree.files():
        if path.name in skip:
            continue
        for call in source_tree.nodes(path):
            if isinstance(call, ast.Call):
                func = call.func
                called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
                if called == name:
                    found.append(f"{path.name}:{call.lineno}")
    return found


def test_s160_24_s160_31_no_state_reader_reads_a_relays_line() -> None:
    """The relaying commands (answer.py, moves.py) read back what they wrote; no reader calls
    relayed_answer, and relay_text and parse_relay are called by nothing"""
    assert {spot.split(":")[0] for spot in _called("relayed_answer")} <= {"answer.py", "moves.py"}
    assert _called("relay_text") == [] and _called("parse_relay") == []
    assert not hasattr(intake, "relay_text")


def test_s160_32_the_retros_relayed_answer_is_its_option_key() -> None:
    body = marked(qf.relay_pair(qf.REPO, by="amy", question=CommentRef(5), option=2))
    reply = {"body": body, "author": {"__typename": "Bot", "login": BOT.removesuffix("[bot]")}}
    assert threads.answer_to(reply, frozenset({BOT}), MAINTAINERS, "5") == "2"
    assert threads.answer_to(reply, frozenset({BOT}), MAINTAINERS, "6") is None  # another question's


# -- #3010: doctor warns of an open upgrade or permission issue no reader reads ---------------------------


class Labelled:
    def __init__(self, found: dict[str, list[Issue]]) -> None:
        self.found = found

    def open_labelled_issues(self, label: str) -> list[Issue]:
        return self.found.get(label, [])


def test_3010_doctor_warns_of_a_legacy_upgrade_or_permission_issue() -> None:
    from shipmill import config_marks

    upgrade = marked(config_marks.upgrade_pair(config_marks.UpgradeMark("lanes", "0.300.0")))
    legacy = "<!-- shipmill-upgrade: lanes 0.200.0 -->\nUpgrade the config."
    found = Labelled(
        {
            "shipmill-upgrade": [Issue(4, "upgrade", upgrade), Issue(3, "upgrade", legacy)],
            "shipmill-permission": [Issue(9, "permission", marked("Grant it."))],
        }
    )
    checks = doctor.legacy_checks(found)  # type: ignore[arg-type]
    assert [(c.status, c.name) for c in checks] == [("WARN", doctor.LEGACY_ROW)] * 2
    assert checks[0].detail.startswith("#3 is open with the shipmill-upgrade label and no upgrade pair")
    assert checks[1].detail.startswith("#9 is open with the shipmill-permission label and no permission pair")
    assert doctor.legacy_checks(None) == []
    assert marker_text.signed(upgrade)


# -- pr_gate: a thread read in part holds the pull request (fail closed) ---------------------------------


def test_s160_13_a_thread_past_the_newest_100_comments_holds_the_pull_request(tmp_path: Path) -> None:
    pull = gate.pr(body="Fixes #12", login="amy")
    cut = gate.thread()
    cut["comments"]["pageInfo"]["hasPreviousPage"] = True
    for name in "ab":
        (tmp_path / name).mkdir()
    held = gate.run_gate(tmp_path / "a", None, {7: pull}, "--bot-login", gate.BOT, threads={7: cut}).stdout
    assert held.startswith("#7 BLOCKED")
    assert "  unread: #7 has more than 100 comments; only the newest 100 were read" in held.splitlines()
    whole = gate.run_gate(tmp_path / "b", None, {7: pull}, "--bot-login", gate.BOT, threads={7: gate.thread()}).stdout
    assert whole.startswith("#7 READY")
