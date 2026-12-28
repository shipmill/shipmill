"""S-173-8: the host's pauses in v2, `store.host_pause` and `store.preflight_pauses` with their rules in
`domain.gate`. `tests/fixtures/host_pauses/files` holds pauses shipmill 0.417.0 wrote, and `read.txt` which
gates that release says they hold and why (its `write.py` says how). Every value here is made up. The
whole-tick cases stay in `tests/test_gate_*.py`"""

import datetime as dt
import fcntl
import shutil
import threading
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.doctor import host_pause_check
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.gate_records import Action, End
from shipmill.domain.gate.host_pause import DISK_FLOOR, HostHeld, HostPause, Rate, still_held
from shipmill.domain.gate.host_pauses import held_pauses, pause_spans
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.preflight_pause import Preflight, PreflightPause, check_key, network_pause
from shipmill.host.disk import free_space
from shipmill.ops.host_checks import HOST_PREFLIGHT
from shipmill.policy.agents import AgentsConfig, Mode
from shipmill.store.host_pause import HostSeams, host_paused, lift_host_pause, load_host_pause, noted_host
from shipmill.store.host_pauses import load_pauses
from shipmill.store.preflight_pauses import (
    PREFLIGHT_LOCK,
    EndReads,
    EndSeams,
    ended_held,
    github_held,
    held_by_end,
    lift_preflight,
    load_preflight,
    noted_by_end,
    noted_network,
    noted_refused,
    preflight_held,
    start_preflight,
)

from .tick_parts import bucket_held

FIXTURES = Path(__file__).parent / "fixtures" / "host_pauses"
FILES = FIXTURES / "files"
NOW = dt.datetime(2026, 12, 26, 9, 15, tzinfo=dt.UTC)
MINUTE = dt.timedelta(minutes=1)
HOST, APP, LIFTED = Bucket("host"), Bucket("app-7-acme"), Bucket("app-7-lifted")
KEY, OTHER = "00000000000000b1", "00000000000000b2"
REPO, CHECKOUT = "acme/widgets", Path("/made-up/checkout")
SESSIONS = [f"0b5f7c1e-{n}{n}{n}{n}-4{n}{n}{n}-8{n}{n}{n}-{str(n) * 12}" for n in range(1, 8)]
FULL = 5 * 1024**3 // 4


def seams(folder: Path, rate: Rate | None = None, free: int = FULL) -> HostSeams:
    return HostSeams(folder, lambda _: rate, lambda _: free)


def refusal(cause: Preflight, key: str) -> PreflightPause:
    return PreflightPause(cause, key, NOW, REPO, f"a made-up {cause.value} problem", "a made-up fix")


def written(folder: Path) -> None:
    """What the fixture's `write.py` writes with 0.417.0 but its hooks_failed pause, written by this tree"""
    spent = seams(folder, Rate(False, NOW + 40 * MINUTE))
    noted_host(spent, End.GITHUB_LIMIT, SESSIONS[0], NOW, False, HOST)
    noted_host(seams(folder), End.GITHUB_LIMIT, SESSIONS[1], NOW, False, APP)
    ended = noted_host(seams(folder), End.GITHUB_LIMIT, SESSIONS[2], NOW, False, LIFTED)
    assert ended is not None
    lift_host_pause(folder, ended, NOW + 2 * MINUTE, "a made-up reason")
    noted_host(seams(folder), End.DISK, SESSIONS[3], NOW, False, HOST)
    for key in ("login", KEY, OTHER):
        start_preflight(folder, refusal(Preflight.CLAUDE, key))
    lift_preflight(folder, refusal(Preflight.CLAUDE, OTHER), NOW + 3 * MINUTE, "claude auth status passes")
    start_preflight(folder, refusal(Preflight.GITHUB, APP.name))
    noted_network(folder, HOST, SESSIONS[4], NOW, REPO, False)
    noted_refused(folder, KEY, SESSIONS[5], NOW - MINUTE, NOW, REPO, NOW, False)
    noted_refused(folder, OTHER, SESSIONS[6], NOW - MINUTE, NOW, REPO, NOW, False)
    preflight_held(folder, OTHER, lambda: True, NOW + 31 * MINUTE, False, REPO)


