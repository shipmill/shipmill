"""#3843: the codec of what `shipmill status` answers from, in the gate's state folder: `report.json`, the last
full live read, which each `status --fresh` writes, and `walked.json`, the rows of the gate's last walk, which
each walking tick writes, whether or not it launches a session. Unlike a row of `snapshot.json`, a row here keeps
what its detail says (#3818), since `status` reads those fields and never the detail's words. #3920: `goals.json`,
the goals' report's rows, which each full `state watch` read writes where a gate keeps its records, the weekly
retro's run among them, as a part of its own, so it and `status --fresh` never write over each other's.

All are caches of GitHub (N-2). A file of another form, such as another release's, is one that keeps
nothing: the next full read, or walk, writes it whole.
"""

import dataclasses
import datetime as dt
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.kept_report import GOALS_PART, KeptGoals, KeptPull, KeptReport, KeptWalk
from shipmill.domain.gate.triage_line import issue_of
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.grammar import zoned as moment
from shipmill.domain.items.agent_as_person import Flagged, Record
from shipmill.domain.items.item import MergeState
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.reference import ItemRef
from shipmill.store.gate_records import write

REPORT = "report.json"
WALKED = "walked.json"
GOALS_KEPT = "goals.json"
SAID = ("named", "people", "to_merge", "waits", "run", "spec", "finding")  # a row's fields of its detail (#3818)
ROW_KEYS = frozenset({"state", "subject", "detail", "agent", "fix", "heads"})
# #3235: less the title, shown text the open items' list gives, and #3992 the goals, kept beside (`served_by`), so
# another release still reads the file
PULL_FIELDS = frozenset(f.name for f in dataclasses.fields(KeptPull)) - {"title", "serves"}


def row_record(row: WatchRow) -> dict[str, object]:
    """A row with what its detail says, less what only the gate's walk reads"""
    found: dict[str, object] = {key: value for key, value in row.json().items() if key in ROW_KEYS}
    said = {name: getattr(row, name) for name in SAID}
    return found | {name: value for name, value in said.items() if value}


def numbers(value: object) -> tuple[int, ...]:
    if not isinstance(value, list) or not all(type(n) is int for n in value):
        raise ValueError(f"expected numbers, got {str(value)[:100]}")
    return tuple(value)


def words(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"expected text, got {str(value)[:100]}")
    return value


def waits(value: object) -> tuple[tuple[int, tuple[str, ...]], ...]:
    if not isinstance(value, list):
        raise ValueError(f"expected what each number waits on, got {str(value)[:100]}")
    found = []
    for number, on in value:
        if type(number) is not int or not isinstance(on, list) or not all(isinstance(o, str) for o in on):
            raise ValueError(f"expected a number and what it waits on, got {number!r} {on!r}")
        found.append((number, tuple(on)))
    return tuple(found)


def item_waits(value: object) -> tuple[tuple[int, tuple[str, ...]], ...]:
    """What each pull request waits on; a reference that is no owner/name#N refuses the file (#3235)"""
    found = waits(value)
    for _, on in found:
        for ref in on:
            ItemRef.parse(ref)
    return found


def row_of(data: Mapping[str, Any]) -> WatchRow:
    return dataclasses.replace(
        WatchRow.of(data),
        named=numbers(data.get("named", [])),
        people=waits(data.get("people", [])),
        to_merge=numbers(data.get("to_merge", [])),
        waits=item_waits(data.get("waits", [])),
        run=words(data.get("run", "")),
        spec=words(data.get("spec", "")),
        finding=words(data.get("finding", "")),
    )


def pull_of(data: Mapping[str, Any]) -> KeptPull:
    if set(data) != PULL_FIELDS or type(data["number"]) is not int:
        raise ValueError(f"a pull request needs exactly {', '.join(sorted(PULL_FIELDS))}")
    return KeptPull(**{**data, "merge": MergeState(data["merge"])})


