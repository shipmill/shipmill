"""S-173-12 and S-173-13: the files a gate's walk and its sessions leave for the next tick are read, and
written back byte for byte, by the codecs in `store`, whose types are `domain.gate`'s.
`tests/fixtures/gate_state` holds what shipmill 0.415.1 wrote and read back (its `write.py.txt` says
how), so a host that goes back to that release reads this one's files as its own. The tick's own files
and the handed list are `test_s169_gate_records.py`'s"""

import datetime as dt
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.start_record import Hold, Start
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.clause import HoldState, Kind
from shipmill.store import gate_snapshot, session_waits, walk_records
from shipmill.store.gate_records import HANDED
from shipmill.store.gate_snapshot import SNAPSHOT, kept_links, not_taken, save_snapshot, snapshot_of, state_counts
from shipmill.store.launches import RECORD
from shipmill.store.session_waits import DECISIONS, DENIED_RECORD, LAST_RESULT, SANDBOX_READ, WAITING
from shipmill.store.walk_records import CURSOR, HELD, LISTED, QUESTIONS, SWEEP, SWEEP_FAILED

FILES = Path(__file__).parent / "fixtures" / "gate_state"
READ = (FILES / "read.txt").read_text(encoding="utf-8").splitlines()
EAST = dt.datetime(2026, 12, 25, 11, 15, 7, 250000, tzinfo=dt.timezone(dt.timedelta(hours=2)))
FLAGS = ("--role", "maintainer=amy", "--parked-days", "14")

type Load = Callable[[Path], Any]
type Save = Callable[[Path, Any], None]


def save_held(path: Path, kept: tuple[dt.datetime, Any]) -> None:
    walk_records.save_held(path, kept[1], kept[0])


CODECS: tuple[tuple[str, Load, Save], ...] = (
    (CURSOR, walk_records.load_cursor, walk_records.save_cursor),
    (f"bare-{CURSOR}", walk_records.load_cursor, walk_records.save_cursor),
    (SWEEP, walk_records.load_swept, walk_records.save_swept),
    (f"bare-{SWEEP}", walk_records.load_swept, walk_records.save_swept),
    (f"failed-{SWEEP}", walk_records.load_swept, walk_records.save_swept),
    (SWEEP_FAILED, walk_records.load_sweep_failed, walk_records.save_sweep_failed),
    (LISTED, walk_records.load_listed, walk_records.save_listed),
    (QUESTIONS, walk_records.load_questions, walk_records.save_questions),
    (HELD, walk_records.load_held, save_held),
    (WAITING, session_waits.load_waiting, session_waits.save_waiting),
    (DECISIONS, session_waits.load_decisions, session_waits.save_decisions),
    (DENIED_RECORD, session_waits.load_denied, session_waits.save_denied),
    (LAST_RESULT, session_waits.load_last_result, session_waits.save_last_result),
    (SANDBOX_READ, session_waits.load_sandbox_read, session_waits.save_sandbox_read),
)
"""Each file, in `read.txt`'s order, with its reader and its writer"""

KEYS: dict[str, set[str]] = {
    CURSOR: {"at", "signature", "base_red", "claims_until"},
    SWEEP: {"at", "rows", "tag", "upgrades", "permissions", "claims"},
    SWEEP_FAILED: {"at", "count", "error"},
    LISTED: {"at", "open"},
    QUESTIONS: {"limit", "free", "waiting", "held"},
    HELD: {"at", "held"},
    LAST_RESULT: {"at", "item", "session"},
    SANDBOX_READ: {"session"},
    SNAPSHOT: {"at", "flags", "precheck", "tiers", "rows", "triage", "inputs", "reconciled", "read"},
}
"""The keys of each file that is one record, with every key it can hold"""

ENTRY_KEYS: dict[str, set[str]] = {
    WAITING: {"since", "notified"},
    DECISIONS: {"since", "notified"},
    DENIED_RECORD: {"command", "session", "at", "notified"},
}
"""The keys of an entry, in a file that maps a session, an item or a tool to one"""


def plain(shown: str) -> str:
    """A repr with an upgrade's id as its text, which slice 13 keeps as `str` and 0.415.1 as `UpgradeId`,
    and with 0.415.1's name of the proposal's class, `Proposed`"""
    return re.sub(r"UpgradeId\(value=('[^']*')\)", r"\1", shown).replace("(ProposedUpgrade(", "(Proposed(")


def the_walk(path: Path) -> None:
    """snapshot.json as the walk of `write.py.txt` keeps it, over tier 6's readings"""
    held = Start("NEEDS_PR", (Hold(Kind.BLOCKER, "octo/demo#5", HoldState.OPEN, pr=6),))
    plans = WatchRow("PLANS", "octo/demo", "PLAN_DUE G-1", True, (), "shipmill goal plan")
    stalled = WatchRow("BOT_STALLED", "release", "no run since «Monday»", False)
    walked = [
        WatchRow("PRS_OPEN", "octo/demo", "#8", True, ((8, "5f3c" * 10),)),
        WatchRow("ISSUES", "octo/demo", "NEEDS_PR #30", True, (), "fix it", True, ((30, 2),), ((30, held),), True),
        stalled,
    ]
    reads: list[dict[str, str | None]] = [{"path": "repos/octo/demo/issues", "etag": 'W/"1"', "digest": None}]
    save_snapshot(path, EAST, FLAGS, reads, (1, 2, 3, 4, 6), walked, (plans, stalled))


