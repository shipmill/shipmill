"""The report's rows (spec 001): the watch's, as `state watch` printed them, and a failed check's"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.commands._script_fleet.steps import METRICS, REPO_ERROR, WATCH, StepFailed, decoded
from shipmill.domain.gate.watch_row import WatchRow

# what every row of the watch holds; the keys only some have (heads, expedite, impact, start) aren't printed
ROW_KEYS = {"state", "subject", "detail", "agent"}
FIX_KEY = "fix"  # its fix (spec 011), a string or null, which this report doesn't print


@dataclass(frozen=True, slots=True)
class Row:
    """One watch row; `action` says whether it needs one, as the watch's exit 1 does"""

    state: str
    subject: str
    detail: str
    action: bool = False


@dataclass(frozen=True, slots=True)
class RepoReport:
    """One repo's rows in the watch's order, a failed check's REPO_ERROR last, and with --metrics what
    `script metrics` answered, null when it wasn't asked or failed"""

    repo: str
    rows: tuple[Row, ...]
    metrics: Mapping[str, object] | None = None

    @property
    def failed(self) -> bool:
        return any(row.state == REPO_ERROR for row in self.rows)


def error_row(failed: StepFailed) -> Row:
    return Row(REPO_ERROR, failed.step, str(failed))


def watch_rows(repo: str, printed: Sequence[Mapping[str, Any]]) -> tuple[Row, ...]:
    """The watch's rows, as `state watch` printed them"""
    rows = []
    for found in printed:
        if (
            not set(found) >= ROW_KEYS
            or not isinstance(found["agent"], bool)
            or not isinstance(found.get(FIX_KEY), (str, type(None)))
        ):
            raise StepFailed(WATCH, f"error: {WATCH} for {repo} printed {json.dumps(found)!r}, not a row")
        read = WatchRow(str(found["state"]), str(found["subject"]), str(found["detail"]), found["agent"])
        rows.append(Row(read.state, read.subject, read.detail, read.action))
    return tuple(rows)


def measures_of(text: str, repo: str) -> Mapping[str, object]:
    """What `script metrics --json` answered; an answer with no measures is unreadable"""
    what = f"{METRICS} for {repo}"
    found = decoded(text, what, METRICS)
    if not isinstance(found, dict) or not isinstance(found.get("measures"), list):
        raise StepFailed(METRICS, f"error: {what} printed no measures")
    return found
