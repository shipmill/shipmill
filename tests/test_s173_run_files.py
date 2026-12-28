"""Spec 173, slice 17: what a run's record, its journal line and a host's pauses look like in their files
(`store/tick_journal.py`, `store/gate_records.py`, `store/host_pauses.py`), and the reads that say a fetch is needed.
`holds` names the old whole-tick cases each test holds"""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.gate_records import (
    End,
    LiveRecord,
    LiveRunning,
    NotTaken,
    Running,
    Switch,
    TickRecord,
    Wait,
    WaitFrom,
    Waits,
)
from shipmill.domain.gate.host_pause import DISK_FLOOR, Rate
from shipmill.domain.gate.launched import SessionBegun
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.gate.precheck import HEAD_READ, LATEST, KeptRead, PrecheckReads, Read
from shipmill.domain.gate.tick_items import TickItems
from shipmill.domain.gate.tick_journal import LaunchedItem, LogResult, Noted, TickEntry
from shipmill.domain.gate.tick_report import TickTold
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.state import StateName
from shipmill.forge.plugin_release import loaded
from shipmill.policy.autonomy import Hold
from shipmill.policy.refused_key import RefusedKey
from shipmill.refused import CATALOGUE
from shipmill.store.gate_cli import load_cli, save_cli
from shipmill.store.gate_records import append, load_tick, load_ticks, save_tick
from shipmill.store.host_pause import HostSeams, host_paused, noted_host
from shipmill.store.host_pauses import PAUSES, load_pauses
from shipmill.store.tick_journal import entry_record, log_result
from shipmill.version import Version

from .old_cases import holds
from .run_world import ENDED, ONE, TWO, RunWorld
from .tick_world import MINUTE, NOW


def waiting(*numbers: int) -> NotTaken:
    return NotTaken(NOW, tuple(Waits(n, StateName("NEEDS_DECISION"), Holder.MAINTAINER, None) for n in numbers))


RECORD = TickRecord(NOW, "LAUNCH", "work", None, None)
FULL = TickEntry(
    replace(RECORD, not_taken=waiting(12), items=TickItems((), {}, {}, None).record()),
    ENDED,
    ONE,
    "NEW #3",
    6,
    (Noted("ISSUES NEW", (3,)),),
    "the disk is full",
    (Noted("ISSUES NEW", (3, 4)),),
    waiting(12),
    {"NEW": 2},
    (LaunchedItem(ONE, "NEW #3"), LaunchedItem(TWO, None)),
    (SessionBegun(ONE, NOW + MINUTE), SessionBegun(TWO, NOW + 2 * MINUTE)),
    (Wait(ONE, 3, NOW, WaitFrom.SEEN, 60),),
)


# -- the tick's line


def test_a_ticks_line_reads_back_as_the_tick_wrote_it(tmp_path: Path) -> None:
    path = tmp_path / "ticks.jsonl"
    append(path, entry_record(FULL))
    [found] = load_ticks(path)
    assert (found.at, found.ended, found.action, found.session, found.item) == (NOW, ENDED, "LAUNCH", ONE, "NEW #3")
    assert [(o.session, o.item, o.start) for o in found.started()] == [
        (ONE, "NEW #3", NOW + MINUTE),
        (TWO, None, NOW + 2 * MINUTE),
    ]
    assert (found.waits, found.states) == (FULL.waits, {"NEW": 2})
    line = json.loads(path.read_text(encoding="utf-8"))
    assert (line["tier"], line["cache_error"]) == (6, "the disk is full")
    assert line["findings"] == [{"kind": "ISSUES NEW", "numbers": [3]}]
    assert line["rows"] == [{"kind": "ISSUES NEW", "numbers": [3, 4]}]
    assert line["not_taken"]["count"] == 1 and not {"items", "next"} & set(line)


def test_a_key_only_a_walk_or_a_launch_has_is_left_out_without_one() -> None:
    bare = entry_record(TickEntry(replace(RECORD, not_taken=waiting(12)), ENDED))
    assert (bare["session"], bare["item"], bare["tier"], bare["findings"]) == (None, None, None, [])
    assert not {"cache_error", "rows", "not_taken", "states", "launches", "starts", "waits"} & set(bare)
    walked = entry_record(TickEntry(RECORD, ENDED, rows=()))
    assert walked["rows"] == [] and not {"not_taken", "states"} & set(walked)


