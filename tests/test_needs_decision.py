"""Spec 005, Waiting on GitHub and Trust: the needs-decision rule and the trust filter in
triage_state.py and watch_state.py, and what the gate makes of a repo whose work waits"""

import datetime as dt
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.item_identity import fingerprint
from shipmill.domain.gate.launch import Launch
from shipmill.domain.items import closed_rules, item_rules, triage_rows, triage_text
from shipmill.domain.marks.agent_marker import marked, unmarked
from shipmill.forge import item_facts
from shipmill.policy.autonomy import Autonomy
from shipmill.state import triage as triage_state

from . import configs, questions, threads, triage_rules, verdicts, watch_out
from .given import some
from .tick_parts import decide
from .watch_lines import parse_findings

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
REPO = ("o", "r")
LEGACY = "<!-- shipmill:needs-decision -->"  # the first line spec 160 retired: no question any more
QUESTION = questions.question("which flag?", ("--x: simpler", "--y: costs more"), to="amy")
BOT = "shipmill-o[bot]"
READER = "romamo"  # the maintainer whose session records readings where no App is set
NOW = dt.datetime(2026, 10, 6, 12, 0, tzinfo=dt.UTC)
DAY = dt.timedelta(hours=24)


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def author(login: str) -> dict[str, str]:
    """GraphQL's author: a Bot's login comes without "[bot]" """
    if login.endswith("[bot]"):
        return {"__typename": "Bot", "login": login.removesuffix("[bot]")}
    return {"__typename": "User", "login": login}


def comment(body: str, by: str = "amy", association: str = "OWNER") -> dict[str, Any]:
    return {"body": body, "createdAt": "2026-10-06T10:00:00Z", "author": author(by), "authorAssociation": association}


def issue(
    *comments: dict[str, Any],
    labels: tuple[str, ...] = ("needs-decision",),
    by: str = "amy",
    association: str = "OWNER",
) -> dict[str, Any]:
    """An open issue as triage_state.py's query returns it, comments oldest first, each person's
    comment read as a session reads it (threads.typed, spec 160 section 3) by the App and by a
    maintainer, so it reads alike with --bot-login and without"""
    node = {
        "number": 7,
        "title": "t",
        "body": "",
        "author": author(by),
        "authorAssociation": association,
        "labels": {"nodes": [{"name": n} for n in labels]},
        "comments": {"nodes": list(comments)},
        "timelineItems": {"nodes": []},
    }
    return threads.read_typed(node, BOT, READER)


def state(item: dict[str, Any], bot_login: str | None = None, trusted_only: bool = False) -> str:
    """As triage_state.py's main reads an open issue"""
    gated = triage_text.gated(item, bot_login, trusted_only)
    found: str = (gated or triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, bot_login))[0]
    return found


# -- S-005-7: triage_state.py's NEEDS_DECISION


def test_s005_7_an_unanswered_question_reads_needs_decision_and_is_no_action() -> None:
    item = issue(comment(verdicts.verdict("implement")), comment(QUESTION))
    assert state(item) == "NEEDS_DECISION"
    assert "NEEDS_DECISION" not in triage_rows.ACTION  # so it never makes the script exit 1


def test_s005_7_a_reply_reads_decided_until_the_label_comes_off() -> None:
    # #309: an answered question is work of its own, an action; once the session acting on
    # it removes the label, the issue reads the state it would without the label
    answered = issue(comment(verdicts.verdict("implement")), comment(QUESTION), comment("1"))
    assert triage_text.gated(answered, None, False) == ("DECIDED", "answered by @amy")
    assert "DECIDED" in triage_rows.ACTION
    unlabelled = issue(comment(verdicts.verdict("implement")), comment(QUESTION), comment("1"), labels=())
    assert state(unlabelled) == "NEEDS_PR"
    assert state(issue(comment(QUESTION), comment("go with 2"))) == "DECIDED"


def test_s005_7_needs_decision_masks_other_states_only_while_it_waits() -> None:
    postponed = ("needs-decision", "postponed")
    assert state(issue(comment(verdicts.verdict("postponed")), comment(QUESTION), labels=postponed)) == "NEEDS_DECISION"
    replied = issue(comment(verdicts.verdict("postponed")), comment(QUESTION), comment("ok"), labels=postponed)
    assert state(replied) == "DECIDED"


# -- S-005-8: the question and the reply


def test_s005_8_without_bot_login_the_question_is_the_newest_marker_comment() -> None:
    assert state(issue(comment(QUESTION), comment("2"), comment(QUESTION))) == "NEEDS_DECISION"
    # a person's text holds no marker (D-62): a quote of the question, its markers too, is a reply
    quoted = issue(comment(QUESTION), comment(f"About this:\n{unmarked(QUESTION)}\nI pick 1"))
    assert state(quoted) == "DECIDED"
    # a comment carrying the marker never answers: it is a newer question
    again = questions.question("still?", ("--x: simpler", "--y: costs more"), to="amy")
    assert state(issue(comment(QUESTION), comment(again))) == "NEEDS_DECISION"


