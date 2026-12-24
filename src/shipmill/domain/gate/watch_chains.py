"""Spec 169 slice 19 (S-169-30): the watch's rows of the chains the repo's open issues belong to, from what
`chains.py show --json` prints (specs 041 and 086), and each ISSUES row's impact. Lifted from
`state/watch.py`, which runs the walk and gives `program`, the script a fix names.
"""

import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_landing import CONFIG
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_tiers import skill_fix
from shipmill.domain.grammar import CHAIN_REF, LISTED_NUMBER, NAMED_REF

NOT_CHAIN_STARTS = frozenset({"SUSPECT_CLOSE", "VERIFY_CLOSED", "DECLINE_RECHECK", "UNTRUSTED"})


def chain_starts(repo: str, triage: str) -> list[str]:
    """The repo's open issues, as owner/repo#N, from triage_state.py's --json lines; none it
    reads as UNTRUSTED, whose holds an outsider wrote, and no closed one (a
    closed VETOED issue's line says "closed": true)"""
    numbers = set()
    for line in triage.splitlines():
        row = json.loads(line)
        if row["state"] not in NOT_CHAIN_STARTS and row.get("closed") is not True:
            numbers.add(int(row["number"]))
    return [f"{repo}#{n}" for n in sorted(numbers)]


def chain_no_gate_rows(shown: object) -> list[WatchRow]:
    """CHAIN_NO_GATE, one row per item `chains.py show --json` marks NO_GATE that is linked to
    another item: one that waits on nothing and that nothing waits on is in no chain. The
    reference is GitHub's own spelling of the item (chains.py reads it from the forge), checked
    here, so the fix names a repo and a number, never an issue's text (D-16)"""
    if not isinstance(shown, dict) or not isinstance(shown.get("rows"), list):
        raise WatchRefused('chains.py show --json printed no {"rows": [...]} object')
    rows = []
    for item in shown["rows"]:
        if not isinstance(item, dict) or item.get("gate") != "NO_GATE":
            continue
        if not (item.get("waits_on") or item.get("waited_on_by")):
            continue
        ref = str(item.get("ref"))
        found = CHAIN_REF.match(ref)
        if found is None:
            raise WatchRefused(f"chains.py show --json printed a malformed reference {ref!r}")
        where = found.group("repo")
        detail = f"ready in {where}, whose {CONFIG} has no [agents] table: no gate takes it up, so its chain stalls"
        fix = f"set up a gate on {where} ({skill_fix('shipmill-setup', where)}), or do {ref} by hand"
        rows.append(made("CHAIN_NO_GATE", ref, detail, fix))
    return rows


def chain_cycle_rows(repo: str, shown: object, program: Path) -> list[WatchRow]:
    """CHAIN_CYCLE (spec 041), one row per distinct loop `chains.py show --json` gives a row
    in "cycle" with an item outside the repo: triage_state.py reads only the repo's own
    issues, so it never sees that cycle. A loop wholly in the repo gets none, since its
    triage reads CYCLE and a session asks. Each reference is checked as owner/repo#N, so the
    row names repos and numbers, never an issue's text (D-16)"""
    if not isinstance(shown, dict) or not isinstance(shown.get("rows"), list):
        raise WatchRefused('chains.py show --json printed no {"rows": [...]} object')
    found: dict[tuple[str, ...], list[str]] = {}
    for item in shown["rows"]:
        loop = item.get("cycle") if isinstance(item, dict) else None
        if loop is None:
            continue
        if not isinstance(loop, list) or len(loop) < 2:
            raise WatchRefused(f"chains.py show --json printed a malformed cycle {loop!r}")
        for ref in loop:
            if not isinstance(ref, str) or CHAIN_REF.match(ref) is None:
                raise WatchRefused(f"chains.py show --json printed a malformed reference {ref!r}")
        found.setdefault(tuple(ref.lower() for ref in loop), loop)
    rows = []
    for loop in found.values():
        if all(ref.partition("#")[0].lower() == repo.lower() for ref in loop):
            continue
        fix = f"answer which link is wrong and remove it: uv run --no-project python {program} show {loop[0]}"
        rows.append(made("CHAIN_CYCLE", loop[0], " -> ".join(loop), fix))
    return rows


WAITING_FOR = frozenset(
    {
        "decision",
        "cycle",
        "items",
        "upstream",
        "postponed",
        "maintainer",
        "person",
        "pull request",
        "no gate",
        "agent",
        "untrusted",
        "unreadable",
    }
)


NOT_HEAD = frozenset({"items", "cycle"})


STALL_DAYS = 7


def whole(item: dict[str, Any], key: str, ref: str, nullable: bool = False) -> int | None:
    """A whole number of 0 or more a show row gives under key, or None where it may be null"""
    value = item.get(key)
    if value is None and nullable:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise WatchRefused(f"chains.py show --json printed a malformed {key} {value!r} for {ref}")
    return value


