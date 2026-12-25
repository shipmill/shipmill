"""Spec 022, #400: triage_state.py reports a build issue outside its feature issue's milestone"""

import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.items import triage_rows, triage_text
from shipmill.forge import triage_answers, triage_queries
from shipmill.state import triage as triage_state

from . import triage_rules, verdicts
from .given import some
from .in_process import gh_answering, triage_run
from .test_triage_state import comment, first_page, open_issue

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
REPO = ("o", "r")
TRIAGED = comment(verdicts.verdict("implement"))


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


def build(own: str | None, goal: str | None, parent_repo: str = "o/r", parent: bool = True) -> dict[str, Any]:
    """Build issue #7, triaged implement, in milestone ``own``, under feature issue #3 in ``goal``"""
    item = open_issue(7, [TRIAGED])
    item["milestone"] = {"title": own} if own is not None else None
    if parent:
        milestone = {"title": goal} if goal is not None else None
        item["parent"] = {"number": 3, "repository": {"nameWithOwner": parent_repo}, "milestone": milestone}
    else:
        item["parent"] = None
    return item


def classify(item: dict[str, Any]) -> tuple[str, str]:
    found: tuple[str, str] = triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO)
    return found


@pytest.mark.parametrize(
    ("own", "note"),
    [
        (None, "parent #3 is in milestone 1.5.0, this is in no milestone"),
        ("1.6.0", "parent #3 is in milestone 1.5.0, this is in milestone 1.6.0"),
    ],
)
def test_s022_12_a_build_issue_outside_its_parents_milestone_reads_off_milestone(own: str | None, note: str) -> None:
    assert classify(build(own, "1.5.0")) == ("OFF_MILESTONE", note)
    assert "OFF_MILESTONE" in triage_rows.ACTION  # the script exits 1 on it


@pytest.mark.parametrize(
    "item",
    [
        build("1.5.0", "1.5.0"),  # already in it
        build(None, None),  # the parent has no milestone
        build("1.6.0", None),
        build(None, None, parent=False),  # no parent at all
        build(None, "1.5.0", parent_repo="other/lib"),  # another repo's milestones aren't this one's
    ],
)
def test_s022_12_one_in_the_milestone_or_whose_parent_has_none_reads_its_usual_state(item: dict[str, Any]) -> None:
    assert classify(item)[0] == "NEEDS_PR"


def test_s022_12_the_parent_repo_compares_without_case() -> None:
    assert classify(build(None, "1.5.0", parent_repo="O/R"))[0] == "OFF_MILESTONE"


def test_s022_12_an_issue_fetched_without_milestone_fields_reads_its_usual_state() -> None:
    assert classify(open_issue(7, [TRIAGED]))[0] == "NEEDS_PR"


def test_s022_12_it_is_read_before_the_other_states_but_after_the_gates() -> None:
    item = build(None, "1.5.0")
    item["timelineItems"]["nodes"] = [{"willCloseTarget": True, "source": {"number": 8, "state": "OPEN"}}]
    assert classify(item)[0] == "OFF_MILESTONE"  # not IN_PROGRESS: one edit, then its usual state
    item["labels"]["nodes"] = [{"name": "needs-decision"}]
    assert some(triage_text.gated(item, None, False))[0] == "NEEDS_DECISION"


def test_s022_12_the_parent_and_milestone_come_in_the_existing_queries() -> None:
    # one query asks for every open issue's parent and milestone, never a call per issue
    for query in (triage_queries.QUERY, triage_queries.OPEN_PAGE):
        assert "milestone { title }" in query
        # STALE_HANDOFF's state and closedAt (#1313) join the same field, no query of their own
        assert "parent { number state closedAt repository { nameWithOwner } milestone { title } }" in query
    # a forge without sub-issues has no parent field either: the text query asks for neither
    for query in (triage_queries.TEXT_QUERY, triage_queries.TEXT_OPEN_PAGE):
        assert "parent" not in query and "milestone { title }" in query
    error = {"extensions": {"code": "undefinedField", "fieldName": "parent"}, "message": "undefined"}
    assert triage_answers.native_refused({"errors": [error]}) is not None


def test_s022_12_the_script_reports_off_milestone_and_exits_1(tmp_path: Path) -> None:
    page = json.dumps({"data": {"repository": first_page([build(None, "1.5.0")])}})
    # a checkout without docs/product.md: spec 111's reads stay off
    proc = triage_run(tmp_path, gh_answering(lambda args: page), "o/r", "--json")
    assert proc.returncode == 1, proc.stderr
    assert [json.loads(line) for line in proc.stdout.splitlines()] == [
        {
            "number": 7,
            "state": "OFF_MILESTONE",
            "title": "issue 7",
            "note": "parent #3 is in milestone 1.5.0, this is in no milestone",
            "tier": 6,  # spec 127: its state's row
            "place": 12,
            "holder": "agent",
            "step": "triage",
        }
    ]


def test_s022_12_an_off_milestone_issue_with_an_open_pr_still_counts_against_the_wip_limit(tmp_path: Path) -> None:
    # OFF_MILESTONE hides IN_PROGRESS; the room under --wip must not grow while it does
    item = build(None, "1.5.0")
    item["timelineItems"]["nodes"] = [{"willCloseTarget": True, "source": {"number": 8, "state": "OPEN"}}]
    page = json.dumps({"data": {"repository": first_page([item])}})
    # a checkout without docs/product.md: spec 111's reads stay off
    proc = triage_run(tmp_path, gh_answering(lambda args: page), "o/r", "--json", "--wip", "1")
    assert proc.returncode == 1, proc.stderr
    lines = [json.loads(line) for line in proc.stdout.splitlines()]
    assert lines[0]["state"] == "OFF_MILESTONE"
    assert lines[-1] == {"wip": 1, "in_progress": 1, "room": 0, "ready": []}
