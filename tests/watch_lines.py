"""The lines `state watch --json` prints, read back as rows: how a test that runs the command compares what it
printed. No code of the package reads them back since spec 148, so the reader lives here (spec 173, slice 14)"""

import json
import re
from collections.abc import Mapping

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.start_record import parse_start
from shipmill.domain.gate.watch_row import HELD_ISSUES, IN_PROGRESS_ISSUES, ISSUES, PRS_OPEN, WatchRow

HEAD_SHA = re.compile(r"[0-9a-f]{40}")  # a PRS_OPEN row's head SHA, as --json prints it (#546)
LISTED = re.compile(r"(?:#[1-9][0-9]*(?: #[1-9][0-9]*)*)?")


def parse_findings(text: str) -> list[WatchRow]:
    """watch_state.py --json's rows; a row without a boolean agent is refused, never guessed"""
    findings = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ShipmillError(f"watch_state.py printed {line[:200]!r}, not JSON: {exc}") from None
        if not isinstance(row, dict):
            raise ShipmillError(f"watch_state.py printed {line[:200]!r}, not a row")
        texts = [row.get(key) for key in ("state", "subject", "detail")]
        if not all(isinstance(t, str) for t in texts) or not isinstance(row.get("agent"), bool):
            raise ShipmillError(
                f"watch_state.py printed {line[:200]!r}: a row needs string state, subject, and detail,"
                " and a boolean agent"
            )
        heads = parse_heads(row, line) if "heads" in row else ()
        fix = row.get("fix")
        if fix is not None and not isinstance(fix, str):
            raise ShipmillError(f"watch_state.py printed {line[:200]!r}: a row's fix must be a string or null")
        expedite = row.get("expedite", False)
        if not isinstance(expedite, bool):
            raise ShipmillError(f"watch_state.py printed {line[:200]!r}: a row's expedite must be true or false")
        impact = parse_impact(row["impact"], line) if "impact" in row else ()
        if "start" in row and row["state"] not in (ISSUES, HELD_ISSUES):
            raise ShipmillError(
                f"watch_state.py printed {line[:200]!r}: only an {ISSUES} or {HELD_ISSUES} row has start"
            )
        start = parse_start(row["start"]) if "start" in row else ()
        if row["state"] == IN_PROGRESS_ISSUES and (row["agent"] or LISTED.fullmatch(row["detail"]) is None):
            raise ShipmillError(
                f"watch_state.py printed {line[:200]!r}: an {IN_PROGRESS_ISSUES} row lists #N only and needs no agent"
            )
        state, subject, detail, weighed = row["state"], row["subject"], row["detail"], "impact" in row
        findings.append(WatchRow(state, subject, detail, row["agent"], heads, fix, expedite, impact, start, weighed))
    return findings


def whole(value: object) -> bool:
    """A positive whole number, never a boolean"""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def parse_impact(found: object, line: str) -> tuple[tuple[int, int], ...]:
    """A row's impact (spec 086): a list of [number, held] pairs of positive whole numbers;
    anything else is refused"""
    pairs = found if isinstance(found, list) else None
    if pairs is None or not all(isinstance(p, list) and len(p) == 2 and whole(p[0]) and whole(p[1]) for p in pairs):
        raise ShipmillError(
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
        raise ShipmillError(f"{shown}: only a {PRS_OPEN} row has heads")
    if not isinstance(found, dict):
        raise ShipmillError(f"{shown}: heads must be an object of pull request numbers to head SHAs")
    heads = []
    for key, sha in found.items():
        if re.fullmatch(r"[1-9][0-9]*", key) is None or not isinstance(sha, str) or HEAD_SHA.fullmatch(sha) is None:
            raise ShipmillError(f"{shown}: heads maps {key[:50]!r} to {str(sha)[:50]!r}, not a number to a head SHA")
        heads.append((int(key), sha))
    listed = re.fullmatch(r"#[0-9]+(?: #[0-9]+)*", str(row["detail"]))
    numbers = {int(n) for n in re.findall(r"#([0-9]+)", str(row["detail"]))} if listed else None
    if numbers != {number for number, _ in heads}:
        raise ShipmillError(f"{shown}: heads must name exactly the pull requests its detail lists")
    return tuple(sorted(heads))
