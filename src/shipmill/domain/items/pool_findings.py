"""What a pool review finds, from what was read alone (spec 145, S-171-36): duplicates, focus moves and
the pool against the direction, with the seeds and the digest a session judges clusters from"""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, TypedDict

from shipmill.domain.grammar import GOAL_ID
from shipmill.domain.items.item_rules import trusted_verdict
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label_registry import FOCUS, GOAL_PLAN, HELD, PLANNED
from shipmill.domain.items.pool_item import Pool, PoolItem, heads, joins, open_pulls, project_head
from shipmill.domain.items.pool_proposal import (
    Fingerprint,
    Proposal,
    ProposalId,
    ProposalKind,
    digest,
    fingerprint,
    proposal_id,
    ranked,
)
from shipmill.domain.items.pool_text import QUALITY_BAR, line_naming, mentions, phrases, quality_bar, spans
from shipmill.domain.marks import verdicts
from shipmill.domain.reference import ItemRef

SHARED = 20  # phrases two issues share, and no third open item holds, to be a duplicate
CITED = 300  # characters of the line a duplicate cites, so 30 proposals fit the record's body (#2776)
ACCEPTED = frozenset({PLANNED, GOAL_PLAN})  # S-145-19: the maintainer's accepted work is never a copy


def duplicate_print(close: PoolItem, keep: PoolItem) -> Fingerprint:
    """A duplicate's fingerprint: its two issues and when each was last edited"""
    return fingerprint(str(close.ref), close.edited or "", str(keep.ref), keep.edited or "")


def _cut(line: str) -> str:
    return line if len(line) <= CITED else f"{line[: CITED - 3]}..."


def duplicates(pool: Pool, joined: Mapping[ItemRef, set[ItemRef]]) -> list[Proposal]:
    """S-145-3: two open issues sharing at least SHARED phrases no third open item holds, joined
    in no form; each issue in at most one, the pair with the most; the newer closed, unless only
    the newer has an open pull request; never a pair holding an accepted opportunity or a goal
    plan (S-145-19). Ranked by shared phrases, most first"""
    held: dict[ItemRef, list[str]] = {i.ref: phrases(i.body) for i in pool.items.values()}
    frequency: dict[str, int] = {}
    for found in held.values():
        for phrase in set(found):
            frequency[phrase] = frequency.get(phrase, 0) + 1
    rare: dict[ItemRef, set[str]] = {
        i.ref: {p for p in held[i.ref] if frequency[p] == 2} for i in pool.issues()
    }  # a phrase two items hold: a third holds none
    owners: dict[str, list[ItemRef]] = {}
    for ref, kept in rare.items():
        for phrase in kept:
            owners.setdefault(phrase, []).append(ref)
    counts: dict[tuple[ItemRef, ItemRef], int] = {}
    for pair in owners.values():
        if len(pair) == 2:
            a, b = sorted(pair)
            counts[(a, b)] = counts.get((a, b), 0) + 1
    pulls = open_pulls(pool)
    taken: set[ItemRef] = set()
    found_: list[Proposal] = []
    for (a, b), shared in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if shared < SHARED or b in joined.get(a, set()) or a in taken or b in taken:
            continue
        if any(name in pool.items[r].labels for name in ACCEPTED for r in (a, b)):
            continue  # S-145-19: an accepted opportunity or a goal plan, and what it groups
        taken |= {a, b}
        older, newer = sorted((pool.items[a], pool.items[b]), key=lambda i: (i.created, i.ref))
        close, keep = newer, older
        if pulls.get(newer.ref) and not pulls.get(older.ref):
            close, keep = older, newer
        phrase = next(p for p in held[close.ref] if p in rare[keep.ref] and p in rare[close.ref])
        cites = line_naming(close.body, keep.ref, close.ref.repo) or line_naming(keep.body, close.ref, keep.ref.repo)
        home = pool.home
        evidence = {
            "close": close.ref.shown(home),
            "keep": keep.ref.shown(home),
            "shared": shared,
            "phrase": phrase,
            "cites": None if cites is None else _cut(cites),
        }
        items = (close.ref, keep.ref)
        print_ = duplicate_print(close, keep)
        found_.append(
            Proposal(
                proposal_id(ProposalKind.DUPLICATE, items), ProposalKind.DUPLICATE, items, evidence, print_, shared
            )
        )
    return found_


