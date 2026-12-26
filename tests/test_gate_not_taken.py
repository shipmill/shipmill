"""#2486: every open issue appears in the walk's record. The ones the walk can't take (a state
with no tier: NEEDS_DECISION, WITH_PERSON, BLOCKED, ...) come from the newest tier 6 read's
readings snapshot.json keeps, with their state, holder (#2485's one rule) and step: tick.json and
`--json` list them, a QUIET or UNCHANGED line ends with their summary, and ticks.jsonl keeps, per
walk, the rows read and the list. Reading the kept list reads nothing of GitHub (D-154)"""

import datetime as dt
import json
from typing import Any

from shipmill.autonomy import Autonomy
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.walk_records import ListedMark
from shipmill.host.git import Git, state_dir
from shipmill.roles import resolve
from shipmill.store.gate_records import TICK
from shipmill.store.walk_records import LISTED, save_listed

from .old_tick import load_tick, tick_lines, tick_record
from .test_gate import HOST
from .test_gate_precheck import Forge, at, first
from .test_gate_precheck import tick as precheck_tick
from .test_gate_walk import LATER, NOW, PRS, Source, cfg, tick
from .test_gate_walk import checkout as checkout
from .test_state_from_labels import T0, Listed4, item, listing

OBSERVING = cfg(land=Autonomy.OBSERVE)  # the open pull request is no work: the walk ends QUIET
FLAGS = ["--role", f"maintainer={HOST}"]  # what the gate reads with under roles=resolve


def reading(number: int, state: str, **extra: Any) -> dict[str, Any]:
    """One open issue's tier 6 reading as triage_state.py --patch keeps it"""
    return {
        "number": number,
        "state": state,
        "title": f"issue {number}",
        "note": "",
        "links": [],
        "due": None,
        "updated": "2026-10-27T09:00:00Z",
        **extra,
    }


def readings(*rows: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(r["number"]): r for r in rows}


WAITING = readings(
    reading(7, "NEEDS_PR"),  # takeable: a row of tier 6, never in the not-taken list
    reading(12, "NEEDS_DECISION"),
    reading(15, "WITH_PERSON", assignees=[HOST], teams=[]),  # assigned to the maintainer
    reading(20, "BLOCKED"),
    reading(21, "WITH_PERSON", assignees=["bo"], teams=[]),
)
LISTED_ISSUES = [
    {"number": 12, "state": "NEEDS_DECISION", "holder": "maintainer", "step": "decide"},
    {"number": 15, "state": "WITH_PERSON", "holder": "maintainer", "step": "person"},
    {"number": 20, "state": "BLOCKED", "holder": "nobody", "step": None},
    {"number": 21, "state": "WITH_PERSON", "holder": "people", "step": "person"},
]
SUMMARY = "2 on you (#12, #15), 1 blocked, 1 with person"


def keep(git: Git, triage: dict[str, dict[str, Any]], read: dt.datetime, flags: list[str] = FLAGS) -> None:
    """snapshot.json as a walk's tier 6 read left it: its flags and every open issue's reading"""
    path = state_dir(git) / "snapshot.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"flags": flags, "triage": triage, "inputs": "abc", "reconciled": read.isoformat(), "read": read.isoformat()}
    path.write_text(json.dumps(data), encoding="utf-8")


def tick_json(git: Git) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((state_dir(git) / "tick.json").read_text(encoding="utf-8"))
    return found


