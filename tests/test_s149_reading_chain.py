"""Spec 149 (#2837): the walk's reading wraps the facts record, and one chain places every
reading's holder with spec 146's `placed` and `carrier`"""

import ast
import dataclasses
import datetime as dt
from pathlib import Path

import pytest

from shipmill import model
from shipmill.model import ClauseHold, Holder, Item, ItemFacts, ItemRef, Kind, Placement, Reading, Walk, chain
from shipmill.start import Clause

from . import source_tree

SRC = Path(model.__file__).parent
REPO = "acme/widget"
ISSUE, BLOCKER, PULL = 10, 11, 12
QUESTION = "NEEDS_DECISION: waits on the maintainer's answer"
# S-149-1's open item record is the walk's record: these are other reads' records, each named with
# its read, which the domain project folds in concept by concept (#2646)
OTHER_RECORDS = {
    ("answer", "Item"),  # an item as the answer reader reads its comments
    ("intake", "Item"),  # an issue or a discussion as intake counts it
    ("plans", "Item"),  # a work item of a goal's plan
    ("pool", "Item"),  # an item as the pool review's full read gives it
    ("product", "Item"),  # a goal, non-goal or quality bar line of docs/product.md
    ("chains", "Item"),  # an item of a chain as chains.py show reads it
    ("fleet", "Item"),  # one row of fleet.py queue, moved as it is (S-148-9)
    ("review_history", "Item"),  # an entry of a pull request's review history
    ("base_red", "Reading"),  # a default branch's CI runs as the base-red check reads them
    ("merge_checks", "Reading"),  # a CI job's commands as read from its workflow
}
WALK_VALUES = {"hand", "due", "running", "handed", "backoff", "idle", "claimed", "held", "observe", "waiting"}


def item(number: int, kind: Kind = Kind.ISSUE, *, waits_on: tuple[str, ...] = (), note: str | None = None) -> Item:
    facts = ItemFacts(ItemRef(REPO, number), kind, waits_on=tuple(ItemRef.parse(ref) for ref in waits_on))  # S-153-4
    return Item(
        facts=facts,
        holder=Holder.NOBODY,
        via=None,
        accept=None,
        why=f"#{number}'s condition",
        clears="",
        step=None,
        conditions=(),
        note=note,
    )


def blocked_behind_a_question(issue: Reading) -> list[Reading]:
    """An issue blocked by an issue whose pull request waits on the maintainer's answer"""
    return [
        issue,
        Reading(item(BLOCKER, waits_on=(f"{REPO}#{PULL}",)), own=Holder.AGENT, walk=Walk.WAITING, reason="IN_PROGRESS"),
        Reading(item(PULL, Kind.PULL), own=Holder.MAINTAINER, walk=Walk.WAITING, reason=QUESTION),
    ]


def test_s149_1_reading_holds_the_item_and_declares_none_of_its_fields() -> None:
    reading = {f.name for f in dataclasses.fields(Reading)}
    facts = {f.name for f in dataclasses.fields(Item)}
    assert reading >= {"item", "walk", "reason", "until", "session", "clause", "verdict", "verdict_error", "own"}
    assert not reading & facts, reading & facts
    # S-158-30: title and since are the facts' now, which the record holds as `facts`
    assert facts >= {"facts", "state", "note", "row", "tier"}
    assert {w.value for w in Walk} == WALK_VALUES


def test_s149_1_no_module_but_model_declares_an_item_record_or_a_walk_status_enum() -> None:
    # spec 166: Item is lifted into domain.item, Reading and Walk into domain.walk; model imports each back
    domain = source_tree.SRC / "domain"
    declared = {source_tree.SRC / "model.py", domain / "item.py", domain / "walk.py"}
    assert (model.Item.__module__, model.Reading.__module__) == ("shipmill.domain.item", "shipmill.domain.walk")
    for path in source_tree.files():
        if path in declared:
            continue
        for node in source_tree.nodes(path):
            if not isinstance(node, ast.ClassDef):
                continue
            if (path.stem, node.name) not in OTHER_RECORDS:
                assert node.name not in {"Item", "Reading", "Walk"}, (path.name, node.name)
            values = {
                s.value.value
                for s in node.body
                if isinstance(s, ast.Assign) and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str)
            }
            assert not values >= {"hand", "handed", "backoff", "waiting"}, (path.name, node.name)