def test_s160_7_a_legacy_needs_decision_first_line_is_no_question() -> None:
    # spec 160 section 6: no reader reads a legacy spelling, so the legacy first line asks nothing
    legacy = f"{LEGACY}\n@amy Decision needed: which flag?\n\n1. --x (recommended): simpler\n2. --y: costs more"
    assert triage_text.gated(issue(comment(legacy)), None, False) == ("NEEDS_DECISION", "labelled, no question")
    assert triage_text.gated(issue(comment(marked(legacy))), None, False) == ("NEEDS_DECISION", "labelled, no question")
    # under a question, it is a person's reply, not a newer question
    assert state(issue(comment(QUESTION), comment(f"{LEGACY}\nstill?"))) == "DECIDED"


@pytest.mark.parametrize("association", ["OWNER", "MEMBER", "COLLABORATOR"])
def test_s005_8_a_trusted_comment_is_a_reply(association: str) -> None:
    item = issue(comment(QUESTION), comment("1", by="bob", association=association))
    assert state(item) == "DECIDED"
    # with an App, the person's marker comment is newer than any bot question: no question
    assert state(item, bot_login=BOT) == "NEEDS_DECISION"


@pytest.mark.parametrize("association", ["CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER", "NONE", "MANNEQUIN"])
def test_s005_8_any_other_author_association_never_replies(association: str) -> None:
    assert state(issue(comment(QUESTION), comment("1", by="eve", association=association))) == "NEEDS_DECISION"
    asked = comment(QUESTION, by=BOT, association="NONE")
    item = issue(asked, comment("1", by="eve", association=association))
    assert state(item, bot_login=BOT) == "NEEDS_DECISION"


def test_s005_8_with_bot_login_the_question_is_the_bots_newest_marker_comment() -> None:
    asked = comment(QUESTION, by=BOT, association="NONE")
    assert state(issue(asked), bot_login=BOT) == "NEEDS_DECISION"
    assert state(issue(asked, comment("1")), bot_login=BOT) == "DECIDED"
    # the bot's own later comment is never a reply, whatever its association
    later = comment("Still waiting", by=BOT, association="MEMBER")
    assert state(issue(asked, later), bot_login=BOT) == "NEEDS_DECISION"
    # a later plain bot comment is no question, so the reply stands; a marked one asks again
    assert state(issue(asked, comment("1"), later), bot_login=BOT) == "DECIDED"
    assert state(issue(asked, comment("1"), asked), bot_login=BOT) == "NEEDS_DECISION"
    # logins compare as GitHub does, without case
    assert state(issue(asked), bot_login="Shipmill-O[bot]") == "NEEDS_DECISION"


def test_s005_8_a_labelled_issue_with_no_question_waits() -> None:
    assert state(issue()) == "NEEDS_DECISION"
    assert state(issue(comment("parking this until Friday"))) == "NEEDS_DECISION"
    assert state(issue(comment("parking"), comment("still parked")), bot_login=BOT) == "NEEDS_DECISION"


def test_s005_8_an_outsiders_marker_comment_never_reparks_an_answered_issue() -> None:
    # #184, input 1: the reply stands, whatever an outsider posts after it
    for association in ("NONE", "CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR"):
        item = issue(comment(QUESTION), comment("1"), comment(QUESTION, by="eve", association=association))
        assert state(item) == "DECIDED"
    # a deleted author (GitHub's ghost) is never a question either
    ghost = {"body": QUESTION, "createdAt": "2026-10-06T10:00:00Z", "author": None, "authorAssociation": "NONE"}
    assert state(issue(comment(QUESTION), comment("1"), ghost)) == "DECIDED"


def test_s005_8_an_outsiders_marker_comment_alone_is_no_question() -> None:
    item = issue(comment(QUESTION, by="eve", association="NONE"))
    assert triage_text.gated(item, None, False) == ("NEEDS_DECISION", "labelled, no question")
    assert triage_text.gated(issue(comment(QUESTION)), None, False) == ("NEEDS_DECISION", "waits on a reply")


def test_s005_8_with_bot_login_a_persons_newer_question_leaves_no_question() -> None:
    # #184, input 2: the bot's plain triage comment, then the maintainer labels and asks
    item = issue(comment(verdicts.verdict("implement"), by=BOT, association="NONE"), comment(QUESTION))
    assert triage_text.gated(item, BOT, False) == ("NEEDS_DECISION", "labelled, no question")
    # a person's question after the bot's question also leaves none
    item = issue(comment(QUESTION, by=BOT, association="NONE"), comment(QUESTION, by="bob", association="MEMBER"))
    assert triage_text.gated(item, BOT, False) == ("NEEDS_DECISION", "labelled, no question")
    # an outsider's marker comment after the bot's question changes nothing
    item = issue(comment(QUESTION, by=BOT, association="NONE"), comment(QUESTION, by="eve", association="NONE"))
    assert triage_text.gated(item, BOT, False) == ("NEEDS_DECISION", "waits on a reply")


