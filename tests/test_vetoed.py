"""Spec 030's veto as triage_state.py and watch_state.py read it (S-030-14 to S-030-16), and as
pr_gate.py reads a relayed veto when a permission read fails (#1569)"""

from __future__ import annotations

import datetime as dt
import importlib.util
import inspect
import json
import os
import re
import sys
from pathlib import Path
from subprocess import CompletedProcess
from types import ModuleType
from typing import Any

import pytest

from shipmill.commands import state_watch
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.items import item_rules, triage_rows, triage_text
from shipmill.domain.marks import question_family
from shipmill.forge import triage_queries
from shipmill.policy.autonomy import Autonomy
from shipmill.state import triage as triage_state
from tests import questions
from tests import test_pr_gate as pg
from tests import test_watch_tiers as tiers

from . import threads, triage_rules, verdicts, watch_out
from .given import some
from .tick_parts import decide
from .watch_lines import parse_findings

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
REPO = ("o", "r")
BOT = "shipmill-o[bot]"
NOW = dt.datetime(2026, 10, 25, 12, 0, tzinfo=dt.UTC)
DAY = dt.timedelta(hours=24)
DECIDED = questions.decided(
    "triage-verdict", dt.datetime(2026, 10, 21, 10, tzinfo=dt.UTC), "close this as a duplicate of #3", to="amy"
)
HANDLED = threads.veto_handled("triage-verdict", "Reopened it, as the veto asks")
VETO = "Veto: keep it open, it is not a duplicate"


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


def comment(body: str, by: str = "amy", association: str = "COLLABORATOR") -> dict[str, Any]:
    return {"body": body, "createdAt": "2026-10-20T10:00:00Z", "author": author(by), "authorAssociation": association}


def decided() -> dict[str, Any]:
    """The bot's decided marker, as the App posts it (GraphQL gives it no trusted association)"""
    return comment(DECIDED, by=BOT, association="NONE")


def issue(*comments: dict[str, Any], labels: tuple[str, ...] = ("decided",)) -> dict[str, Any]:
    """An open issue the bot triaged as one to implement, comments oldest first, each person's
    comment read as a session reads it (threads.typed, spec 160 section 3) by the App and by a
    maintainer, so it reads alike with --bot-login and without"""
    node = {
        "number": 7,
        "title": "t",
        "body": "",
        "author": author("amy"),
        "authorAssociation": "OWNER",
        "labels": {"nodes": [{"name": n} for n in labels]},
        "comments": {"nodes": [comment(verdicts.verdict("implement"), by=BOT, association="NONE"), *comments]},
        "timelineItems": {"nodes": []},
    }
    return threads.read_typed(node, BOT, "romamo")


def state(item: dict[str, Any], bot_login: str | None = BOT) -> tuple[str, str]:
    """As triage_state.py's main reads an open issue"""
    found: tuple[str, str] = triage_text.gated(item, bot_login, False) or triage_rules.classify_open(
        item, "Triage:", "postponed", {}, None, REPO, bot_login
    )
    return found


# -- S-030-14: an open issue


def test_s030_14_a_collaborators_veto_after_the_bots_decided_marker_reads_vetoed() -> None:
    assert state(issue(decided(), comment(VETO))) == ("VETOED", "vetoed by @amy")
    assert "VETOED" in triage_rows.ACTION  # an action: the script exits 1
    # the first word in any case, from an OWNER or MEMBER too
    for body, association in (("veto, see the thread", "OWNER"), ("VETO", "MEMBER"), ("\n\nVeto.", "COLLABORATOR")):
        assert state(issue(decided(), comment(body, association=association)))[0] == "VETOED", body


def test_s030_14_a_contributors_veto_or_a_veto_mid_comment_leaves_the_usual_state() -> None:
    assert state(issue(decided())) == ("NEEDS_PR", "")
    assert state(issue(decided(), comment("veto", by="eve", association="CONTRIBUTOR")))[0] == "NEEDS_PR"
    assert state(issue(decided(), comment("I would veto this one", association="OWNER")))[0] == "NEEDS_PR"
    assert state(issue(decided(), comment("vetoes are rare", association="OWNER")))[0] == "NEEDS_PR"
    # nor does the bot veto its own decision
    assert state(issue(decided(), comment("Veto", by=BOT, association="MEMBER")))[0] == "NEEDS_PR"


