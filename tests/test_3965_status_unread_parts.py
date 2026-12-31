"""#3965: plain `shipmill status` says beside its verdict whether every part of the facts was read, and an IDLE
over facts with a part never read here says it found nothing to do in what was read, naming `status --fresh`"""

import json
from collections.abc import Mapping
from pathlib import Path

from shipmill.domain.gate.kept_report import KeptReport
from shipmill.domain.items.listing import Listing, RecordedWaits
from shipmill.store.gate_snapshot import SNAPSHOT, save_snapshot
from shipmill.store.kept_report import save_report

from .test_3843_status_from_kept import HOUR, OFF_HOST, gate_here, no_live
from .test_s169_status import NOW, Reads, checkout, host, shipmill

HOSTED = 'name = "web"\nmode = "off"\n'  # no [agents], so no App to ask for: no reason but the facts' own
FULL_READ = "goals, plans, stalled chains and the rest"
EMPTY = KeptReport(NOW - HOUR, (), (), (), None)


def nothing_open(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
    return Listing({})


def readings_only(state: Path) -> None:
    """The gate's triage readings, an hour old and placing no issue, and no full read of the goals ever kept"""
    save_snapshot(state / SNAPSHOT, NOW - HOUR, [], (), (1, 2, 3, 4), (), ())
    kept = json.loads((state / SNAPSHOT).read_text(encoding="utf-8"))
    read = (NOW - HOUR).isoformat()
    (state / SNAPSHOT).write_text(json.dumps(kept | {"triage": {}, "read": read}), encoding="utf-8")


def test_s009_28_a_part_never_read_says_so_beside_the_verdict_and_qualifies_nothing_to_do(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", HOSTED)
    readings_only(gate_here(root))
    given, _ = no_live(tmp_path, listing=nothing_open)
    ran = shipmill(given, "--repo", str(root), "status", "--json")
    assert ran.answer["verdict"] == "IDLE", ran.answer["reasons"]
    assert ran.answer["complete"] is False
    assert ran.answer["unread"] == [FULL_READ]
    assert [p["part"] for p in ran.answer["facts"] if p["at"] is None] == [FULL_READ]
    (said,) = ran.answer["working"]
    assert said.startswith("nothing to do in what was read; ")
    assert said.endswith(" status --fresh reads the rest")


def test_s009_28_a_full_kept_read_is_complete_and_reads_as_before(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", HOSTED)
    save_report(gate_here(root), EMPTY)
    given, _ = no_live(tmp_path, listing=nothing_open)
    ran = shipmill(given, "--repo", str(root), "status", "--json")
    assert ran.answer["verdict"] == "IDLE", ran.answer["reasons"]
    assert (ran.answer["complete"], ran.answer["unread"]) == (True, [])
    assert ran.answer["working"] == ["nothing to do"]


def test_s009_28_a_fresh_read_is_complete(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", HOSTED)
    readings_only(gate_here(root))
    given = host(tmp_path, Reads(rows=()), **{**OFF_HOST, "listing": nothing_open})
    ran = shipmill(given, "--repo", str(root), "status", "--fresh", "--json")
    assert ran.answer["verdict"] == "IDLE", ran.answer["reasons"]
    assert (ran.answer["complete"], ran.answer["unread"]) == (True, [])
    assert ran.answer["working"] == ["nothing to do"]
