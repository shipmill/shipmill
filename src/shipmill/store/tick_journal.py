"""The JSON of a tick's line in ticks.jsonl, and of the result a session's log ends with (specs 113 and 138; spec
173, slice 17)"""

from collections.abc import Iterable, Mapping, Sequence

from shipmill.domain.gate.gate_records import NOT_TAKEN
from shipmill.domain.gate.tick_items import ITEMS, NEXT
from shipmill.domain.gate.tick_journal import LogResult, Noted, TickEntry
from shipmill.store.gate_records import LAUNCHES, STARTS, STATES, WAITS


def entry_record(entry: TickEntry) -> dict[str, object]:
    """Its line; a key only a walk or a launch has is left out without one"""
    line = {k: v for k, v in entry.record.record().items() if k not in (NOT_TAKEN, ITEMS, NEXT)}
    line |= {"ended": entry.ended.isoformat(), "session": entry.session, "item": entry.item}
    line |= {"tier": entry.tier, "findings": _noted(entry.findings)}
    if entry.cache_error is not None:
        line["cache_error"] = entry.cache_error
    if entry.rows is not None:
        line["rows"] = _noted(entry.rows)
        if entry.not_taken is not None:
            line[NOT_TAKEN] = entry.not_taken.journal()
        if entry.states is not None:
            line[STATES] = dict(entry.states)
    if entry.launches:
        line[LAUNCHES] = [{"session": one.session, "item": one.item} for one in entry.launches]
    if entry.begun:
        line[STARTS] = {one.session: one.at.isoformat() for one in entry.begun}
    if entry.waits:
        line[WAITS] = [one.record() for one in entry.waits]
    return line


def _noted(rows: Iterable[Noted]) -> list[dict[str, object]]:
    return [{"kind": row.kind, "numbers": list(row.numbers)} for row in rows]


def log_result(events: Sequence[Mapping[str, object]]) -> LogResult:
    """The last `result` event of a log. A field of another type than Claude Code writes fails, so an end is never
    guessed"""
    results = [event for event in events if event.get("type") == "result"]
    result = results[-1] if results else {}
    subtype, cost, is_error = result.get("subtype"), result.get("total_cost_usd"), result.get("is_error")
    said = result.get("result", "")
    if subtype is not None and not isinstance(subtype, str):
        raise ValueError(f"a result's subtype must be a string, got {subtype!r}")
    if cost is not None and (isinstance(cost, bool) or not isinstance(cost, int | float) or cost < 0):
        raise ValueError(f"a result's total_cost_usd must be a number, got {cost!r}")
    if is_error is not None and not isinstance(is_error, bool):
        raise ValueError(f"a result's is_error must be true or false, got {is_error!r}")
    if not isinstance(said, str):
        raise ValueError(f"a result's result must be a string, got {said!r}")
    return LogResult(subtype, None if cost is None else float(cost), is_error, said)
