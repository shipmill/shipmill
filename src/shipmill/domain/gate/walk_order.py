"""The order a gate's walk takes its work in (S-046-12): each tier's kinds, a row's tier, and the rows sorted.
Which rows a tier reads is the watch's table, `watch_tiers.TIERS`, and the rows a sweep reads its `SWEPT`; the
kinds here are made of them and the triage states' places. Lifted from `walk.py` (spec 173, slice 14)"""

from collections.abc import Iterable, Iterator, Sequence

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import watch_tiers
from shipmill.domain.gate.walk_records import WAITING_TIER
from shipmill.domain.gate.watch_row import AGENT_DRAFT, ISSUES, LAND_DUE, NEEDS_DECISION, PRS_OPEN, WatchRow
from shipmill.domain.grammar import NAMED_NUMBER
from shipmill.domain.items.item_rules import STATES, StateRow
from shipmill.domain.items.state import PLAN_ROW

UNPLACED = 6  # the tier of a kind no tier names
REPORTED = frozenset({NEEDS_DECISION, "PRS_PARKED"})  # the rows a tier's read reports and no walk hands
# land-stage items: a walk takes them only when land isn't observe
LANDING = frozenset({LAND_DUE, PRS_OPEN, AGENT_DRAFT})
READ = (1, 2, 3, 4, 6)  # the tiers a walk reads from GitHub; 5 and 7 come from the sweep
# S-149-8: the tier 7 read's rows of the goal plans waiting on the maintainer's accept, rows no tier
# hands: PLAN_OPEN names them, PLAN_STATE their answer dates; a walk reads them only in tier 7
PLAN_TIER = 7
PLAN_ROWS = frozenset({PLAN_ROW, "PLAN_STATE"})
# spec 120: the build work a gate at its [agents] questions limit starts none of (S-120-2)
BUILD = frozenset({f"{ISSUES} NEEDS_PR", f"{ISSUES} UNBLOCKED"})
LISTED_TIERS = (WAITING_TIER, 6)  # spec 123: the tiers a walk reads only when its list read shows an item due
EXPEDITED = frozenset({3, 6})  # spec 070: the tiers whose expedite rows come before the standard ones
WEIGHED = frozenset({4, 6})  # spec 086: the tiers whose rows go by their highest held first


def issue_kinds(states: Iterable[StateRow], tier: int) -> tuple[str, ...]:
    """S-127-4: the `ISSUES <state>` kinds of a tier, from triage_state.py's STATES: the rows
    the tier hands in the ISSUES row, in their place order. A row whose tier, place, or row isn't
    what the table allows, or two rows at one place, is refused"""
    placed: dict[int, str] = {}
    for r in states:
        if r.tier != tier or r.row != ISSUES:
            continue
        if r.place is None or r.place < 1 or r.place in placed:
            raise ShipmillError(f"triage_state.py's STATES places {r.name} at {r.place!r} in tier {tier}")
        placed[r.place] = r.name
    return tuple(f"{ISSUES} {placed[p]}" for p in sorted(placed))


def tier_6(states: Iterable[StateRow]) -> tuple[str, ...]:
    """Tier 6's ISSUES kinds in place order, with SPEC_UNSPLIT (spec 053: watch_state.py's
    approved spec nobody split, triage's to split, a watch kind and no triage state) kept in its
    slot right after UNBLOCKED"""
    kinds = issue_kinds(states, 6)
    after = f"{ISSUES} UNBLOCKED"
    if after not in kinds:
        raise ShipmillError("triage_state.py's STATES places no UNBLOCKED in tier 6, SPEC_UNSPLIT's slot")
    cut = kinds.index(after) + 1
    return (*kinds[:cut], f"{ISSUES} SPEC_UNSPLIT", *kinds[cut:])


def tiers_from(states: Iterable[StateRow]) -> dict[int, tuple[str, ...]]:
    """The tiers a walk reads in order, each its kinds in the order a walk takes them: the watch's tiers
    (`watch_tiers.TIERS`) less the rows they only report, each ISSUES row as its triage states, by the
    state table's rows. A watch kind no tier names is read in tier 6 (S-046-12); every triage state a
    tier hands has its place (S-127-4)"""
    rows = list(states)

    def kinds(tier: int) -> Iterator[str]:
        for state in watch_tiers.TIERS[tier]:
            if state == ISSUES:
                yield from tier_6(rows) if tier == UNPLACED else issue_kinds(rows, tier)
            elif state not in REPORTED:
                yield state

    return {tier: tuple(kinds(tier)) for tier in watch_tiers.TIERS}


KINDS = tiers_from(STATES)


def tier_of(finding: WatchRow) -> int:
    """The tier a walk takes the row in"""
    return kind_tier(finding.kind)


def kind_tier(kind: str) -> int:
    return next((n for n, kinds in KINDS.items() if kind in kinds), UNPLACED)


def order(findings: Iterable[WatchRow]) -> list[WatchRow]:
    """A walk's fixed order (S-046-12): the tier, the kind's place in it, then the subject. In
    tiers 3 and 6 an expedite row comes before every standard row (S-070-4), and each group
    keeps that order; tiers 1 and 2 still come first. In tiers 4 and 6 a row whose issues hold
    more open issues comes first within its group (spec 086), a row without impact reading 0,
    so with no impact the order is S-046-12's"""

    def key(f: WatchRow) -> tuple[int, bool, int, int, int, str, str]:
        tier = tier_of(f)
        kinds = KINDS.get(tier, ())
        place = kinds.index(f.kind) if f.kind in kinds else len(kinds)
        number = int(f.subject[1:]) if NAMED_NUMBER.fullmatch(f.subject) else 0  # #9 before #10
        weight = -f.held if tier in WEIGHED else 0
        return tier, not (f.expedite and tier in EXPEDITED), weight, place, number, f.subject, f.detail

    return sorted(findings, key=key)


def span(tiers: Sequence[int]) -> str:
    """The tiers a walk read, ascending, as the decision line names them: each run of consecutive
    tiers as `1-3`, a lone tier as `5`, a gap as `, ` (#2665): `1-3, 5, 7` when the walk skipped
    tiers 4 and 6 by its list read (D-154)"""
    if not tiers:
        return "none"
    runs: list[list[int]] = []
    for tier in tiers:
        if runs and tier == runs[-1][-1] + 1:
            runs[-1].append(tier)
        else:
            runs.append([tier])
    return ", ".join(str(run[0]) if len(run) == 1 else f"{run[0]}-{run[-1]}" for run in runs)


def listed_tier(kind: str) -> bool:
    """A kind of tier 4 or 6, or one no tier names, which tier 6 reads (S-046-12)"""
    return kind_tier(kind) in LISTED_TIERS
