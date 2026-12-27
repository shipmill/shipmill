"""S-173-8: the host's pauses in v2, `store.host_pause` and `store.preflight_pauses` with their rules in
`domain.gate`. `tests/fixtures/host_pauses/files` holds pauses shipmill 0.417.0 wrote, and `read.txt` which
gates that release says they hold and why (its `write.py` says how). Every value here is made up. The
whole-tick cases stay in `tests/test_gate_*.py`"""

import datetime as dt
import fcntl
import json
import shutil
import threading
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.autonomy import Hold
from shipmill.commands import gate
from shipmill.doctor import host_pause_check
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import preflight_pause
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.change_check import Source
from shipmill.domain.gate.gate_records import Action, End
from shipmill.domain.gate.host_pause import DISK_FLOOR, HostHeld, HostPause, Rate, still_held
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.preflight_pause import Preflight, PreflightPause, PreflightReads, check_key, network_pause
from shipmill.hooks import HookTest
from shipmill.host.disk import free_space
from shipmill.ops.host_checks import HOST_PREFLIGHT
from shipmill.policy.agents import AgentsConfig, Mode
from shipmill.reconcile.state_read import StateRead
from shipmill.store.host_pause import HostSeams, host_paused, lift_host_pause, load_host_pause, noted_host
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
    timeouts_over,
)

from .old_cases import holds
from .old_tick import bucket_held
from .test_gate import NO_PRUNE, FakeClaude
from .test_gate_host_preflight import checkout_of
from .test_gate_plugin import FakeRunner, plugin_host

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


def refusal(cause: Preflight, key: str | None, version: str | None = None) -> PreflightPause:
    return PreflightPause(cause, key, NOW, REPO, f"a made-up {cause.value} problem", "a made-up fix", version)


def written(folder: Path) -> None:
    """What the fixture's `write.py` writes with 0.417.0, written by this tree"""
    spent = seams(folder, Rate(False, NOW + 40 * MINUTE))
    noted_host(spent, End.GITHUB_LIMIT, SESSIONS[0], NOW, False, HOST)
    noted_host(seams(folder), End.GITHUB_LIMIT, SESSIONS[1], NOW, False, APP)
    ended = noted_host(seams(folder), End.GITHUB_LIMIT, SESSIONS[2], NOW, False, LIFTED)
    assert ended is not None
    lift_host_pause(folder, ended, NOW + 2 * MINUTE, "a made-up reason")
    noted_host(seams(folder), End.DISK, SESSIONS[3], NOW, False, HOST)
    start_preflight(folder, refusal(Preflight.HOOKS, None, "0.417.0"))
    for key in ("login", KEY, OTHER):
        start_preflight(folder, refusal(Preflight.CLAUDE, key))
    lift_preflight(folder, refusal(Preflight.CLAUDE, OTHER), NOW + 3 * MINUTE, "claude auth status passes")
    start_preflight(folder, refusal(Preflight.GITHUB, APP.name))
    noted_network(folder, HOST, SESSIONS[4], NOW, REPO, False)
    noted_refused(folder, KEY, SESSIONS[5], NOW - MINUTE, NOW, REPO, NOW, False)
    noted_refused(folder, OTHER, SESSIONS[6], NOW - MINUTE, NOW, REPO, NOW, False)
    reads = PreflightReads(lambda: None, lambda: True)
    preflight_held(folder, OTHER, reads, NOW + 31 * MINUTE, False, True, REPO)


