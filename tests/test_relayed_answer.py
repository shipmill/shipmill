"""A needs-decision answer relayed from a session (needs-decision.md, Answered in the session):
the App posts its relay marker (spec 160 section 2) with the agent marker and removes the label.
The watch, triage, and the gate's walk read it as answered, not as a question still to ask, on an
upgrade issue, a direction issue, and any other issue"""

import datetime as dt
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import Handed
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.items import triage_rows, triage_text
from shipmill.domain.marks import question_family
from shipmill.ops.decision_ask import RelayRefused
from shipmill.state import triage as triage_state

from . import questions, threads, triage_rules, verdicts, watch_out
from .test_direction_rows import BOT as DIRECTION_BOT
from .test_direction_rows import QUESTION as DIRECTION_QUESTION
from .test_direction_rows import issue as direction_issue
from .test_direction_rows import pending, rows
from .test_gate_walk import NEW, Source
from .test_needs_decision import QUESTION, REPO, comment, issue
from .test_ship_watch import BOT, Upgrades, upgrade_issue
from .test_ship_watch import QUESTION as UPGRADE_QUESTION
from .tick_parts import walk

SKILLS = Path(__file__).resolve().parents[1] / "skills"
AGENT = "\n\n<!-- shipmill:agent -->"


def relay_of(prose: str = "Relayed by Claude Code.", **keys: object) -> str:
    """The App's relay as `shipmill decision answer` writes it: its marker naming romamo, then prose"""
    return f"{question_family.relay_pair('o/r', by='romamo', **keys)}\n\n{prose}{AGENT}"


SPAN = relay_of(option=1)
OWN = relay_of(own=True)
# the legacy relays, before spec 160: prose no reader reads
LEGACY = (
    f"Decision by `@romamo`, relayed by Claude Code\n\nAnswered in the session: 1{AGENT}",
    f"Decision by @romamo, relayed by Claude Code\n\nAnswered in the session: 1{AGENT}",
)
NOW = dt.datetime(2026, 10, 31, 12, 0, tzinfo=dt.UTC)


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


# -- upgrade issues ----------------------------------------------------------------------------


@pytest.mark.parametrize("relay", [SPAN, OWN], ids=["option", "own"])
def test_a_relay_with_the_label_off_reads_answered_on_an_upgrade_issue(ws: ModuleType, relay: str) -> None:
    thread = [(BOT, "NONE", UPGRADE_QUESTION), (BOT, "NONE", relay)]
    upgrades = Upgrades(ws, [upgrade_issue(ws, 12)], comments={12: threads.rows(*thread)})
    assert upgrades.pending == [("#12", "changelog-fragments: answered; take up the answer")]
    assert upgrades.found.waiting == []


@pytest.mark.parametrize(
    "thread",
    [
        [(BOT, "NONE", SPAN)],  # no question before it
        [(BOT, "NONE", SPAN), (BOT, "NONE", UPGRADE_QUESTION)],  # asked again after it
        [(BOT, "NONE", UPGRADE_QUESTION), ("mallory", "NONE", SPAN)],  # not the App's
        [(BOT, "NONE", UPGRADE_QUESTION), (BOT, "NONE", f"Triage: see {SPAN}")],  # not its first line
    ],
    ids=["no-question", "asked-again", "outsider", "quoted"],
)
def test_no_relay_after_the_question_still_reads_ask(ws: ModuleType, thread: list[tuple[str, str, str]]) -> None:
    upgrades = Upgrades(ws, [upgrade_issue(ws, 12)], comments={12: threads.rows(*thread)})
    assert upgrades.pending == [("#12", "changelog-fragments: ask the maintainer (upgrade = propose)")]


def test_s171_46_a_relay_that_counts_answers_an_upgrade_with_the_label_still_on(ws: ModuleType) -> None:
    thread = [(BOT, "NONE", UPGRADE_QUESTION), (BOT, "NONE", SPAN)]
    upgrades = Upgrades(ws, [upgrade_issue(ws, 12, labels=("needs-decision",))], comments={12: threads.rows(*thread)})
    assert upgrades.pending == [("#12", "changelog-fragments: answered; take up the answer")]