def test_s005_8_with_bot_login_a_bot_question_then_a_trusted_reply_no_longer_waits() -> None:
    triaged = comment(verdicts.verdict("implement"), by=BOT, association="NONE")
    item = issue(triaged, comment(QUESTION, by=BOT, association="NONE"))
    assert triage_text.gated(item, BOT, False) == ("NEEDS_DECISION", "waits on a reply")
    reply = comment("go with 1", by="bob", association="COLLABORATOR")
    item = issue(triaged, comment(QUESTION, by=BOT, association="NONE"), reply)
    assert triage_text.gated(item, BOT, False) == ("DECIDED", "answered by @bob")
    item["labels"]["nodes"] = []  # the session acting on the reply removed the label
    assert state(item, bot_login=BOT) == "NEEDS_PR"


def test_s005_8_with_bot_login_a_plain_bot_comment_is_no_question() -> None:
    item = issue(comment("Decision needed: which flag?", by=BOT, association="NONE"), comment("1"))
    assert triage_text.gated(item, BOT, False) == ("NEEDS_DECISION", "labelled, no question")


def test_s005_8_the_rule_reads_the_comments_raw() -> None:
    rows = threads.rows(("amy", "OWNER", QUESTION), ("eve", "CONTRIBUTOR", "1"))
    assert triage_text.waits_on_decision(rows, None)
    assert not triage_text.waits_on_decision([*rows, threads.row("bob", "COLLABORATOR", "2")], None)
    assert triage_text.waits_on_decision(threads.rows((BOT, "NONE", QUESTION), (BOT, "OWNER", "again")), BOT)
    assert not triage_text.waits_on_decision(threads.rows((BOT, "NONE", QUESTION), ("amy", "OWNER", "1")), BOT)
    # a typed reply no reading covers answers nothing (spec 160 section 3)
    assert triage_text.waits_on_decision(
        [*threads.rows((BOT, "NONE", QUESTION)), item_rules.Comment("amy", "OWNER", "1")], BOT
    )
    assert triage_text.waits_on_decision([], None)


# -- S-005-10: the trust filter