def read(folder: Path) -> list[str]:
    """`write.py --read`'s questions, asked of this tree"""
    now = NOW + MINUTE
    found = []

    def say(asked: str, held: HostHeld | None) -> None:
        found.append(f"{asked}: {'nothing holds' if held is None else held.reason}")

    for bucket in (HOST, APP, LIFTED):
        say(f"bucket_held {bucket}", bucket_held(seams(folder), bucket, now, True))
        say(f"bucket_held {bucket}, room", bucket_held(seams(folder, Rate(True, None)), bucket, now, True))
        say(f"host_paused {bucket}", host_paused(seams(folder), None, CHECKOUT, now, True, bucket))
        say(f"github_held {bucket}", github_held(folder, bucket, lambda: True, now, True))
    unread, passes = PreflightReads(lambda: None, lambda: False), PreflightReads(lambda: None, lambda: True)
    same = PreflightReads(lambda: "0.417.0", lambda: False)
    for credential in ("login", KEY, OTHER):
        say(f"preflight_held {credential}, plugin 0.417.0", preflight_held(folder, credential, same, now, True))
        say(f"preflight_held {credential}, plugin None", preflight_held(folder, credential, unread, now, True))
        for repo in (REPO, "acme/gadgets"):
            held = preflight_held(folder, credential, passes, now, True, True, repo)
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
    assert read(folder) == (FIXTURES / "read.txt").read_text(encoding="utf-8").splitlines()
    assert files(folder) == files(FILES)  # each question was a dry run


def test_s173_8_v2_writes_the_pauses_the_last_release_wrote_to_the_byte(tmp_path: Path) -> None:
    written(tmp_path)  # a hooks_failed pause's fix names its own path, `host_pauses/` in the fixture
    assert {name: text.replace(str(tmp_path), "host_pauses") for name, text in files(tmp_path).items()} == files(FILES)


# -- the pauses' rules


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
        (Preflight.HOOKS, "login"),
        (Preflight.CLAUDE, None),
        (Preflight.REFUSED, "../escape"),
        (Preflight.CLAUDE, "host"),
    ],
)
def test_s173_8_a_key_its_cause_doesnt_take_names_no_file(tmp_path: Path, cause: Preflight, key: str | None) -> None:
    with pytest.raises(ValueError, match="keyed on"):
        check_key(cause, key)
    with pytest.raises(ValueError, match="keyed on"):
        load_preflight(tmp_path, cause, key)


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


def test_s173_8_a_lifted_pause_is_kept_and_holds_no_gate(tmp_path: Path) -> None:
    pause = noted_host(seams(tmp_path), End.DISK, "s1", NOW, False, HOST)
    assert pause is not None
    assert host_paused(seams(tmp_path, free=DISK_FLOOR), None, CHECKOUT, NOW + MINUTE, False, HOST) is None
    kept = load_host_pause(tmp_path, End.DISK)
    assert kept is not None and kept.lifted == NOW + MINUTE
    assert noted_host(seams(tmp_path), End.DISK, "s1", NOW, False, HOST) is None  # the same end writes no second one


# -- another command's answer


@holds("test_gate_host_preflight::test_status")
def test_status_and_doctor_name_the_pause_a_tick_stops_on_and_lift_nothing(tmp_path: Path) -> None:
    agents, folder = AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS), tmp_path / "host"

    def row() -> tuple[str, str]:
        found = host_pause_check(agents, REPO, None, tmp_path / "claude", tmp_path)  # the folder beside the host's
        return found.status, found.detail

    assert row()[0] == "PASS"
    start_preflight(folder, refusal(Preflight.HOOKS, None, "0.417.0"))
    held = preflight_held(folder, "login", PreflightReads(lambda: "0.417.0", lambda: True), NOW, False, repo=REPO)
    assert held is not None and row() == ("WARN", held.reason)
    shown = HOST_PREFLIGHT.match(f"{Action.PAUSED.value}: {held.reason}")
    assert shown is not None and shown.group(1) == "hooks_failed"
    assert shown.group(2).startswith("the installed shipmill@shipmill is no longer 0.417.0")
    kept = load_preflight(folder, Preflight.HOOKS)
    assert kept is not None and kept.holds


# -- a self-test that only timed out (#3739)


def slow_pause(folder: Path) -> None:
    assert start_preflight(folder, refusal(Preflight.SLOW, None, "0.417.0"))