def read(folder: Path) -> list[str]:
    """`write.py --read`'s questions, asked of this tree, but those of a plugin's version (#3739)"""
    now = NOW + MINUTE
    found = []

    def say(asked: str, held: HostHeld | None) -> None:
        found.append(f"{asked}: {'nothing holds' if held is None else held.reason}")

    for bucket in (HOST, APP, LIFTED):
        say(f"bucket_held {bucket}", bucket_held(seams(folder), bucket, now, True))
        say(f"bucket_held {bucket}, room", bucket_held(seams(folder, Rate(True, None)), bucket, now, True))
        say(f"host_paused {bucket}", host_paused(seams(folder), None, CHECKOUT, now, True, bucket))
        say(f"github_held {bucket}", github_held(folder, bucket, lambda: True, now, True))
    for credential in ("login", KEY, OTHER):
        say(f"preflight_held {credential}, plugin None", preflight_held(folder, credential, lambda: False, now, True))
        for repo in (REPO, "acme/gadgets"):
            held = preflight_held(folder, credential, lambda: True, now, True, repo)
            say(f"preflight_held {credential}, {repo}", held)
            say(f"ended_held {credential}, {repo}", ended_held(folder, credential, None, repo, now))
    say(f"ended_held {HOST}", ended_held(folder, None, HOST, REPO, now))
    return found


def files(folder: Path) -> dict[str, str]:
    return {
        str(p.relative_to(folder)): p.read_text(encoding="utf-8")
        for p in sorted(folder.rglob("*"))
        if p.is_file() and p.suffix != ".lock"
    }


# -- the last release's files and v2's


def test_s173_8_pauses_the_last_release_wrote_hold_the_same_gates_for_the_same_reasons(tmp_path: Path) -> None:
    folder = tmp_path / "host_pauses"
    shutil.copytree(FILES, folder)  # a copy, so a dry run that wrote would never change the fixture
    asked = (FIXTURES / "read.txt").read_text(encoding="utf-8").splitlines()
    assert read(folder) == [line for line in asked if "plugin 0.417.0: hooks_failed: " not in line]
    assert files(folder) == files(FILES)  # each question was a dry run


def test_s173_8_v2_writes_the_pauses_the_last_release_wrote_to_the_byte(tmp_path: Path) -> None:
    written(tmp_path)
    last = files(FILES)
    del last["hooks_failed.json"]  # no gate writes it, nor its journal line, since #3739
    kept = [line for line in last["pauses.jsonl"].splitlines(keepends=True) if '"cause":"hooks_failed"' not in line]
    assert files(tmp_path) == last | {"pauses.jsonl": "".join(kept)}


def test_s026_16_a_hooks_pause_an_older_release_left_holds_no_gate_and_its_history_still_reads(tmp_path: Path) -> None:
    folder = tmp_path / "host"
    folder.mkdir()
    for name in ("hooks_failed.json", "pauses.jsonl"):
        shutil.copy(FILES / name, folder / name)
    assert preflight_held(folder, "login", lambda: True, NOW, False, REPO) is None
    agents = AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS)
    assert host_pause_check(agents, REPO, None, tmp_path / "claude", tmp_path).status == "PASS"
    (folder / "hooks_failed.json").write_text("{", encoding="utf-8")  # nor is it read
    assert preflight_held(folder, "login", lambda: True, NOW, False, REPO) is None
    assert host_pause_check(agents, REPO, None, tmp_path / "claude", tmp_path).status == "PASS"
    lines = load_pauses(folder / "pauses.jsonl")
    (start,) = [line for line in lines if line.cause == "hooks_failed"]
    assert held_pauses(lines, None, NOW)  # each line is still told
    lifted = replace(start, event="lift", at=NOW + MINUTE)
    assert [s.lift for s in pause_spans([*lines, lifted]) if s.start == start] == [lifted]
    assert start not in [s.start for s in pause_spans(lines)]  # with no gate to lift it, it would be held for ever


# -- the pauses' rules


# proves: S-095-5
def test_s173_8_a_pause_lifts_with_the_reason_its_journal_keeps() -> None:
    limit = HostPause(End.GITHUB_LIMIT, "s1", NOW, bucket=HOST)
    disk = HostPause(End.DISK, "s1", NOW)

    def asked(pause: HostPause, rate: Rate | None, free: int, at: dt.datetime) -> HostHeld | str:
        return still_held(pause, lambda _: rate, lambda _: free, CHECKOUT, at)

    assert asked(limit, Rate(True, None), 0, NOW) == "gh api rate_limit shows room on host"
    assert isinstance(asked(limit, Rate(False, NOW), 0, NOW + 90 * MINUTE), HostHeld)  # spent: no clock
    assert isinstance(asked(limit, None, 0, NOW + 59 * MINUTE), HostHeld)
    assert "its lift time 2026-12-26T10:15+00:00 passed" in str(asked(limit, None, 0, NOW + 60 * MINUTE))
    assert isinstance(asked(disk, None, DISK_FLOOR - 1, NOW), HostHeld)
    assert asked(disk, None, DISK_FLOOR, NOW) == "the checkout's file system has 2.0 GiB free"


def test_s173_8_the_free_space_is_the_file_systems(tmp_path: Path) -> None:
    assert free_space(tmp_path) > 0