def served_by(pull: KeptPull, serves: object) -> KeptPull:
    """#3992: pull with the goals the full read found its plan to name, kept beside the pull requests, so another
    release, which has no such key, still reads the file; as it was where the file has none of it"""
    if not isinstance(serves, dict):
        raise ValueError(f"expected the goals of each pull request, got {str(serves)[:100]}")
    goals = serves.get(str(pull.number))
    if goals is None:
        return pull
    if not isinstance(goals, list):
        raise ValueError(f"expected goals, got {str(goals)[:100]}")
    return dataclasses.replace(pull, serves=tuple(words(goal) for goal in goals))


def triage_row_of(data: Mapping[str, Any]) -> TriageRow:
    if type(data["number"]) is not int or not isinstance(data["state"], str):
        raise ValueError(f"an issue needs a number and a state, got {str(data)[:100]}")
    row = TriageRow.of(data)
    issue_of(row)  # `status` reads it so: a value this release doesn't know refuses the file here
    return row


def people_of(data: object) -> Flagged | None:
    if data is None:
        return None
    if not isinstance(data, list):
        raise ValueError(f"expected records, got {str(data)[:100]}")
    return Flagged(tuple(Record(str(url), str(author)) for url, author in data))


def report_of(data: Mapping[str, Any]) -> KeptReport:
    return KeptReport(
        moment(data["at"], "at"),
        tuple(row_of(r) for r in data["rows"]),
        tuple(triage_row_of(i) for i in data["issues"]),
        tuple(served_by(pull_of(p), data.get("serves", {})) for p in data["pulls"]),
        people_of(data["people"]),
    )


def walk_of(data: Mapping[str, Any]) -> KeptWalk:
    return KeptWalk(moment(data["at"], "at"), numbers(data["tiers"]), tuple(row_of(r) for r in data["rows"]))


def goals_of(data: Mapping[str, Any]) -> KeptGoals:
    rows = tuple(row_of(r) for r in data["rows"])
    if any(row.state not in GOALS_PART for row in rows):
        raise ValueError(f"goals.json holds only {', '.join(sorted(GOALS_PART))} rows")
    return KeptGoals(moment(data["at"], "at"), rows)


def cached[Found](path: Path, of: Callable[[Mapping[str, Any]], Found]) -> Found | None:
    """What of makes of the file; None from one that is missing or of another form (N-2)"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return of(data) if isinstance(data, dict) else None
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        ShipmillError,
    ):  # a JSON or UTF-8 error is a ValueError
        return None


def load_report(state: Path) -> KeptReport | None:
    return cached(state / REPORT, report_of)


def load_walk(state: Path) -> KeptWalk | None:
    return cached(state / WALKED, walk_of)


def load_goals(state: Path) -> KeptGoals | None:
    return cached(state / GOALS_KEPT, goals_of)


def save_report(state: Path, report: KeptReport) -> None:
    people = None if report.people is None else [[r.url, r.author] for r in report.people.records]
    found = {
        "at": report.at.isoformat(),
        "rows": [row_record(r) for r in report.rows],
        "issues": [dataclasses.asdict(i) for i in report.issues],
        "pulls": [{k: v for k, v in dataclasses.asdict(p).items() if k in PULL_FIELDS} for p in report.pulls],
        "people": people,
        "serves": {str(p.number): list(p.serves) for p in report.pulls if p.serves is not None},
    }
    write(state / REPORT, found)


def save_walk(state: Path, at: dt.datetime, tiers: Sequence[int], rows: Sequence[WatchRow]) -> None:
    found = {"at": at.isoformat(), "tiers": sorted(set(tiers)), "rows": [row_record(r) for r in rows]}
    write(state / WALKED, found)


def save_goals(state: Path, goals: KeptGoals) -> None:
    """goals' rows of GOALS_PART alone, through gate_records' one write, so two writers never half-write it"""
    found = {"at": goals.at.isoformat(), "rows": [row_record(r) for r in goals.rows if r.state in GOALS_PART]}
    write(state / GOALS_KEPT, found)
