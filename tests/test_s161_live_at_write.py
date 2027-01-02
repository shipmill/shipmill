"""Spec 161 section 10 (D-217, #3196): the writes that depend on holds read them live. `claim N --build`
checks N's start at the claim, its item reads through a `Forge` and its claims on a `Replay`"""

import dataclasses
from pathlib import Path

import pytest

from shipmill.commands import claim as command
from shipmill.commands import item_read
from shipmill.commands.frame import Desk
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Claim, ClaimNumber, Holder, Until
from shipmill.domain.items import graph, label, state
from shipmill.domain.items.source import AS_IS
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_list
from shipmill.forge.claim_refs import ClaimRefs
from shipmill.forge.writer import AppReach, OneCall, Writer
from shipmill.host.origin_head import state_folder
from shipmill.ops import item_answer
from shipmill.ops.claim import Claimed, ClaimList, Outcome, read_claims
from shipmill.store.cache import Cache
from shipmill.store.token_files import TokenFiles
from shipmill.views.claim import claimed_lines

from . import item_commands
from .claims_hub import take
from .replay import Replay
from .test_s158_item_cache import LOCAL, REPO, Clock, Forge, issue, ref
from .test_s158_items_show import BLOCKER, ISSUE, NOW, PULL
from .test_s158_items_show import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)
from .test_s161_items_show import WIP, candidate
from .test_s161_items_show import lone as lone  # noqa: F401  (a fixture)
from .test_s162_item_answer import gate_files

HOLD = label.Labels.of(["shipmill-hold"])
YES = graph.Take(graph.Answer.YES, graph.Action.BUILD, None, ())
MINE = Holder("8d6e3a1b-2c4f-4e5d-9a7b-0c1d2e3f4a5b")
GATE = Holder("gate 5f1c0d2e")


def no_graphql(top: Path) -> item_list.GraphQL:
    def graphql(query: str, variables: object) -> dict[str, object]:
        raise AssertionError("no GraphQL read past the item cache's reads")

    return graphql


def reading(forge: Forge, rules: state.Rules = WIP) -> item_read.Sources:
    """What the CLI reads an item's graph through, the start record `candidate`'s"""
    return item_read.Sources(
        lambda top, bot_login: forge,
        lambda settings, top, repo, cache, fresh: rules,
        lambda: NOW,
        no_graphql,
        start_of=lambda rules: candidate,
    )


def warm(checkout: Path, forge: Forge) -> None:
    """`items show 4` as it is: the cache keeps the listing and the rows it read"""
    assert (
        item_commands.main(
            ["items", "show", str(ISSUE), "--repo", str(checkout), "--json"],
            item_reads=lambda top, bot_login: forge,
            item_rules=lambda settings, top, repo, cache, fresh: WIP,
            now=NOW,
        )
        == 0
    )


def kept(checkout: Path, forge: Forge) -> tuple[int, ...]:
    """The numbers of the listing the checkout's item cache keeps, read with no list read"""
    folder = state_folder(checkout)
    assert folder is not None
    found = Cache(folder, forge, Clock(), listed_mounts=LOCAL)
    try:
        lists = list(forge.list_reads)
        numbers = tuple(sorted(found.listing(REPO, AS_IS).items))
        assert forge.list_reads == lists
        return numbers
    finally:
        found.close()


class Claims:
    """`shipmill claim` in checkout, its live read through forge"""

    def __init__(self, checkout: Path, forge: Forge) -> None:
        self.replay = Replay({"repo": REPO, "viewer": "amy"})
        once = OneCall("claim", (), as_host=True)
        writer = Writer(
            checkout,
            REPO,
            "claim",
            environ={},
            home=checkout,
            gh=self.replay.gh,
            once=once,
            reach=AppReach.real(TokenFiles()),
        )
        self.hub = ClaimRefs.of(writer)
        self._desk = Desk[object](
            "claim", checkout, REPO, None, writer, settings=lambda: None, maintainers=lambda: frozenset()
        )
        self._reading = reading(forge)

    def start(self, here: Desk[object], item: ItemRef, other: Claim | None) -> item_answer.Answered:
        return item_read.live(self._reading, item_read.ReadSettings(), here.top, item, other)

    def run(self, *words: str) -> Claimed | ClaimList:
        return command.run(
            words,
            at=lambda root, name, *, write, repo=None, once=None: self._desk,
            start=self.start,
            environ={},
            clock=lambda: NOW,
        )

    def build(self, holder: Holder = MINE) -> Claimed:
        found = self.run(str(ISSUE), "--build", "--holder", str(holder))
        assert isinstance(found, Claimed)
        return found

    def hold(self, holder: Holder, until: str) -> None:
        take(self.hub, Claim(ClaimNumber(ISSUE), holder, Until.parse(until)))
        self.replay.writes.clear()


# -- S-161-37: claim --build reads the start live and claims only on yes with build


