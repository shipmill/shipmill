"""#4035 (D-96): under land = "propose", a shipmill-ready pull request whose base is the head branch of another
open pull request of the repo is stacked on it. Merging it would land it in that pull request's branch, so the
watch's `to_merge`, `status` and `items show` never give it to the maintainer to merge: it waits on the other one.
Retargeted to the default branch, it is the maintainer's to merge again. One based on a branch no open pull request
has as its head, a release branch, stays the maintainer's, and the step names the branch it merges into."""

import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import items_show
from shipmill.domain.author import Association, Author
from shipmill.domain.gate.status_report import On, StepAction
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items import item as items_item
from shipmill.domain.items import item_rules, label
from shipmill.domain.items.graph import EdgeType
from shipmill.domain.items.item import ItemFacts, MergeState
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.walk import GateRecord
from shipmill.domain.reference import ItemRef
from shipmill.ops import item_answer
from shipmill.ops.status_report import MERGE_READ, Pull, report
from shipmill.store.answers import ANSWER_AGE
from shipmill.store.cache import Cache

from . import triage_rules
from . import watch_out as watch
from .test_s158_item_cache import HEAD_A, LOCAL, T0, Clock, Forge, iso
from .test_s158_triage_facts import BOT
from .test_status_picture import REPO, SHA, facts

FIRST, SECOND = 21, 22
READY = "shipmill-ready"


def listed(number: int, head: str, base: str, *, fork: bool = False) -> dict[str, Any]:
    """An open, green pull request labelled shipmill-ready, as the watch's gh pr list reads it"""
    return {
        "number": number,
        "isDraft": False,
        "isCrossRepository": fork,
        "labels": [{"name": READY}],
        "headRefOid": SHA,
        "assignees": [],
        "author": {"login": "amy"},
        "depends": [],
        "headRefName": head,
        "baseRefName": base,
    }


def parked(prs: list[dict[str, Any]], **given: Any) -> WatchRow:
    """The watch's PRS_PARKED row under land = "propose\""""
    rows = watch.intake(REPO, 0, "", prs, lambda n: [], land="propose", **given)
    return next(r for r in rows if r.state == "PRS_PARKED")


STACKED = [listed(FIRST, "feature-a", "main"), listed(SECOND, "feature-b", "feature-a")]
RETARGETED = [listed(FIRST, "feature-a", "main"), listed(SECOND, "feature-b", "main")]


def test_4035_the_watch_gives_only_the_stacks_base_to_merge_and_the_other_waits_on_it() -> None:
    row = parked(STACKED)
    assert row.to_merge == (FIRST,)
    assert row.waits == ((SECOND, (f"{REPO}#{FIRST}",)),)
    assert row.detail == f"TO_MERGE #{FIRST}; WAITS_ON #{SECOND} ({REPO}#{FIRST})"


def test_4035_retargeted_to_the_default_branch_the_watch_gives_both_to_merge() -> None:
    row = parked(RETARGETED)
    assert (row.to_merge, row.waits) == ((FIRST, SECOND), ())


def test_4035_a_forks_head_or_a_closed_pull_requests_branch_stacks_nothing() -> None:
    fork = [listed(FIRST, "feature-a", "main", fork=True), listed(SECOND, "feature-b", "feature-a")]
    assert parked(fork).to_merge == (FIRST, SECOND)
    closed = [listed(SECOND, "feature-b", "feature-a")]  # the pull request of feature-a is no longer open
    assert parked(closed).to_merge == (SECOND,)


def test_4035_a_pull_request_based_on_the_default_branch_is_stacked_on_nothing() -> None:
    """A pull request of the repo whose head is the default branch, such as one syncing it into a release
    branch, holds none based on the default branch"""
    prs = [listed(FIRST, "main", "release"), listed(SECOND, "feature-b", "main")]
    assert parked(prs, default="main").to_merge == (FIRST, SECOND)


def pulls_of(prs: list[dict[str, Any]]) -> list[Pull]:
    return [Pull(p["number"], False, MergeState.CLEAN, p["baseRefName"], True, branch=p["headRefName"]) for p in prs]


