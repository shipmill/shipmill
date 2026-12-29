"""Spec 131: every gate skips tiers 4 and 6 by the list read, whatever [agents] state_labels
says, and neither the list read nor the change check's signature treats a state label apart"""

import datetime as dt
from typing import Any

import pytest

from shipmill.domain.gate.change_check import Pull
from shipmill.domain.gate.gate_records import End, Hand, Handed, Head, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.walk_records import ListedMark, Swept
from shipmill.domain.gate.walked import Pick, due_items
from shipmill.domain.items.listing import Blocker, Listed
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_list

from .test_gate_walk import NEEDS_PR, NOW, changed, graphql_answer, pull
from .test_gate_walk import checkout as checkout
from .test_state_from_labels import AFTER, REPO, RETRY, T0, Listed4, Pages, item, listing, mark_of, node, page
from .tick_parts import walk

ERRORED = Hand(GateSession("s"), T0, ended=End.ERROR, errors=1, until=AFTER)


def idle_on(number: int) -> Hand:
    """An idle hand waiting on #number of the repo"""
    return Hand(GateSession("s"), T0, idle=True, waits=ItemRef(REPO, number))


@pytest.mark.parametrize(
    ("why", "pick", "items", "hands"),
    [
        ("no listed.json", {"at": None}, [item(7)], {}),
        ("forced, a sweep, or a lapsed claim", {"always": True}, [item(7)], {}),
        ("updated at at", {}, [item(7, updated=T0)], {}),
        ("updated after at", {}, [item(7, updated=AFTER)], {}),
        ("a blocker closed since", {}, [item(7, blockers=(Blocker(REPO, 2, True, T0),))], {}),
        (
            "past retry, not idle",
            {},
            [item(7)],
            {"ISSUES NEEDS_PR #7": Hand(GateSession("s"), NOW - RETRY - dt.timedelta(1))},
        ),
        ("an error end past its hold", {}, [item(7)], {"VETOED #7": ERRORED}),
        (
            "idle and due",
            {},
            [item(7)],
            {"ISSUES NEEDS_PR #7": Hand(GateSession("s"), NOW - dt.timedelta(days=4), idle=True)},
        ),
        ("idle on an unread item", {}, [item(7)], {"ISSUES DECIDED #7": idle_on(99)}),
        ("idle on an updated item", {}, [item(7)], {"ISSUES DECIDED #7": idle_on(98)}),
    ],
)
def test_s131_2_an_item_is_due_and_the_walk_reads_both_tiers(
    why: str, pick: dict[str, Any], items: list[Listed], hands: dict[str, Hand]
) -> None:
    source = Listed4({}, listed=listing(*items))
    chosen = Pick(source.listing, mark_of(source, pick.get("at", T0)), always=pick.get("always", False))
    waited = {ItemRef(REPO, 98): WaitedItem(AFTER, False)}
    assert due_items(source.listed, chosen, Handed(hands), NOW, RETRY, 3, waited) == (7,), why
    found = walk(
        source,
        source.changes(None),
        Swept(NOW, (), None),
        Handed(hands),
        NOW,
        RETRY,
        True,
        idle_days=3,
        waited_read=waited,
        pick=chosen,
    )
    assert 4 in found.tiers and 6 in found.tiers, why


def test_s131_2_an_item_closed_since_and_a_hand_by_fingerprint_past_retry_are_due() -> None:
    source = Listed4({}, listed=listing(item(7)))
    closed = Pick(source.listing, ListedMark(T0, frozenset({7, 8})))  # #8 was open then
    assert due_items(source.listed, closed, Handed(), NOW, RETRY, 3, {}) == (8,)
    printed = Listed4({}, listed=listing(item(7)))
    walk(
        printed,
        printed.changes(None),
        Swept(NOW, (), None),
        Handed({"f" * 16: Hand(GateSession("s"), NOW - RETRY * 2)}),
        NOW,
        RETRY,
        True,
        pick=Pick(printed.listing, mark_of(printed)),
    )
    assert "tier 4" in printed.reads and "tier 6" in printed.reads


@pytest.mark.parametrize("is_pull", [False, True])
def test_s131_2_the_idle_test_reads_the_raw_updated_at(is_pull: bool) -> None:
    """An idle subject written on since its hand is handed again, whoever wrote: no labels.json
    entry keeps it idle"""
    handed_at = NOW - RETRY - dt.timedelta(hours=1)  # past retry, so only its being idle keeps it
    head = Head("a" * 40, "SUCCESS")
    hand = Hand(GateSession("s"), handed_at, idle=True, head=head if is_pull else None)
    relabelled = handed_at + dt.timedelta(hours=2)
    source = Listed4({6: [NEEDS_PR]}, listed=listing(item(7, updated=relabelled, pull=is_pull)))
    if is_pull:
        source.pulls = {7: Pull(head, relabelled)}
    else:
        source.issued = {7: relabelled}
    pick = Pick(source.listing, mark_of(source), always=True)
    hands = Handed({"ISSUES NEEDS_PR #7": hand})
    found = walk(source, source.changes(None), Swept(NOW, (), None), hands, NOW, RETRY, True, idle_days=3, pick=pick)
    assert found.item == NEEDS_PR


def test_s131_9_the_list_read_gives_an_item_no_holder_step_kind_or_zone() -> None:
    labels = ("holder:agent", "step:build", "zone:scope", "bug")
    none = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
    found = item_list.read(REPO, Pages([page([node(4, labels=labels, blockedBy=none)], [])]))
    four = found.items[4]
    assert four.labels.names == labels
    for attribute in ("holder", "step", "zone"):
        assert not hasattr(four, attribute), attribute


@pytest.mark.parametrize("label", ["holder:agent", "step:land", "zone:release-policy", "shipmill-ready"])
def test_s131_9_any_label_added_to_a_pull_request_changes_the_signature(label: str) -> None:
    def labelled(*names: str) -> str:
        found = pull(3)
        found["labels"] = {"nodes": [{"name": name} for name in names]}
        return changed(graphql_answer(pulls=[found])).signature

    assert labelled(label) != labelled()
    assert labelled("bug", label) != labelled("bug")