@pytest.mark.parametrize("association", ["CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "NONE"])
def test_s005_10_trusted_only_reads_an_outsiders_issue_as_untrusted(association: str) -> None:
    item = issue(labels=(), by="eve", association=association)
    assert state(item) == "NEW"  # without the filter, mode 1 works on it
    assert state(item, trusted_only=True) == "UNTRUSTED"
    assert "UNTRUSTED" not in triage_rows.ACTION
    labelled = issue(comment(QUESTION), by="eve", association=association)
    assert state(labelled, trusted_only=True) == "UNTRUSTED"


@pytest.mark.parametrize("association", ["OWNER", "MEMBER", "COLLABORATOR"])
def test_s005_10_trusted_authors_issues_read_as_usual(association: str) -> None:
    assert state(issue(labels=(), by="bob", association=association), trusted_only=True) == "NEW"


def test_s005_10_the_bots_own_issue_is_trusted() -> None:
    item = issue(labels=(), by=BOT, association="NONE")
    assert state(item, trusted_only=True) == "UNTRUSTED"
    assert state(item, bot_login=BOT, trusted_only=True) == "NEW"


def test_s005_10_a_deleted_author_is_untrusted() -> None:
    item = issue(labels=())
    item["author"], item["authorAssociation"] = None, "NONE"
    assert state(item, trusted_only=True) == "UNTRUSTED"


# -- #314, D-30: the release workflow's config upgrade issue is trusted

UPGRADE_LINE = configs.upgrade_pair("changelog-fragments", "0.37.0")
WORKFLOW = "github-actions[bot]"


def upgrade(
    body: str = f"{UPGRADE_LINE}\nshipmill 0.37.0 offers ...\n", labels: tuple[str, ...] = ("shipmill-upgrade",)
) -> dict[str, Any]:
    """An upgrade issue as the release workflow opens it, marked as shipmill writes it: GraphQL
    gives its author as the Bot github-actions, with authorAssociation NONE"""
    item = issue(labels=labels, by=WORKFLOW, association="NONE")
    item["body"] = marked(body)
    return item


def test_s014_10_d30_the_workflows_upgrade_issue_with_label_and_marker_is_trusted() -> None:
    item = upgrade()
    assert item["author"] == {"__typename": "Bot", "login": "github-actions"}
    assert item_facts.upgrade_node(item)
    assert state(item, trusted_only=True) == "NEW"
    assert state(item, bot_login=BOT, trusted_only=True) == "NEW"
    assert state(upgrade(body=f"{UPGRADE_LINE}\r\nbody"), trusted_only=True) == "NEW"
    # it still reads the needs-decision rule: the trust filter only lets it in
    asked = upgrade(labels=("shipmill-upgrade", "needs-decision"))
    asked["comments"]["nodes"] = [comment(QUESTION, by=BOT, association="NONE")]
    assert state(asked, bot_login=BOT, trusted_only=True) == "NEEDS_DECISION"


@pytest.mark.parametrize(
    ("body", "labels"),
    [
        ("shipmill 0.37.0 offers ...\n", ("shipmill-upgrade",)),  # the label only
        (f"{UPGRADE_LINE}\n", ()),  # the marker only
        (f"{UPGRADE_LINE}\n", ("shipmill-upgrade-later",)),  # a look-alike label alone
        (f"Upgrade\n{UPGRADE_LINE}\n", ("shipmill-upgrade",)),  # the marker on line 2
        ("<!-- shipmill-upgrade: changelog-fragments 0.37.0 -->\n", ("shipmill-upgrade",)),  # the legacy line
        (f"> {UPGRADE_LINE}\n", ("shipmill-upgrade",)),  # quoted
        ("Upgrade Bad_Id from 0.37.0.\n<!-- shipmill:upgrade id=Bad_Id version=0.37.0 -->\n", ("shipmill-upgrade",)),
    ],
    ids=["label-only", "marker-only", "look-alike-label", "marker-line-2", "legacy", "quoted", "bad-id"],
)
def test_d30_any_other_workflow_issue_stays_untrusted(body: str, labels: tuple[str, ...]) -> None:
    item = upgrade(body=body, labels=labels)
    assert not item_facts.upgrade_node(item)
    assert state(item, trusted_only=True) == "UNTRUSTED"
    assert triage_text.gated(item, BOT, True) == ("UNTRUSTED", f"opened by @{WORKFLOW} (none)")


@pytest.mark.parametrize(
    "author",
    [
        {"__typename": "User", "login": "github-actions"},  # a User named like the Bot
        {"__typename": "User", "login": "github-actions[bot]"},
        {"__typename": "Bot", "login": "github-actions-x"},  # another Bot
        {"__typename": "Bot", "login": "shipmill-o"},
        None,  # a deleted author
    ],
    ids=["user", "user-bot-suffix", "other-bot", "app-bot", "ghost"],
)
def test_d30_only_the_github_actions_bot_counts(author: dict[str, str] | None) -> None:
    item = upgrade()
    item["author"] = author
    assert not item_facts.upgrade_node(item)
    assert state(item, trusted_only=True) == "UNTRUSTED"


def test_d30_gated_reads_an_outsiders_issue_untrusted_before_its_labels_and_body() -> None:
    """#3430: gated asks D-30 of a Bot's issue alone, as upgrade_node does, so a person's
    untrusted issue reads UNTRUSTED by its author alone, its labels and body unread"""
    item = {"author": {"__typename": "User", "login": "eve"}, "authorAssociation": "NONE"}
    assert not item_facts.upgrade_node(item)
    assert triage_text.gated(item, BOT, True) == ("UNTRUSTED", "opened by @eve (none)")


def test_d30_another_bots_issue_reads_untrusted_before_its_labels_and_body() -> None:
    """#3430: D-30 reads labels and body of github-actions[bot]'s issue alone, as before the
    typed rule, so another Bot's untrusted issue reads UNTRUSTED by its author alone"""
    item = {"author": {"__typename": "Bot", "login": "dependabot"}, "authorAssociation": "NONE"}
    assert not item_facts.upgrade_node(item)
    assert triage_text.gated(item, BOT, True) == ("UNTRUSTED", "opened by @dependabot[bot] (none)")


# -- watch_state.py's intake rows


def pr(number: int, *, draft: bool = False, fork: bool = False, labels: tuple[str, ...] = ()) -> dict[str, Any]:
    """One `gh pr list --json number,isDraft,isCrossRepository,labels,headRefOid` row"""
    found = {"number": number, "isDraft": draft, "isCrossRepository": fork, "labels": [{"name": n} for n in labels]}
    return {**found, "headRefOid": f"{number:040x}", "depends": []}


def triage(*rows: tuple[int, str]) -> str:
    return "\n".join(json.dumps({"number": n, "state": s, "title": "t", "note": ""}) for n, s in rows)


Comments = list[tuple[str, str, str]]


def comments(by_pr: dict[int, Comments]) -> Any:
    """A fake for the comments of a pull request; it fails on one the test didn't expect read"""

    def read(number: int) -> Comments:
        if number not in by_pr:
            raise AssertionError(f"read the comments of #{number}")
        return threads.rows(*by_pr[number])  # each person's comment read as a session reads it

    return read


def rows(ws: ModuleType, found: list[Any]) -> dict[str, dict[str, Any]]:
    return {r.state: r.json() for r in found}


def test_s005_9_waiting_items_leave_issues_and_prs_open_for_a_needs_decision_row(ws: ModuleType) -> None:
    out = triage((12, "NEW"), (7, "NEEDS_DECISION"), (9, "NEEDS_PR"))
    prs = [pr(3), pr(4, labels=("needs-decision",)), pr(5, labels=("needs-decision",)), pr(6, draft=True)]
    asked = {4: [("amy", "OWNER", QUESTION)], 5: [("amy", "OWNER", QUESTION), ("bob", "MEMBER", "1")]}
    found = rows(ws, ws.intake("o/r", 1, out, prs, comments(asked)))
    assert found["ISSUES"]["detail"] == "NEEDS_PR #9; NEW #12"
    assert found["PRS_OPEN"]["detail"] == "#3 #5"  # #5 was answered; #6 is a draft
    assert found["NEEDS_DECISION"] == {
        "state": "NEEDS_DECISION",
        "subject": "o/r",
        "detail": "#4 #7",
        "agent": False,
        "fix": "answer the needs-decision question on o/r #4 #7",
    }
    assert "NEEDS_DECISION" in ws.ACTION and "NEEDS_DECISION" not in ws.AGENT


def test_s005_9_a_waiting_pr_follows_the_bot_login(ws: ModuleType) -> None:
    asked = {4: [(BOT, "NONE", QUESTION), (BOT, "NONE", "still")]}
    found = rows(ws, ws.intake("o/r", 0, "", [pr(4, labels=("needs-decision",))], comments(asked), BOT))
    assert found["NEEDS_DECISION"]["detail"] == "#4" and "PRS_OPEN" not in found


def test_s005_8_a_pr_follows_the_trusted_question_rule(ws: ModuleType) -> None:
    labelled = ("needs-decision",)
    answered = {4: [(BOT, "NONE", QUESTION), ("amy", "OWNER", "1"), ("eve", "NONE", QUESTION)]}
    found = rows(ws, ws.intake("o/r", 0, "", [pr(4, labels=labelled)], comments(answered), BOT))
    assert found["PRS_OPEN"]["detail"] == "#4" and "NEEDS_DECISION" not in found
    # a maintainer's marker question after the bot's plain comment is no reply: it waits
    asked = {4: [(BOT, "NONE", verdicts.verdict("implement")), ("amy", "OWNER", QUESTION)]}
    found = rows(ws, ws.intake("o/r", 0, "", [pr(4, labels=labelled)], comments(asked), BOT))
    assert found["NEEDS_DECISION"]["detail"] == "#4" and "PRS_OPEN" not in found


def test_s005_9_a_repo_whose_only_work_waits_reads_quiet_at_the_gate(ws: ModuleType) -> None:
    prs = [pr(4, labels=("needs-decision",))]
    found = ws.intake("o/r", 0, triage((7, "NEEDS_DECISION")), prs, comments({4: [("amy", "OWNER", QUESTION)]}))
    text = "\n".join(json.dumps(r.json(), sort_keys=True) for r in found)
    findings = parse_findings(text)
    assert [f.state for f in findings] == ["NEEDS_DECISION"]
    for land in Autonomy:
        assert decide(findings, [], None, NOW, DAY, land).action is Action.QUIET


def test_s005_9_a_waiting_item_does_not_change_the_gates_fingerprint(ws: ModuleType) -> None:
    def work(code: int, out: str, prs: list[dict[str, Any]], asked: dict[int, Comments], last: Launch | None) -> Any:
        text = "\n".join(json.dumps(r.json()) for r in ws.intake("o/r", code, out, prs, comments(asked)))
        return decide(parse_findings(text), [], last, NOW, DAY, Autonomy.ACT)

    before = work(1, triage((12, "NEW")), [], {}, None)
    last = Launch(fingerprint(before.work), "s1", NOW - dt.timedelta(minutes=15))
    # #7 and #4 now wait on a decision: the findings that started s1 are unchanged
    after = work(
        1,
        triage((12, "NEW"), (7, "NEEDS_DECISION")),
        [pr(4, labels=("needs-decision",))],
        {4: [("amy", "OWNER", QUESTION)]},
        last,
    )
    assert fingerprint(after.work) == fingerprint(before.work)
    assert after.action is Action.UNCHANGED


def test_s005_10_trusted_only_lists_fork_prs_as_untrusted(ws: ModuleType) -> None:
    prs = [pr(3), pr(8, fork=True), pr(9, fork=True, labels=("needs-decision",))]
    out = triage((11, "UNTRUSTED"), (12, "NEW"))
    found = rows(ws, ws.intake("o/r", 1, out, prs, comments({}), None, True))
    assert found["PRS_OPEN"]["detail"] == "#3"
    assert {k: v for k, v in found["UNTRUSTED"].items() if k != "fix"} == {
        "state": "UNTRUSTED",
        "subject": "o/r",
        "detail": "#8 #9 #11",
        "agent": False,
    }
    assert "UNTRUSTED" not in ws.ACTION and "UNTRUSTED" not in ws.AGENT
    # mode 1 doesn't filter: a fork's pull request is open work
    assert rows(ws, ws.intake("o/r", 0, "", prs[:2], comments({})))["PRS_OPEN"]["detail"] == "#3 #8"


def test_existing_intake_rows_keep_their_shape(ws: ModuleType) -> None:
    found = ws.intake("o/r", 1, triage((12, "NEW"), (9, "NEEDS_PR"), (5, "TRIAGED")), [pr(3), pr(4)], comments({}))
    # S-011-1: the fix is added beside the four keys, which keep their values; so are PRS_OPEN's heads (#546)
    assert [{k: v for k, v in r.json().items() if k not in ("fix", "heads")} for r in found] == [
        {"state": "ISSUES", "subject": "o/r", "detail": "NEEDS_PR #9; NEW #12", "agent": True},
        {"state": "ISSUES_OPEN", "subject": "o/r", "detail": "TRIAGED #5", "agent": False},  # #182
        {"state": "PRS_OPEN", "subject": "o/r", "detail": "#3 #4", "agent": False},
    ]


# -- #332, D-29: a confirmed close starts no session

CLOSE_CONFIRMED = threads.close_confirmed("The close is right: done by hand")


def closed_by_hand(*comments: dict[str, Any], closed: str = "2026-10-06T09:00:00Z") -> dict[str, Any]:
    """#81 closed as completed by hand, with no merged PR mentioning it, comments oldest first"""
    return {
        "number": 81,
        "title": "Rollback drill",
        "stateReason": "COMPLETED",
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "bug"}]},
        "comments": {"nodes": list(comments)},
        "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
        "timelineItems": {"nodes": [{"createdAt": closed, "actor": None, "closer": None}]},
    }