@pytest.mark.parametrize(
    ("cause", "key"),
    [
        (Preflight.REFUSED, "../escape"),
        (Preflight.CLAUDE, "host"),
    ],
)
def test_s173_8_a_key_its_cause_doesnt_take_names_no_file(tmp_path: Path, cause: Preflight, key: str) -> None:
    with pytest.raises(ValueError, match="keyed on"):
        check_key(cause, key)
    with pytest.raises(ValueError, match="keyed on"):
        load_preflight(tmp_path, cause, key)


@pytest.mark.parametrize("text", ["{", '{"cause": "claude_auth"}', '{"cause": "claude_auth", "version": "0.417.0"}'])
def test_s173_8_a_malformed_record_fails_naming_its_file(tmp_path: Path, text: str) -> None:
    path = tmp_path / "claude_auth" / "login.json"
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ShipmillError, match="login.json is malformed"):
        preflight_held(tmp_path, "login", lambda: True, NOW, False, REPO)


def test_s173_8_a_bucket_pause_on_no_bucket_names_no_file(tmp_path: Path) -> None:
    with pytest.raises(ShipmillError, match="bucket"):
        load_preflight(tmp_path, Preflight.NETWORK, "../escape")


# -- one record, many gates


def test_s173_8_a_write_waits_for_the_lock_another_gate_holds(tmp_path: Path) -> None:
    """The lock file and its kind are what a gate of the last release takes too"""
    with (tmp_path / PREFLIGHT_LOCK).open("a", encoding="utf-8") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        write = threading.Thread(target=start_preflight, args=(tmp_path, network_pause(HOST, "s1", NOW, REPO)))
        write.start()
        write.join(0.3)
        assert write.is_alive() and load_preflight(tmp_path, Preflight.NETWORK, HOST.name) is None
        fcntl.flock(other, fcntl.LOCK_UN)
        write.join(10)
    assert load_preflight(tmp_path, Preflight.NETWORK, HOST.name) is not None


# -- a session's end


def ends(refused: bool) -> EndReads:
    return EndReads(lambda: NOW, lambda: refused)


def test_s173_8_only_a_network_end_and_claudes_403_pause_the_host_and_a_dry_run_holds_unwritten(
    tmp_path: Path,
) -> None:
    gate = EndSeams(tmp_path, HOST, REPO, KEY)
    launch = Launch("fp", "s1", NOW - MINUTE)
    assert noted_by_end(gate, launch, End.LIMIT, ends(True), NOW, False) is None
    assert noted_by_end(gate, launch, End.AUTH, ends(False), NOW, False) is None  # a 401: the credential's own pause
    assert held_by_end(gate, (), NOW, False) is None
    dry = noted_by_end(gate, launch, End.AUTH, ends(True), NOW, True)
    assert dry is not None and dry.cause is Preflight.REFUSED and dry.key == KEY
    assert load_preflight(tmp_path, Preflight.REFUSED, KEY) is None
    held = held_by_end(gate, (dry,), NOW, True)
    assert held is not None and held.reason == dry.held().reason
    noted = noted_by_end(gate, launch, End.NETWORK, ends(False), NOW, False)
    assert noted is not None and noted == load_preflight(tmp_path, Preflight.NETWORK, HOST.name)
    held = held_by_end(gate, (noted,), NOW, False)
    assert held is not None and held.reason.startswith("network: ")


# proves: S-095-5
def test_s173_8_a_lifted_pause_is_kept_and_holds_no_gate(tmp_path: Path) -> None:
    pause = noted_host(seams(tmp_path), End.DISK, "s1", NOW, False, HOST)
    assert pause is not None
    assert host_paused(seams(tmp_path, free=DISK_FLOOR), None, CHECKOUT, NOW + MINUTE, False, HOST) is None
    kept = load_host_pause(tmp_path, End.DISK)
    assert kept is not None and kept.lifted == NOW + MINUTE
    assert noted_host(seams(tmp_path), End.DISK, "s1", NOW, False, HOST) is None  # the same end writes no second one


# -- another command's answer


def test_status_and_doctor_name_the_pause_a_tick_stops_on_and_lift_nothing(tmp_path: Path) -> None:
    agents, folder = AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS), tmp_path / "host"

    def row() -> tuple[str, str]:
        found = host_pause_check(agents, REPO, None, tmp_path / "claude", tmp_path)  # the folder beside the host's
        return found.status, found.detail

    assert row()[0] == "PASS"
    start_preflight(folder, refusal(Preflight.CLAUDE, "login"))
    held = preflight_held(folder, "login", lambda: False, NOW, False, REPO)
    assert held is not None and row() == ("WARN", held.reason)
    shown = HOST_PREFLIGHT.match(f"{Action.PAUSED.value}: {held.reason}")
    assert shown is not None and shown.group(1) == "claude_auth"
    assert shown.group(2).startswith("claude auth status passes with this credential")
    kept = load_preflight(folder, Preflight.CLAUDE, "login")
    assert kept is not None and kept.holds
