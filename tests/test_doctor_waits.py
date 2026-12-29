"""Spec 126: doctor warns on each open item labelled blocked, the deprecated reading (S-126-16)"""

from shipmill import cli_command
from shipmill.commands._doctor.row import Row
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.repo_labels import LabelledItems
from shipmill.forge.doctor_hub import LABELLED_LIMIT
from shipmill.policy.table import CONFIG_PATH

from . import triage_rules
from .conftest import FakeGitHub, Repo
from .doctoring import a_row, blocked_label_checks, doctor

AGENTS = '\n[agents]\nprompt = "/t"\n'


def rows(repo: Repo, github: FakeGitHub | None = None) -> list[Row]:
    return [c for c in doctor(repo.root, github or repo.github) if c.name in ("text-wait", "blocked")]


def agents(repo: Repo) -> None:
    repo.write(str(CONFIG_PATH), repo.read(str(CONFIG_PATH)) + AGENTS)


def test_s126_16_no_row_without_agents_or_gh(repo: Repo) -> None:
    repo.github.labelled["blocked"] = (8,)
    assert rows(repo) == []  # D-9: no [agents], nothing reads the label
    agents(repo)
    assert [c for c in doctor(repo.root, None) if c.name == "blocked"] == []


class Unreadable(FakeGitHub):
    def open_labelled(self, label: str) -> LabelledItems:
        raise ShipmillError("gh api search/issues failed: HTTP 502")


def test_s126_16_a_failed_read_warns() -> None:
    detail = "can't read the open items labelled blocked: gh api search/issues failed: HTTP 502"
    assert blocked_label_checks(Unreadable()) == [a_row("WARN", "blocked", detail)]


def test_s126_16_warns_on_each_open_item_labelled_blocked_naming_it_and_shipmill_link(repo: Repo) -> None:
    agents(repo)
    repo.github.labelled["blocked"] = tuple(range(1, LABELLED_LIMIT + 2))
    found = rows(repo)
    assert found[0] == a_row(
        "WARN",
        "blocked",
        "#1 carries the blocked label, a deprecated way to mark a hold (D-249, spec 126):"
        f" link the wait with `{cli_command()} link #1 --blocked-by <owner/repo#M>`, then remove the label",
    )
    assert len(found) == LABELLED_LIMIT + 1
    assert found[-1] == a_row("WARN", "blocked", "1 more open items carry the blocked label, not read")


# proves: S-126-16, S-173-34
def test_s126_16_silent_when_no_item_is_labelled_blocked(repo: Repo) -> None:
    agents(repo)
    repo.github.labelled["text-wait"] = (7,)
    assert rows(repo) == []
    assert "text-wait" not in repo.github.labelled_reads


def test_s126_16_triage_state_still_reads_the_blocked_label_as_blocked() -> None:
    member = {"author": {"__typename": "User", "login": "ana"}, "authorAssociation": "MEMBER"}
    verdict = {"createdAt": "2026-12-01T10:00:00Z", "body": "Triage: **implement**.", **member}
    item = {
        "number": 7,
        "body": "",
        "labels": {"nodes": [{"name": "blocked"}]},
        "comments": {"nodes": [verdict]},
        "timelineItems": {"nodes": []},
    }
    assert triage_rules.classify_open(item, "Triage:", "postponed", {}, None, ("o", "r"))[:2] == (
        "BLOCKED",
        "labelled blocked",
    )