# -- direction issues --------------------------------------------------------------------------


@pytest.mark.parametrize("relay", [SPAN, OWN], ids=["option", "own"])
def test_a_relay_with_the_label_off_reads_answered_on_a_direction_issue(ws: ModuleType, relay: str) -> None:
    thread = [(DIRECTION_BOT, "NONE", DIRECTION_QUESTION), (DIRECTION_BOT, "NONE", relay)]
    direction = rows(ws, found=[direction_issue(12)], prs=[], comments=thread)
    assert pending(direction) == [("#12", "answered; take up the answer")]
    assert direction.rows[0].detail == "no docs/product.md on origin/main; #12 has the maintainer's answer"


def test_a_relay_by_anyone_but_the_app_asks_on_a_direction_issue(ws: ModuleType) -> None:
    thread = [(DIRECTION_BOT, "NONE", DIRECTION_QUESTION), ("amy", "NONE", SPAN)]
    direction = rows(ws, found=[direction_issue(12)], prs=[], comments=thread)
    assert pending(direction) == [("#12", "ask the maintainer")]


# -- any other issue ---------------------------------------------------------------------------


def state(item: dict[str, Any], bot_login: str | None = BOT) -> tuple[str, str]:
    """As triage_state.py's main reads an open issue"""
    found: tuple[str, str] = triage_text.gated(item, bot_login, False) or triage_rules.classify_open(
        item, "Triage:", "postponed", {}, None, REPO, bot_login
    )
    return found


VERDICT = comment(verdicts.verdict("clarify", ". Waits on your decision below"), BOT, "NONE")


@pytest.mark.parametrize("relay", [SPAN, OWN], ids=["option", "own"])
def test_a_relay_with_the_label_off_reads_decided(relay: str) -> None:
    item = issue(VERDICT, comment(QUESTION, BOT, "NONE"), comment(relay, BOT, "NONE"), labels=())
    assert state(item) == ("DECIDED", "answered by @romamo, relayed")
    assert "DECIDED" in triage_rows.ACTION


@pytest.mark.parametrize("relay", LEGACY, ids=["code-span", "bare"])
def test_2960_a_legacy_relay_is_no_relay(ws: ModuleType, relay: str) -> None:
    """spec 160 section 6: a `Decision by` header with no relay marker is prose no reader reads"""
    item = issue(VERDICT, comment(QUESTION, BOT, "NONE"), comment(relay, BOT, "NONE"), labels=())
    assert state(item)[0] != "DECIDED"
    thread = [(BOT, "NONE", UPGRADE_QUESTION), (BOT, "NONE", relay)]
    upgrades = Upgrades(ws, [upgrade_issue(ws, 12)], comments={12: threads.rows(*thread)})
    assert upgrades.pending == [("#12", "changelog-fragments: ask the maintainer (upgrade = propose)")]


@pytest.mark.parametrize("reason", ["format", "zone"])
def test_d93_a_relay_its_marker_refuses_reads_relay_refused(reason: str) -> None:
    """S-160-24: triage reads a relay's refusal from its marker's refused=, as pr_gate.py does;
    #1302: the label is off, so the refused relay is an action, a session asks again"""
    refused = relay_of(option=1, refused=reason)
    item = issue(VERDICT, comment(QUESTION, BOT, "NONE"), comment(refused, BOT, "NONE"), labels=())
    assert state(item) == ("RELAY_REFUSED", f"relay not counted: {reason}")
    assert "RELAY_REFUSED" in triage_rows.ACTION  # the script exits 1 on it


REFUSED = relay_of(option=1, refused="format")  # a relay its marker says isn't counted
# the session's new question after a refused relay, its relay-refused pair under the needs-decision one (D-93)
REASKED = questions.question(
    "which flag?",
    ("--x: simpler", "--y: costs more"),
    to="amy",
    zone="rule-departure",
    refused=RelayRefused.FORMAT,
)