def test_s030_14_a_newer_veto_handled_comment_by_the_bot_answers_the_veto() -> None:
    handled = comment(HANDLED, by=BOT, association="NONE")
    assert state(issue(decided(), comment(VETO), handled))[0] == "NEEDS_PR"
    # an outsider's veto-handled marker answers nothing, and a veto after the handled one counts again
    outsider = comment(HANDLED, by="eve", association="NONE")
    assert state(issue(decided(), comment(VETO), outsider))[0] == "VETOED"
    assert state(issue(decided(), comment(VETO), handled, comment("Veto again")))[0] == "VETOED"


def test_s030_14_a_veto_counts_only_after_a_trusted_decided_marker_on_a_labelled_issue() -> None:
    assert state(issue(comment(VETO), decided()))[0] == "NEEDS_PR"  # before the decision
    outsider = comment(DECIDED, by="eve", association="NONE")
    assert state(issue(outsider, comment(VETO)))[0] == "NEEDS_PR"
    assert state(issue(decided(), comment(VETO), labels=()))[0] == "NEEDS_PR"  # no decided label
    # spec 160: a legacy first-line decided marker is no marker, and a decided pair counts only
    # where it opens shipmill's own text: one past prose is quoted
    legacy = comment(
        "<!-- shipmill:decided zone=interpretation until=2026-10-07T12:00:00Z -->\nDecided.\n\n"
        "Written by shipmill.\n<!-- shipmill:agent -->",
        by=BOT,
        association="NONE",
    )
    assert state(issue(legacy, comment(VETO)))[0] == "NEEDS_PR"
    quoted = comment(f"About this:\n{DECIDED}", by=BOT, association="NONE")
    assert state(issue(quoted, comment(VETO)))[0] == "NEEDS_PR"
    # without --bot-login, a trusted author's marker is the decision
    assert state(issue(comment(DECIDED, association="MEMBER"), comment(VETO)), None)[0] == "VETOED"


def test_s030_14_vetoed_is_read_right_after_decided_and_before_any_other_state() -> None:
    question = comment(questions.question("which?", to="amy"), by=BOT, association="NONE")
    both = ("needs-decision", "decided")
    # a session that took the veto up as a question: the question waits, then its answer is DECIDED
    assert state(issue(decided(), comment(VETO), question, labels=both))[0] == "NEEDS_DECISION"
    assert state(issue(decided(), comment(VETO), question, comment("1"), labels=both))[0] == "DECIDED"
    # a veto naming an open issue is no hold, and a postponed or blocked issue still reads VETOED
    held = issue(decided(), comment("Veto: this waits on o/r#40"), labels=("decided", "postponed", "blocked"))
    assert state(held)[0] == "VETOED"
    # an upstream report still waits outside, and an untrusted author's issue stays UNTRUSTED
    assert state(issue(decided(), comment(VETO), labels=("decided", "upstream")))[0] == "UPSTREAM"
    outsiders = issue(decided(), comment(VETO))
    outsiders["author"], outsiders["authorAssociation"] = author("eve"), "NONE"
    assert some(triage_text.gated(outsiders, BOT, True))[0] == "UNTRUSTED"


# -- #1482: a maintainer's veto relayed by a session through the App (D-103)

MAINTAINERS = frozenset({"amy"})  # as the --role maintainer=amy flag gives them


def relay(named: str = "amy", by: str = BOT, prose: str = "Relayed by Claude Code.", **keys: Any) -> dict[str, Any]:
    """A session's relay of a person's answer (D-93): its relay marker naming them (spec 160
    section 2), then prose no reader reads"""
    body = f"{question_family.relay_pair('o/r', by=named, **keys)}\n\n{prose}\n\n<!-- shipmill:agent -->\n"
    return comment(body, by=by, association="NONE")


def vetoed(text: str = "keep it open", named: str = "amy", by: str = BOT) -> dict[str, Any]:
    """A session's relay of the maintainer's veto, as `shipmill decision veto` writes it"""
    return relay(named, by, f"Relayed by Claude Code.\nInstead: {text}", own=True, veto=True)


# the legacy veto relay (D-103 before spec 160): prose no reader reads
LEGACY_VETO = "Decision by `@amy`, relayed by Claude Code\n\nown: veto\n\n<!-- shipmill:agent -->\n"