def held_at(folder: Path, minutes: int, version: str | None = "0.417.0", dry_run: bool = False) -> HostHeld | None:
    reads = PreflightReads(lambda: version, lambda: True)
    return preflight_held(folder, "login", reads, NOW + minutes * MINUTE, dry_run, repo=REPO)


def test_3739_a_timed_out_self_test_pauses_the_host_for_15_minutes_and_no_longer(tmp_path: Path) -> None:
    slow_pause(tmp_path)
    held = held_at(tmp_path, 14)
    assert held is not None and "until it ends by itself at 2026-12-26T09:30+00:00" in held.reason
    assert held.reason.startswith("hooks_timeout: ") and "rm " not in held.reason
    assert held_at(tmp_path, 15, dry_run=True) is None
    kept = load_preflight(tmp_path, Preflight.SLOW)
    assert kept is not None and kept.holds  # a dry run lifts nothing
    assert held_at(tmp_path, 15) is None
    lifted = load_preflight(tmp_path, Preflight.SLOW)
    assert lifted is not None and lifted.lifted == NOW + 15 * MINUTE
    again = replace(refusal(Preflight.SLOW, None, "0.417.0"), at=NOW + 16 * MINUTE)
    assert start_preflight(tmp_path, again) and held_at(tmp_path, 30) is not None  # it timed out once more


def test_3739_the_timed_pause_holds_and_lifts_by_the_plugins_version_as_d_167_says(tmp_path: Path) -> None:
    slow_pause(tmp_path)
    assert held_at(tmp_path, 1, version=None) is None  # a gate on a project's install
    assert held_at(tmp_path, 1) is not None
    assert held_at(tmp_path, 1, version="0.418.0") is None
    assert held_at(tmp_path, 1) is None  # lifted


def test_3739_a_hook_that_answers_wrongly_holds_past_the_15_minutes(tmp_path: Path) -> None:
    start_preflight(tmp_path, refusal(Preflight.HOOKS, None, "0.417.0"))
    held = held_at(tmp_path, 24 * 60)
    assert held is not None and held.reason.startswith("hooks_failed: ")


def test_3739_a_gate_of_an_older_release_reads_nothing_of_a_timed_pause(tmp_path: Path) -> None:
    """It refuses a key it doesn't know in `hooks_failed.json`, so the timed pause is a file of its own"""
    slow_pause(tmp_path)
    assert (tmp_path / "hooks_timeout.json").is_file() and not (tmp_path / "hooks_failed.json").exists()


def test_3739_doctor_names_a_timed_pause_until_its_end(tmp_path: Path) -> None:
    agents, folder = AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS), tmp_path / "host"
    slow_pause(folder)
    held = held_at(folder, 1)

    def row(minutes: int) -> tuple[str, str]:
        at = NOW + minutes * MINUTE
        found = host_pause_check(agents, REPO, None, tmp_path / "claude", tmp_path, lambda: at)
        return found.status, found.detail

    assert held is not None and row(1) == ("WARN", held.reason) and row(15)[0] == "PASS"


def slow_again(folder: Path, times: int, version: str = "0.417.0", since: int = 0) -> HostHeld:
    """The pause a gate reads after the self-test timed out ``times`` times, each once the last pause ended"""
    held = None
    for n in range(times):
        minutes = since + n * 20
        assert start_preflight(folder, replace(refusal(Preflight.SLOW, None, version), at=NOW + minutes * MINUTE))
        held = held_at(folder, minutes + 1, version)
        assert held is not None and held_at(folder, minutes + 15, version) is None
    assert held is not None
    return held


def test_3739_the_third_timeout_in_a_row_asks_the_maintainer_and_still_ends_by_itself(tmp_path: Path) -> None:
    second = slow_again(tmp_path, 2)
    assert "in a row" not in second.reason and second.fix == "a made-up fix"
    third = slow_again(tmp_path, 1, since=40)
    assert "timed out 3 times in a row" in third.reason and "until it ends by itself at " in third.reason
    assert third.fix == preflight_pause.SLOW_AGAIN_FIX and third.reason.endswith(
        f"; fix: {preflight_pause.SLOW_AGAIN_FIX}"
    )
    assert "timed out 4 times in a row" in slow_again(tmp_path, 1, since=60).reason
    shown = HOST_PREFLIGHT.match(f"PAUSED: {third.reason}")
    assert shown is not None and shown.group(1) == "hooks_timeout"


