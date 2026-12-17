"""Spec 126: doctor lists the open issues labelled text-wait in an OK row (S-126-15), and warns
on each open item labelled blocked, the deprecated reading (S-126-16)"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import cli_command
from shipmill.config import CONFIG_PATH
from shipmill.doctor import Check, doctor, label_wait_checks
from shipmill.errors import ReleaseError
from shipmill.label_waits import QUERY, LabelWaits, TextWait, parse
from shipmill.model import ItemRef

from . import items
from .conftest import FakeGitHub, Repo

AGENTS = '\n[agents]\nprompt = "/t"\n'
TRIAGE_STATE = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
CROSS = ItemRef("other/lib", 7)  # a link the forge refused, recorded where only shipmill writes (S-160-23)


def rows(repo: Repo, github: FakeGitHub | None = None) -> list[Check]:
    return [c for c in doctor(repo.root, github or repo.github) if c.name in ("text-wait", "blocked")]


def agents(repo: Repo) -> None:
    repo.write(str(CONFIG_PATH), repo.read(str(CONFIG_PATH)) + AGENTS)


def test_s126_15_no_issue_labelled_reads_text_wait_none(repo: Repo) -> None:
    agents(repo)
    assert rows(repo) == [Check("PASS", "text-wait", "none")]
    assert repo.github.waits_reads == 1  # one query for both labels


def test_s126_15_each_issue_with_the_items_its_unrecorded_records_name_in_one_ok_row(repo: Repo) -> None:
    agents(repo)
    named = (ItemRef("o/demo", 5), CROSS, ItemRef("o/demo", 9), ItemRef("o/demo", 11))
    repo.github.waits = LabelWaits(
        "o/demo",
        (
            TextWait(14, (), frozenset()),  # no record left: the label is stale
            TextWait(12, named, frozenset({("o/demo", 5), ("o/demo", 9)})),  # #5 and #9 are relations
        ),
        2,
    )
    assert rows(repo) == [Check("PASS", "text-wait", "#12 on other/lib#7, #11; #14 names no item")]


def test_s126_15_the_row_says_how_many_it_did_not_read(repo: Repo) -> None:
    agents(repo)
    repo.github.waits = LabelWaits("o/demo", (TextWait(3, (CROSS,), frozenset()),), 101)
    assert rows(repo) == [Check("PASS", "text-wait", "#3 on other/lib#7; 100 more not read")]


def test_s126_15_no_row_without_agents_or_gh(repo: Repo) -> None:
    assert rows(repo) == []  # D-9: no [agents], nothing reads the labels
    assert repo.github.waits_reads == 0
    agents(repo)
    assert [c for c in doctor(repo.root, None) if c.name in ("text-wait", "blocked")] == []


class Unreadable(FakeGitHub):
    def label_waits(self, bot_login: str | None = None) -> LabelWaits:
        raise ReleaseError("gh api graphql failed: HTTP 502")


def test_s126_15_a_failed_read_warns() -> None:
    detail = "can't read the issues labelled text-wait or blocked: gh api graphql failed: HTTP 502"
    assert label_wait_checks(Unreadable()) == [Check("WARN", "text-wait", detail)]


def test_s126_16_warns_on_each_open_item_labelled_blocked_naming_it_and_shipmill_link(repo: Repo) -> None:
    agents(repo)
    repo.github.waits = LabelWaits("o/demo", blocked_issues=(8,), blocked_pulls=(4,), blocked_total=3)
    found = rows(repo)
    assert found[0] == Check("PASS", "text-wait", "none")
    link = f"{cli_command()} link"
    assert found[1:] == [
        Check(
            "WARN",
            "blocked",
            "pull request #4 carries the blocked label, a deprecated way to mark a hold (D-63, spec 126):"
            f" link the wait with `{link} #4 --blocked-by <owner/repo#M>`, then remove the label",
        ),
        Check(
            "WARN",
            "blocked",
            "issue #8 carries the blocked label, a deprecated way to mark a hold (D-63, spec 126):"
            f" link the wait with `{link} #8 --blocked-by <owner/repo#M>`, then remove the label",
        ),
        Check("WARN", "blocked", "1 more open items carry the blocked label, not read"),
    ]


def test_s126_16_silent_when_no_item_is_labelled_blocked(repo: Repo) -> None:
    agents(repo)
    assert [c for c in rows(repo) if c.name == "blocked"] == []


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    spec = importlib.util.spec_from_file_location("triage_state", TRIAGE_STATE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_s126_16_triage_state_still_reads_the_blocked_label_as_blocked(ts: ModuleType) -> None:
    member = {"author": {"__typename": "User", "login": "ana"}, "authorAssociation": "MEMBER"}
    verdict = {"createdAt": "2026-12-01T10:00:00Z", "body": "Triage: **implement**.", **member}
    item = {
        "number": 7,
        "body": "",
        "labels": {"nodes": [{"name": "blocked"}]},
        "comments": {"nodes": [verdict]},
        "timelineItems": {"nodes": []},
    }
    assert ts.classify_open(item, "Triage:", "postponed", {}, None, ("o", "r"))[:2] == ("BLOCKED", "labelled blocked")


def answer(waits: list[object], issues: list[object], pulls: list[object], total: int | None = None) -> object:
    def connection(nodes: list[object]) -> dict[str, object]:
        return {"totalCount": len(nodes) if total is None else total, "nodes": nodes}

    repository = {
        "nameWithOwner": "o/demo",
        "waits": connection(waits),
        "blockedIssues": connection(issues),
        "blockedPulls": connection(pulls),
    }
    return {"data": {"repository": repository}}


def test_s126_15_one_query_reads_both_labels_and_their_answer_parses() -> None:
    assert 'labels: ["text-wait"]' in QUERY and QUERY.count('labels: ["blocked"]') == 2
    relation = {"number": 5, "repository": {"nameWithOwner": "O/Demo"}}
    author = {"author": {"__typename": "Bot", "login": "shipmill-o"}, "authorAssociation": "NONE"}
    times: dict[str, object] = {"createdAt": "2026-01-01T00:00:00Z", "lastEditedAt": None, "comments": {"nodes": []}}
    body = items.body("Why.", depends=("other/lib#7",), repo="o/demo")
    wait = {"number": 12, "body": body, **author, **times, "blockedBy": {"nodes": [relation]}}
    found = parse(answer([wait], [{"number": 8}], [{"number": 4}]))
    assert found == LabelWaits("o/demo", (TextWait(12, (CROSS,), frozenset({("o/demo", 5)})),), 1, (8,), (4,), 2)


@pytest.mark.parametrize(
    "bad",
    [
        {"data": {}},
        answer([{"number": 12, "blockedBy": {"nodes": []}, "comments": {"nodes": []}}], [], []),  # no body
        answer([{"number": 12, "body": "", "blockedBy": {"nodes": []}}], [], []),  # no comments
        answer([], [{"number": 0}], []),
        answer([], [{"number": 1}], [], total=0),  # fewer counted than read
    ],
)
def test_s126_15_a_malformed_answer_is_refused(bad: object) -> None:
    with pytest.raises(ReleaseError, match="the labelled waits can't be read"):
        parse(bad)