NEAR = 0.25  # the code-span cosine a near seed reaches


@dataclass(frozen=True, slots=True)
class Spans:
    """Each open issue's code spans, and how many open issues hold each"""

    of: Mapping[ItemRef, frozenset[str]]
    frequency: Mapping[str, int]

    @classmethod
    def read(cls, pool: Pool) -> Spans:
        of = {i.ref: spans(i.body) for i in pool.items.values()}
        frequency: dict[str, int] = {}
        for item in pool.issues():
            for span in of[item.ref]:
                frequency[span] = frequency.get(span, 0) + 1
        return cls(of, frequency)

    def weight(self, span: str, total: int) -> float:
        return math.log(total / self.frequency.get(span, 1)) if total else 0.0

    def rarest(self, ref: ItemRef, count: int) -> list[str]:
        return sorted(self.of[ref], key=lambda s: (self.frequency.get(s, 0), s))[:count]


def references(pool: Pool, joined: Mapping[ItemRef, set[ItemRef]]) -> list[dict[str, str]]:
    """Each open issue whose body names another open issue outside a fence, with no join between
    the two, with the sentence that names it, once per pair"""
    found: list[dict[str, str]] = []
    for item in pool.issues():
        seen: set[ItemRef] = set()
        for named, sentence in mentions(item.body, item.ref.repo):
            if named in seen or named == item.ref or not pool.open_issue(named):
                continue
            if named in joined.get(item.ref, set()):
                continue
            seen.add(named)
            found.append({"item": item.ref.shown(pool.home), "names": named.shown(pool.home), "sentence": sentence})
    return found


class Near(TypedDict):
    """Two issues whose code spans are close, as `near` lists them"""

    items: list[str]
    cosine: float
    spans: list[str]


def _telling(held: Spans, ref: ItemRef, total: int, norm: float) -> list[str]:
    """The rarest of an issue's spans, down to where the ones left out can't reach NEAR alone. Two issues
    that are near share one of both their lists: the rarest they share is outside a list only when all
    they share is, whose cosine is then under NEAR. So a span most issues hold pairs none of them"""
    if not norm:
        return []
    left = norm**2
    kept = []
    for span in held.rarest(ref, len(held.of[ref])):
        if math.sqrt(max(left, 0.0)) < NEAR * norm * (1 - 1e-9):
            break
        kept.append(span)
        left -= held.weight(span, total) ** 2
    return kept


def near(pool: Pool, joined: Mapping[ItemRef, set[ItemRef]], held: Spans) -> list[Near]:
    """Two open issues with no join whose code spans give a cosine of at least NEAR, each span
    weighted by its inverse frequency over the open issues, with the spans they share, rarest
    first; the closest pairs first"""
    issues = [i.ref for i in pool.issues()]
    total = len(issues)
    norms = {r: math.sqrt(sum(held.weight(s, total) ** 2 for s in held.of[r])) for r in issues}
    holders: dict[str, list[ItemRef]] = {}
    pairs: set[tuple[ItemRef, ItemRef]] = set()
    for r in issues:  # in order, so a pair's first is the lower
        for span in _telling(held, r, total, norms[r]):
            before = holders.setdefault(span, [])
            pairs.update((a, r) for a in before)
            before.append(r)
    found: list[tuple[float, ItemRef, ItemRef, list[str]]] = []
    for a, b in sorted(pairs):
        shared = held.of[a] & held.of[b]
        if not norms[a] or not norms[b] or b in joined.get(a, set()):
            continue
        cosine = sum(held.weight(s, total) ** 2 for s in shared) / (norms[a] * norms[b])
        if cosine >= NEAR:
            found.append((cosine, a, b, sorted(shared, key=lambda s: (held.frequency.get(s, 0), s))))
    found.sort(key=lambda f: (-f[0], f[1], f[2]))
    return [
        {"items": [a.shown(pool.home), b.shown(pool.home)], "cosine": round(c, 2), "spans": shared}
        for c, a, b, shared in found
    ]


@dataclass(frozen=True, slots=True)
class PoolDirection:
    """The direction's goals on the default branch: those of kind goal neither met nor dropped,
    the standing measures (which never end), and the digest of docs/product.md's text"""

    open: frozenset[str]
    standing: frozenset[str]
    digest: str


