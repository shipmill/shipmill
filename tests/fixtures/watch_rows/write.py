"""S-169-28's inputs, and what they read as. `expected.json` beside this file is `everything()` as the
release before the one row type, 0.386.1, gave it, where `as_the_gate_reads` was
`gate.finding_of`: every row state with every key a row can carry, the rows refused, and the hands
of `handed.json`, sound and broken, as the watch's GATE_* rows show them. It is never written
again: a difference is a row that changed. A refusal reads `error: ` and its message, as the old watch
printed it"""

import datetime as dt
import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from shipmill.domain.gate import walk_order, watch_waits
from shipmill.domain.gate.item_identity import fingerprint, item_key
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.gate.watch_snapshot import printed
from shipmill.store.walk_records import record_of
from tests import watch_out as watch

NOW = dt.datetime(2026, 12, 23, 12, tzinfo=dt.UTC)
AT = "2026-12-20T10:00:00+00:00"
HEAD = "a" * 40
VETO = {"kind": "veto", "on": "o/r#30", "state": "merged", "until": "2026-12-24T08:00:00Z", "vetoed": "amy", "pr": None}
BLOCKER = {"kind": "blocker", "on": "o/r#9", "state": "open", "until": None, "vetoed": None, "pr": "#20"}
QUIET = ("BOT_OK", "PRS_OPEN", "PRS_PARKED", "ISSUES_OPEN", "ISSUES_IN_PROGRESS", "GATE_IDLE", "LAND_QUEUED", "X_NEW")

KEYED = ("ISSUES", "ISSUES_OPEN", "PRS_OPEN", "LAND_DUE", "AGENT_DRAFT", "BASE_RED", "FEEDBACK_DUE", "VETOED", "BOT_OK")

START = {"unheld": "UNBLOCKED", "holds": [VETO, BLOCKER]}
STARTS: tuple[Any, ...] = (
    START,
    {"unheld": "NEEDS_PR", "holds": []},
    [],
    {"unheld": "BLOCKED", "holds": []},
    {"unheld": "NEEDS_PR"},
    *(
        {"unheld": "NEEDS_PR", "holds": [{**BLOCKER, **bad}]}
        for bad in ({"kind": "wip"}, {"state": "x"}, {"on": "#9"}, {"pr": "20"}, {"vetoed": 3}, {"more": 1})
    ),
)

HAND = {"session": "s1", "at": AT}
IDLE = {**HAND, "idle": True}
ERRED = {**HAND, "ended": "error", "errors": 2, "until": "2026-12-23T16:00:00+02:00"}
HANDS: dict[str, Any] = {
    "all": {
        "ISSUES VERIFY_DUE #842": {**IDLE, "waits": "o/r#5"},
        "PRS_OPEN #12": {**HAND, "head": HEAD, "rollup": "SUCCESS", "ended": "ok"},
        "PRS_OPEN #13": {**HAND, "head": HEAD, "rollup": None, "idle": True, "wake": "idle"},
        "ISSUES NEW #7": {**HAND, "at": "2026-12-22T23:30:00+05:00", "ended": "ok", "wake": "idle"},
        "ISSUES NEW #8": {**HAND, "ended": "no_github"},
        "0011aabb": {**HAND, "ended": "no_github", "at": "2026-12-19T10:00:00+00:00"},
        "0011aabc": ERRED,
        "ISSUES NEW #9": {**ERRED, "until": "2026-12-23T11:00:00+00:00"},
        "ISSUES NEW #10": {**HAND, "ended": "limit"},
        "ISSUES NEW #11": HAND,
    },
    "none": {},
    "a list": [],
    "not JSON": None,
    "no session": {"PRS_OPEN #1": {"at": AT}},
    "empty session": {"PRS_OPEN #1": {**HAND, "session": ""}},
    "another key": {"PRS_OPEN #1": {**HAND, "x": 1}},
    "not an object": {"PRS_OPEN #1": "s1"},
    "at not a time": {"PRS_OPEN #1": {**HAND, "at": "yesterday"}},
    "at without a zone": {"PRS_OPEN #1": {**HAND, "at": "2026-12-20T10:00:00"}},
    "at a number": {"PRS_OPEN #1": {**HAND, "at": 5}},
    "a head alone": {"PRS_OPEN #1": {**HAND, "head": HEAD}},
    "an empty head": {"PRS_OPEN #1": {**HAND, "head": "", "rollup": None}},
    "a rollup number": {"PRS_OPEN #1": {**HAND, "head": HEAD, "rollup": 1}},
    "idle null": {"PRS_OPEN #1": {**HAND, "idle": None}},
    "idle on no subject": {"0011aabb": IDLE},
    "waits on no item": {"PRS_OPEN #1": {**IDLE, "waits": "o/r"}},
    "waits, not idle": {"PRS_OPEN #1": {**HAND, "waits": "o/r#5"}},
    "wake of another word": {"PRS_OPEN #1": {**IDLE, "wake": "x"}},
    "an unknown end": {"PRS_OPEN #1": {**HAND, "ended": "dead"}},
    "no errors": {"PRS_OPEN #1": {**HAND, "errors": 0}},
    "until alone": {"PRS_OPEN #1": {**HAND, "until": AT}},
    "until not a time": {"PRS_OPEN #1": {**ERRED, "until": "x"}},
}