def relayed_state(item: dict[str, Any], maintainers: frozenset[str] = MAINTAINERS) -> tuple[str, str]:
    """As triage_state.py's main reads an open issue with --role maintainer=amy"""
    found: tuple[str, str] = triage_text.gated(item, BOT, False, maintainers=maintainers) or triage_rules.classify_open(
        item, "Triage:", "postponed", {}, None, REPO, BOT
    )
    return found


@pytest.mark.parametrize(
    ("prose", "keys"),
    [
        ("Relayed by Claude Code.\nInstead: keep it open, it is not a duplicate", {}),
        ("Relayed by Claude Code.", {}),
        ("Thanks!", {}),  # prose no reader reads
        ("Relayed by Claude Code.\nNote: said in the session", {"basis": "item"}),
    ],
)
def test_1482_a_relayed_veto_naming_the_maintainer_reads_vetoed(prose: str, keys: dict[str, Any]) -> None:
    veto = relay(prose=prose, own=True, veto=True, **keys)
    assert relayed_state(issue(decided(), veto)) == ("VETOED", "vetoed by @amy")
    # the maintainer named in any case
    named = relay("Amy", prose=prose, own=True, veto=True, **keys)
    assert relayed_state(issue(decided(), named)) == ("VETOED", "vetoed by @Amy")


def test_1482_a_relayed_veto_reads_vetoed_on_a_closed_issue_and_a_pull_request() -> None:
    data = {"vetoable": {"nodes": [closed(9, decided(), vetoed())]}, "closed": {"nodes": []}}
    rows = triage_rules.closed_rows(data, ("o", "r"), BOT, maintainers=MAINTAINERS)
    assert rows == [
        {"number": 9, "state": "VETOED", "title": "issue 9", "note": "closed, vetoed by @amy", "closed": True}
    ]
    relayed = threads.row(BOT, "NONE", vetoed()["body"])
    assert item_rules.vetoed([*threads.rows(*DECIDED_PR), relayed], BOT, MAINTAINERS) == "amy"
    assert item_rules.unhandled_veto([*threads.rows(*DECIDED_PR), relayed], BOT, MAINTAINERS) == 1


def test_1482_a_newer_veto_handled_marker_answers_a_relayed_veto() -> None:
    handled = comment(HANDLED, by=BOT, association="NONE")
    assert relayed_state(issue(decided(), vetoed(), handled))[0] == "NEEDS_PR"
    assert relayed_state(issue(decided(), vetoed(), handled, vetoed("close it after all")))[0] == "VETOED"


@pytest.mark.parametrize(
    "comments",
    [
        pytest.param((vetoed(), decided()), id="a relay before the decided marker"),
        pytest.param((decided(), vetoed(named="eve")), id="a relay naming no maintainer"),
        pytest.param((decided(), vetoed(by="other-app[bot]")), id="a relay by another bot"),
        pytest.param((decided(), vetoed(by="eve")), id="a relay-shaped comment by a user"),
        pytest.param((decided(), relay(own=True, veto=True, refused="format")), id="a refused relay"),
        pytest.param((decided(), relay(own=True)), id="own words that are no veto"),
        pytest.param((decided(), relay(option=1)), id="an option"),
        pytest.param(
            (decided(), relay(prose="Relayed by Claude Code.\nTheir own answer: veto", own=True)), id="veto in prose"
        ),
        pytest.param((decided(), relay()), id="no answer"),
        pytest.param(
            (decided(), comment("Relaying it:\n" + relay(own=True, veto=True)["body"], by=BOT)),
            id="the pair past the first line",
        ),
        pytest.param((decided(), comment(LEGACY_VETO, by=BOT, association="NONE")), id="a legacy veto relay"),
        pytest.param((decided(), comment("Veto\n\n<!-- shipmill:agent -->", by=BOT)), id="the bot's own veto"),
    ],
)
def test_1482_a_relay_out_of_d_103_is_no_veto(comments: tuple[dict[str, Any], ...]) -> None:
    assert relayed_state(issue(*comments))[0] == "NEEDS_PR"


def test_1482_without_a_maintainer_given_no_relay_is_a_veto() -> None:
    assert relayed_state(issue(decided(), vetoed()), frozenset())[0] == "NEEDS_PR"
    assert state(issue(decided(), vetoed()))[0] == "NEEDS_PR"  # gated's default


def test_1482_the_maintainers_come_from_the_role_flags(ts: ModuleType) -> None:
    roles = ts.parse_roles(["maintainer=Amy,@o/core", "ops=bob"])
    assert item_rules.maintainers_of(roles) == frozenset({"amy"})
    assert item_rules.maintainers_of(None) == frozenset()


