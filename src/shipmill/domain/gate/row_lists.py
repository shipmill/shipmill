"""The items two of tier 4's and tier 6's rows list as `#N` alone: those that wait on a reply (S-005-9), and
the agents' issues in progress (S-130-9). Lifted from `findings.py` (spec 173, slice 14)"""

from collections.abc import Iterable

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.watch_row import IN_PROGRESS_ISSUES, NEEDS_DECISION, WatchRow
from shipmill.domain.grammar import HOME_REF, HOME_REFS


def waiting_items(findings: Iterable[WatchRow]) -> list[int]:
    """The items watch_state.py's NEEDS_DECISION row lists as `#N`; any other token is refused"""
    items: set[int] = set()
    for f in findings:
        if f.state != NEEDS_DECISION:
            continue
        for token in f.detail.split():
            if not HOME_REF.fullmatch(token):
                raise ShipmillError(f"watch_state.py's {NEEDS_DECISION} row lists {token[:50]!r}, not #N")
            items.add(int(token[1:]))
    return sorted(items)


def in_progress(findings: Iterable[WatchRow]) -> tuple[int, ...] | None:
    """S-130-9: the agents' issues in progress the tier 6 read's ISSUES_IN_PROGRESS row lists, as
    triage_state.py --wip counts them; None without the row (no [agents] wip, or another tier)"""
    rows = [f for f in findings if f.state == IN_PROGRESS_ISSUES]
    if not rows:
        return None
    if len(rows) > 1:
        raise ShipmillError(f"watch_state.py printed {len(rows)} {IN_PROGRESS_ISSUES} rows, not one")
    if HOME_REFS.fullmatch(rows[0].detail) is None:
        raise ShipmillError(f"watch_state.py's {IN_PROGRESS_ISSUES} row lists {rows[0].detail[:100]!r}, not #N only")
    return tuple(int(token[1:]) for token in rows[0].detail.split())