def test_4035_status_gives_only_the_stacks_base_to_merge_and_the_other_waits_on_it() -> None:
    found = report(facts(parked(STACKED), pulls=pulls_of(STACKED)))
    yours = {s.ref.number: s for s in found.waits_on_you.items if s.ref is not None}
    assert set(yours) == {FIRST}
    assert (yours[FIRST].action, yours[FIRST].step, yours[FIRST].frees) == (StepAction.MERGE, MERGE_READ, 1)
    theirs = {w.ref.number: w for w in found.waits_on_others.items}
    assert (theirs[SECOND].on, theirs[SECOND].waits_for) == (On.ITEM, f"{REPO}#{FIRST}")


def test_4035_retargeted_status_gives_both_to_merge() -> None:
    found = report(facts(parked(RETARGETED), pulls=pulls_of(RETARGETED)))
    yours = {s.ref.number: s.step for s in found.waits_on_you.items if s.ref is not None}
    assert yours == {FIRST: MERGE_READ, SECOND: MERGE_READ}
    assert not found.waits_on_others.items


def test_4035_a_pull_request_into_another_branch_names_the_branch_it_merges_into() -> None:
    prs = [listed(FIRST, "fix-a", "release/1.x")]
    found = report(facts(parked(prs), pulls=pulls_of(prs)))
    steps = [(s.ref, s.step) for s in found.waits_on_you.items if s.ref is not None]
    assert steps == [(ItemRef(REPO, FIRST), "merge it into release/1.x once you have read it")]


# -- items show


WIDGET = "acme/widget"
NOW = T0 + dt.timedelta(minutes=4)
DAY = dt.timedelta(days=1)
OWNER = Author("amy", Association.OWNER)


def ready(number: int, base: str) -> ItemFacts:
    """An open, green pull request of amy's labelled shipmill-ready; the fake forge lists its head as
    branch-<number>"""
    head = items_item.PullFacts(HEAD_A, base, False, MergeState.CLEAN, items_item.Rollup.SUCCESS)
    return ItemFacts(
        ItemRef(WIDGET, number),
        Kind.PULL,
        title=f"pull {number}",
        updated_at=iso(T0),
        pull=head,
        labels=label.Labels.of([READY]),
        author=OWNER,
    )


@pytest.fixture
def cache(tmp_path: Path) -> Iterator[Cache]:
    forge = Forge()
    forge.put(ready(FIRST, "main"))
    forge.put(ready(SECOND, f"branch-{FIRST}"))
    found = Cache(tmp_path / "shipmill", forge, Clock(), listed_mounts=LOCAL)
    yield found
    found.close()


def shown(cache: Cache, number: int) -> Any:
    rules = item_rules.TriageRules(item_rules.Setup(bot_login=BOT), triage_rules.Answers(), DAY, "propose")
    rules = rules.stacked_by(items_show.open_heads(cache.refresh))  # as `items show` sets its rules
    return item_answer.answer(
        cache,
        ItemRef(WIDGET, number),
        GateRecord(),
        rules,
        NOW,
        DAY,
        start_of=lambda derivation: lambda facts: None,
        listed=cache.refresh,
        later=ANSWER_AGE,
        open_age=DAY,
    )


def test_4035_items_show_gives_only_the_stacks_base_to_merge_and_the_other_waits_on_it(cache: Cache) -> None:
    for root in (FIRST, SECOND):
        graph = shown(cache, root)
        first, second = ItemRef(WIDGET, FIRST), ItemRef(WIDGET, SECOND)
        assert graph.nodes[first].state == "PRS_PARKED TO_MERGE", root
        assert graph.nodes[second].state == "PRS_PARKED WAITS_ON", root
        assert [(e.src, e.dst, e.type) for e in graph.edges] == [(second, first, EdgeType.WAITS_ON)], root


def test_4035_retargeted_items_show_gives_both_to_merge(tmp_path: Path) -> None:
    forge = Forge()
    forge.put(ready(FIRST, "main"))
    forge.put(ready(SECOND, "main"))
    with_cache = Cache(tmp_path / "shipmill", forge, Clock(), listed_mounts=LOCAL)
    try:
        for root in (FIRST, SECOND):
            graph = shown(with_cache, root)
            assert graph.nodes[ItemRef(WIDGET, root)].state == "PRS_PARKED TO_MERGE", root
            assert graph.edges == (), root
    finally:
        with_cache.close()