# -- #1569: pr_gate.py's relayed veto when the maintainer's permission can't be read

NOT_FOUND = 'sys.exit("gh: Not Found (HTTP 404)")'


def failing_gate(tmp_path: Path, failure: str, issue_comments: tuple[dict[str, Any], ...]) -> CompletedProcess[str]:
    """pr_gate.py on #7, a person's PR closing #12 whose thread holds issue_comments, outside a
    checkout and with no [agents.roles], in process as test_pr_gate.py's run_gate runs it, but each
    permission read ends as failure does instead of answering; a transient read's rerun waits for
    nothing (#3141)"""
    source = inspect.getsource(pg.answer_gh)
    assert NOT_FOUND in source
    answers: dict[str, Any] = {"json": json, "re": re, "Any": Any}
    # answer_gh's text as FAKE_GH runs it, the failure in: an answer that is no JSON ends the call there
    exec(source.replace(NOT_FOUND, f"{failure}; return"), answers)
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    data = tmp_path / "gh.json"
    fake = {
        "7": pg.pr(body="Fixes #12", login="amy"),
        "repo": "demo/app",
        "issues": {"12": pg.thread(*issue_comments)},
        "base": {"sha": pg.BASE_SHA, "statuses": [], "check_runs": []},
        "threads": {"7": pg.thread()},
        "permissions": {},
        "reviews": {"7": [pg.APPROVED]},
        "holds": [],
        "deployments": {},
        "incidents": {},
    }
    data.write_text(json.dumps(fake), encoding="utf-8")
    env = {
        **os.environ,
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "XDG_STATE_HOME": str(tmp_path / "host-state"),  # the test's own host state (spec 155)
        "FAKE_GH_DATA": str(data),
        "FAKE_GH_CALLS": str(tmp_path / "gh-calls"),
        "GIT_CEILING_DIRECTORIES": str(tmp_path),
    }
    outside = tmp_path / "outside"
    outside.mkdir()
    execute = pg.in_process(fake, tmp_path / "gh-calls", env, outside, answers["answer_gh"])
    return pg.gate_in_process(["7", "--bot-login", pg.BOT], execute, env, outside, lambda _: None)


RELAYED = (pg.decided_by_app(), pg.RELAYED_VETO)  # the App's decided marker, then its relay of @romamo's veto


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param('sys.exit("gh: Bad Gateway (HTTP 502)")', id="a server error"),
        pytest.param('sys.exit("gh: Resource not accessible by integration (HTTP 403)")', id="forbidden"),
        pytest.param('print("<html>rate limited</html>")', id="an answer that is no JSON"),
    ],
)
def test_1569_a_relayed_veto_whose_permission_read_fails_stops_the_gate(tmp_path: Path, failure: str) -> None:
    """with no [agents.roles] maintainer, a failed read of the relay's named login stops the gate
    (exit 2) rather than reading no veto and letting the PR land"""
    proc = failing_gate(tmp_path, failure, RELAYED)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "READY" not in proc.stdout
    assert "romamo" in proc.stderr and "permission" in proc.stderr, proc.stderr


def test_1569_a_relayed_veto_naming_a_login_github_does_not_find_keeps_the_verdict(tmp_path: Path) -> None:
    """a 404 is GitHub's answer that the login is no collaborator, so no maintainer: the gate reads on"""
    proc = failing_gate(tmp_path, NOT_FOUND, RELAYED)
    assert (proc.returncode, proc.stdout) == (0, pg.MAIN_READY), proc.stderr


def test_1569_a_relay_that_is_no_veto_reads_no_permission_so_a_failing_read_never_stops_it(tmp_path: Path) -> None:
    """the veto's path asks for the named login last (triage_state.py's relayed_veto): a relayed
    option is no veto, so the gate reads on whatever a permission read would do"""
    relayed_option = (pg.decided_by_app(), pg.relay(pg.RELAY_HEADER, "1. Land it"))
    proc = failing_gate(tmp_path, 'sys.exit("gh: Bad Gateway (HTTP 502)")', relayed_option)
    assert (proc.returncode, proc.stdout) == (0, pg.MAIN_READY), proc.stderr
    assert pg.permission_reads(tmp_path) == []


# -- S-030-15: a closed issue