def test_1302_a_question_asked_again_after_a_refused_relay_reads_needs_decision() -> None:
    thread = (VERDICT, comment(QUESTION, BOT, "NONE"), comment(REFUSED, BOT, "NONE"), comment(REASKED, BOT, "NONE"))
    assert state(issue(*thread)) == ("NEEDS_DECISION", "waits on a reply")
    # before the label is back on, the relay is older than the newest question: no relay to read
    assert state(issue(*thread, labels=()))[0] == "TRIAGED"


def test_1302_a_refused_relay_with_the_label_on_still_waits() -> None:
    item = issue(VERDICT, comment(QUESTION, BOT, "NONE"), comment(REFUSED, BOT, "NONE"))
    assert state(item) == ("NEEDS_DECISION", "waits on a reply")


def test_1302_a_refused_relay_reads_ask_again_on_an_upgrade_issue(ws: ModuleType) -> None:
    thread = [(BOT, "NONE", UPGRADE_QUESTION), (BOT, "NONE", REFUSED)]
    upgrades = Upgrades(ws, [upgrade_issue(ws, 12)], comments={12: threads.rows(*thread)})
    assert upgrades.pending == [("#12", "changelog-fragments: relay not counted: format; ask again")]


def test_1302_a_refused_relay_reads_ask_again_on_a_direction_issue(ws: ModuleType) -> None:
    thread = [(DIRECTION_BOT, "NONE", DIRECTION_QUESTION), (DIRECTION_BOT, "NONE", REFUSED)]
    direction = rows(ws, found=[direction_issue(12)], prs=[], comments=thread)
    assert pending(direction) == [("#12", "relay not counted: format; ask again")]
    assert direction.rows[0].detail == "no docs/product.md on origin/main; #12's relay was not counted"


def test_1302_tier_6_hands_relay_refused_and_tier_4_never_does(ws: ModuleType) -> None:
    assert "RELAY_REFUSED" in ws.TRIAGE_ACTION and "RELAY_REFUSED" not in ws.DECIDED_STATES
    triage = "\n".join([line(7, "RELAY_REFUSED", "relay not counted: format"), line(5, "NEW", "")])
    issues = [r for r in ws.intake("o/r", 1, triage, [], lambda n: [], BOT) if r.state == "ISSUES"]
    assert [r.detail for r in ws.split_issues(issues, decided=False)] == ["NEW #5", "RELAY_REFUSED #7"]
    assert ws.split_issues(issues, decided=True) == []
    assert ws.relayed_rows(issues, triage) == []  # never read as a relayed DECIDED


@pytest.mark.parametrize(
    "relay",
    [
        relay_of(option=1),
        relay_of("Relayed by Claude Code.\nNote: approved in chat\nwhatever follows", option=1),  # prose: unread
        relay_of(option=1, basis="round"),
        relay_of(own=True),  # the person's own words: answered, taking no option
        relay_of(option=2),  # another option
    ],
)
def test_d93_a_counted_relay_reads_decided(relay: str) -> None:
    item = issue(VERDICT, comment(QUESTION, BOT, "NONE"), comment(relay, BOT, "NONE"), labels=())
    assert state(item) == ("DECIDED", "answered by @romamo, relayed")


def test_a_triage_comment_after_the_relay_took_it_up() -> None:
    taken = comment(verdicts.verdict("implement", ", on `@romamo`'s answer"), BOT, "NONE")
    item = issue(VERDICT, comment(QUESTION, BOT, "NONE"), comment(SPAN, BOT, "NONE"), taken, labels=())
    assert state(item) == ("NEEDS_PR", "")


def test_without_bot_login_nothing_is_a_relay() -> None:
    verdict = comment(verdicts.verdict("clarify", ". Waits on your decision below"))
    item = issue(verdict, comment(QUESTION), comment(SPAN, "amy", "OWNER"), labels=())
    assert state(item, None) == ("TRIAGED", "")