def test_s149_1_a_reading_keeps_its_clause_and_verdict_to_their_cases() -> None:
    with pytest.raises(ValueError, match="held reading names its clause"):
        Reading(item(ISSUE), own=Holder.POSTPONED, walk=Walk.HELD)
    with pytest.raises(ValueError, match="held reading names its clause"):
        Reading(item(ISSUE), own=Holder.POSTPONED, walk=Walk.WAITING, clause=ClauseHold(Clause.BLOCKER, BLOCKER))
    with pytest.raises(ValueError, match="only a pull request"):
        Reading(item(ISSUE), own=Holder.POSTPONED, verdict={"verdict": "READY"})
    with pytest.raises(ValueError, match="no verdict error"):
        Reading(item(PULL, Kind.PULL), own=Holder.AGENT, verdict={"verdict": "READY"}, verdict_error="exit 2")
    with pytest.raises(ValueError, match="issue or pull request number"):
        ClauseHold(Clause.BLOCKER, 0)
    with pytest.raises(ValueError, match="comes through no item"):
        ClauseHold(Clause.VETO, BLOCKER)
    assert ClauseHold(Clause.BLOCKER).on is None  # S-141-2: another repo's blocker waits elsewhere
    pull = Reading(item(PULL, Kind.PULL), own=Holder.AGENT, verdict={"verdict": "BLOCKED", "head": "abc", "lines": []})
    assert pull.item.number == pull.number == PULL


def test_s149_3_an_issue_behind_a_question_reads_the_maintainer_with_its_chain() -> None:
    waiting = Reading(item(ISSUE, waits_on=(f"{REPO}#{BLOCKER}",)), own=Holder.POSTPONED, walk=Walk.WAITING)
    placed = chain(blocked_behind_a_question(waiting), REPO)

    issue = placed[ISSUE]
    assert waiting.own is Holder.POSTPONED
    assert issue == Placement(Holder.MAINTAINER, (BLOCKER, PULL), PULL, QUESTION, ())
    assert issue.record() == {
        "holder": "maintainer",
        "chain": [BLOCKER, PULL],
        "root": f"#{PULL}",
        "clears": QUESTION,
        "blocks": [],
    }
    assert placed[BLOCKER] == Placement(Holder.MAINTAINER, (PULL,), PULL, QUESTION, (ISSUE,))
    assert placed[PULL] == Placement(Holder.MAINTAINER, (), PULL, QUESTION, (BLOCKER, ISSUE))


@pytest.mark.parametrize("clause", [Clause.BLOCKER, Clause.STACK])
def test_s149_3_the_same_issue_held_by_a_blocker_or_stack_clause_reads_the_same(clause: Clause) -> None:
    waiting = Reading(item(ISSUE, waits_on=(f"{REPO}#{BLOCKER}",)), own=Holder.POSTPONED, walk=Walk.WAITING)
    held = Reading(item(ISSUE), own=Holder.POSTPONED, walk=Walk.HELD, reason="held", clause=ClauseHold(clause, BLOCKER))

    facts = chain(blocked_behind_a_question(waiting), REPO)[ISSUE]
    gated = chain(blocked_behind_a_question(held), REPO)[ISSUE]
    assert (gated.holder, gated.chain, gated.root) == (facts.holder, facts.chain, facts.root)
    assert (gated.holder, gated.chain, gated.root) == (Holder.MAINTAINER, (BLOCKER, PULL), PULL)


def test_s149_3_a_direct_clause_holder_is_the_readings_own() -> None:
    vetoed = Reading(item(ISSUE), own=Holder.NOBODY, walk=Walk.HELD, reason="veto", clause=ClauseHold(Clause.VETO))
    assert chain([vetoed], REPO)[ISSUE] == Placement(Holder.NOBODY, (), ISSUE, "veto", ())


