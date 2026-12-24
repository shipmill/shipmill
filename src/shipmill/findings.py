"""What the gate makes of the watch's rows: their fingerprint, the items they name, and
`parse_findings`, watch_state.py --json's lines read back. The row's type is the watch's own,
`domain.gate.watch_row.WatchRow` (S-169-28); old code imports it from here as `Finding`"""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping

from shipmill.domain.gate.watch_row import HELD_ISSUES as HELD_ISSUES
from shipmill.domain.gate.watch_row import IN_PROGRESS_ISSUES as IN_PROGRESS_ISSUES
from shipmill.domain.gate.watch_row import ISSUES as ISSUES
from shipmill.domain.gate.watch_row import NEEDS_DECISION as NEEDS_DECISION
from shipmill.domain.gate.watch_row import PRS_OPEN as PRS_OPEN
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.grammar import TRIAGE_STATE as TRIAGE_STATE
from shipmill.errors import ReleaseError
from shipmill.start import parse_start

Finding = WatchRow  # the gate's name for the row, which its callers and the walk still use
HEAD_SHA = re.compile(r"[0-9a-f]{40}")  # a PRS_OPEN row's head SHA, as --json prints it (#546)
LISTED = re.compile(r"(?:#[1-9][0-9]*(?: #[1-9][0-9]*)*)?")


def fingerprint(work: Iterable[Finding]) -> str:
    """A finding's heads join its line only when it has some (#546), so a row without them
    hashes as it did before"""
    lines = sorted(f"{f.state}\x00{f.subject}\x00{f.detail}{heads_part(f.heads)}" for f in work)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]


def heads_part(heads: tuple[tuple[int, str], ...]) -> str:
    return "".join(f"\x00#{number}={sha}" for number, sha in heads)


def parse_findings(text: str) -> list[Finding]:
    """watch_state.py --json's rows; a row without a boolean agent is refused, never guessed"""
    findings = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ReleaseError(f"watch_state.py printed {line[:200]!r}, not JSON: {exc}") from None
        if not isinstance(row, dict):
            raise ReleaseError(f"watch_state.py printed {line[:200]!r}, not a row")
        texts = [row.get(key) for key in ("state", "subject", "detail")]
        if not all(isinstance(t, str) for t in texts) or not isinstance(row.get("agent"), bool):
            raise ReleaseError(
                f"watch_state.py printed {line[:200]!r}: a row needs string state, subject, and detail,"
                " and a boolean agent"
            )
        heads = parse_heads(row, line) if "heads" in row else ()
        fix = row.get("fix")
        if fix is not None and not isinstance(fix, str):
            raise ReleaseError(f"watch_state.py printed {line[:200]!r}: a row's fix must be a string or null")
        expedite = row.get("expedite", False)
        if not isinstance(expedite, bool):
            raise ReleaseError(f"watch_state.py printed {line[:200]!r}: a row's expedite must be true or false")
        impact = parse_impact(row["impact"], line) if "impact" in row else ()
        if "start" in row and row["state"] not in (ISSUES, HELD_ISSUES):
            raise ReleaseError(
                f"watch_state.py printed {line[:200]!r}: only an {ISSUES} or {HELD_ISSUES} row has start"
            )
        start = parse_start(row["start"]) if "start" in row else ()
        if row["state"] == IN_PROGRESS_ISSUES and (row["agent"] or LISTED.fullmatch(row["detail"]) is None):
            raise ReleaseError(
                f"watch_state.py printed {line[:200]!r}: an {IN_PROGRESS_ISSUES} row lists #N only and needs no agent"
            )
        state, subject, detail, weighed = row["state"], row["subject"], row["detail"], "impact" in row
        findings.append(Finding(state, subject, detail, row["agent"], heads, fix, expedite, impact, start, weighed))
    return findings


def whole(value: object) -> bool:
    """A positive whole number, never a boolean"""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def parse_impact(found: object, line: str) -> tuple[tuple[int, int], ...]:
    """A row's impact (spec 086): a list of [number, held] pairs of positive whole numbers;
    anything else is refused"""
    pairs = found if isinstance(found, list) else None
    if pairs is None or not all(isinstance(p, list) and len(p) == 2 and whole(p[0]) and whole(p[1]) for p in pairs):
        raise ReleaseError(
            f"watch_state.py printed {line[:200]!r}: a row's impact must be a list of [number, held] pairs"
            " of positive whole numbers"
        )
    return tuple((int(p[0]), int(p[1])) for p in pairs)


def parse_heads(row: Mapping[str, object], line: str) -> tuple[tuple[int, str], ...]:
    """A PRS_OPEN row's heads (#546): an object mapping each pull request its detail lists, as
    a number string, to its 40-hex head SHA, and nothing else; anything else is refused"""
    found = row["heads"]
    shown = f"watch_state.py printed {line[:200]!r}"
    if row["state"] != PRS_OPEN:
        raise ReleaseError(f"{shown}: only a {PRS_OPEN} row has heads")
    if not isinstance(found, dict):
        raise ReleaseError(f"{shown}: heads must be an object of pull request numbers to head SHAs")
    heads = []
    for key, sha in found.items():
        if re.fullmatch(r"[1-9][0-9]*", key) is None or not isinstance(sha, str) or HEAD_SHA.fullmatch(sha) is None:
            raise ReleaseError(f"{shown}: heads maps {key[:50]!r} to {str(sha)[:50]!r}, not a number to a head SHA")
        heads.append((int(key), sha))
    listed = re.fullmatch(r"#[0-9]+(?: #[0-9]+)*", str(row["detail"]))
    numbers = {int(n) for n in re.findall(r"#([0-9]+)", str(row["detail"]))} if listed else None
    if numbers != {number for number, _ in heads}:
        raise ReleaseError(f"{shown}: heads must name exactly the pull requests its detail lists")
    return tuple(sorted(heads))


def waiting_items(findings: Iterable[Finding]) -> list[int]:
    """The items watch_state.py's NEEDS_DECISION row lists as `#N`; any other token is refused"""
    items: set[int] = set()
    for f in findings:
        if f.state != NEEDS_DECISION:
            continue
        for token in f.detail.split():
            if not re.fullmatch(r"#[1-9][0-9]*", token):
                raise ReleaseError(f"watch_state.py's {NEEDS_DECISION} row lists {token[:50]!r}, not #N")
            items.add(int(token[1:]))
    return sorted(items)


def in_progress(findings: Iterable[Finding]) -> tuple[int, ...] | None:
    """S-130-9: the agents' issues in progress the tier 6 read's ISSUES_IN_PROGRESS row lists, as
    triage_state.py --wip counts them; None without the row (no [agents] wip, or another tier)"""
    rows = [f for f in findings if f.state == IN_PROGRESS_ISSUES]
    if not rows:
        return None
    if len(rows) > 1:
        raise ReleaseError(f"watch_state.py printed {len(rows)} {IN_PROGRESS_ISSUES} rows, not one")
    if LISTED.fullmatch(rows[0].detail) is None:
        raise ReleaseError(f"watch_state.py's {IN_PROGRESS_ISSUES} row lists {rows[0].detail[:100]!r}, not #N only")
    return tuple(int(token[1:]) for token in rows[0].detail.split())