@pytest.mark.parametrize(("at", "name", "load"), [(i, n, load) for i, (n, load, _) in enumerate(CODECS)])
def test_s173_12_a_file_the_last_release_wrote_reads_as_that_release_read_it(at: int, name: str, load: Load) -> None:
    found = load(FILES / name)
    if name == LISTED:  # a set has no order of its own
        found = (found.at, sorted(found.open))
    assert plain(repr(found)) == plain(READ[at])


@pytest.mark.parametrize(("name", "load", "save"), CODECS)
def test_s173_12_a_file_is_written_back_byte_for_byte(name: str, load: Load, save: Save, tmp_path: Path) -> None:
    save(tmp_path / name, load(FILES / name))
    assert (tmp_path / name).read_bytes() == (FILES / name).read_bytes()


def test_s173_12_the_snapshot_reads_as_the_last_release_read_it() -> None:
    """snapshot.json, with the walk's part and with tier 6's readings alone"""
    found: list[object] = []
    for path in (FILES / SNAPSHOT, FILES / f"triage-{SNAPSHOT}"):
        found += [not_taken(path), snapshot_of(path), state_counts(path), sorted(kept_links(path))]
    assert [repr(f) for f in found] == READ[len(CODECS) :]


def test_s173_12_the_snapshot_is_written_byte_for_byte_over_the_readings_it_keeps(tmp_path: Path) -> None:
    path = tmp_path / SNAPSHOT
    shutil.copyfile(FILES / f"triage-{SNAPSHOT}", path)
    the_walk(path)
    assert path.read_bytes() == (FILES / SNAPSHOT).read_bytes()


# proves: S-003-9, S-005-13, S-048-24, S-120-7
@pytest.mark.parametrize(("name", "load"), [(n, load) for n, load, _ in CODECS])
def test_s173_12_a_missing_file_is_none_and_a_malformed_one_fails_with_its_fix(
    name: str, load: Load, tmp_path: Path
) -> None:
    path = tmp_path / name
    assert not load(path)  # None, or no entry
    for text in ("{", "[]", '{"of_a_later_release": 1}'):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ShipmillError, match="is malformed") as refused:
            load(path)
        assert str(path) in str(refused.value) and refused.value.fix == f"rm {path}"
        assert path.read_text(encoding="utf-8") == text  # it stays for a person to read


AT = "2026-12-28T09:00:00+00:00"
UNZONED = "2026-12-28T09:00:00"
EMPTY: tuple[object, ...] = ([], {}, None)


# proves: S-003-9, S-005-13, S-112-14, S-130-14
@pytest.mark.parametrize(
    ("load", "malformed"),
    [
        (
            session_waits.load_waiting,
            [
                {"s1": {"since": AT}},
                {"s1": {"since": AT, "notified": None, "later": 1}},
                {"s1": {"since": "yesterday", "notified": None}},
                {"s1": {"since": UNZONED, "notified": None}},
                {"s1": {"since": AT, "notified": 5}},
            ],
        ),
        (
            session_waits.load_decisions,
            [{key: {"since": AT, "notified": None}} for key in ("x7", "07", "0", "-7", "")]
            + [{"7": {"since": 5, "notified": None}}],
        ),
        (
            walk_records.load_sweep_failed,
            [{"at": AT, "count": count, "error": "e"} for count in (0, -1, True, 1.5, "2")]
            + [{"at": "soon", "count": 1, "error": "e"}, {"at": AT, "count": 1, "error": None}],
        ),
        (
            walk_records.load_held,
            [{"at": AT, "held": held} for held in EMPTY]
            + [{"at": AT, "held": {key: ["blocker"]}} for key in ("#9", "09", "0", "x")]
            + [
                {"at": AT, "held": {"9": clauses}}
                for clauses in ([], "blocker", ["unknown"], ["blocker", "blocker"], ["wip", "blocker"])
            ]
            + [{"at": UNZONED, "held": {"9": ["blocker"]}}],
        ),
    ],
    ids=["waiting", "decisions", "sweep-failed", "held"],
)
def test_s173_12_a_file_whose_values_are_malformed_fails_with_its_path(
    load: Load, malformed: list[dict[str, object]], tmp_path: Path
) -> None:
    path = tmp_path / "kept.json"
    for data in malformed:
        path.write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(ShipmillError, match="is malformed") as refused:
            load(path)
        assert str(path) in str(refused.value), data


def test_s173_13_no_file_gains_loses_or_renames_a_key(tmp_path: Path) -> None:
    """Every key a file can hold, as this tree writes it: no more, none fewer than 0.415.1's"""
    for name, load, save in CODECS:
        save(tmp_path / name, load(FILES / name))
    shutil.copyfile(FILES / f"triage-{SNAPSHOT}", tmp_path / SNAPSHOT)
    the_walk(tmp_path / SNAPSHOT)
    for name, keys in KEYS.items():
        assert set(json.loads((tmp_path / name).read_text(encoding="utf-8"))) == keys, name
    for name, keys in ENTRY_KEYS.items():
        entries = json.loads((tmp_path / name).read_text(encoding="utf-8")).values()
        assert [set(e) for e in entries] == [keys] * len(entries) and entries, name


def test_s173_13_every_file_these_modules_name_is_covered() -> None:
    """A file named later in the three codecs fails here until its keys are listed"""
    named = {
        value
        for module in (walk_records, session_waits, gate_snapshot)
        for name, value in vars(module).items()
        if name.isupper() and isinstance(value, str) and value.endswith(".json")
    }
    # the launch's file and the hands' are read by two of them and named by `gate_records` and `launches`
    assert named - {RECORD, HANDED} == KEYS.keys() | ENTRY_KEYS.keys()
