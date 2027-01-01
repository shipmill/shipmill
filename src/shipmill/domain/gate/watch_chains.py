"""Spec 169 slice 19 (S-169-30): the watch's rows of the chains the repo's open issues belong to, from the
rows `script chains show` reads (specs 041 and 086), and each ISSUES row's impact. `shipmill` is how a fix
runs the CLI, `uvx shipmill==<version>`, never a path into one install (#3921).
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from shipmill.domain.gate.watch_landing import CONFIG
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_tiers import skill_fix
from shipmill.domain.grammar import LISTED_NUMBER, NAMED_REF
from shipmill.domain.items.chain import ChainRow, stalled_rows
from shipmill.domain.items.item_rules import NO_LINKS
from shipmill.domain.items.triage_shown import TriageRow

NOT_CHAIN_STARTS = NO_LINKS | {"SUSPECT_CLOSE", "VERIFY_CLOSED", "DECLINE_RECHECK"}


def chain_starts(repo: str, issues: Sequence[TriageRow]) -> list[str]:
    """The repo's open issues, as owner/repo#N, from state triage's rows; none it reads as UNTRUSTED,
    whose holds an outsider wrote, or as a kind of shipmill's no session takes, and no closed one (a closed
    VETOED issue)"""
    numbers = {issue.number for issue in issues if issue.state not in NOT_CHAIN_STARTS and not issue.closed}
    return [f"{repo}#{n}" for n in sorted(numbers)]


def chain_no_gate_rows(rows: Sequence[ChainRow]) -> list[WatchRow]:
    """CHAIN_NO_GATE, one row per NO_GATE item linked to another: one that waits on nothing and that nothing
    waits on is in no chain. The fix names a repo and a number, never an issue's text (D-16)"""
    found = []
    for row in rows:
        if row.gate is None or not (row.waits_on or row.waited_on_by):
            continue
        where = row.ref.repo
        detail = f"ready in {where}, whose {CONFIG} has no [agents] table: no gate takes it up, so its chain stalls"
        fix = f"set up a gate on {where} ({skill_fix('shipmill-setup', where)}), or do {row.ref} by hand"
        found.append(made("CHAIN_NO_GATE", str(row.ref), detail, fix))
    return found


def chain_cycle_rows(repo: str, rows: Sequence[ChainRow], shipmill: str) -> list[WatchRow]:
    """CHAIN_CYCLE (spec 041), one row per distinct loop with an item outside the repo: the triage read sees the
    repo's own issues alone, so it never sees that cycle. A loop wholly in the repo gets none, since its triage
    reads CYCLE and a session asks"""
    found = []
    for loop in dict.fromkeys(row.cycle for row in rows if row.cycle is not None):
        if all(ref.repo.casefold() == repo.casefold() for ref in loop):
            continue
        fix = f"answer which link is wrong and remove it: {shipmill} script chains show {loop[0]}"
        # #3948: the loop's items that are the repo's own, each once
        own = tuple(dict.fromkeys(ref.number for ref in loop if ref.repo.casefold() == repo.casefold()))
        found.append(made("CHAIN_CYCLE", str(loop[0]), " -> ".join(map(str, loop)), fix, named=own))
    return found


def chain_stalled_rows(rows: Sequence[ChainRow], shipmill: str) -> list[WatchRow]:
    """CHAIN_STALLED (spec 086), one report-only row per head idle STALL_DAYS or more, in the walk's order, from
    its reference, its numbers and what it waits for alone (D-16)"""
    stalled = frozenset(row.ref for row in stalled_rows(rows))
    found = []
    for row in rows:
        if row.ref in stalled:
            detail = f"holds {row.held} open issue(s), no event for {row.idle_days} day(s), waits for {row.waiting_for}"
            fix = f"see its chain: {shipmill} script chains show {row.ref}"
            found.append(made("CHAIN_STALLED", str(row.ref), detail, fix))
    return found


def chain_unreadable_row(repo: str, starts: list[str], error: str, shipmill: str) -> WatchRow:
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
    fix = f"see why: {shipmill} script chains show --trusted-only {again}"
    return made("CHAIN_UNREADABLE", subject, first, fix)


def held_counts(repo: str, rows: Sequence[ChainRow]) -> dict[int, int]:
    """spec 086: how many open issues wait on each of the repo's own items that hold 1 or more, by number"""
    return {row.ref.number: row.held for row in rows if row.held and row.ref.repo.casefold() == repo.casefold()}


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