@dataclass(frozen=True, slots=True)
class Serves:
    """What an item says it serves: the goals, and whether the quality bar"""

    goals: tuple[str, ...]
    quality: bool = False


type PlanServes = Callable[[str], str | None]  # a pull request body's plan's one `Serves:` line


def verdict_serves(item: PoolItem, bot_login: str | None) -> Serves:
    """An issue's newest trusted triage verdict's goals, its verdict marker's `serves` (spec 160)"""
    body = trusted_verdict([c.node() for c in item.comments], bot_login)
    found = None if body is None else verdicts.read(body, verdicts.REPO)
    return Serves(() if found is None else tuple(goal.goal for goal in found.serves))


def plan_serves(item: PoolItem, line: PlanServes) -> Serves | None:
    """A pull request's plan's `Serves:` line, None without one (the plan reader's)"""
    serves = line(item.body)
    if serves is None:
        return None
    # an id followed by one more digit is longer than the grammar's, and its first digits name another goal
    goals = tuple(m[0] for m in GOAL_ID.finditer(serves) if not serves[m.end() : m.end() + 1].isdigit())
    return Serves(goals, quality_bar(serves))


def served(pool: Pool, bot_login: str | None, line: PlanServes) -> dict[ItemRef, Serves | None]:
    return {
        i.ref: plan_serves(i, line) if i.kind is Kind.PULL else verdict_serves(i, bot_login)
        for i in pool.items.values()
    }


def against_direction(
    pool: Pool, serves: Mapping[ItemRef, Serves | None], direction: PoolDirection | None
) -> list[Proposal]:
    """S-145-7: an idle-goal for each open goal no open verdict or plan serves, and a no-goal for
    each open pull request whose plan serves only goals the direction doesn't list as open; a
    plan serving the quality bar is never one"""
    if direction is None:
        return []
    found: list[Proposal] = []
    listed = direction.open | direction.standing
    for pull in pool.pulls():
        said = serves.get(pull.ref)
        if said is None or said.quality or not said.goals or set(said.goals) & listed:
            continue
        evidence: dict[str, Any] = {
            "pull": pull.ref.shown(pool.home),
            "serves": list(said.goals),
            "open_goals": sorted(listed),
        }
        print_ = fingerprint(str(pull.ref), pull.head or "", *sorted(listed))
        found.append(
            Proposal(
                proposal_id(ProposalKind.NO_GOAL, (pull.ref,)), ProposalKind.NO_GOAL, (pull.ref,), evidence, print_
            )
        )
    naming: dict[str, list[ItemRef]] = {}
    for ref, said in serves.items():
        for goal in () if said is None else said.goals:
            naming.setdefault(goal, []).append(ref)
    for goal in sorted(direction.open):
        if naming.get(goal):
            continue
        idle: dict[str, Any] = {"goal": goal, "naming": 0}
        pid = ProposalId("P-" + digest(ProposalKind.IDLE_GOAL.value, goal))  # it names no item: its id is the goal's
        found.append(Proposal(pid, ProposalKind.IDLE_GOAL, (), idle, fingerprint(goal)))
    return found


FOCUS_AT = 3  # open items a head holds before focus is proposed on it


def holds(pool: Pool) -> dict[ItemRef, int]:
    """For each head, the open items outside its project that its own open sub-issues hold by a
    blocked-by relation"""
    found: dict[ItemRef, int] = {}
    for head in heads(pool):
        subs = {i.ref for i in pool.issues() if i.parent == head.ref}
        held = {
            i.ref
            for i in pool.issues()
            if subs & set(i.blockers) and i.ref != head.ref and project_head(pool, i.ref) != head.ref
        }
        found[head.ref] = len(held)
    return found