# proves: S-161-37
def test_s161_37_a_hold_filed_by_hand_since_the_listing_was_kept_writes_no_claim(checkout: Path, lone: Forge) -> None:
    warm(checkout, lone)
    lone.put(issue(77, labels=HOLD))  # filed by hand on GitHub: the kept listing lacks it
    lists, items = len(lone.list_reads), len(lone.item_reads)
    claims = Claims(checkout, lone)
    found = claims.build()
    assert found.outcome is Outcome.NOT_READY and claims.replay.writes == []
    assert len(lone.list_reads) == lists + 1 and ref(ISSUE) in lone.item_reads[items:]  # read live
    assert claimed_lines(found) == [
        f"{REPO}#4 is not claimed to build: its start's take is no/build",
        "take: no build",
        # who: the hold issue's own holder as the rules place it (WIP's default, agent)
        "  hold #77: the release hold #77 is open; clears #77 closing; who agent",
    ]
    assert 77 in kept(checkout, lone)  # the listing it read is written to the cache


# proves: S-161-37
def test_s161_37_a_start_the_live_read_finds_free_is_claimed_and_its_rows_written(checkout: Path, lone: Forge) -> None:
    claims = Claims(checkout, lone)
    found = claims.build()
    assert (found.outcome, found.holder, str(found.until)) == (Outcome.CLAIMED, MINE, "2026-12-15T10:04Z")
    assert found.take is not None and found.take.answer is graph.Answer.YES and found.take.because == ()
    (read,) = read_claims(claims.hub)
    assert read.claim is not None and read.claim.holder == MINE
    assert kept(checkout, lone) == (ISSUE, PULL, BLOCKER)


# proves: S-162-34
def test_s162_34_claim_build_reads_the_take_beside_the_graph_and_keeps_the_gates_hand(
    checkout: Path, lone: Forge
) -> None:
    """Spec 162 section 9: `claim N --build` reads the root's take `ops/item_answer.py` returns beside
    the graph, no node's (a node carries none), with the gate's own records as before: a hand within
    its retry still holds the claim, though `items show` names no hand"""
    assert "take" not in {f.name for f in dataclasses.fields(graph.Node)}
    claims = Claims(checkout, lone)
    answered = claims.start(claims._desk, ref(ISSUE), None)
    assert answered.take.answer is graph.Answer.YES and answered.graph.nodes[ref(ISSUE)].ready is True
    gate_files(checkout)
    found = claims.build()
    assert found.outcome is Outcome.NOT_READY and claims.replay.writes == []
    assert found.take is not None and [b.clause for b in found.take.because] == ["hand"]
    assert claimed_lines(found)[1:] == [
        "take: no build when=2026-12-15T18:00:00+00:00",  # the walk reading's until, before the hand's retry
        f"  hand: the last tick handed it to a session; clears the session s-{ISSUE}'s end; who agent",
    ]


# -- S-161-38: an issue alone, the holder's own claim holds nothing


# proves: S-161-38
def test_s161_38_a_pull_request_is_refused_after_the_read_of_n_writing_no_claim(checkout: Path, lone: Forge) -> None:
    claims = Claims(checkout, lone)
    with pytest.raises(ShipmillError, match=r"takes an issue, and acme/widget#9 is a pull; no claim was written"):
        claims.run(str(PULL), "--build")
    assert ref(PULL) in lone.item_reads and claims.replay.writes == []


# proves: S-161-38
def test_s161_38_the_holders_own_claim_holds_nothing_and_anothers_holds_it(checkout: Path, lone: Forge) -> None:
    claims = Claims(checkout, lone)
    claims.hold(MINE, "2026-12-15T09:34Z")
    assert claims.build().outcome is Outcome.CLAIMED
    claims.replay.writes.clear()
    found = claims.build(GATE)
    assert found.outcome is Outcome.NOT_READY and claims.replay.writes == []
    held = f"  claim: claimed by {MINE} until 2026-12-15T10:04Z; clears the claim's release or lapse"
    assert any(line.startswith(held) for line in claimed_lines(found))


def test_a_failed_claim_to_build_is_run_again_with_build(checkout: Path, lone: Forge) -> None:
    """Without it the rerun would claim the issue with its start unread"""
    claims = Claims(checkout, lone)
    claims.replay.state["fail"]["0"] = {"stderr": "gh: Forbidden (HTTP 403)", "landed": False}
    with pytest.raises(ShipmillError, match="HTTP 403") as failed:
        claims.build()
    assert failed.value.fix is not None and failed.value.fix.endswith(f"claim {ISSUE} --build --holder {MINE}` again")


# proves: S-161-38
def test_s161_38_claim_without_build_makes_no_start_read(checkout: Path, lone: Forge) -> None:
    found = Claims(checkout, lone).run(str(ISSUE))
    assert isinstance(found, Claimed) and found.outcome is Outcome.CLAIMED and found.take is None
    assert lone.list_reads == [] and lone.item_reads == []
