"""Spec 151's moved readers: triage, upstream, the pull request gate's land window and setup read a
label spelled in another case as the lowercase one, since GitHub compares a label's name case-blind
and keeps the spelling a person typed"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import pytest

from shipmill import item_rules, model
from shipmill.domain.gate.zone_reads import WindowRead
from shipmill.domain.items import closed_rules, triage_text, upstream_reports
from shipmill.domain.items.window import WindowNow, queued
from shipmill.ops.gate_answer import label_names
from shipmill.state import setup

from . import questions, threads, triage_rules, verdicts

REPO = ("o", "r")
BOT = "shipmill-o[bot]"
QUESTION = questions.question("which flag?", ("--x: simpler", "--y: costs more"), to="amy")
DECIDED = questions.decided(
    "triage-verdict", dt.datetime(2026, 10, 21, 10, tzinfo=dt.UTC), "close this as a duplicate of #3", to="amy"
)


def author(login: str) -> dict[str, str]:
    """GraphQL's author: a Bot's login comes without "[bot]" """
    if login.endswith("[bot]"):
        return {"__typename": "Bot", "login": login.removesuffix("[bot]")}
    return {"__typename": "User", "login": login}


def comment(body: str, by: str = "amy", association: str = "OWNER") -> dict[str, Any]:
    return {"body": body, "createdAt": "2026-10-20T10:00:00Z", "author": author(by), "authorAssociation": association}


def issue(*comments: dict[str, Any], labels: tuple[str, ...]) -> dict[str, Any]:
    """An open issue as triage_state.py's query returns it, comments oldest first, each person's
    typed comment read as a session reads it (threads.read_typed, spec 160), by the App and by a
    maintainer, so it reads alike with --bot-login and without"""
    node = {
        "number": 7,
        "title": "t",
        "body": "",
        "author": author("amy"),
        "authorAssociation": "OWNER",
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in labels]},
        "comments": {"nodes": list(comments)},
        "timelineItems": {"nodes": []},
    }
    return threads.read_typed(node, BOT, "romamo")


def read(item: dict[str, Any], bot_login: str | None = None) -> tuple[str, str]:
    """As triage_state.py's main reads an open issue"""
    found: tuple[str, str] = triage_text.gated(item, bot_login, False) or triage_rules.classify_open(
        item, "Triage:", "postponed", {}, None, REPO, bot_login
    )
    return found


CASES = [
    pytest.param(
        (comment(verdicts.verdict("implement")), comment(QUESTION)),
        "needs-decision",
        None,
        "NEEDS_DECISION",
        id="asked",
    ),
    pytest.param(
        (comment(verdicts.verdict("implement")), comment(QUESTION), comment("1")),
        "needs-decision",
        None,
        "DECIDED",
        id="answered",
    ),
    pytest.param((comment(verdicts.verdict("upstream")),), "upstream", None, "UPSTREAM", id="upstream"),
    pytest.param(
        (
            comment(verdicts.verdict("implement"), by=BOT, association="NONE"),
            comment(DECIDED, by=BOT, association="NONE"),
            comment("Veto: keep it open", association="COLLABORATOR"),
        ),
        "decided",
        BOT,
        "VETOED",
        id="decided",
    ),
    pytest.param(
        (comment(verdicts.verdict("postponed", ", after the release")),), "postponed", None, "POSTPONED", id="postponed"
    ),
]


@pytest.mark.parametrize(("comments", "label", "bot_login", "state"), CASES)
@pytest.mark.parametrize("spelling", [str.title, str.upper])
def test_s151_11_triage_reads_a_label_in_another_case_as_the_lowercase_one(
    comments: tuple[dict[str, Any], ...], label: str, bot_login: str | None, state: str, spelling: Any
) -> None:
    lower = read(issue(*comments, labels=("bug", label)), bot_login)
    assert lower[0] == state
    assert read(issue(*comments, labels=("bug", spelling(label))), bot_login) == lower