def gate_on_closed(ws: ModuleType, item: dict[str, Any]) -> Any:
    """The gate's decision on a repo whose only issue is ``item``: triage_state.py's line and
    exit code for it, as its main prints them, through watch_state.py's intake rows"""
    verdict = closed_rules.classify_closed(item, "release-blocker", bot_login=BOT)
    lines = [] if verdict is None else [{"number": item["number"], "state": verdict[0], "title": "t", "note": ""}]
    code = 1 if any(line["state"] in triage_rows.ACTION for line in lines) else 0
    found = ws.intake("o/r", code, "\n".join(json.dumps(line) for line in lines), [], comments({}), BOT, True)
    text = "\n".join(json.dumps(r.json(), sort_keys=True) for r in found)
    return decide(parse_findings(text), [], None, NOW, DAY)


def test_332_a_confirmed_close_starts_no_session(ws: ModuleType) -> None:
    suspect = gate_on_closed(ws, closed_by_hand())
    assert suspect.action is Action.LAUNCH
    assert [(f.state, f.detail) for f in suspect.work] == [("ISSUES", "SUSPECT_CLOSE #81")]
    # the maintainer's or the App's marker after the close ends it: the repo reads QUIET
    for confirmed in (comment(CLOSE_CONFIRMED), comment(CLOSE_CONFIRMED, by=BOT, association="NONE")):
        quiet = gate_on_closed(ws, closed_by_hand(confirmed))
        assert quiet.action is Action.QUIET and quiet.work == ()
    # `gh issue close --comment` posts the marker before the close: it never counts
    before = closed_by_hand(comment(CLOSE_CONFIRMED), closed="2026-10-06T10:00:05Z")
    assert gate_on_closed(ws, before).action is Action.LAUNCH


