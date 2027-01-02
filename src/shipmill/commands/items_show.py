"""`shipmill items show N` and `items show G-n` (specs 158, 161, 162 and 163): why an item is not
done and who moves it, as the item graph the item cache's facts give, read through `commands/item_read.py`"""

import argparse
import datetime as dt
import functools
import io
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.item_read import LIVE, Host, ReadSettings, Sources, opened, verdict_inputs
from shipmill.domain import author as author_rules
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.items import item_text
from shipmill.domain.items.graph import Detail, Edge, ItemGraph, Node
from shipmill.domain.items.graph_filter import (
    ItemGraphFilter,
    view_item,
    view_members,
    view_tree,
    view_waited_by,
    view_waits,
)
from shipmill.domain.items.item_rules import HeadsOf, TriageRules, Unreviewed
from shipmill.domain.items.source import AS_IS
from shipmill.domain.items.stacked import OpenHeads, listing_heads
from shipmill.domain.items.walk import GateRecord
from shipmill.domain.reference import ItemRef
from shipmill.forge import goal_reads
from shipmill.forge.gate_files import added_specs
from shipmill.forge.gate_gh import EXECUTE, Execute
from shipmill.forge.gate_pulls import author_of, docs_only, fetch, listed_messages, pull_commits, reviews_of
from shipmill.forge.graphql_pages import Runner
from shipmill.host import checkout
from shipmill.host.merge_base import Bases
from shipmill.host.same_change import pull_base, same_change
from shipmill.ops import gate_review
from shipmill.ops.item_answer import (
    ItemStore,
    Listed,
    ListedOnce,
    Reviewed,
    Tagged,
    answer,
    goal_graph,
)
from shipmill.store.answers import StoredReads
from shipmill.store.cache import Cache

NAME = "items show"
HELP = "say why an issue, a pull request or a goal is not done and who moves it, as its item graph (spec 158)"

FILTERS: Mapping[ItemGraphFilter, Callable[[ItemGraph], ItemGraph]] = {
    ItemGraphFilter.ITEM: view_item,
    ItemGraphFilter.TREE: view_tree,
    ItemGraphFilter.WAITS: view_waits,
    ItemGraphFilter.WAITED_BY: view_waited_by,
    ItemGraphFilter.MEMBERS: view_members,
}
"""Spec 163 (D-214): the pure function of the graph each `--view` gives its part by"""


@dataclass(frozen=True, slots=True)
class ItemsShown(ops.Result):
    """The item graph of spec 162, or the part of it a `--view` keeps (S-169-16: its keys are the
    graph's, beside `ok` and `command`)"""

    root: ItemRef
    as_of: dt.datetime
    nodes: Mapping[ItemRef, Node]
    edges: tuple[Edge, ...]
    detail: Detail

    @classmethod
    def of(cls, graph: ItemGraph) -> Self:
        return cls(NAME, graph.root, graph.as_of, graph.nodes, graph.edges, graph.detail)

    def graph(self) -> ItemGraph:
        return ItemGraph(self.root, self.as_of, self.nodes, self.edges, self.detail)


@dataclass(frozen=True, slots=True)
class MembersShown(ItemsShown):
    """`--view members`, whose text says `members: none` when nothing belongs to the item (#3177)"""


def shown(graph: ItemGraph, view: ItemGraphFilter) -> ItemsShown:
    """The part of the graph the view keeps, as the result that prints it"""
    kind = MembersShown if view is ItemGraphFilter.MEMBERS else ItemsShown
    return kind.of(FILTERS[view](graph))


def goal_horizons(cache: Cache, fresh: bool, run: Runner, bot: str | None) -> tuple[Tagged, Reviewed]:
    """S-161 section 8: whether a release horizon is tagged, and whether the App's goal review
    names a goal and horizon, through product intake's own queries, their answers served from the
    cache as they are (D-211), none under --fresh"""
    asked = StoredReads(cache, LIVE if fresh else AS_IS).through(run)

    def tagged(repo: str, release: str) -> bool:
        return release in goal_reads.release_tagged(repo, [release], asked)

    def reviewed(repo: str, goal: str, horizon: str) -> bool:
        return (goal, horizon) in goal_reads.reviewed(repo, bot, asked)

    return tagged, reviewed


