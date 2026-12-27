"""S-106-30 (#1823): a started project reads alike everywhere, as triage_state.py reads it since
S-106-29. chains.py's walk never holds the head on its own check issue, the gate's walk reads the
check issue waiting on the head's work and the head on its due check, and
`intake_state.py --projects` reads a head whose work is done closing, its linked pull requests
read for it; without gh or the network"""

import datetime as dt
import re
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import project_rows
from shipmill.domain.items.item_links import local_holds, waiters
from shipmill.forge import intake_queries, product_counts
from shipmill.model import ItemRef

from . import items, threads
from .given import some
from .test_chains_show import Forge, forge, shown
from .test_chains_show import ch as ch
from .test_intake_projects import BOT, CHECK, Gh, check, head, read, sub
from .test_status_picture import REPO

__all__ = ["forge"]

MERGED_AT = "2026-11-26T10:00:00Z"


def state(node: dict[str, Any]) -> str:
    """The state a head reads; it is a head"""
    found = read(node)
    assert found is not None
    return found[0]


def linked(pr: int, state: str, part: str | None = "#7", rest: str = "", updated: str = MERGED_AT) -> dict[str, Any]:
    """A same-repo pull request linked to head #7, as intake's WORK reads it: shipmill's own body
    building part of ``part`` by its `item part_of=` pair, none when None (spec 160 E1: a `Part of`
    line links nothing)"""
    merged = MERGED_AT if state == "MERGED" else None
    return {
        "willCloseTarget": False,
        "isCrossRepository": False,
        "source": {
            "number": pr,
            "state": state,
            "title": "Build it",
            "body": items.body(rest) if part is None else items.part(part, rest),
            "mergedAt": merged,
            "updatedAt": updated,
        },
    }


def started(*prs: dict[str, Any], subs: tuple[dict[str, Any], ...] = (), more: bool = False) -> dict[str, Any]:
    """Head #7 with its open check issue #50, its parts subs, and the pull requests linked to it"""
    node = head(subs=(check(), *subs))
    node["prs"] = {"pageInfo": {"hasNextPage": more}, "nodes": list(prs)}
    return node


def served(references: int) -> dict[str, Any]:
    """Head #7 as GitHub gives it to the heads' own query with that many cross-references, the last its merged part"""
    found = re.search(r"prs: timelineItems\(.*?first: (\d+)\)", intake_queries.OPEN_HEADS)
    first = int(some(found)[1])
    events = [*(linked(n, "OPEN", part=None) for n in range(100, 99 + references)), linked(80, "MERGED")]
    return started(*events[:first], more=references > first)


# proves: S-106-29
def test_3737_a_head_with_up_to_100_cross_references_is_read_and_one_with_more_refused() -> None:
    for references in (50, 52, 100):
        assert state(served(references)) == "PROJECT_CLOSING"
    with pytest.raises(ShipmillError, match=r"project #7 has more than 100 cross-references"):
        read(served(101))


# -- intake_state.py --projects ---------------------------------------------------------------


def test_s106_30_a_head_with_no_parts_reads_closing_once_its_part_of_pr_merged() -> None:
    assert read(started()) == ("PROJECT_ACTIVE", "no part filed")
    building = some(project_rows.project_row(started(linked(80, "OPEN")), BOT))
    assert (building.state, building.note, building.counted) == ("PROJECT_ACTIVE", "no part filed, a PR open", True)
    done = some(project_rows.project_row(started(linked(80, "MERGED")), BOT))
    assert (done.state, done.note, done.counted) == ("PROJECT_CLOSING", "no cleanup listed", False)
    # another pull request of the head still open: its work isn't done
    assert read(started(linked(80, "MERGED"), linked(81, "OPEN"))) == (
        "PROJECT_ACTIVE",
        "no part filed, a PR open",
    )
    # a closed unmerged pull request is no work, and a mention that neither closes nor is Part of is none
    assert state(started(linked(80, "CLOSED"), linked(82, "MERGED", part=None, rest="See #7"))) == "PROJECT_ACTIVE"


def test_s106_30_a_head_with_parts_closes_once_they_closed_and_no_pr_of_its_is_open() -> None:
    assert state(started(subs=(sub(8, "CLOSED"),))) == "PROJECT_CLOSING"
    assert read(started(linked(80, "OPEN"), subs=(sub(8, "CLOSED"),))) == (
        "PROJECT_ACTIVE",
        "0 of 1 parts open, a PR open",
    )
    assert read(started(linked(80, "MERGED"), subs=(sub(8),))) == ("PROJECT_ACTIVE", "1 of 1 parts open")


def test_s106_30_a_reverted_pr_is_no_done_work_while_its_revert_stands() -> None:
    record = ((BOT, threads.reverted(80, 81)),)
    reverted = started(linked(80, "MERGED"))
    reverted["comments"] = head(comments=record)["comments"]
    assert read(reverted) == ("PROJECT_ACTIVE", "no part filed")
    # the same record by anyone else counts for nothing
    other = started(linked(80, "MERGED"))
    other["comments"] = head(comments=(("drive-by", record[0][1]),))["comments"]
    assert state(other) == "PROJECT_CLOSING"
    # the revert closed unmerged, read on the head: #80 counts again
    refused = started(linked(80, "MERGED"), linked(81, "CLOSED", rest="Revert #80"))
    refused["comments"] = reverted["comments"]
    assert state(refused) == "PROJECT_CLOSING"


