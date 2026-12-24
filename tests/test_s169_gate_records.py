"""S-169-21: the types of the gate's records (the tick, the ticks, the sessions, the handed list) are
in `domain.gate.gate_records`, their codec in `store.gate_records`, and the files the previous release
wrote read the same. `tests/fixtures/gate_records` holds what shipmill 0.385.0 wrote and read back
(its `write.py` says how); a file this tree writes from the same values is those bytes again, so a
host that goes back to that release reads it as its own"""

import json
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

import pytest

from shipmill import catch_up, gate, gate_files, history, plugin, tick_read, walk, worktrees
from shipmill.domain.gate import gate_records as records
from shipmill.errors import ReleaseError
from shipmill.refused import CATALOGUE
from shipmill.store import gate_records as codec

from .fixtures.gate_records import write as fixture

FILES = Path(__file__).parent / "fixtures" / "gate_records"
READ = (FILES / "read.txt").read_text(encoding="utf-8").splitlines()


def read_by_0_385(kind: str) -> list[str]:
    """The reprs of one kind of record as shipmill 0.385.0 read the files"""
    return [line for line in READ if line.partition("(")[0].split()[-1] == kind]


def line_of(record: object) -> str:
    return json.dumps(record, separators=(",", ":"))


def text(name: str) -> str:
    return (FILES / name).read_text(encoding="utf-8")


def test_s169_21_the_tick_reads_and_writes_as_the_previous_release_did(tmp_path: Path) -> None:
    """The tick: every key at once, none of the later ones, and one kept from a release below the
    re-exec floor"""
    names = ("tick.json", "tick-quiet.json", "tick-below-floor.json")
    found = [codec.load_tick(FILES / name, CATALOGUE) for name in names]
    assert [repr(t) for t in found] == read_by_0_385("TickRecord")
    assert found[0] is not None and found[0].record() == fixture.whole_tick().record()
    for name, tick in zip(names, found, strict=True):
        assert tick is not None and type(tick) is records.TickRecord
        codec.save_tick(tmp_path / name, tick)
        assert (tmp_path / name).read_text(encoding="utf-8") == text(name)


def test_s169_21_the_ticks_read_as_the_previous_release_read_them(tmp_path: Path) -> None:
    """The ticks: a launch of two sessions with every key a line can hold but tier 6's, a stalled
    tick and a quiet one"""
    found = codec.load_ticks(FILES / codec.TICKS)
    assert [repr(t) for t in found] == read_by_0_385("TickLine")
    assert [type(t) for t in found] == [records.TickLine] * 3
    assert [len(t.started()) for t in found] == [2, 0, 0]
    for tick in found:
        codec.append(tmp_path / codec.TICKS, tick.record)
    assert (tmp_path / codec.TICKS).read_text(encoding="utf-8") == text(codec.TICKS)


def test_s169_21_the_sessions_read_and_write_as_the_previous_release_did() -> None:
    """The sessions: one that ended ok, one the gate stopped, and a limit end with its unpushed
    worktree"""
    found = codec.load_sessions(FILES / codec.SESSIONS_JOURNAL)
    assert [repr(e) for e in found.values()] == read_by_0_385("SessionEnd")
    assert [type(e) for e in found.values()] == [records.SessionEnd] * 3
    assert "".join(line_of(e.record()) + "\n" for e in found.values()) == text(codec.SESSIONS_JOURNAL)


def test_s169_21_the_handed_list_reads_and_writes_as_the_previous_release_did(tmp_path: Path) -> None:
    """The handed list: a hand of each shape, read as the domain's list and as the walk's"""
    found = codec.load_hands(FILES / codec.HANDED)
    assert [f"{key}: {hand!r}" for key, hand in found.items()] == read_by_0_385("Hand")
    assert found == fixture.hands().hands and walk.Handed.load(FILES / codec.HANDED) == fixture.hands()
    codec.save_hands(tmp_path / "core.json", found)
    walk.Handed(found).save(tmp_path / "walk.json")
    for name in ("core.json", "walk.json"):
        assert (tmp_path / name).read_text(encoding="utf-8") == text(codec.HANDED)


def test_s169_21_a_gate_writes_the_files_the_previous_release_wrote(tmp_path: Path) -> None:
    """The same values through the gate's own writers, `history_step` included, give the same bytes,
    so the previous release reads this one's files as it reads its own"""
    fixture.write(tmp_path)
    written = {p.name: p.read_text(encoding="utf-8") for p in tmp_path.iterdir()}
    assert written == {name: text(name) for name in written} and len(written) == 6
    assert fixture.read(tmp_path).splitlines() == READ


def test_s169_21_the_handed_list_keeps_its_class() -> None:
    """The walk's list judges the walk's items, so a rule of the domain's list hands it back whole"""
    for hands in (fixture.hands(), records.Handed(fixture.hands().hands)):
        assert type(hands.without(fixture.FIRST)) is type(hands)
    assert issubclass(walk.Handed, records.Handed)


def test_s169_21_a_tick_with_a_key_of_a_later_release_reads_without_it(tmp_path: Path) -> None:
    """D-164: a gate back on this release reads the file a later one wrote; a known key's bad value
    still fails, naming the file"""
    path = tmp_path / codec.TICK
    kept = json.loads(text("tick.json"))
    path.write_text(json.dumps(kept | {"of_a_later_release": 1}), encoding="utf-8")
    assert codec.load_tick(path, CATALOGUE) == codec.load_tick(FILES / codec.TICK, CATALOGUE)
    path.write_text(json.dumps(kept | {"failing": {"since": None}}), encoding="utf-8")
    with pytest.raises(ReleaseError, match=r"tick\.json is malformed \(failing: expected exactly since and count"):
        codec.load_tick(path, CATALOGUE)


def names(module: object, wanted: Iterable[str]) -> dict[str, object]:
    return {name: getattr(module, name) for name in wanted}


def test_s169_21_the_types_are_in_domain_and_the_codec_in_store() -> None:
    """Each record's type is `domain.gate.gate_records`' and its reader `store.gate_records`', and the old
    modules hold the same objects under the names old code imports"""
    for module, moved in (
        (gate, "TickRecord Running LiveRunning LiveRecord LastResult HandedPull HandWhy InFlight Action"),
        (gate, "PruneRun SandboxRefused PrecheckRun Failing SweepMark After"),
        (history, "TickLine SessionEnd Launched Phases Ready Wait WaitFrom"),
        (walk, "Hand Head End WaitedItem Landed Flight Backoff NotTaken Waits"),
        (gate_files, "TickSeen"),
        (tick_read, "ReadsAs Reader"),
        (plugin, "Switch"),
        (catch_up, "CatchUp How"),
        (worktrees, "Unpushed"),
    ):
        found = names(module, moved.split())
        assert found == names(records, moved.split())
        assert {getattr(t, "__module__", None) for t in found.values()} == {records.__name__}
    for module, moved in (
        (gate, "save_tick items_of"),
        (history, "load_ticks load_sessions append"),
        (gate_files, "load_hands hand_of load_tick_seen malformed moment"),
    ):
        assert names(module, moved.split()) == names(codec, moved.split())


def test_s169_21_reading_a_record_loads_no_gate_walk_or_github_client() -> None:
    """A read of a gate, such as slice 11's `history`, reads the records without the modules that
    write them"""
    code = "import sys, shipmill.store.gate_records; print(*(m for m in sys.modules if m.startswith('shipmill.')))"
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split()
    assert {m.split(".")[1] for m in found} == {"domain", "policy", "store"}