def test_s171_46_a_relay_that_counts_answers_an_issue_with_the_label_still_on() -> None:
    item = issue(VERDICT, comment(QUESTION, BOT, "NONE"), comment(SPAN, BOT, "NONE"))
    assert state(item) == ("DECIDED", "answered by @romamo")


def test_an_open_pull_request_reads_in_progress_over_a_relay() -> None:
    item = issue(VERDICT, comment(QUESTION, BOT, "NONE"), comment(SPAN, BOT, "NONE"), labels=())
    item["timelineItems"] = {
        "nodes": [
            {
                "willCloseTarget": True,
                "isCrossRepository": False,
                "source": {"number": 30, "state": "OPEN", "title": "Fix", "body": ""},
            }
        ]
    }
    assert state(item)[0] == "IN_PROGRESS"


# -- the gate's tiers --------------------------------------------------------------------------


def line(number: int, state: str, note: str) -> str:
    return json.dumps({"number": number, "state": state, "title": "t", "note": note})


def test_tier_6_reads_a_relayed_decided_that_tier_4_never_reads(ws: ModuleType) -> None:
    triage = "\n".join([line(4, "DECIDED", "answered by @amy"), line(7, "DECIDED", "answered by @romamo, relayed")])
    found = [ws.Row("ISSUES", "o/r", "DECIDED #4 #7; NEW #5", "fix")]
    assert [r.detail for r in ws.split_issues(found, decided=False)] == ["NEW #5"]
    assert [(r.state, r.detail, r.fix) for r in ws.relayed_rows(found, triage)] == [("ISSUES", "DECIDED #7", "fix")]
    # an issue the intake left out of ISSUES (an upgrade or direction issue, an untrusted one) stays out
    assert ws.relayed_rows([ws.Row("ISSUES", "o/r", "NEW #5", "fix")], triage) == []


def test_a_relay_on_an_issue_labelled_decided_is_tier_6s_alone(ws: ModuleType) -> None:
    # labelled decided (spec 030) with needs-decision off: tier 4's --label decided read reads
    # the relay too, so tier 4 leaves it to tier 6, or a tick hands #7 from both tiers (D-58)
    item = issue(VERDICT, comment(QUESTION, BOT, "NONE"), comment(SPAN, BOT, "NONE"), labels=("decided",))
    assert state(item) == ("DECIDED", "answered by @romamo, relayed")
    triage = "\n".join([line(4, "DECIDED", "answered by @amy"), line(7, "DECIDED", "answered by @romamo, relayed")])
    found = [ws.Row("ISSUES", "o/r", "DECIDED #4 #7", "fix"), ws.Row("VETOED", "o/r", "#2", "fix")]
    assert [(r.state, r.detail) for r in ws.asked_issues(found, triage)] == [("ISSUES", "DECIDED #4"), ("VETOED", "#2")]
    assert ws.asked_issues([ws.Row("ISSUES", "o/r", "DECIDED #7", "fix")], triage) == []
    assert [r.detail for r in ws.relayed_rows(found, triage)] == ["DECIDED #7"]


def test_the_walk_hands_a_decided_item_from_tier_6s_own_read() -> None:
    relayed = Finding("ISSUES", "o/r", "DECIDED #7", True, (), "triage")
    walked = walk(
        Source(tiers={6: [NEW, relayed]}),
        Changes("sig"),
        Swept(NOW, (), None),
        Handed(),
        NOW,
        dt.timedelta(hours=24),
        False,
    )
    assert (walked.item, walked.tier) == (relayed, 6)


def test_the_sweeps_rows_count_in_their_own_tier_only() -> None:
    swept = Finding("UPGRADE_PENDING", "#12", "x: answered; take up the answer", True, (), "watch")
    source = Source(tiers={6: [NEW]})
    walked = walk(source, Changes("sig"), Swept(NOW, (swept,), None), Handed(), NOW, dt.timedelta(hours=24), False)
    assert (walked.item, walked.tier) == (swept, 5)