def review_owed(ref: ItemRef, bot_login: str | None, top: Path, execute: Execute | None = None) -> str:
    """#2857, D-239: why the merge gate would read open pull request ref UNREVIEWED, or "": the gate's own
    reads (`forge.gate_pulls`) and its own review step (`gate_review.owed`), as `state watch`'s review_owed
    asks them, never a second copy of the rule. An agent's is the bot login's own or one carrying the agent
    marker; a record of another head covers this one when, in top, a checkout of ref's repo, its own change
    is the same. execute runs its gh calls (default: each as a process); a failed read raises GateError"""
    token = EXECUTE.set(execute) if execute is not None else None
    try:
        number, repo = ref.number, ref.repo
        bases = Bases(None, repo, str(top), io.StringIO())
        data = fetch(number, repo)
        head, branch = str(data["headRefOid"]), str(data["baseRefName"])

        @functools.cache
        def covers(commit: str) -> bool:
            if not bases.inside:
                return False
            base = pull_base(bases.checkout, branch)
            return same_change(bases.checkout, base, commit, head, added_specs(data, number, repo))

        commits = functools.cache(functools.partial(pull_commits, number, repo))
        at_head = gate_review.HeadReview(number, head, bot_login, covers, commits)
        marked = item_text.by_agent(str(data.get("body") or ""))
        agent = gate_review.by_agent(author_of(data.get("author") or {}), bot_login, marked)
        docs = functools.partial(docs_only, data, number, repo)
        pushed = functools.partial(gate_review.pushed_by_session, listed_messages(data), commits)
        return gate_review.owed(agent, docs, at_head, functools.partial(reviews_of, number, repo), pushed)
    finally:
        if token is not None:
            EXECUTE.reset(token)


def gate_unreviewed(
    top: Path, bot_login: str | None, owed: Callable[[ItemRef, str | None, Path], str] = review_owed
) -> Unreviewed:
    """#2857, D-239: whether the merge gate reads an open pull request UNREVIEWED, by its own check (owed,
    default review_owed), each pull request read once. The rules ask it only of a shipmill-ready pull request
    under land = "propose", so other pull requests and levels read nothing. A read that fails, or a pull
    request the gate can't judge, refuses the answer"""

    @functools.cache
    def unreviewed(ref: ItemRef) -> bool:
        try:
            return bool(owed(ref, bot_login, top))
        except GateError as exc:
            raise ShipmillError(f"the merge gate's review read of {ref}: {exc}") from exc

    return unreviewed


def open_heads(listed: Listed) -> HeadsOf:
    """#4035: a repo's open pull requests by their head branch, from the listing the answer reads (listed), each
    repo's read once and only when a shipmill-ready pull request under land = "propose" asks it"""

    @functools.cache
    def heads(repo: str) -> OpenHeads:
        return listing_heads(listed(repo))

    return heads


