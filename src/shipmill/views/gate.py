"""The text of `gate --dry-run --walk`'s listing (S-141-6), in its two views. Lifted from `walk.py`
(spec 173, slice 15); the command's own text comes with it in slice 18"""

from collections.abc import Sequence
from typing import Any

from shipmill.domain.gate.listing import Listed
from shipmill.domain.gate.walk_records import counted
from shipmill.domain.items.holder import LINES, PRECEDENCE
from shipmill.domain.items.walk import Placement, Reading
from shipmill.views.base import View

VIEWS: tuple[View[Any], ...] = ()  # none until the command gives a result type (slice 18)
LISTING_VIEWS = ("holder", "tier")  # S-141-6: the text's views, the first the default


def lines(listed: Listed, view: str) -> list[str]:
    """S-141-6: the repo, its totals, and its open items, then the records by holder or by
    the walk's tier and row; S-149-9: what the walk takes and what an answer frees first,
    right after the decision's line; S-149-11: the holder view groups each record under its
    placed holder, and a line whose holder came through the chain ends ` via #<root>`"""
    if view not in LISTING_VIEWS:
        raise ValueError(f"a listing's view is one of {', '.join(LISTING_VIEWS)}, got {view!r}")
    found = [
        *listed.next.lines(),
        f"{listed.repo}: {counted(listed.issues, 'open issue', 'open issues')},"
        f" {counted(listed.pulls, 'pull request', 'pull requests')}",
        f"  open items: {len(listed.readings)}",
    ]
    behind = {r.number: waiting_behind(r, listed.repo) for r in listed.readings}

    def shown(r: Reading) -> list[str]:
        return reading_lines(r, behind[r.number], listed.placed[r.number])

    if view == "holder":
        for holder in PRECEDENCE:
            label = dict(LINES)[holder]
            held = [r for r in listed.readings if listed.placed[r.number].holder is holder]
            if not held:
                found.append(f"  {label}: none")
                continue
            found.append(f"  {label}")
            lead = sorted((r for r in held if behind[r.number]), key=lambda r: (-len(behind[r.number]), r.number))
            for r in [*lead, *(r for r in held if not behind[r.number])]:
                found += shown(r)
        return found
    placed = sorted((r for r in listed.readings if listed.places[r.number] is not None), key=listed.place)
    heading = None
    for r in placed:
        item = r.item
        if (item.tier, item.row) != heading:
            heading = (item.tier, item.row)
            found.append(f"  tier {item.tier} {item.row}")
        found += shown(r)
    rest = [r for r in listed.readings if listed.places[r.number] is None]
    if rest:
        found.append("  no tier")
        for r in rest:
            found += shown(r)
    return found


def waiting_behind(reading: Reading, repo: str) -> tuple[str, ...]:
    """S-094-7: the issues that wait on an item, its blocks, this repo's as #N first"""
    refs = sorted((w.ref for w in reading.item.blocks), key=lambda r: (r.repo.casefold() != repo.casefold(), r.key))
    return tuple(r.shown(repo) for r in refs)


def reading_lines(reading: Reading, behind: Sequence[str], placement: Placement) -> list[str]:
    """S-141-6: `#N <kind> <walk>: <reason>` with S-094-7's waiters, ending ` via #<root>` when its
    holder came through its chain (S-149-11), and under a pull request whose verdict was read its
    merge gate line and the verdict's lines beneath"""
    waiting = f" [{len(behind)} wait{'s' if len(behind) == 1 else ''} behind it: {', '.join(behind)}]" if behind else ""
    walked = "" if reading.walk is None else f" {reading.walk.value}"
    via = f" via #{placement.root}" if placement.chain else ""
    found = [f"    #{reading.number} {reading.item.kind.value}{walked}: {reading.reason}{waiting}{via}"]
    verdict = reading.verdict
    if verdict is not None:
        head = verdict.get("head")
        sha = head[:7] if isinstance(head, str) else "an unnamed head"
        found.append(f"      merge gate: {verdict['verdict']} at {sha}")
        lines = verdict.get("lines")
        found += [f"        {line.strip()}" for line in (lines if isinstance(lines, list) else [])[1:]]
    return found