@holds("test_gate_not_taken::test_the_journal")
def test_a_line_names_fifty_of_the_issues_no_walk_can_take_and_counts_them_all() -> None:
    kept = waiting(*range(100, 160))
    line = entry_record(TickEntry(replace(RECORD, not_taken=kept), ENDED, rows=(), not_taken=kept))
    found = line["not_taken"]
    assert isinstance(found, dict) and (found["count"], len(found["issues"])) == (60, 50)


# -- the last result of a session's log


def test_a_log_says_what_its_last_result_says() -> None:
    first = {"type": "result", "subtype": "error_max_turns", "total_cost_usd": 1, "is_error": True, "result": "a"}
    last = {"type": "result", "subtype": "success", "total_cost_usd": 2, "is_error": False, "result": "b"}
    assert log_result([first, {"type": "user"}, last, {"type": "system"}]) == LogResult("success", 2.0, False, "b")
    assert log_result([{"type": "result"}]) == log_result([]) == LogResult()


@holds("test_gate_journal_gaps::test_s173_24_a_malformed_result")
@pytest.mark.parametrize(
    ("wrong", "said"),
    [
        ({"subtype": 5}, "subtype"),
        ({"total_cost_usd": "2"}, "total_cost_usd"),
        ({"total_cost_usd": True}, "total_cost_usd"),
        ({"total_cost_usd": -1}, "total_cost_usd"),
        ({"is_error": "no"}, "is_error"),
        ({"result": 5}, "result's result"),
    ],
)
def test_a_result_of_another_shape_is_refused(wrong: dict[str, object], said: str) -> None:
    with pytest.raises(ValueError, match=said):
        log_result([{"type": "result", **wrong}])


# -- tick.json


def test_the_refusals_are_the_settings_own_and_read_back_as_written_whatever_the_catalogue(tmp_path: Path) -> None:
    """R-16: v2 matches a refusal to no catalogue, so one that this release's lacks reads back whole"""
    path, world = tmp_path / "tick.json", RunWorld()
    known = RefusedKey(CATALOGUE[0].table, CATALOGUE[0].key, "001", "what the settings said", "do this")
    unknown = RefusedKey("[agents]", "a_key_of_another_release", "999", "nothing", "remove it")
    world.told = TickTold((known, unknown))
    world.run()
    save_tick(path, world.recorded())
    found = load_tick(path)
    assert found is not None and found.refused == (known, unknown)
    assert json.loads(path.read_text(encoding="utf-8"))["refused"] == [known.record(), unknown.record()]


@holds("test_gate_switch::test_2497_a_switch_refused", "test_gate_switch::test_2497_the_tick_records")
def test_a_switch_is_in_tick_json_unless_the_plugins_version_would_refuse_the_key(tmp_path: Path) -> None:
    path, world = tmp_path / "tick.json", RunWorld()
    here = Version.parse("1.0.0")
    for target, error, kept in (("1.1.0", None, True), ("1.1.0", "uvx failed", True), ("0.284.0", "too old", False)):
        switch = Switch(here, Version.parse(target), error)
        world.told = TickTold(switched=switch)
        world.run()
        save_tick(path, world.recorded())
        found = load_tick(path)
        assert found is not None and found.switched == (switch if kept else None)
        assert entry_record(world.journal.entries[-1])["switched"] == switch.record()


@holds("test_gate_live_record::test_s116_16_a_live", "test_gate_live_record::test_s116_16_tick_json_refuses")
@pytest.mark.parametrize(
    "change",
    [
        {"live": None},
        {"max_sessions": None},
        {"live": [{"session": "s"}]},
        {"live": "s"},
        {"max_sessions": 0},
    ],
)
def test_the_live_sessions_read_back_and_a_malformed_list_is_refused(tmp_path: Path, change: dict[str, object]) -> None:
    path = tmp_path / "tick.json"
    live = LiveRecord((LiveRunning(Running(ONE, "NEW #3", 5, 1), None),), 2)
    save_tick(path, replace(RECORD, live=live))
    found = load_tick(path)
    assert found is not None and found.live == live
    data = {k: v for k, v in (json.loads(path.read_text(encoding="utf-8")) | change).items() if v is not None}
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ShipmillError, match="malformed"):
        load_tick(path)


@holds("test_gate_not_taken::test_a_not_taken")
def test_an_issue_another_release_wrote_in_its_own_words_is_dropped_and_fails_nothing(tmp_path: Path) -> None:
    path = tmp_path / "tick.json"
    save_tick(path, replace(RECORD, not_taken=waiting(12)))
    data = json.loads(path.read_text(encoding="utf-8"))
    row = data["not_taken"]["issues"][0]
    data["not_taken"]["issues"] += [
        row | {"number": 30, "state": "RENAMED_SINCE"},
        row | {"number": 31, "state": "NEEDS_PR"},
        row | {"number": 32, "holder": "someone_new"},
        row | {"number": 33, "step": "a_new_step"},
    ]
    data["not_taken"]["count"] = 5
    path.write_text(json.dumps(data), encoding="utf-8")
    found = load_tick(path)
    assert found is not None and found.not_taken == waiting(12)