def read(
    root: Path,
    number: int | str,
    reading: Sources,
    repo: str | None = None,
    fresh: bool = False,
    view: ItemGraphFilter = ItemGraphFilter.ITEM,
) -> ItemsShown:
    """Spec 158, sections 5 and 6: the graph of an issue or pull request by its number, or of a
    goal of the direction by its id, G-n (S-161-28), in the checkout's repo or the one given.
    D-211: it answers from the cache as it is, reading only what the cache doesn't have, the hold
    issues from the kept listing; D-217: fresh is a debugging read that reads everything from
    GitHub, the repo's list, the item, its links, the open set and the holds, and every repo they
    reach listed once (S-161-40). An item that can't be read is refused; a link that can't is a
    node of the graph, unread. Spec 162 section 9 (S-162-25): it reads none of the gate's own
    records, so the answer is the same whatever the gate's files hold"""
    top = checkout.top(root)
    settings = ReadSettings.read(top)
    repo = repo or checkout.origin(top)
    if repo is None:
        raise ShipmillError(f"{top}'s origin isn't a GitHub repo; name the item's repo with -R owner/name")
    ref = ItemRef(repo, goal=number) if isinstance(number, str) else ItemRef(repo, number)
    max_age = LIVE if fresh else AS_IS
    # D-223: the trust this answer reads asks the repo's permission read of an author whose
    # association reads as an outsider to this token, once each, so a person's token and the
    # gate's read the item alike; nothing of it goes into the cache (D-210)
    with (
        author_rules.permissions(reading.permission_of(repo)),
        opened(reading, settings, top, ref, fresh) as found,
    ):
        cache = found.cache
        once = ListedOnce(cache, lambda r: cache.listing(r, max_age)) if fresh else None
        source: ItemStore = cache if once is None else once
        listed: Listed = (lambda r: cache.listing(r, max_age)) if once is None else once.listing
        gate = GateRecord()  # section 9: no tick, walk reading or hand of the gate's
        rules = found.rules
        if isinstance(rules, TriageRules):  # #2857, D-239: a ready pull request's row reads the gate's review
            rules = rules.reviewed_by(gate_unreviewed(top, found.bot))
            rules = rules.stacked_by(open_heads(listed))  # #4035: and whether it is stacked on another
        if ref.goal is not None:
            goals = reading.goals_of(top)
            tagged, reviewed = goal_horizons(cache, fresh, goals.run, found.bot)
            graph = goal_graph(
                source,
                cache,
                goals.direction,
                ref,
                gate,
                rules,
                reading.clock(),
                max_age,
                listed=listed,
                later=max_age,
                open_age=max_age,
                tagged=tagged,
                reviewed=reviewed,
                start_of=reading.start_of(rules),
                limits=settings.limits,
                bot_login=found.bot,
            )
        else:
            graph = answer(
                source,
                ref,
                gate,
                rules,
                reading.clock(),
                max_age,
                start_of=reading.start_of(rules),
                listed=listed,
                later=max_age,
                open_age=max_age,
                limits=settings.limits,
                bot_login=found.bot,
                verdicts=verdict_inputs(top, cache, found.bot, found.own, reading.graphql_of(top)),
            )
    return shown(graph, view)


def item_or_goal(text: str) -> int | str:
    """S-161-27: an issue or pull request number, or a goal's id, G-n"""
    digits = text.removeprefix("G-")
    if not (digits.isascii() and digits.isdecimal()) or digits.startswith("0"):
        raise argparse.ArgumentTypeError(
            f"an issue or pull request number, such as 12, or a goal, such as G-3; got {text!r}"
        )
    return int(text) if digits == text else text


def run(argv: Sequence[str], reading: Sources | None = None) -> ItemsShown:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument(
        "number", type=item_or_goal, help="the issue or pull request number, or a goal of the direction, G-n"
    )
    parser.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="a debugging read that reads everything live: the repo's list, the item, its links, the open set,"
        " the holds and the rules' reads, no kept answer served, and every other repo its links reach listed;"
        " without it the answer is the item cache's as it is, its hold the kept listing's, the read a workflow"
        " uses; a write that depends on a hold reads it live itself (D-217)",
    )
    parser.add_argument(
        "--view",
        choices=[name.value for name in ItemGraphFilter],
        default=ItemGraphFilter.ITEM.value,
        help="print the part of the graph that answers one question: item, the item and its direct links (the"
        " default); tree, the whole graph; waits, what it waits on; waited-by, what waits on it; members, what"
        " belongs to it (spec 163); whether and when the gate works on it is shipmill status's answer",
    )
    args = parser.parse_args(argv)
    through = Sources.of(Host.now()) if reading is None else reading
    return read(args.repo, args.number, through, args.item_repo, args.fresh, ItemGraphFilter(args.view))