# -- #309: an answered question is DECIDED, work for the next tick

# the shape of a maintainer's answer that links an open issue as context, not as a blocker
ANSWER = "3 — no change here: close this issue; the long-run problem goes to spec/spec#83 (§79, PR #84), next"


def answered_item() -> dict[str, Any]:
    """The bot's question, then an OWNER's answer naming an open issue"""
    asked = comment(QUESTION, by=BOT, association="CONTRIBUTOR")
    return issue(comment(verdicts.verdict("implement"), by=BOT, association="CONTRIBUTOR"), asked, comment(ANSWER))


def test_309_an_answer_linking_an_open_issue_reads_decided_not_blocked() -> None:
    item = answered_item()
    open_ = {("spec", "spec", 83): "OPEN"}
    assert triage_text.gated(item, BOT, False) == ("DECIDED", "answered by @amy")
    assert triage_text.gated(item, BOT, True) == ("DECIDED", "answered by @amy")  # the bot's issue is trusted
    # the answer is no hold line: without the label, the issue reads its verdict, not BLOCKED
    item["labels"]["nodes"] = []
    assert triage_rules.classify_open(item, "Triage:", "postponed", open_, None, REPO, BOT)[0] == "NEEDS_PR"


def test_309_an_unanswered_question_still_reads_needs_decision() -> None:
    item = answered_item()
    item["comments"]["nodes"].pop()
    assert triage_text.gated(item, BOT, False) == ("NEEDS_DECISION", "waits on a reply")
    # nor does a reply by an outsider, or the bot's own comment, decide it
    for later in (comment("3", by="eve", association="NONE"), comment("3", by=BOT, association="MEMBER")):
        assert some(triage_text.gated(issue(*item["comments"]["nodes"], later), BOT, False))[0] == "NEEDS_DECISION"