def test_s149_3_the_chain_follows_only_this_repos_open_items_and_ends_on_a_cycle() -> None:
    elsewhere = Reading(
        item(ISSUE, waits_on=("other/repo#3", f"{REPO}#99"), note="BLOCKED: waits elsewhere"),
        own=Holder.ELSEWHERE,
    )
    assert chain([elsewhere], REPO)[ISSUE] == Placement(Holder.ELSEWHERE, (), ISSUE, "BLOCKED: waits elsewhere", ())

    first = Reading(item(1, waits_on=(f"{REPO}#2",)), own=Holder.POSTPONED)
    second = Reading(item(2, waits_on=(f"{REPO}#1",)), own=Holder.NOBODY)
    looped = chain([first, second], REPO)
    assert looped[1] == Placement(Holder.POSTPONED, (), 1, "#1's condition", ())
    assert looped[2] == Placement(Holder.NOBODY, (), 2, "#2's condition", ())

    with pytest.raises(ValueError, match="one reading per open item"):
        chain([first, first], REPO)

    outside = Reading(item(3, waits_on=(f"{REPO}#1",)), own=Holder.NOBODY)
    assert chain([first, second, outside], REPO)[3] == Placement(Holder.POSTPONED, (1,), 1, "#1's condition", ())


MERGED_PART = "#3104:merged(part)"  # #3119: NEEDS_PR's note, the linked pull requests and their states


def test_s149_3_a_needs_pr_issue_clears_by_its_condition_never_its_linked_pull_list() -> None:
    needs = Reading(dataclasses.replace(item(ISSUE, note=MERGED_PART), state="NEEDS_PR"), own=Holder.AGENT)
    assert needs.clears == needs.item.why == f"#{ISSUE}'s condition"
    assert chain([needs], REPO)[ISSUE].clears == needs.item.why

    # every other state's note still says what moves it
    blocked = Reading(dataclasses.replace(item(ISSUE, note="revert #5 of #4 open"), state="BLOCKED"), own=Holder.AGENT)
    assert blocked.clears == "revert #5 of #4 open"


class NeedsPr:
    """The rules of one open issue the triage state rule reads NEEDS_PR with a merged partial pull"""

    retry = dt.timedelta(hours=4)

    def issue(self, facts: ItemFacts, known: object, now: dt.datetime) -> model.Triaged:
        return model.Triaged("NEEDS_PR", MERGED_PART, Holder.AGENT, "ISSUES", 6)

    def pull(self, facts: ItemFacts, known: object, now: dt.datetime) -> model.PullRow:
        raise AssertionError("no pull request here")


def test_s149_3_a_derived_needs_pr_issue_names_no_merged_pull_as_what_clears_it() -> None:
    now = dt.datetime(2026, 12, 19, 12, tzinfo=dt.UTC)
    (reading,), _ = model.derive([ItemFacts(ItemRef(REPO, ISSUE), Kind.ISSUE)], model.GateRecord(), now, NeedsPr())
    placed = chain([reading], REPO)[ISSUE]
    for clears in (reading.clears, placed.clears, reading.item.why):
        assert clears and "#3104" not in clears, clears
    assert reading.clears == placed.clears == reading.item.why
    assert reading.item.note == MERGED_PART  # the state listing keeps it


def test_s149_3_a_clause_item_also_waited_on_is_one_link() -> None:
    held = Reading(
        item(ISSUE, waits_on=(f"{REPO}#{BLOCKER}",)),
        own=Holder.POSTPONED,
        walk=Walk.HELD,
        reason="held",
        clause=ClauseHold(Clause.BLOCKER, BLOCKER),
    )
    assert model.links(held, REPO, frozenset({ISSUE, BLOCKER, PULL})) == (BLOCKER,)


def test_s149_3_chain_places_with_placed_and_carrier_alone() -> None:
    # spec 166: chain is lifted into domain.walk, and model imports it back
    assert model.chain.__module__ == "shipmill.domain.walk"
    tree = ast.parse((SRC / "domain" / "walk.py").read_text(encoding="utf-8"))
    (function,) = (n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "chain")
    called = {n.func.id for n in ast.walk(function) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert {"placed", "carrier"} <= called
    others = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)} - {"chain", "placed", "carrier", "links"}
    assert not called & others, called & others