def chain_stalled_rows(shown: object, program: Path) -> list[WatchRow]:
    """CHAIN_STALLED (spec 086), one report-only row per head `chains.py show --json` gives
    idle STALL_DAYS or more: an open issue (its idle_days not null) holding one or more,
    whose waiting_for is neither items nor cycle. The row is built from the checked
    reference, the numbers, and a waiting_for of chains.py's fixed words alone (D-16)"""
    if not isinstance(shown, dict) or not isinstance(shown.get("rows"), list):
        raise WatchRefused('chains.py show --json printed no {"rows": [...]} object')
    rows = []
    for item in shown["rows"]:
        if not isinstance(item, dict):
            raise WatchRefused("chains.py show --json printed a row that is no object")
        ref = str(item.get("ref"))
        if CHAIN_REF.match(ref) is None:
            raise WatchRefused(f"chains.py show --json printed a malformed reference {ref!r}")
        held = whole(item, "held", ref)
        idle = whole(item, "idle_days", ref, nullable=True)
        waits = item.get("waiting_for")
        if waits is not None and waits not in WAITING_FOR:
            raise WatchRefused(f"chains.py show --json printed a malformed waiting_for {waits!r} for {ref}")
        if idle is None or held is None or held < 1 or waits is None or waits in NOT_HEAD or idle < STALL_DAYS:
            continue
        detail = f"holds {held} open issue(s), no event for {idle} day(s), waits for {waits}"
        fix = f"see its chain: uv run --no-project python {program} show {ref}"
        rows.append(made("CHAIN_STALLED", ref, detail, fix))
    return rows


def chain_unreadable_row(repo: str, starts: list[str], error: str, program: Path) -> WatchRow:
    """CHAIN_UNREADABLE: the chain walk failed (a gh error, an issue past a page of labels or
    relations, a config it can't parse), so the chains weren't checked; the rest of the
    watch stands. The subject is the item the error's first line names, checked as
    owner/repo#N, else the repo; the fix reruns the walk on it (else on the starts, the
    repo's own open issues) to see the error, from those checked values alone"""
    lines = [line.strip() for line in error.splitlines() if line.strip()]
    first = next((line for line in lines if line.startswith("error:")), lines[0] if lines else "no error output")
    named = NAMED_REF.search(first)
    subject = named.group(0) if named is not None else repo
    again = subject if named is not None else " ".join(starts)
    fix = f"see why: uv run --no-project python {program} show --trusted-only {again}"
    return made("CHAIN_UNREADABLE", subject, first, fix)


def held_counts(repo: str, shown: object) -> dict[int, int]:
    """spec 086: the held of each of the repo's own issues `chains.py show --json` gives one of
    1 or more, by number; a held that isn't a whole number of 0 or more is refused"""
    if not isinstance(shown, dict) or not isinstance(shown.get("rows"), list):
        raise WatchRefused('chains.py show --json printed no {"rows": [...]} object')
    found: dict[int, int] = {}
    for item in shown["rows"]:
        ref = str(item.get("ref")) if isinstance(item, dict) else repr(item)
        matched = CHAIN_REF.match(ref)
        if matched is None or not isinstance(item, dict):
            raise WatchRefused(f"chains.py show --json printed a malformed reference {ref!r}")
        held = item.get("held")
        if not isinstance(held, int) or isinstance(held, bool) or held < 0:
            raise WatchRefused(f"chains.py show --json printed a malformed held {held!r} for {ref}")
        if held and matched.group("repo").lower() == repo.lower():
            found[int(ref.rpartition("#")[2])] = held
    return found


def issue_numbers(row: WatchRow) -> list[int] | None:
    """An ISSUES row's issues, each `STATE #N ...` part's numbers (the full report joins the
    parts with "; "); None for a part with any other word, as SPEC_UNSPLIT's"""
    found: list[int] = []
    for part in row.detail.split("; "):
        words = part.split(" ")[1:]
        if not words or not all(LISTED_NUMBER.fullmatch(w) for w in words):
            return None
        found += [int(w[1:]) for w in words]
    return found


def with_impact(rows: list[WatchRow], held: Mapping[int, int]) -> list[WatchRow]:
    """spec 086: each ISSUES row with its impact, (number, held) for each of its issues that
    holds 1 or more, most held first, then the number; () for none, and for a row naming no
    issue. Every other row as it is"""
    marked = []
    for row in rows:
        if row.state != "ISSUES":
            marked.append(row)
            continue
        numbers = dict.fromkeys(issue_numbers(row) or ())
        impact = sorted(((n, held[n]) for n in numbers if held.get(n, 0) >= 1), key=lambda p: (-p[1], p[0]))
        marked.append(replace(row, impact=tuple(impact), weighed=True))
    return marked