def closed(number: int, *comments: dict[str, Any]) -> dict[str, Any]:
    """A closed issue labelled decided, as the first query's vetoable connection returns it, each
    person's comment read as a session reads it (threads.typed)"""
    node = {"number": number, "title": f"issue {number}", "comments": {"nodes": list(comments)}}
    return threads.read_typed(node, BOT, "romamo")


def recent(number: int) -> dict[str, Any]:
    """One of the --closed most recently updated closed issues: closed by hand, no merged PR"""
    return {
        "number": number,
        "title": f"issue {number}",
        "stateReason": "COMPLETED",
        "body": "",
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "decided"}]},
        "comments": {"nodes": []},
        "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
        "timelineItems": {"nodes": [{"createdAt": "2026-10-20T09:00:00Z", "actor": None, "closer": None}]},
    }


def test_s030_15_a_closed_decided_issue_reads_vetoed_with_an_unanswered_trusted_veto() -> None:
    data = {
        "vetoable": {"nodes": [closed(9, decided(), comment(VETO)), closed(8, decided())]},
        "closed": {"nodes": [recent(9), recent(8)]},
    }
    rows = triage_rules.closed_rows(data, ("o", "r"), BOT)
    # #9 reads VETOED and nothing else; #8, with no veto, reads only what any closed issue reads
    assert rows == [
        {"number": 9, "state": "VETOED", "title": "issue 9", "note": "closed, vetoed by @amy", "closed": True},
        {"number": 8, "state": "SUSPECT_CLOSE", "title": "issue 8", "note": rows[1]["note"]},
    ]


def test_s030_15_a_closed_decided_issue_reports_nothing_without_an_unanswered_trusted_veto() -> None:
    handled = comment(HANDLED, by=BOT, association="NONE")
    for comments in (
        (decided(),),
        (decided(), comment("veto", by="eve", association="CONTRIBUTOR")),
        (decided(), comment(VETO), handled),
    ):
        data = {"vetoable": {"nodes": [closed(9, *comments)]}, "closed": {"nodes": []}}
        assert triage_rules.closed_rows(data, ("o", "r"), BOT) == []