def journal(git: Git) -> list[dict[str, Any]]:
    text = (state_dir(git) / "ticks.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_a_quiet_tick_names_the_issues_waiting_on_the_maintainer(checkout: Git) -> None:
    keep(checkout, WAITING, NOW + dt.timedelta(minutes=1))  # read by this tick's walk
    decision = tick(checkout, Source({3: [PRS]}), agents=OBSERVING, roles=resolve)
    assert decision.action is Action.QUIET
    assert decision.reason.endswith(f"; waiting: {SUMMARY}")
    listed = {"at": (NOW + dt.timedelta(minutes=1)).isoformat(), "count": 4, "issues": LISTED_ISSUES}
    assert tick_json(checkout)["not_taken"] == listed
    assert tick_record(decision, None, (), (), False)["not_taken"] == listed


def test_a_not_taken_entry_a_later_shipmill_no_longer_reads_never_fails_tick_json(checkout: Git) -> None:
    # an upgrade that renames a state, gives one a tier, or changes a holder or step value must not
    # make every later tick fail on tick.json: nothing reads not_taken back to decide anything
    keep(checkout, WAITING, NOW)
    tick(checkout, Source({3: [PRS]}), agents=OBSERVING, roles=resolve)
    path = state_dir(checkout) / TICK
    data = tick_json(checkout)
    data["not_taken"]["issues"] += [
        {"number": 30, "state": "RENAMED_SINCE", "holder": "maintainer", "step": "decide"},
        {"number": 31, "state": "NEEDS_PR", "holder": "nobody", "step": None},  # a state with a tier now
        {"number": 32, "state": "BLOCKED", "holder": "someone_new", "step": None},
        {"number": 33, "state": "WITH_PERSON", "holder": "people", "step": "a_new_step"},
    ]
    data["not_taken"]["count"] = 8
    path.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_tick(path)
    assert loaded is not None and loaded.not_taken is not None
    assert [w.number for w in loaded.not_taken.issues] == [12, 15, 20, 21]  # those it still reads
    tick(checkout, Source({3: [PRS]}), LATER, agents=OBSERVING, roles=resolve)  # and the next tick runs


def test_the_printed_line_ends_with_the_waiting_list_then_why_it_checked(checkout: Git) -> None:
    source, forge = Source({3: [PRS]}), Forge()
    first(checkout, source, forge)
    keep(checkout, WAITING, at(15))
    forge.head = "h2"  # the pre-check reads a move: the change check runs, and the line says why
    decision = precheck_tick(checkout, source, forge, at(15), agents=OBSERVING, roles=resolve)
    assert decision.action is Action.QUIET
    assert f"; waiting: {SUMMARY}; checked: moved" in tick_lines(decision, None, (), (), False)[0]


def test_a_tick_without_kept_readings_says_nothing_more(checkout: Git) -> None:
    decision = tick(checkout, Source({3: [PRS]}), agents=OBSERVING, roles=resolve)
    assert decision.action is Action.QUIET and "waiting" not in decision.reason
    assert "not_taken" not in tick_json(checkout)
    assert "not_taken" not in tick_record(decision, None, (), (), False)


def test_a_malformed_snapshot_is_no_list_and_fails_nothing(checkout: Git) -> None:
    path = state_dir(checkout) / "snapshot.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    decision = tick(checkout, Source({3: [PRS]}), agents=OBSERVING, roles=resolve)
    assert decision.action is Action.QUIET and "waiting" not in decision.reason


def test_a_reading_whose_number_is_no_whole_number_is_no_list(checkout: Git) -> None:
    # a number tick.json can't read back would fail every later tick; mixed with ints, the sort fails this one
    keep(checkout, readings(reading(3, "BLOCKED"), {**reading(12, "NEEDS_DECISION"), "number": "12"}), NOW)
    decision = tick(checkout, Source({3: [PRS]}), agents=OBSERVING, roles=resolve)
    assert decision.action is Action.QUIET and "waiting" not in decision.reason
    tick(checkout, Source({3: [PRS]}), LATER, agents=OBSERVING, roles=resolve)  # reads tick.json back


def test_a_walk_that_skips_tiers_4_and_6_reports_the_kept_list_with_its_age(checkout: Git) -> None:
    agents = cfg(land=Autonomy.OBSERVE, state_labels=True)
    source = Listed4({3: [PRS]}, listed=listing(item(7)))
    tick(checkout, source, agents=agents, roles=resolve)  # no listed.json and a sweep due: reads both tiers
    save_listed(state_dir(checkout) / LISTED, ListedMark(T0, frozenset({7})))  # a walk since handed none
    keep(checkout, WAITING, NOW - dt.timedelta(hours=2))
    source.reads.clear()
    source.signature = "moved"  # a change, and no item written on since listed.json
    decision = tick(checkout, source, LATER, agents=agents, roles=resolve)
    assert decision.action is Action.QUIET
    assert source.reads == ["changes", "tier 1", "tier 2", "tier 3", "list"]  # no read for the kept list
    assert decision.reason.endswith(f"; waiting, read 2 h ago: {SUMMARY}")
    assert tick_json(checkout)["not_taken"]["at"] == (NOW - dt.timedelta(hours=2)).isoformat()


def test_a_tick_with_no_change_reports_the_kept_list_and_reads_no_tier(checkout: Git) -> None:
    source = Source({3: [PRS]}, signature="same")
    tick(checkout, source, agents=OBSERVING, roles=resolve)
    keep(checkout, WAITING, NOW)
    source.reads.clear()
    decision = tick(checkout, source, LATER, agents=OBSERVING, roles=resolve)
    assert decision.action is Action.QUIET and decision.reason.startswith("no change since")
    assert source.reads == ["changes"]
    assert decision.reason.endswith(f"; waiting, read 15 min ago: {SUMMARY}")


def test_ticks_jsonl_keeps_each_walks_rows_and_not_taken_list(checkout: Git) -> None:
    source = Source({3: [PRS]}, signature="same")
    keep(checkout, WAITING, NOW)
    tick(checkout, source, agents=OBSERVING, roles=resolve, clock=lambda: NOW)  # the journal keeps 30 days
    tick(checkout, source, LATER, agents=OBSERVING, roles=resolve, clock=lambda: LATER)  # no change: no walk
    walked, quiet = journal(checkout)
    assert walked["rows"] == [{"kind": "PRS_OPEN", "numbers": [3]}]
    assert walked["not_taken"] == {"at": NOW.isoformat(), "count": 4, "issues": LISTED_ISSUES}
    assert "rows" not in quiet and "not_taken" not in quiet


def test_the_journal_and_the_line_stay_bounded(checkout: Git) -> None:
    many = readings(*(reading(n, "NEEDS_DECISION") for n in range(100, 160)))
    keep(checkout, many, NOW)
    decision = tick(checkout, Source({3: [PRS]}), agents=OBSERVING, roles=resolve, clock=lambda: NOW)
    assert decision.reason.endswith("; waiting: 60 on you (#100, #101, #102, #103, #104, and 55 more)")
    (line,) = journal(checkout)
    assert line["not_taken"]["count"] == 60 and len(line["not_taken"]["issues"]) == 50
    assert len(tick_json(checkout)["not_taken"]["issues"]) == 60
    assert len(json.dumps(line["not_taken"], separators=(",", ":"))) < 4096  # as the journal writes it


def test_the_holder_is_read_with_the_roles_the_readings_were_read_with(checkout: Git) -> None:
    keep(checkout, WAITING, NOW, flags=[])  # no --role: no maintainer resolved, so #15 stays people's
    decision = tick(checkout, Source({3: [PRS]}), agents=OBSERVING)
    assert decision.reason.endswith("; waiting: 1 on you (#12), 1 blocked, 2 with person")