def focus(pool: Pool, slots: int | None) -> list[Proposal]:
    """S-145-6: focus on the head that holds the most when no head is in focus and it holds at
    least FOCUS_AT, or it holds at least FOCUS_AT and twice what the head in focus holds; naming
    the head losing focus and the slot it takes: a free one of `[agents] projects`, or the active
    head holding the fewest, to be held"""
    held = holds(pool)
    if not held:
        return []
    focused = [r for r in held if FOCUS in pool.items[r].labels]
    candidates = sorted((r for r in held if r not in focused), key=lambda r: (-held[r], r))
    if not candidates:
        return []
    best = candidates[0]
    current = max(focused, key=lambda r: (held[r], -r.number)) if focused else None
    if held[best] < FOCUS_AT or (current is not None and held[best] < 2 * held[current]):
        return []
    active = [r for r in held if HELD not in pool.items[r].labels]
    slot: dict[str, Any]
    if best in active:
        slot = {"active": True}
    elif slots is None or len(active) < slots:
        slot = {"free": True}
    else:
        others = [r for r in active if r != best]
        if not others:  # no free slot and no active head to hold for one: nothing to focus on
            return []
        fewest = min(others, key=lambda r: (held[r], r))
        slot = {"hold": fewest.shown(pool.home)}
    home = pool.home
    evidence = {
        "focus": best.shown(home),
        "unfocus": None if current is None else current.shown(home),
        "slot": slot,
        "holds": {r.shown(home): held[r] for r in sorted(held)},
        "slots": slots,
    }
    items = (best,) if current is None else (best, current)
    print_ = fingerprint(str(best), "" if current is None else str(current), *(f"{r}={held[r]}" for r in sorted(held)))
    return [Proposal(proposal_id(ProposalKind.FOCUS, items), ProposalKind.FOCUS, items, evidence, print_, held[best])]


def cluster(pool: Pool, root: ItemRef, members: Sequence[ItemRef], case: str) -> Proposal:
    """A root-cause cluster with its evidence: the root, the members, each member's open pull
    requests, and the session's case; its fingerprint over each one's lastEditedAt"""
    pulls = open_pulls(pool)
    home = pool.home
    ordered = sorted(members)
    evidence = {
        "root": root.shown(home),
        "members": [m.shown(home) for m in ordered],
        "pulls": {m.shown(home): [p.shown(home) for p in pulls.get(m, [])] for m in ordered},
        "case": case,
    }
    items = (root, *ordered)
    edits = (f"{r}={pool.items[r].edited or ''}" if r in pool.items else str(r) for r in items)
    return Proposal(
        proposal_id(ProposalKind.CLUSTER, items),
        ProposalKind.CLUSTER,
        items,
        evidence,
        fingerprint(*edits),
        len(ordered),
    )


DIGEST_SPANS = 5


class ItemRow(TypedDict):
    """One open item, as `items` lists it"""

    number: str
    kind: str
    title: str
    serves: list[str]
    labels: list[str]
    project: str | None
    joins: list[str]
    pulls: list[str]
    spans: list[str]


def item_digest(
    pool: Pool, joined: Mapping[ItemRef, set[ItemRef]], serves: Mapping[ItemRef, Serves | None], held: Spans
) -> list[ItemRow]:
    """`items`: every open item's number, kind, title, goals served, labels, project head,
    joins, open pull requests, and its five rarest code spans"""
    pulls = open_pulls(pool)
    home = pool.home
    found: list[ItemRow] = []
    for ref, item in sorted(pool.items.items()):
        said = serves.get(ref)
        head = project_head(pool, ref)
        found.append(
            {
                "number": ref.shown(home),
                "kind": item.kind.value,
                "title": item.title,
                "serves": [] if said is None else [*said.goals, *([QUALITY_BAR] if said.quality else [])],
                "labels": sorted(item.labels.names),
                "project": None if head is None else head.shown(home),
                "joins": [j.shown(home) for j in sorted(joined.get(ref, set()))],
                "pulls": [p.shown(home) for p in pulls.get(ref, [])],
                "spans": held.rarest(ref, DIGEST_SPANS),
            }
        )
    return found


@dataclass(frozen=True, slots=True)
class Findings:
    """What one read of the pool proposes and seeds"""

    proposals: list[Proposal]
    references: list[dict[str, str]]
    near: list[Near]
    items: list[ItemRow]
    joined: Mapping[ItemRef, set[ItemRef]] = field(default_factory=dict)


def find(
    pool: Pool, bot_login: str | None, direction: PoolDirection | None, slots: int | None, line: PlanServes
) -> Findings:
    """Every proposal the command finds on its own, ranked, and the seeds and digest"""
    joined = joins(pool, bot_login)
    held = Spans.read(pool)
    serves = served(pool, bot_login, line)
    proposals = ranked([*duplicates(pool, joined), *focus(pool, slots), *against_direction(pool, serves, direction)])
    return Findings(
        proposals, references(pool, joined), near(pool, joined, held), item_digest(pool, joined, serves, held), joined
    )