def test_309_untrusted_is_still_read_before_decided() -> None:
    item = answered_item()
    item["author"], item["authorAssociation"] = author("eve"), "NONE"
    assert triage_text.gated(item, BOT, True) == ("UNTRUSTED", "opened by @eve (none)")
    assert some(triage_text.gated(item, BOT, False))[0] == "DECIDED"


def test_309_a_decided_issue_is_issues_work_not_needs_decision(ws: ModuleType) -> None:
    found = rows(ws, ws.intake("o/r", 1, triage((7, "DECIDED"), (9, "BLOCKED")), [], comments({})))
    assert found["ISSUES"] == {
        "state": "ISSUES",
        "subject": "o/r",
        "detail": "DECIDED #7",
        "agent": True,
        "fix": found["ISSUES"]["fix"],
    }
    assert "NEEDS_DECISION" not in found
    assert found["ISSUES_OPEN"]["detail"] == "BLOCKED #9"
    assert "DECIDED" in ws.TRIAGE_ACTION


def test_309_the_gate_starts_a_session_for_a_decided_item_inside_the_retry_window(ws: ModuleType) -> None:
    def work(out: str, last: Launch | None) -> Any:
        text = "\n".join(json.dumps(r.json()) for r in ws.intake("o/r", 1, out, [], comments({})))
        return decide(parse_findings(text), [], last, NOW, DAY)

    # s1 started 15 minutes ago for #12, while #7 waited on its question
    before = work(triage((12, "NEW"), (7, "NEEDS_DECISION")), None)
    last = Launch(fingerprint(before.work), "s1", NOW - dt.timedelta(minutes=15))
    assert work(triage((12, "NEW"), (7, "BLOCKED")), last).action is Action.UNCHANGED  # the bug
    after = work(triage((12, "NEW"), (7, "DECIDED")), last)
    assert after.action is Action.LAUNCH
    assert [f.detail for f in after.work] == ["DECIDED #7; NEW #12"]


# -- S-005-17: the reference and the headless rules


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_s005_17_the_reference_defines_the_protocol() -> None:
    ref = folded(SKILLS / "github-issue-triage" / "references" / "needs-decision.md")
    asking = ref.split("## Asking ", 1)[1]  # "Who decides" comes first (spec 030), with its own templates
    first = asking.split("```", 2)[1].split(" ", 1)[1].strip()  # the comment template, after its fence's language
    assert "<!-- shipmill:needs-decision zone=<id> to=<login>" in first  # #1922, spec 160
    assert "@<login> Decision needed: <the question" in first
    assert "1. <option> (recommended):" in first and "2. <option>:" in first
    for rule in (
        "adds the `needs-decision` label",
        "Leave the item",
        "A denied tool call is a decision",
        "Removes the `needs-decision` label before it acts",
    ):
        assert rule in ref, rule


@pytest.mark.parametrize("skill", ["github-issue-triage", "github-issue-resolve", "github-pr-triage"])
def test_s005_17_each_skill_carries_a_headless_rule_linking_it(skill: str) -> None:
    text = folded(SKILLS / skill / "SKILL.md")
    link = (
        "references/needs-decision.md"
        if skill == "github-issue-triage"
        else ("../github-issue-triage/references/needs-decision.md")
    )
    assert f"]({link})" in text
    assert "Headless:" in text


@pytest.mark.parametrize("skill", ["github-issue-triage", "github-issue-resolve", "github-pr-triage"])
def test_d21_each_skill_asks_on_github_first_in_every_gate_session(skill: str) -> None:
    # #206, D-21: an interactive gate session asks through the protocol too, then in the session
    text = folded(SKILLS / skill / "SKILL.md")
    assert "`Gate session:`" in text and "`Headless:`" in text
    assert re.search(r"also asks? with AskUserQuestion", text)
    assert "started by hand asks with AskUserQuestion only" in text


def test_a_chained_call_is_rerun_one_command_per_call_not_routed_around() -> None:
    # #312: a compound command is denied whole when one part is off the list; rerunning its
    # allowlisted commands as separate calls is not routing around it, an unlisted one stays a decision
    section = folded(SKILLS / "github-issue-triage" / "references" / "needs-decision.md").split(
        "## A denied tool call is a decision", 1
    )[1]
    section = section.split("## ", 1)[0]
    assert "One allowlisted command per Bash call." in section
    assert "`git -C <dir> ...`, not `cd <dir> && ...`" in section
    assert "rerun them as separate calls" in section
    unlisted = "A command that isn't on the list is different. Don't retry it in another form or route around it."
    assert unlisted in section


