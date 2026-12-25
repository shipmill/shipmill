"""Spec 169 slice 7 (S-169-18): the triage read derives its lines in `domain` and reads GitHub in
`forge`, and prints what it printed, save an issue a waits-on comment holds with no `text-wait`
label. `state/triage.py` keeps the command and each name its importers use."""

import datetime as dt
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from shipmill import item_rules, model
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import closed_rules, triage_context, triage_patch, triage_rows, triage_text
from shipmill.forge import triage_facts, triage_queries, triage_reads
from shipmill.state import triage

from . import tag_reads, threads
from .test_s158_triage_context import project, started_check
from .test_s158_triage_facts import NODES as FACTS_NODES
from .test_s158_triage_facts import checkout, issue, run_in_checkout, said
from .test_s158_triage_holds import ISSUES, STATES, classify, facts_holds, held, wait
from .test_triage_state import commit_closed

REPO = ("o", "r")
BOT = "shipmill-app[bot]"
T0 = dt.datetime(2026, 12, 15, 12, 0, tzinfo=dt.UTC)


def labelled(node: dict[str, Any], *names: str) -> dict[str, Any]:
    return {**node, "labels": {**node["labels"], "nodes": [*node["labels"]["nodes"], *({"name": n} for n in names)]}}


@pytest.mark.parametrize(
    ("name", "home"),
    [
        ("closed_comments_due", closed_rules),
        ("projects_of", triage_context),
        ("plan_reread", triage_patch),
        ("wip_room", triage_rows),
        ("gated", triage_text),
        ("QUERY", triage_queries),
        ("read_states", triage_reads),
        ("ReadItems", triage_facts),
    ],
)
def test_s169_18_the_rules_are_domains_and_the_reads_forges(name: str, home: Any) -> None:
    assert getattr(triage, name) is getattr(home, name)


@pytest.mark.parametrize("bot", [None, BOT])
@pytest.mark.parametrize("labels", [(), ("text-wait",)])
@pytest.mark.parametrize(
    ("on", "found"),
    [
        ("o/r#9", ("BLOCKED", "o/r#9:open")),
        ("o/r#8", ("BLOCKED", "o/r#8:open")),  # a pull request
        ("x/lib#6", ("BLOCKED", "x/lib#6:open")),
        ("o/r#4", ("UNBLOCKED", "o/r#4:closed")),
    ],
)
def test_s169_18_the_apps_waits_on_comment_holds_its_issue_with_and_without_the_label(
    on: str, found: tuple[str, str], labels: tuple[str, ...], bot: str | None
) -> None:
    """HOLD_UNLINKED no longer: the comment is the record. With no --bot-login the App's verdict
    counts for nothing (D-16), so the issue reads NEW"""
    assert {("o", "r", 9), ("o", "r", 4)} <= ISSUES and ("o", "r", 8) in STATES
    node = labelled(held(said(wait(on), minute=1)), *labels)
    facts = triage.issue_facts(node, REPO, bot_login=bot)
    assert classify(node, bot, facts_holds(facts, node, bot)) == classify(node, bot) == (found if bot else ("NEW", ""))


def test_s169_18_a_hold_no_pair_records_still_asks_for_its_link() -> None:
    spoken = [("o", "r", 9)]
    assert item_rules.unlinked_of(spoken, REPO, [], {}, {("o", "r", 9): "OPEN"}, ISSUES, None) == spoken


@pytest.mark.parametrize("labels", [(), ("text-wait",)])
def test_s169_18_the_read_asks_the_state_of_an_item_a_comment_alone_names(labels: tuple[str, ...]) -> None:
    """A project's check waiting on #5 by an unlabelled comment read BLOCKED on `#5:?`, whatever #5's
    state: the read never asked it"""
    issues = project(parts=(), inner=(), foreign=False)
    issues[1] = labelled(started_check(said(wait("o/r#5"), minute=1))[0], *labels)
    facts = {int(i["number"]): triage_facts.readable_facts(i, REPO, BOT) for i in issues}
    read = triage_rows.OpenRead(
        REPO,
        issues,
        facts,
        triage_facts.ReadItems(issues, facts, REPO, T0),
        lambda node: triage_facts.RelationNodes(node, T0),
        item_rules.Setup(bot_login=BOT),
        T0,
    )
    assert ("o", "r", 5) in read.named()


@pytest.mark.parametrize("number", [0, -3, "12", True])
def test_3108_a_comment_whose_id_is_refused_holds_its_issue_unread(tmp_path: Path, number: object) -> None:
    """The read goes on: the comment's issue alone reads UNREAD, the other one as before"""
    bad = issue({**said("Looks right"), "databaseId": number}, number=1)
    assert triage.readable_facts(bad, REPO) is None
    top = checkout(tmp_path / "clone")
    nodes = [bad, {**FACTS_NODES["asked"], "number": 2}]
    proc = run_in_checkout(top, nodes, "--bot-login", BOT, "--trusted-only", "--role", "maintainer=amy")
    assert proc.returncode in (0, 1) and "Traceback" not in proc.stderr, proc.stderr
    printed = {line["number"]: (line["state"], line["note"]) for line in map(json.loads, proc.stdout.splitlines())}
    assert printed == {
        1: (model.UNREAD, item_rules.REFUSED_UNREAD),
        2: ("NEEDS_DECISION", "waits on a reply"),
    }, proc.stderr


@pytest.mark.parametrize(
    ("message", "closes"),
    [
        ("Fixes #424", True),
        ("Fixes #0424", True),  # the title and the gate read 424 too (S-169-11)
        ("Recorded as D-14. Closes #424.", False),
        ("Fixes #4240", False),
    ],
)
def test_s169_18_a_commit_closes_by_the_line_reading_of_domain_closing(message: str, closes: bool) -> None:
    item = commit_closed()
    item["timelineItems"]["nodes"][0]["closer"]["message"] = message
    found = triage.classify_closed(item, "release-blocker")
    assert (found is None) is closes, found


def test_s169_18_the_first_querys_tags_are_asked_once() -> None:
    asked: list[object] = []

    def run(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        asked.append(variables.get("cursor"))
        older = {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": []}
        return {"data": {"repository": {"tags": older}}}

    def no_call(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise AssertionError(cmd)

    held_page = {
        "pageInfo": {"hasPreviousPage": True, "startCursor": "c0"},
        "nodes": [{"name": "v1.0.0", "target": {"committedDate": "2026-10-01T10:00:00Z"}}],
    }
    revisits = tag_reads.revisits(held_page, run, no_call)
    assert revisits.stable()[1] == "v1.0.0" and asked == []
    assert revisits.base(dt.datetime(2026, 9, 1, tzinfo=dt.UTC)) is None and asked == ["c0"]


def test_s169_18_forge_raises_and_the_read_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    def refused(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        return {"errors": [{"message": "no"}]}

    said_no = 'GitHub GraphQL errors: [{"message": "no"}]'
    with pytest.raises(ShipmillError) as raised:
        triage_reads.declined(refused, "o/r")
    assert str(raised.value) == said_no
    direction = triage.DirectionIds(lambda: '{"goals": [], "non_goals": []}')
    with pytest.raises(SystemExit) as exited:
        triage.declined_rows("o/r", "Triage:", BOT, direction, run=refused)
    assert exited.value.code == 2 and capsys.readouterr().err == f"error: {said_no}\n"


def test_s169_18_a_waits_on_turn_holds_nothing() -> None:
    node = held(said(threads.waits_on("o/r#9", turn=True, repo="o/r"), minute=1))
    assert classify(node, BOT) == ("NEEDS_PR", "")