def test_s106_30_a_head_read_without_its_prs_or_with_more_than_a_page() -> None:
    assert read(head(subs=(check(),))) == ("PROJECT_ACTIVE", "no part filed")  # a closed head's read
    with pytest.raises(ShipmillError):
        some(project_rows.project_row(started(linked(80, "MERGED"), more=True), BOT))
    assert "prs: timelineItems" in intake_queries.OPEN_HEADS and "prs: timelineItems" in product_counts.heads_query(
        ["o/a"]
    )
    assert "prs: timelineItems" not in intake_queries.CLOSED_HEADS


def test_s106_30_a_done_head_of_another_repo_counts_nothing() -> None:
    summed = check()
    del summed["subIssues"]
    summed["subIssuesSummary"] = {"total": 0, "completed": 0}
    done = head(5, (summed,))
    done["prs"] = {"pageInfo": {"hasNextPage": False}, "nodes": [linked(80, "MERGED", part="#5")]}
    building = head(6, (dict(summed),))
    building["prs"] = {"pageInfo": {"hasNextPage": False}, "nodes": [linked(81, "OPEN", part="#6")]}
    product = project_rows.Product("o/home", ("o/home", "o/api"), 3)
    assert some(product_counts.projects_active(product, [], Gh({"o/api": [done, building]}), BOT)).active == 1


def test_s106_30_a_pr_linked_to_the_head_moves_its_tree() -> None:
    later = "2026-12-20T10:00:00Z"
    node = started(linked(80, "OPEN", updated=later))
    assert project_rows.tree_updated(node, BOT) == dt.datetime(2026, 12, 20, 10, tzinfo=dt.UTC)
    # a pull request that only mentions the head, or one of another repo, is no work of its
    mention = started(linked(81, "OPEN", part=None, rest="See #7", updated=later))
    assert project_rows.tree_updated(mention, BOT) < dt.datetime(2026, 12, 20, 10, tzinfo=dt.UTC)
    foreign = linked(82, "OPEN", updated=later) | {"isCrossRepository": True}
    assert project_rows.tree_updated(started(foreign), BOT) < dt.datetime(2026, 12, 20, 10, tzinfo=dt.UTC)


# -- chains.py show ---------------------------------------------------------------------------


def project(forge: Forge, labels: tuple[str, ...] = ("project",), check_repo: str = "o/r") -> str:
    forge.issue("o/r#7", labels=list(labels), children=[f"{check_repo}#50"], blocking=["o/r#9"])
    forge.issue(f"{check_repo}#50", title="Check: the page shows the plan", body=CHECK, parent="o/r#7")
    forge.issue("o/r#9", blocked_by=["o/r#7"])
    forge.configs = {"o/r": None, "o/x": None}
    return f"{check_repo}#50"


def test_s106_30_the_walk_never_holds_a_started_head_on_its_check(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    check_ref = project(forge)
    _, rows = shown(ch, forge, capsys, "o/r#7")
    by = {r["ref"]: r for r in rows}
    assert (by["o/r#7"]["holds"], by["o/r#7"]["state"]) == ([], "READY")
    assert check_ref not in by  # the check issue is in no chain of its head's
    _, rows = shown(ch, forge, capsys, check_ref)
    assert [(r["ref"], r["waited_on_by"]) for r in rows] == [(check_ref, [])]


@pytest.mark.parametrize(("labels", "check_repo"), [(("project", "held"), "o/r"), (("project",), "o/x"), ((), "o/r")])
def test_s106_30_a_held_head_another_repos_check_or_no_project_reads_as_before(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str], labels: tuple[str, ...], check_repo: str
) -> None:
    check_ref = project(forge, labels, check_repo)
    _, rows = shown(ch, forge, capsys, check_ref)
    by = {r["ref"]: r for r in rows}
    assert by["o/r#7"]["holds"] == [check_ref] and by["o/r#7"]["state"] == "BLOCKED"
    assert by[check_ref]["waited_on_by"] == ["o/r#7"]


# -- the walk's waiters (`shipmill status --item`, which printed them as blocks:, was dropped in #3048,
# see D-205) ---------------------------------------------------------------------------------------


def waiting_on(notes: list[tuple[int, str, str]], number: int) -> list[tuple[str, tuple[ItemRef, ...]]]:
    """The open issues this repo's triage_state.py notes hold on #number, as the walk reads them"""
    holds = local_holds(REPO, [(n, state, note, None) for n, state, note in notes])
    return [(str(w.ref), w.waits_on) for w in waiters(ItemRef(REPO, number), holds, lambda _: None)]


def test_s106_30_the_check_issue_waits_on_the_heads_work_not_the_head_on_it() -> None:
    waits = "project #7: check waits on its work (no part filed, a PR open)"
    notes = [(7, "IN_PROGRESS", "#80:open(part)"), (50, "BLOCKED", waits)]
    assert waiting_on(notes, 50) == []
    assert waiting_on(notes, 7) == [(f"{REPO}#50", (ItemRef(REPO, 7),))]


def test_s106_30_a_done_projects_head_waits_on_its_check() -> None:
    due = "project #7: check #50 due (no part filed, 1 PR merged)"
    notes = [(7, "BLOCKED", due), (50, "VERIFY_DUE", "project #7: run its ## Check")]
    assert waiting_on(notes, 7) == []
    assert waiting_on(notes, 50) == [(f"{REPO}#7", (ItemRef(REPO, 50),))]