def as_the_gate_reads(row: Any) -> Finding:
    """The watch's row in the gate's hands: the row itself"""
    return row  # type: ignore[no-any-return]


def shown(row: Any) -> dict[str, Any]:
    """All a watch row prints, and all the gate makes of it"""
    item = as_the_gate_reads(row)
    return {
        "json": json.dumps(row.json(), sort_keys=True),
        "text": row.text(),
        "action": row.action,
        "gate": {
            "agent": item.agent,
            "kind": item.kind,
            "tier": walk_order.tier_of(item),
            "line": item.line(),
            "brief": item.brief(),
            "held": item.held,
            "first": item.first_by_impact,
            "started": repr([(n, item.started(n)) for n in (1, 2)]),
            "fingerprint": fingerprint([item]),
            "key": item_key(item),
            "kept": record_of(item),
            "snapshot": printed(item),
        },
    }


def made(*args: Any, **more: Any) -> dict[str, Any]:
    try:
        return shown(watch.Row(*args, **more))
    except ValueError as exc:
        return {"refused": str(exc)}


def rows() -> dict[str, Any]:
    """Every state's row, with and without a fix, then with each key a row can carry, on a state
    that carries it and on ones that don't"""
    states = sorted({*watch.ACTION, *watch.AGENT, *watch.FIXED, *QUIET})
    start = tuple(watch.start_records(json.dumps({"number": 1, "state": "NEEDS_PR", "start": START})).items())
    records = tuple((n, record) for n, (_, record) in start)
    keys: dict[str, dict[str, Any]] = {
        "heads": {"heads": ((3, HEAD), (4, "b" * 40))},
        "expedite": {"expedite": True},
        "impact": {"impact": ((2, 5), (1, 5), (3, 1))},
        "no impact": {"impact": ()},
        "report_only": {"report_only": True},
        "needs_agent": {"needs_agent": True},
        "start": {"start": records},
    }
    found = {f"{s} fix": made(s, "o/r", "NEEDS_PR #1 #2", "do it") for s in states}
    found |= {f"{s} no fix": made(s, "#9", "") for s in states}
    for name, more in keys.items():
        found |= {f"{s} {name}": made(s, "o/r", "UNBLOCKED #1", "do it", **more) for s in KEYED}
    found["its detail ends with its fix"] = made("BOT_FAILED", "a.yml", "failed; gh run rerun 5", "gh run rerun 5")
    return found


def starts() -> list[str]:
    """triage's start records as the watch reads them and prints them again, or refuses them"""
    found = []
    for start in STARTS:
        if not isinstance(start, dict) or "holds" not in start:
            continue  # the triage read is typed: a start of another shape can't reach the watch
        line = json.dumps({"number": 7, "state": "BLOCKED", "start": start})
        try:
            records = watch.start_records(line)
        except watch.Refused as exc:
            found.append(f"refused: error: {exc}")
            continue
        (row,) = watch.with_start([], records, frozenset(), "o/r")
        found.append(json.dumps(row.json(), sort_keys=True))
    return found


def hands(folder: Path) -> dict[str, Any]:
    """Each handed.json as the GATE_* rows show it, or the refusal that ends the watch"""
    subjects = {
        12: watch_waits.Subject(dt.datetime.fromisoformat("2026-12-20T09:00:00+00:00"), HEAD, "SUCCESS"),
        7: watch_waits.Subject(dt.datetime.fromisoformat("2026-12-22T18:24:59+00:00")),
    }
    moved = {12: watch_waits.Subject(subjects[12].updated, HEAD, "FAILURE")}
    path, record = folder / "handed.json", folder / "gate.json"
    record.write_text(json.dumps({"fingerprint": "0011aabb", "item": "BOT_FAILED release.yml"}), encoding="utf-8")
    found: dict[str, Any] = {}
    for name, data in HANDS.items():
        path.write_text("{bad" if data is None else json.dumps(data), encoding="utf-8")
        reads: dict[str, Callable[[], Sequence[Any]]] = {
            "ended": lambda: watch.ended_subjects(path),
            "idle": lambda: watch.idle_rows(path, NOW),
            "idle, 3 days": lambda: watch.idle_rows(path, NOW, 3, reads=subjects),
            "idle, moved": lambda: watch.idle_rows(path, NOW, 0, reads=moved),
            "retry": lambda: watch.retry_rows(path, record, NOW),
            "no GitHub": lambda: watch.no_github_rows(path, record),
        }
        for what, read in reads.items():
            try:
                rows = [r if isinstance(r, int) else json.dumps(r.json(), sort_keys=True) for r in read()]
            except watch.Refused as exc:
                found[f"{name}: {what}"] = f"refused: error: {exc}".replace(str(folder), "<folder>")
            else:
                found[f"{name}: {what}"] = [str(r).replace(str(folder), "<folder>") for r in rows]
    return found


def everything(folder: Path) -> dict[str, Any]:
    """All of it as plain JSON, as expected.json holds it"""
    whole = {"rows": rows(), "starts": starts(), "hands": hands(folder)}
    return json.loads(json.dumps(whole))  # type: ignore[no-any-return]