class Recorder:
    """A fake GraphQL runner: the first query, with a second page of closed decided issues"""

    def __init__(self, ts: ModuleType) -> None:
        self.ts = ts
        self.calls: list[tuple[str, dict[str, str | int]]] = []

    def __call__(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        self.calls.append((query, variables))
        empty: dict[str, Any] = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
        if query == triage_queries.VETOABLE_PAGE:
            page = {
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "nodes": [closed(5, decided(), comment(VETO))],
            }
            return {"data": {"repository": {"vetoable": page}}}
        first = {"pageInfo": {"hasNextPage": True, "endCursor": "v1"}, "nodes": [closed(9, decided())]}
        tags = {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": []}
        return {"data": {"repository": {"open": empty, "tags": tags, "closed": {"nodes": []}, "vetoable": first}}}


def test_s030_15_the_closed_decided_issues_of_the_last_14_days_come_with_the_first_query(ts: ModuleType) -> None:
    gh = Recorder(ts)
    data = triage_rules.fetch("o/r", 20, run=gh, now=NOW)
    first, page = gh.calls
    assert first[0] == triage_queries.QUERY and first[1]["since"] == "2026-10-11T12:00:00Z"
    assert 'labels: ["decided"]' in triage_queries.QUERY and "filterBy: {since: $since}" in triage_queries.QUERY
    assert "states: CLOSED" in triage_queries.QUERY.split("vetoable:")[1]
    assert (
        page[0] == triage_queries.VETOABLE_PAGE
        and page[1]["cursor"] == "v1"
        and page[1]["since"] == "2026-10-11T12:00:00Z"
    )
    assert [i["number"] for i in data["vetoable"]["nodes"]] == [9, 5]
    rows = triage_rules.closed_rows(data, ("o", "r"), BOT)
    assert [(r["number"], r["state"]) for r in rows] == [(5, "VETOED")]


# -- S-030-16: watch_state.py's VETOED row


def pr(number: int, *, labels: tuple[str, ...] = (), fork: bool = False) -> dict[str, Any]:
    """One `gh pr list --json number,isDraft,isCrossRepository,labels,headRefOid` row"""
    found = {"number": number, "isDraft": False, "isCrossRepository": fork, "labels": [{"name": n} for n in labels]}
    return {**found, "headRefOid": f"{number:040x}", "depends": []}


def triage(*rows: dict[str, Any]) -> str:
    return "\n".join(json.dumps({"title": "t", "note": "", **r}) for r in rows)


Comments = list[tuple[str, str, str]]
DECIDED_PR: Comments = [(BOT, "NONE", DECIDED)]
VETOED_PR: Comments = [*DECIDED_PR, ("amy", "COLLABORATOR", VETO)]


def comments(by_pr: dict[int, Comments]) -> Any:
    """A fake for the comments of a pull request; it fails on one the test didn't expect read"""

    def read(number: int) -> Comments:
        if number not in by_pr:
            raise AssertionError(f"read the comments of #{number}")
        return threads.rows(*by_pr[number])  # each person's comment read as a session reads it

    return read


def test_s030_16_vetoed_issues_and_pull_requests_open_closed_or_merged_share_a_work_row(ws: ModuleType) -> None:
    lines = triage(
        {"number": 7, "state": "VETOED"},
        {"number": 9, "state": "VETOED", "closed": True},
        {"number": 12, "state": "NEW"},
    )
    open_prs = [pr(3, labels=("decided",)), pr(4)]
    closed_prs = [{"number": 5, "isCrossRepository": False}, {"number": 6, "isCrossRepository": False}]
    read = comments({3: VETOED_PR, 5: VETOED_PR, 6: VETOED_PR})  # #5 closed, #6 merged: gh lists both
    found = {r.state: r.json() for r in ws.intake("o/r", 1, lines, open_prs, read, BOT, closed_prs=closed_prs)}
    assert found["VETOED"] == {
        "state": "VETOED",
        "subject": "o/r",
        "detail": "#3 #5 #6 #7 #9",
        "agent": True,
        "fix": "take up each veto (needs-decision.md): /shipmill:github-issue-triage o/r",
    }
    assert found["ISSUES"]["detail"] == "NEW #12"  # a vetoed issue is in no other row
    assert found["PRS_OPEN"]["detail"] == "#4"
    assert "VETOED" in ws.ACTION and "VETOED" in ws.AGENT
    # the gate starts a session for it alone
    only = ws.intake("o/r", 1, triage({"number": 7, "state": "VETOED"}), [], comments({}), BOT)
    text = "\n".join(json.dumps(r.json(), sort_keys=True) for r in only)
    assert decide(parse_findings(text), [], None, NOW, DAY).action is Action.LAUNCH
    # a closed vetoed issue starts no chain walk; an open one does
    assert ws.chain_starts("o/r", lines) == ["o/r#7", "o/r#12"]


def test_s030_16_an_item_labelled_decided_without_a_veto_is_in_no_work_row(ws: ModuleType) -> None:
    lines = triage({"number": 7, "state": "TRIAGED"})  # triage_state.py reads it as it would unlabelled
    open_prs = [pr(3, labels=("decided",))]
    closed_prs = [{"number": 5, "isCrossRepository": False}]
    handled: Comments = [*VETOED_PR, (BOT, "NONE", HANDLED)]
    outsider: Comments = [*DECIDED_PR, ("eve", "CONTRIBUTOR", "veto")]
    for history in (DECIDED_PR, handled, outsider):
        read = comments({3: history, 5: history})
        found = ws.intake("o/r", 0, lines, open_prs, read, BOT, closed_prs=closed_prs)
        # the rows are what they are without the label: a notify pull request still lands when ready
        plain = ws.intake("o/r", 0, lines, [pr(3)], comments({}), BOT)
        assert [r.json() for r in found] == [r.json() for r in plain]
        assert not [r for r in found if r.json()["agent"]]
        text = "\n".join(json.dumps(r.json(), sort_keys=True) for r in found)
        # land observe: the open pull request alone, not a veto, would be work (S-040-9)
        assert decide(parse_findings(text), [], None, NOW, DAY, Autonomy.OBSERVE).action is Action.QUIET


def test_s030_16_a_forks_closed_pull_request_starts_no_unattended_session(ws: ModuleType) -> None:
    closed_prs = [{"number": 5, "isCrossRepository": True}]
    assert ws.intake("o/r", 0, "", [], comments({}), BOT, True, closed_prs=closed_prs) == []
    found = ws.intake("o/r", 0, "", [], comments({5: VETOED_PR}), BOT, closed_prs=closed_prs)
    assert [(r.state, r.detail) for r in found] == [("VETOED", "#5")]


def test_s030_16_the_closed_pull_requests_read_are_the_decided_ones_of_the_last_14_days(ws: ModuleType) -> None:
    assert ws.decided_prs_command("o/r", NOW) == [
        "gh",
        "pr",
        "list",
        "-R",
        "o/r",
        "--state",
        "closed",
        "--label",
        "decided",
        "--search",
        "updated:>=2026-10-11",
        "--json",
        "number,isCrossRepository",
        "-L",
        "1000",
    ]


# -- #3382, #3384: a pull request's relayed veto, and a text after its decision nobody read yet


@pytest.mark.parametrize(
    ("roles", "state"), [(("maintainer=amy",), "VETOED"), (("maintainer=zed",), "PRS_OPEN"), ((), "PRS_OPEN")]
)
def test_3382_the_watch_reads_an_open_pull_requests_relayed_veto(
    tmp_path: Path, roles: tuple[str, ...], state: str
) -> None:
    said = {"7": [[tiers.BOT, "NONE", DECIDED], [tiers.BOT, "NONE", vetoed()["body"]]]}
    flags = [item for role in roles for item in ("--role", role)]
    data = tiers.known(prs=[tiers.pr(7, "decided")])
    rows, _ = tiers.tier(tmp_path, 3, data, "--bot-login", tiers.BOT, *flags, comments=said)
    # D-103: tier 4 hands a VETOED one, so tier 3 lists it for landing no more
    assert [(r["state"], r["detail"]) for r in rows] == ([] if state == "VETOED" else [(state, "#7")])


def test_3382_a_relayed_veto_gives_the_row_a_typed_one_gives_open_and_merged(ws: ModuleType) -> None:
    relayed = [*threads.rows(*DECIDED_PR), threads.row(BOT, "NONE", vetoed()["body"])]
    found = ws.intake(
        "o/r",
        0,
        "",
        [pr(3, labels=("decided",))],
        lambda number: relayed,
        BOT,
        closed_prs=[{"number": 5, "isCrossRepository": False}],
        maintainers=MAINTAINERS,
    )
    assert [(r.state, r.detail) for r in found] == [("VETOED", "#3 #5")]


def test_3382_the_full_reports_intake_reads_a_relayed_veto_with_the_maintainers(ws: ModuleType, tmp_path: Path) -> None:
    # the full report's intake_rows, with the --role flags' maintainers
    said = [(BOT, "NONE", DECIDED), (BOT, "NONE", vetoed()["body"])]

    def read(cmd: list[str]) -> str:
        if cmd[:3] == ["gh", "pr", "list"]:
            return json.dumps([{"number": 5, "isCrossRepository": False}] if "closed" in cmd else [])
        nodes = [
            {
                "author": {"__typename": "Bot", "login": who.removesuffix("[bot]")},
                "authorAssociation": association,
                "body": body,
                "createdAt": "2026-10-22T10:00:00Z",
                "databaseId": n,
                "lastEditedAt": None,
            }
            for n, (who, association, body) in enumerate(said, 1)
        ]
        comments = {"pageInfo": {"hasPreviousPage": False}, "nodes": nodes}
        return json.dumps({"data": {"repository": {"n5": {"comments": comments}}}})

    def found(*role: str) -> list[tuple[str, str]]:
        w = ws.watch(tmp_path, NOW, bot_login=BOT, role=role)
        rows = state_watch.intake_rows(w, ws.answered(""), "act", None, frozenset(), frozenset(), "main", read)
        return [(r.state, r.detail) for r in rows]

    assert found(*(f"maintainer={login}" for login in MAINTAINERS)) == [("VETOED", "#5")]
    assert found() == []


@pytest.mark.parametrize(
    ("said", "rows"),
    [
        (comment("Keep it out of the release"), [("VETOED", "#5")]),
        (comment("Keep it out", by="eve", association="NONE"), []),  # an outsider's is owed no reading (D-16)
        (comment(verdicts.verdict("implement"), by=BOT, association="NONE"), []),
    ],
)
def test_3384_an_unread_comment_after_a_merged_pull_requests_decision_may_be_a_veto(
    ws: ModuleType, said: dict[str, Any], rows: list[tuple[str, str]]
) -> None:
    history = item_rules.comment_tuples({"comments": {"nodes": [decided(), said]}}, BOT)
    closed_prs = [{"number": 5, "isCrossRepository": False}]
    found = ws.intake("o/r", 0, "", [], lambda number: history, BOT, closed_prs=closed_prs)
    assert [(r.state, r.detail) for r in found] == rows
