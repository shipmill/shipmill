"""watch_state.py's rows as the gate reads them: a finding, and its fingerprint"""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from shipmill.errors import ReleaseError
from shipmill.start import Start, parse_start

NEEDS_DECISION = "NEEDS_DECISION"  # watch_state.py's items waiting on a reply, `#N` only (S-005-9)
PRS_OPEN = "PRS_OPEN"  # watch_state.py's open pull requests: work unless [autonomy] land is observe (S-040-9)
HEAD_SHA = re.compile(r"[0-9a-f]{40}")  # a PRS_OPEN row's head SHA, as --json prints it (#546)
ISSUES = "ISSUES"  # triage's work; in a tier read, one row per triage state, `STATE #N ...` (spec 046)
HELD_ISSUES = "ISSUES_OPEN"  # S-130-11: tier 6's row of the candidates triage reads BLOCKED, no action
# S-130-9: tier 6's row of the agents' issues in progress under [agents] wip, `#N ...` or empty, no action
IN_PROGRESS_ISSUES = "ISSUES_IN_PROGRESS"
TRIAGE_STATE = re.compile(r"[A-Z][A-Z_]*")
LISTED = re.compile(r"(?:#[1-9][0-9]*(?: #[1-9][0-9]*)*)?")


@dataclass(frozen=True, slots=True)
class Finding:
    """One watch_state.py row; agent is its own verdict that the row needs an agent. heads,
    on a PRS_OPEN row only, is each listed pull request's head SHA by number (#546), so a
    push to one is new work; () for every other row and for a watch_state.py before it. fix
    is the one line that clears it (spec 011), built from trusted values only, None without.
    expedite marks a row of tier 3 or 6 naming an expedite outcome's issues or the pull
    requests closing one (S-070-3), which the walk takes before the tier's standard rows; it
    joins no fingerprint, so a row hashes as it did before spec 070. impact is (number, held)
    for each of the row's issues that holds open issues (spec 086), most held first, which
    orders tiers 4 and 6; () without, and it joins no fingerprint either (S-046-13, D-87).
    start is (number, Start) for each of a tier 6 ISSUES or ISSUES_OPEN row's issues that is a
    candidate for build work (spec 130, S-130-11), which the start predicate reads; () without,
    and it joins no fingerprint"""

    state: str
    subject: str
    detail: str
    agent: bool
    heads: tuple[tuple[int, str], ...] = ()
    fix: str | None = None
    expedite: bool = False
    impact: tuple[tuple[int, int], ...] = ()
    start: tuple[tuple[int, Start], ...] = ()

    def started(self, number: int) -> Start | None:
        """The start record of one of its issues, None without one (S-130-11)"""
        return next((record for n, record in self.start if n == number), None)

    @property
    def held(self) -> int:
        """The most open issues one of the row's issues holds, 0 without impact (spec 086)"""
        return max((held for _, held in self.impact), default=0)

    @property
    def first_by_impact(self) -> tuple[int, int] | None:
        """The row's issue that holds the most, and its count, the lower number on a tie; None
        without impact (spec 086)"""
        return min(self.impact, key=lambda pair: (-pair[1], pair[0]), default=None)

    @property
    def kind(self) -> str:
        """The state, and for an ISSUES row its triage state, the first word of its detail
        (spec 046): what places it in a tier"""
        first = self.detail.split(" ", 1)[0]
        return f"{ISSUES} {first}" if self.state == ISSUES and TRIAGE_STATE.fullmatch(first) else self.state

    def line(self) -> str:
        return f"{self.state} {self.subject}: {self.detail}" if self.detail else f"{self.state} {self.subject}"

    def brief(self) -> str:
        """Kind and subject only: a detail can carry text anyone who edits an issue controls"""
        return f"{self.kind} {self.subject}"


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
        found = Finding(row["state"], row["subject"], row["detail"], row["agent"], heads, fix, expedite, impact, start)
        findings.append(found)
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