# -- when the pre-check's reads spare a fetch


@holds("test_gate_fetch_once::test_2502_a_failed", "test_gate_fetch_once::test_2502_a_release")
def test_the_head_read_is_trusted_only_beside_a_release_read_that_answered_and_stood() -> None:
    def read(path: str, *, moved: bool = False, failed: bool = False) -> Read:
        return Read(KeptRead(f"repos/acme/app{path}", None, "digest"), moved, False, failed)

    head, release = read(f"{HEAD_READ}main", moved=True), read(f"/{LATEST}")
    assert PrecheckReads.of([head, release]).head == "digest"
    for reads in (
        [replace(head, failed=True), release],
        [head, replace(release, moved=True)],
        [head, replace(release, failed=True)],
        [head],
        [release],
    ):
        assert PrecheckReads.of(reads).head is None


# -- the plugin a session here loads


@holds("test_gate_plugin::test_s031_17_the_gates", "test_gate_plugin::test_s031_21")
def test_a_lagging_plugin_or_cli_is_read_named_with_its_fix_and_never_updated(tmp_path: Path) -> None:
    root, ran = tmp_path.resolve(), []
    install = {"id": "shipmill@shipmill", "version": "0.31.0", "scope": "user", "enabled": True}
    entry = {"name": "shipmill", "source": {"source": "github", "repo": "shipmill/shipmill", "ref": "v0.32.2"}}

    def run(command: list[str], folder: Path) -> str:
        ran.append(command[:3])
        listed = [install, install | {"scope": "project", "projectPath": str(root), "version": "0.25.0"}]
        return json.dumps(listed if command[0] == "claude" else {"name": "shipmill", "plugins": [entry]})

    cli = GateCli(Version.parse("0.30.0"), "uv tool upgrade shipmill")
    found = loaded(root, root, run, cli, None)
    assert found.error is None and found.latest == Version.parse("0.32.2")
    assert (found.cli, [lag.latest for lag in found.lags]) == (cli, [found.latest])
    assert found.install is not None and str(found.install.version) == "0.25.0"
    assert [str(shadow.install.version) for shadow in found.shadowing] == ["0.25.0"]
    assert ran == [["claude", "plugin", "list"], ["gh", "api", "-H"]]
    assert loaded(root, root, run, GateCli(found.latest, "x"), None).cli is None
    save_cli(root / "state" / "cli.json", cli.version)
    assert load_cli(root / "state" / "cli.json") == cli.version


def test_a_tick_keeps_the_gates_own_version_whatever_it_decides() -> None:
    world = RunWorld()
    world.tick.github.holding = Hold(("#1 Stop the gate",))
    world.run()
    assert "write cli.json" in world.seen


# -- the host's pauses, journalled as they start and lift


@holds("test_history_pauses::")
@pytest.mark.parametrize(
    ("end", "bucket", "reason", "lifted"),
    [
        (End.GITHUB_LIMIT, "host", "GitHub's rate limit stopped session s1", "gh api rate_limit shows room on host"),
        (End.DISK, None, "no space left on device stopped session s1", "the checkout's file system has 2.0 GiB free"),
    ],
)
def test_a_host_pause_is_journalled_once_as_it_starts_and_once_as_it_lifts(
    tmp_path: Path, end: End, bucket: str | None, reason: str, lifted: str
) -> None:
    host, rates, free = Bucket("host"), [Rate(False, None)], [100]
    seams = HostSeams(tmp_path, lambda _: rates[-1], lambda _: free[-1])

    def held(minutes: int) -> bool:
        at = NOW + minutes * MINUTE
        return host_paused(seams, None, Path("/gates/app"), at, False, host) is not None

    noted_host(seams, end, "s1", NOW, False, host)
    noted_host(seams, end, "s1", NOW, False, host)
    assert held(10) and held(20)
    rates.append(Rate(True, None))
    free.append(DISK_FLOOR)
    assert not held(30) and not held(40)
    assert [
        (p.at, p.event, p.cause, None if p.bucket is None else str(p.bucket), p.reason)
        for p in load_pauses(tmp_path / PAUSES)
    ] == [
        (NOW, "start", end.value, bucket, reason),
        (NOW + 30 * MINUTE, "lift", end.value, bucket, lifted),
    ]