def test_3739_a_timeout_found_while_the_pause_holds_counts_once(tmp_path: Path) -> None:
    slow_pause(tmp_path)
    assert not start_preflight(tmp_path, replace(refusal(Preflight.SLOW, None, "0.417.0"), at=NOW + MINUTE))
    kept = load_preflight(tmp_path, Preflight.SLOW)
    assert kept is not None and kept.timeouts == 1


def test_3739_a_pass_or_a_new_plugin_version_starts_the_count_again(tmp_path: Path) -> None:
    slow_again(tmp_path, 2)
    timeouts_over(tmp_path, lambda: "0.417.0")
    assert "in a row" not in slow_again(tmp_path, 2, since=40).reason
    assert "in a row" not in slow_again(tmp_path, 2, version="0.418.0", since=80).reason


@pytest.mark.parametrize("version", [None, "0.416.0"], ids=["a projects install", "another version"])
def test_3739_a_pass_of_another_install_leaves_the_count(tmp_path: Path, version: str | None) -> None:
    slow_again(tmp_path, 2)
    timeouts_over(tmp_path, lambda: version)
    assert "timed out 3 times in a row" in slow_again(tmp_path, 1, since=40).reason


def test_3739_a_pass_with_no_count_reads_no_plugin(tmp_path: Path) -> None:
    def unread() -> str | None:
        raise AssertionError("the plugin was read with no count to end")

    timeouts_over(tmp_path, unread)
    slow_again(tmp_path, 1)
    timeouts_over(tmp_path, lambda: "0.417.0")
    timeouts_over(tmp_path, unread)


@pytest.mark.parametrize("count", ["3", True, -1, None])
def test_3739_a_count_shipmill_does_not_write_fails_the_read(tmp_path: Path, count: object) -> None:
    slow_pause(tmp_path)
    path = tmp_path / "hooks_timeout.json"
    path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | {"timeouts": count}), encoding="utf-8")
    with pytest.raises(ShipmillError, match="timeouts"):
        load_preflight(tmp_path, Preflight.SLOW)


@pytest.mark.parametrize("scope", ["user", "project"])
def test_3739_a_gates_passing_self_test_ends_the_count_of_the_install_it_loads(tmp_path: Path, scope: str) -> None:
    folder, git = tmp_path / "host", checkout_of(tmp_path, "demo", "romamo/demo")
    slow_again(folder, 2, version="0.32.2")
    user = scope == "user"
    runner = FakeRunner(git.root, version=None if user else "0.32.2", user="0.32.2" if user else None)
    plugin = plugin_host(runner)

    def walks_nothing(_: StateRead) -> Source:
        raise AssertionError("a self-test walked")

    def after(found: HookTest, dry_run: bool = False) -> int:
        """The count once a gate's launch tested the hooks and got ``found``"""
        agents = AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS)
        tick = gate.Tick(
            git,
            "romamo/demo",
            lambda: agents,
            FakeClaude(),
            walks_nothing,
            NOW,
            Hold,
            NO_PRUNE,
            dry_run=dry_run,
            plugin=plugin,
            hooks=lambda: found,
            host_seams=seams(folder),
        )
        assert gate.Preflights(tick, gate.Pauses(tick)).hooks() is found
        kept = load_preflight(folder, Preflight.SLOW)
        assert kept is not None
        return kept.timeouts

    passed = HookTest(None, None, "refused each")
    assert after(HookTest("the settings can't be read", "fix them", unread=True)) == 2
    assert after(passed, dry_run=True) == 2
    assert after(passed) == (0 if scope == "user" else 2)