def test_s151_11_a_closed_upstream_report_or_hold_label_in_another_case_reads_as_the_lowercase_one() -> None:
    closed = issue(labels=("Upstream",)) | {"stateReason": "COMPLETED", "timelineItems": {"nodes": [{"closer": None}]}}
    assert closed_rules.classify_closed(closed, "release-blocker") is None
    held = closed | {"labels": {"nodes": [{"name": "Release-Blocker"}]}}
    assert closed_rules.classify_closed(held, "release-blocker") is None
    incident = closed | {"labels": {"nodes": [{"name": "Incident"}]}}
    assert closed_rules.classify_closed(incident, "release-blocker", "incident") is None


@pytest.mark.parametrize("label", ["Role:Infra", "ROLE:infra", "Human"])
def test_s151_11_a_person_items_role_label_reads_in_any_case(label: str) -> None:
    item = issue(labels=(label,))
    roles = ["maintainer"] if label == "Human" else ["infra"]
    assert item_rules.item_roles(item) == roles
    shown = "human" if label == "Human" else "role:infra"
    assert item_rules.no_assignee_note(item) == f"labelled {shown}, no assignee"


@pytest.mark.parametrize(
    ("comments", "state"),
    [
        pytest.param((comment(QUESTION),), "ASKED", id="asked"),
        pytest.param((comment(QUESTION), comment("1")), "ANSWERED", id="answered"),
    ],
)
@pytest.mark.parametrize("spelling", ["Needs-Decision", "NEEDS-DECISION"])
def test_s151_11_upstream_reads_a_report_labelled_needs_decision_in_another_case(
    comments: tuple[dict[str, Any], ...], state: str, spelling: str
) -> None:
    lower = upstream_reports.decision(issue(*comments, labels=("upstream", "needs-decision")), None)
    assert lower is not None and lower[0] == state
    assert upstream_reports.decision(issue(*comments, labels=("Upstream", spelling)), None) == lower


def window(labels: tuple[str, ...], bypass: tuple[str, ...] = ()) -> WindowRead:
    moment = dt.datetime(2026, 11, 16, 9, 0, tzinfo=dt.UTC)
    return WindowRead(WindowNow("UTC", False, moment, moment), labels, bypass)


def test_s151_12_the_land_window_holds_a_pr_labelled_in_another_case() -> None:
    held = window(("rollout:high",), ("full-ci",))
    assert held.held(("Rollout:High", "docs")) == ("rollout:high",)  # the config's spelling, as it printed
    assert held.held(("ROLLOUT:HIGH",)) == ("rollout:high",)
    assert held.held(("Rollout:High", "Full-CI")) == ()
    assert held.held(("docs",)) == ()
    now = dt.datetime(2026, 11, 16, 8, 0, tzinfo=dt.UTC)
    [line] = queued(held.now, held.held(("Rollout:High",)), now)
    assert line.text == "held by the land window (rollout:high); opens 2026-11-16 09:00 UTC"


def test_s151_12_the_gate_reads_an_issues_labels_case_blind() -> None:
    labels = label_names({"labels": {"nodes": [{"name": "Needs-Decision"}]}}, "#12")
    assert "needs-decision" in labels
    assert labels.names == ("Needs-Decision",)
    assert not label_names({}, "#12")


class FakeGh:
    """Answers `gh label list` with the repo's labels and records every call"""

    def __init__(self, names: list[str]) -> None:
        self.names = names
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> str:
        self.calls.append(cmd)
        return json.dumps([{"name": n} for n in self.names]) if cmd[1:3] == ["label", "list"] else ""


def test_s151_13_setup_counts_needs_decision_in_another_case_as_there_and_creates_none() -> None:
    wanted = {name: ("ededed", "d") for name in ("postponed", "needs-decision", "upstream")}
    gh = FakeGh(["Needs-Decision", "Postponed", "bug"])
    have = setup.existing_labels("me/demo", gh)
    assert have.names == ("Needs-Decision", "Postponed", "bug")
    missing = setup.missing_labels(wanted, have)
    assert missing == ["upstream"]
    setup.create_labels("me/demo", wanted, missing, ["gh"], gh)
    created = [call[3] for call in gh.calls if call[1:3] == ["label", "create"]]
    assert created == ["upstream"]
    assert setup.labels_row(setup.missing_labels(wanted, model.Labels.of(["NEEDS-DECISION"])), wanted).detail == (
        "postponed, upstream"
    )