def test_s064_10_a_denial_a_hook_refusal_and_a_not_found_each_get_their_own_fix() -> None:
    # spec 064: an exit 127 asked as a denial got the allowlist widened, which changed nothing
    section = folded(SKILLS / "github-issue-triage" / "references" / "needs-decision.md").split(
        "## A denied tool call is a decision", 1
    )[1]
    section = section.split("## ", 1)[0]
    denied = section.split("- **Denied**: ", 1)[1].split("- **", 1)[0]
    hook = section.split("- **Refused by the hook**: ", 1)[1].split("- **", 1)[0]
    missing = section.split("- **Not found**: ", 1)[1]
    assert "no allow rule matches it" in denied
    assert '--claude-arg=--allowedTools --claude-arg "<tool>"' in denied and "do that step by hand" in denied
    assert "`shipmill hook <rule>:`" in hook and "`Instead:` line" in hook
    assert "`[hooks] uv_run`" in hook and "never an allowlist change" in hook
    assert "exited 127" in missing and "`command not found`" in missing
    assert "not on the gate host's PATH" in missing and "names the program" in missing
    assert "installing that program into a folder of the PATH the gate runs with" in missing
    assert "never proposes widening the allowlist" in missing
    assert "--allowedTools" not in hook + missing


def test_s087_15_a_sandbox_refusal_is_told_from_the_other_three_and_its_option_is_an_agents_sandbox_entry() -> None:
    # spec 087: a refused host or path asked as a denial would get --claude-arg widened, which
    # can't widen the sandbox
    section = folded(SKILLS / "github-issue-triage" / "references" / "needs-decision.md").split(
        "## A denied tool call is a decision", 1
    )[1]
    section = section.split("## ", 1)[0]
    assert "one of four ways" in section
    sandbox = section.split("- **Refused by the sandbox**: ", 1)[1].split("- **", 1)[0]
    assert "`<sandbox_violations>`" in sandbox and "`deny network-outbound <host>:<port>`" in sandbox
    assert "`Operation not permitted`" in sandbox and "`Read-only file system`" in sandbox
    assert "none of the three above" in sandbox
    assert "Claude Code allowed the call, the hook let it through, and the program was found" in sandbox
    assert "names the command and the path or host" in sandbox
    assert "its option is an `[agents.sandbox]` entry (`domains`, `read` or `write`)" in sandbox
    assert "a pull request the maintainer approves" in sandbox
    assert "it never proposes `--claude-arg`" in sandbox
    assert "never retries the step through another program" in sandbox
    assert "--allowedTools" not in sandbox


@pytest.mark.parametrize(
    "path",
    [
        "github-issue-triage/SKILL.md",
        "github-issue-resolve/SKILL.md",
        "github-pr-triage/SKILL.md",
        "github-issue-triage/references/implementer-brief.md",
        "github-pr-triage/references/reviewer-brief.md",
    ],
)
def test_each_skill_and_brief_carries_the_one_command_per_call_rule(path: str) -> None:
    # #312: a subagent gets the rule its headless parent follows, so it doesn't stop on a chain
    text = folded(SKILLS / path)
    assert "one allowlisted command per bash call" in text.lower()
    assert "separate calls" in text
    assert "&& git" not in text  # the briefs' own examples run one command per call


@pytest.mark.parametrize(
    "path",
    [
        "github-issue-triage/references/needs-decision.md",
        "github-issue-resolve/SKILL.md",
        "github-issue-triage/references/implementer-brief.md",
        "github-pr-triage/references/reviewer-brief.md",
    ],
)
def test_the_headless_rule_names_the_variable_form_that_passes(path: str) -> None:
    # #842: `env VAR=... uv run` and `PYTHONPATH=. uv run` were refused 26 times; #1018 (D-82): the
    # delivery hook refuses `uv run env` in a headless gate session, so variables go in an env file
    text = folded(SKILLS / path)
    assert "`uv run --env-file tmp/<name>.env <command>`, whose command is still one the delivery hook allows" in text
    assert "never a `VAR=value uv run` or `env VAR=value` prefix, nor `uv run env`, which the hook refuses" in text
    assert "uv run env VAR=value" not in text
    assert "(`uv run pytest`), not `PYTHONPATH=.`" in text


def test_d21_the_reference_covers_interactive_gate_sessions() -> None:
    ref = folded(SKILLS / "github-issue-triage" / "references" / "needs-decision.md")
    assert "**`Gate session:`** an interactive session" in ref
    assert "**Interactive (`Gate session:`) only:** ask the same question" in ref
    answered = ref.split("## Answered in the session", 1)[1].split(" ## ", 1)[0]
    assert "<!-- shipmill:relay by=amy question=3141592653 option=1 basis=item -->" in answered
    assert "Option 1. <the option's name as listed>" in answered
    assert "Remove the `needs-decision` label" in answered
    comments = folded(SKILLS / "github-issue-triage" / "references" / "comments.md")
    assert "[needs-decision protocol](needs-decision.md)" in comments and "(D-21)" in comments
