"""Spec 114: one budget per GitHub limit on a host. A fake gh answers `api rate_limit` from the
test's numbers and records every other call; the clock is a fake whose sleeps move it"""

import dataclasses
import datetime as dt
import fcntl
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.cli import _GhBudget, _run_checked
from shipmill.errors import ReleaseError
from shipmill.gate import session_end
from shipmill.github_budget import (
    BUDGET_ENV,
    HOST,
    PRIORITY_ENV,
    REFUSED_EXIT,
    STALE,
    TURN_WAIT,
    WRITE_GAP,
    Bucket,
    Budget,
    Clock,
    Ledger,
    Priority,
    Ran,
    Record,
    call_ran,
    ledger_dir,
    priority_of,
    reading_of,
    shim_text,
    spends,
    write_shim,
)
from shipmill.gitrepo import Git
from shipmill.host_pause import (
    HostPause,
    HostSeams,
    Rate,
    bucket_held,
    host_paused,
    load_host_pause,
    noted_host,
    rate_of,
    rate_probe,
    save_host_pause,
)
from shipmill.sandbox import SandboxConfig, Where, write_scope
from shipmill.store.watch_host import host_pauses
from shipmill.tick_read import AS_APP, WITHOUT_APP, TickReads
from shipmill.walk import End

from .test_gate import checkout
from .test_gate_ends import INIT, OK, SESSION, launch, logged
from .test_gate_outside_ends import failed
from .test_gate_precheck import Forge, Holds, at, first, tick
from .test_gate_walk import Source
from .test_watch_gate_idle import ws

__all__ = ["checkout", "ws"]  # the fixtures, imported for the tests below

NOW = dt.datetime(2026, 12, 2, 4, 0, tzinfo=dt.UTC)
APP = Bucket.app(5209412, "Shipmill")
LIMIT = 5000
READ = ["gh", "issue", "list"]
WRITE = ["gh", "issue", "comment", "7", "--body", "done"]


def rate_text(core: int, graphql: int, reset: dt.datetime, limit: int = LIMIT) -> str:
    stamp = int(reset.timestamp())
    budgets = {
        name: {"limit": limit, "remaining": left, "reset": stamp}
        for name, left in (("core", core), ("graphql", graphql))
    }
    return json.dumps({"resources": {**budgets, "search": {"limit": 30, "remaining": 30, "reset": stamp}}})


@dataclass
class FakeClock:
    """The time, moved by each sleep, which it records; the spread is its low end"""

    at: dt.datetime = NOW
    slept: list[float] = field(default_factory=list)

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.at += dt.timedelta(seconds=seconds)

    def clock(self) -> Clock:
        return Clock(lambda: self.at, self.sleep, lambda low, high: low)


@dataclass
class FakeGh:
    """gh's answers: rate_limit from texts (one a probe, the last kept), each call's Ran from
    results (the last kept), and every call and its environment recorded"""

    texts: list[str | None]
    results: list[Ran] = field(default_factory=lambda: [Ran(0, "")])
    calls: list[list[str]] = field(default_factory=list)
    envs: list[Mapping[str, str]] = field(default_factory=list)
    probes: int = 0

    last: str | None = None

    def probe(self) -> str | None:
        self.probes += 1
        self.last = self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]
        return self.last

    def graphql(self) -> Budget | None:
        """S-155-4: GraphQL's own rateLimit, here the graphql of the rate_limit text the probe
        just read, so a test's numbers hold for both"""
        found = None if self.last is None else reading_of(self.last, APP, NOW)
        return None if found is None else found.budgets["graphql"]

    def run(self, argv: Sequence[str], env: Mapping[str, str]) -> Ran:
        self.calls.append(list(argv))
        self.envs.append(env)
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]


def ledger(tmp_path: Path) -> Ledger:
    return Ledger(tmp_path / "host" / "github")


def through(
    found: Ledger,
    gh: FakeGh,
    argv: Sequence[str],
    fake: FakeClock,
    read: Priority = Priority.TICK,
    bucket: Bucket = APP,
) -> int:
    if found.load(bucket) is None:  # S-155-11: as a first answer's headers would seed it
        found.refresh(bucket, gh.probe, fake.at, gh.graphql)
    return call_ran(
        found, bucket, read, argv, {"PATH": "/usr/bin"}, gh.run, gh.probe, fake.clock(), graphql=gh.graphql
    ).code


# -- S-114-1: a bucket per budget


def test_s114_1_a_bucket_is_the_hosts_or_an_apps_installation_on_an_owner() -> None:
    assert APP.name == "app-5209412-shipmill" and HOST.name == "host"
    assert Bucket.of_gate(5209412, "Shipmill/shipmill") == APP
    assert Bucket.of_gate(None, "Shipmill/shipmill") == HOST
    for bad in ("", "app", "app-0-x", "app-1-", "app-1-Owner", "host/../x", "bob"):
        with pytest.raises(ReleaseError, match="bucket"):
            Bucket(bad)


# -- S-114-2: the ledger


def test_s114_2_the_ledger_keeps_one_record_per_bucket_read_from_rate_limit(tmp_path: Path) -> None:
    assert ledger_dir({"XDG_STATE_HOME": str(tmp_path)}, Path("/home/u")) == tmp_path / "shipmill" / "host" / "github"
    found = ledger(tmp_path)
    assert found.load(APP) is None
    reset = NOW + dt.timedelta(minutes=30)
    record = found.refresh(APP, lambda: rate_text(4000, 12, reset), NOW)
    assert record is not None and found.load(APP) == record and found.load(HOST) is None
    core = {"remaining": 4000, "limit": LIMIT, "reset": reset.isoformat(), "read_at": NOW.isoformat()}
    # proves: S-155-11: REST /rate_limit's graphql is never saved; GraphQL's own probe fills it
    assert json.loads(found.path(APP).read_text()) == {"bucket": "app-5209412-shipmill", "core": core}
    record = found.refresh(APP, lambda: rate_text(4000, 4000, reset), NOW, lambda: Budget(12, LIMIT, reset, NOW))
    data = json.loads(found.path(APP).read_text())
    assert data == {
        "bucket": "app-5209412-shipmill",
        "core": core,
        "graphql": {"remaining": 12, "limit": LIMIT, "reset": reset.isoformat(), "read_at": NOW.isoformat()},
    }
    assert found.refresh(APP, lambda: None, NOW) is None and found.refresh(APP, lambda: "{}", NOW) is None
    assert found.load(APP) == record  # a failed probe saves nothing


def test_s114_2_a_missing_or_stale_record_is_read_before_a_call_and_a_fresh_one_is_not(tmp_path: Path) -> None:
    found, fake = ledger(tmp_path), FakeClock()
    gh = FakeGh([rate_text(4000, 4000, NOW + dt.timedelta(hours=1))])
    assert through(found, gh, READ, fake) == 0 and gh.probes == 1  # missing
    assert through(found, gh, READ, fake) == 0 and gh.probes == 1  # fresh
    fake.at += STALE + dt.timedelta(seconds=1)
    assert through(found, gh, READ, fake) == 0 and gh.probes == 2  # stale
    gh.results = [Ran(1, "HTTP 502")]
    assert through(found, gh, READ, fake) == 1 and gh.probes == 3  # read again after a failed call


def test_s114_2_a_record_read_at_a_time_ahead_is_read_again(tmp_path: Path) -> None:
    # a clock set back, or a forged record, never wedges a bucket at its reserve: the probe corrects it
    found, fake = ledger(tmp_path), FakeClock()
    far = NOW + dt.timedelta(days=365)
    record = found.refresh(APP, lambda: rate_text(0, 0, far), far)
    assert record is not None and not record.stale(far) and record.stale(NOW)
    gh = FakeGh([rate_text(4000, 4000, NOW + dt.timedelta(minutes=30))])
    assert through(found, gh, READ, fake) == 0 and gh.probes == 1 and gh.calls == [READ]


def test_s114_2_a_record_shipmill_doesnt_write_is_refused(tmp_path: Path) -> None:
    found = ledger(tmp_path)
    found.folder.mkdir(parents=True)
    for bad in (
        "not json",
        json.dumps({"bucket": "host"}),
        json.dumps({"bucket": "app-1-x", "core": {}, "graphql": {}}),
    ):
        found.path(HOST).write_text(bad)
        with pytest.raises(ReleaseError, match="malformed"):
            found.load(HOST)
    assert reading_of(json.dumps({"resources": {"core": {"remaining": -1, "limit": 1, "reset": 1}}}), HOST, NOW) is None


# -- S-114-3: one entry point


def test_s114_3_a_write_goes_first_and_a_read_keeps_its_priority_as_the_env_lowers_it() -> None:
    assert priority_of(WRITE[1:], Priority.TICK, {}) is Priority.WRITE
    assert priority_of(["api", "-X", "POST", "repos/o/r/issues"], Priority.REPORT, {}) is Priority.WRITE
    assert priority_of(READ[1:], Priority.SESSION, {}) is Priority.SESSION
    assert priority_of(READ[1:], Priority.SESSION, {PRIORITY_ENV: "report"}) is Priority.REPORT
    assert priority_of(READ[1:], Priority.REPORT, {PRIORITY_ENV: "session"}) is Priority.REPORT  # never raised
    assert priority_of(WRITE[1:], Priority.TICK, {PRIORITY_ENV: "report"}) is Priority.WRITE
    with pytest.raises(ReleaseError, match=PRIORITY_ENV):
        priority_of(READ[1:], Priority.TICK, {PRIORITY_ENV: "urgent"})
    assert spends(["api", "graphql", "-f", "query=q"]) == ("graphql",)
    assert spends(["api", "-H", "Accept: x", "repos/o/r"]) == ("core",)
    assert spends(["pr", "view", "1"]) == ("core", "graphql")


def test_s114_3_a_call_inside_another_runs_gh_as_given(tmp_path: Path) -> None:
    gh = FakeGh([rate_text(0, 0, NOW + dt.timedelta(hours=1))])
    code = call_ran(
        ledger(tmp_path), APP, Priority.TICK, READ, {BUDGET_ENV: "host"}, gh.run, gh.probe, FakeClock().clock()
    ).code
    assert code == 0 and gh.probes == 0 and gh.calls == [READ] and gh.envs == [{BUDGET_ENV: "host"}]


def test_s114_3_the_call_marks_its_bucket_in_ghs_environment(tmp_path: Path) -> None:
    gh = FakeGh([rate_text(4000, 4000, NOW + dt.timedelta(hours=1))])
    through(ledger(tmp_path), gh, READ, FakeClock())
    assert gh.envs == [{"PATH": "/usr/bin", BUDGET_ENV: APP.name}]


FAKE_GH = """#!/bin/sh
if [ "$1 $2" = "api rate_limit" ]; then cat "$RATE"; exit 0; fi
if [ "$1 $2 $3" = "api graphql --include" ] && [ -n "$GQL" ]; then cat "$GQL"; exit 0; fi
echo "$* budget=$SHIPMILL_GH_BUDGET token=$GH_TOKEN" >> "$CALLS"
"""


def test_s114_3_a_shim_runs_the_real_gh_through_the_budget(tmp_path: Path) -> None:
    real = tmp_path / "real" / "gh"
    real.parent.mkdir()
    real.write_text(FAKE_GH)
    real.chmod(0o700)
    folder = write_shim(tmp_path / "shim" / APP.name, Path(sys.executable), real, APP, Priority.TICK)
    rate, calls = tmp_path / "rate.json", tmp_path / "calls"
    rate.write_text(rate_text(4000, 4000, dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)))
    env = {**os.environ, "PATH": f"{folder}:/usr/bin:/bin", "XDG_STATE_HOME": str(tmp_path / "state")}
    env |= {"RATE": str(rate), "CALLS": str(calls), "GH_TOKEN": "t"}
    done = subprocess.run(["gh", "issue", "list"], env=env, capture_output=True, text=True, check=False)
    assert (done.returncode, done.stderr) == (0, "")
    assert calls.read_text() == "issue list budget=app-5209412-shipmill token=t\n"
    found = Ledger(tmp_path / "state" / "shipmill" / "host" / "github")
    assert found.load(APP) is None  # S-155-11: a missing record is seeded by headers, not probed
    an_hour = dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)
    found.save(rate_record(APP, 4000, an_hour, dt.datetime.now(dt.UTC) - 2 * STALE))  # stale: probed
    gql = tmp_path / "gql"
    rate_limit = {"limit": LIMIT, "remaining": 10, "used": LIMIT - 10, "resetAt": an_hour.isoformat()}
    gql.write_text("HTTP/2.0 200 OK\n\n" + json.dumps({"data": {"rateLimit": rate_limit}}))  # under the tick's reserve
    env["GQL"] = str(gql)
    done = subprocess.run(["gh", "issue", "list"], env=env, capture_output=True, text=True, check=False)
    assert (
        done.returncode == REFUSED_EXIT
        and "graphql budget of app-5209412-shipmill is at its tick reserve" in done.stderr
    )
    assert calls.read_text().count("\n") == 1


RACERS = 12
ROUNDS = 40


def race(work: Callable[[], object]) -> list[BaseException]:
    """work run ROUNDS times by each of RACERS threads at once; what they raised"""
    start = threading.Barrier(RACERS)
    raised: list[BaseException] = []

    def racer() -> None:
        start.wait()
        for _ in range(ROUNDS):
            try:
                work()
            except OSError as exc:
                raised.append(exc)
                return

    threads = [threading.Thread(target=racer) for _ in range(RACERS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return raised


def test_s114_3_threads_of_one_process_write_the_shim_at_once(tmp_path: Path) -> None:
    # #2235: parallel tick reads each wrote the shim through one temp file per process
    folder, real = tmp_path / "shim", tmp_path / "real" / "gh"
    assert race(lambda: write_shim(folder, Path(sys.executable), real, APP, Priority.TICK)) == []
    shim = folder / "gh"
    assert shim.read_text(encoding="utf-8") == shim_text(Path(sys.executable), real, APP, Priority.TICK)
    assert shim.stat().st_mode & 0o777 == 0o700
    assert sorted(p.name for p in folder.iterdir()) == ["gh"]  # no temp file left behind


def test_s114_2_threads_of_one_process_save_a_record_at_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # #2235: Ledger.save had the shim's race, each lost rename reported as an unusable ledger
    found = ledger(tmp_path)
    record = reading_of(rate_text(4000, 4000, NOW + dt.timedelta(hours=1)), APP, NOW)
    assert record is not None
    assert race(lambda: found.save(record)) == []
    assert capsys.readouterr().err == ""
    assert found.load(APP) == record
    assert sorted(p.name for p in found.folder.iterdir()) == [found.path(APP).name]


def test_s114_3_a_ticks_reads_put_the_shim_first_on_path_as_the_app_and_as_the_host(tmp_path: Path) -> None:
    seen = []

    def shim(found: object) -> Path:
        seen.append(found)
        return tmp_path / "shim"

    app = TickReads(lambda: (AS_APP, "tok"), {"PATH": "/usr/bin"}, shim)
    assert app.env() == {
        "PATH": f"{tmp_path / 'shim'}{os.pathsep}/usr/bin",
        "GH_TOKEN": "tok",
        "SHIPMILL_GH_PRIORITY": "tick",
    }
    host = TickReads(lambda: (WITHOUT_APP, None), {"PATH": "/usr/bin"}, shim)
    assert host.env() == {"PATH": f"{tmp_path / 'shim'}{os.pathsep}/usr/bin", "SHIPMILL_GH_PRIORITY": "tick"}
    assert seen == [AS_APP, WITHOUT_APP]
    assert TickReads(lambda: (WITHOUT_APP, None), {"PATH": "/usr/bin"}).env() is None  # no shim: as before


def test_s114_3_shipmill_gh_runs_its_gh_through_the_budget_by_the_ledger_as_it_stands(tmp_path: Path) -> None:
    found = ledger(tmp_path)
    budget = _GhBudget(found, APP)
    ran: list[list[str]] = []

    def runner(argv: Sequence[str], env: Mapping[str, str]) -> int:
        ran.append(list(argv))
        return 0

    assert _run_checked(runner, lambda a, e, s: 0, READ, {}, None, budget) == 0  # no record: nothing to hold
    found.save(rate_record(APP, 0, NOW.replace(year=2099)))
    assert _run_checked(runner, lambda a, e, s: 0, READ, {}, None, budget) == REFUSED_EXIT
    assert _run_checked(runner, lambda a, e, s: 0, WRITE, {}, None, budget) == REFUSED_EXIT  # none left at all
    found.save(rate_record(APP, 200, NOW.replace(year=2099)))  # under the session's 5%, over a write's 0
    assert _run_checked(runner, lambda a, e, s: 0, READ, {}, None, budget) == REFUSED_EXIT
    assert _run_checked(runner, lambda a, e, s: 0, WRITE, {}, None, budget) == 0
    assert ran == [READ, WRITE]


def rate_record(bucket: Bucket, remaining: int, reset: dt.datetime, read_at: dt.datetime | None = None) -> Record:
    found = reading_of(rate_text(remaining, remaining, reset), bucket, read_at or dt.datetime.now(dt.UTC))
    assert found is not None
    return found


# -- S-114-4: priorities with a reserve


def test_s114_4_at_the_ticks_reserve_a_tick_read_is_refused_and_a_write_still_goes(tmp_path: Path) -> None:
    found, fake = ledger(tmp_path), FakeClock()
    reset = NOW + dt.timedelta(hours=1)
    gh = FakeGh([rate_text(4000, 400, reset)])  # graphql at 8%: under the tick's 10%, over the session's 5%
    assert through(found, gh, READ, fake) == REFUSED_EXIT and gh.calls == []
    assert through(found, gh, READ, fake, Priority.SESSION) == 0
    assert through(found, gh, WRITE, fake) == 0
    assert through(found, gh, ["gh", "api", "repos/o/r"], fake) == 0  # core has room
    assert gh.calls == [READ, WRITE, ["gh", "api", "repos/o/r"]]


@pytest.mark.parametrize(
    ("priority", "left"), [(Priority.REPORT, 1000), (Priority.TICK, 500), (Priority.SESSION, 250), (Priority.WRITE, 0)]
)
def test_s114_4_each_priority_stops_at_its_reserve(tmp_path: Path, priority: Priority, left: int) -> None:
    gh = FakeGh([rate_text(left, left, NOW + dt.timedelta(hours=1))])
    argv = WRITE if priority is Priority.WRITE else READ
    assert through(ledger(tmp_path), gh, argv, FakeClock(), priority) == REFUSED_EXIT
    gh = FakeGh([rate_text(left + 1, left + 1, NOW + dt.timedelta(hours=1))])
    assert through(ledger(tmp_path / "next"), gh, argv, FakeClock(), priority) == 0


def test_s114_4_a_reserve_whose_reset_passed_holds_nothing(tmp_path: Path) -> None:
    found, fake = ledger(tmp_path), FakeClock()
    found.save(rate_record(APP, 0, NOW - dt.timedelta(seconds=1), NOW))
    gh = FakeGh([None])  # unread
    assert through(found, gh, READ, fake) == 0


# -- S-114-5: waiting out a limit


def test_s114_5_a_near_reset_is_waited_out_and_the_call_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    found, fake = ledger(tmp_path), FakeClock()
    reset = NOW + dt.timedelta(minutes=4)
    gh = FakeGh([rate_text(0, 0, reset), rate_text(5000, 5000, reset + dt.timedelta(hours=1))])
    assert through(found, gh, READ, fake) == 0
    assert fake.slept == [240 + 5.0] and gh.calls == [READ]  # a read wakes 5 s or more after the reset
    fake2 = FakeClock()
    gh = FakeGh([rate_text(0, 0, reset), rate_text(5000, 5000, reset + dt.timedelta(hours=1))])
    assert through(ledger(tmp_path / "w"), gh, WRITE, fake2) == 0
    assert fake2.slept == [240 + 0.0]  # a write wakes first
    assert capsys.readouterr().err == ""


def test_s114_5_a_far_reset_ends_the_call_with_it_and_gh_never_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reset = NOW + dt.timedelta(minutes=6)
    gh = FakeGh([rate_text(0, 0, reset)])
    assert through(ledger(tmp_path), gh, READ, FakeClock(), Priority.SESSION) == REFUSED_EXIT and gh.calls == []
    assert capsys.readouterr().err == (
        "shipmill: GitHub's graphql budget of app-5209412-shipmill is at its session reserve "
        f"until {reset.isoformat(timespec='seconds')}\n"
    )


def test_s114_5_a_session_whose_gh_the_budget_refused_ends_github_limit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # the refusal is GitHub's limit to the session's end (spec 095), so its item isn't left idle
    reset = NOW + dt.timedelta(minutes=30)
    gh = FakeGh([rate_text(0, 0, reset)])
    assert through(ledger(tmp_path), gh, WRITE, FakeClock()) == REFUSED_EXIT and gh.calls == []
    logged(tmp_path, INIT, failed(capsys.readouterr().err), OK)
    assert session_end(tmp_path, launch(), SESSION) is End.GITHUB_LIMIT


# -- S-114-6: GitHub's secondary and primary limits


def test_s114_6_a_secondary_limits_refusal_runs_again_after_60_and_120_seconds(tmp_path: Path) -> None:
    fake, refused = FakeClock(), Ran(1, "gh: You have exceeded a secondary rate limit.")
    gh = FakeGh([rate_text(4000, 4000, NOW + dt.timedelta(hours=1))], [refused, refused, Ran(0, "")])
    post = ["gh", "api", "-X", "POST", "repos/o/r/issues/7/comments", "-f", "body=done"]  # one request
    assert through(ledger(tmp_path), gh, post, fake) == 0 and len(gh.calls) == 3
    assert fake.slept == [60, 120]
    gh = FakeGh([rate_text(4000, 4000, NOW + dt.timedelta(hours=1))], [refused])
    assert through(ledger(tmp_path / "x"), gh, READ, FakeClock()) == 1 and len(gh.calls) == 3  # the third is gh's


def test_s114_6_a_primary_limits_refusal_records_the_buckets_reset(tmp_path: Path) -> None:
    found, reset = ledger(tmp_path), NOW + dt.timedelta(minutes=50)
    gh = FakeGh(
        [rate_text(4000, 4000, NOW + dt.timedelta(hours=1)), rate_text(4000, 0, reset)],
        [Ran(1, "API rate limit already exceeded for installation ID 1")],
    )
    # proves: S-155-6: a tick read refused on a reset 50 min away is not waited out
    assert through(found, gh, READ, FakeClock()) == REFUSED_EXIT and len(gh.calls) == 1
    record = found.load(APP)
    assert record is not None and [b.reset for b in record.budgets.values() if b.remaining <= 0] == [reset]


# -- S-114-7: writes one at a time


def test_s114_7_two_writes_on_one_bucket_run_one_after_the_other(tmp_path: Path) -> None:
    found = ledger(tmp_path)
    found.save(rate_record(APP, 4000, dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)))
    spans: list[tuple[float, float]] = []

    def run(argv: Sequence[str], env: Mapping[str, str]) -> Ran:
        start = time.monotonic()
        time.sleep(0.3)
        spans.append((start, time.monotonic()))
        return Ran(0, "")

    def write() -> None:
        call_ran(found, APP, Priority.SESSION, WRITE, {}, run, lambda: None)

    threads = [threading.Thread(target=write) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    (first_start, first_end), (second_start, _) = sorted(spans)
    assert second_start >= first_end + WRITE_GAP.total_seconds() - 0.05  # after the first, a second apart
    last = dt.datetime.fromisoformat(found.lock_path(APP).read_text())
    assert last.tzinfo is not None


def test_s114_7_a_last_write_recorded_ahead_holds_the_next_at_most_the_gap(tmp_path: Path) -> None:
    # a clock set back, or a lock file a sandboxed session wrote, never holds the bucket's writes longer
    found, fake = ledger(tmp_path), FakeClock()
    found.folder.mkdir(parents=True)
    found.lock_path(APP).write_text((NOW + dt.timedelta(days=365)).isoformat())
    with found.write_turn(APP, fake.clock()):
        pass
    assert fake.slept == [WRITE_GAP.total_seconds()]


def test_s114_7_reads_take_no_write_turn(tmp_path: Path) -> None:
    found = ledger(tmp_path)
    gh = FakeGh([rate_text(4000, 4000, NOW + dt.timedelta(hours=1))])
    through(found, gh, READ, FakeClock())
    assert not found.lock_path(APP).exists()


# -- S-114-8: the pause follows the bucket


class Probes:
    """Each bucket's rate as its own token reads it; a bucket missing reads as None"""

    def __init__(self, **rates: Rate | None) -> None:
        self.rates = {Bucket(name.replace("_", "-")): rate for name, rate in rates.items()}
        self.read: list[Bucket] = []

    def __call__(self, bucket: Bucket) -> Rate | None:
        self.read.append(bucket)
        return self.rates.get(bucket)


def test_s114_8_an_installations_limit_pauses_its_gates_while_the_host_login_has_room(tmp_path: Path) -> None:
    folder, reset = tmp_path / "host", NOW + dt.timedelta(minutes=50)
    spent, room = (
        rate_of(rate_text(4000, 0, reset), Budget(0, LIMIT, reset, NOW)),
        rate_of(rate_text(4000, 4000, reset), Budget(4000, LIMIT, reset, NOW)),
    )
    probes = Probes(host=room)
    probes.rates[APP] = spent
    seams = HostSeams(folder, probes, lambda _: 10**12)
    noted = noted_host(seams, End.GITHUB_LIMIT, "s1", NOW, False, APP)
    assert noted == HostPause(End.GITHUB_LIMIT, "s1", NOW, reset, bucket=APP) and probes.read == [APP]
    assert json.loads((folder / "github_limit" / f"{APP}.json").read_text())["bucket"] == APP.name
    assert not (folder / "github_limit.json").exists()
    held = host_paused(seams, None, tmp_path, NOW + dt.timedelta(minutes=10), False, APP)
    assert held is not None and f"on {APP}" in held.reason
    assert host_paused(seams, None, tmp_path, NOW + dt.timedelta(minutes=10), False, HOST) is None  # another bucket
    probes.rates[APP] = room
    assert host_paused(seams, None, tmp_path, reset, False, APP) is None
    found = load_host_pause(folder, End.GITHUB_LIMIT, APP)
    assert found is not None and found.lifted == reset


def test_s114_8_a_bucket_its_own_token_cant_read_lifts_by_the_clock(tmp_path: Path) -> None:
    folder, resets = tmp_path / "host", NOW + dt.timedelta(minutes=30)
    save_host_pause(folder, HostPause(End.GITHUB_LIMIT, "s1", NOW, resets, bucket=APP))
    seams = HostSeams(folder, Probes(), lambda _: 10**12)
    assert host_paused(seams, None, tmp_path, resets - dt.timedelta(minutes=1), False, APP) is not None
    assert host_paused(seams, None, tmp_path, resets, False, APP) is None


def test_s114_8_a_pause_record_names_its_bucket(tmp_path: Path) -> None:
    folder = tmp_path / "host"
    with pytest.raises(ValueError, match="bucket"):
        HostPause(End.GITHUB_LIMIT, "s1", NOW)
    with pytest.raises(ValueError, match="bucket"):
        HostPause(End.DISK, "s1", NOW, bucket=HOST)
    save_host_pause(folder, HostPause(End.GITHUB_LIMIT, "s1", NOW, bucket=APP))
    (folder / "github_limit" / "host.json").write_text((folder / "github_limit" / f"{APP}.json").read_text())
    with pytest.raises(ReleaseError, match="malformed"):
        load_host_pause(folder, End.GITHUB_LIMIT, HOST)


# -- S-114-9: a paused bucket reads nothing


def test_s114_9_a_bucket_at_the_ticks_reserve_reads_nothing_and_starts_nothing(checkout: Git, tmp_path: Path) -> None:
    source, forge, holds = Source(), Forge(), Holds()
    first(checkout, source, forge)
    folder = tmp_path / "host"
    seams = HostSeams(folder, Probes(), lambda _: 10**12)
    seams.ledger.save(rate_record(HOST, 100, at(60), at(5)))
    forge.head = "h2"
    paused = tick(checkout, source, forge, at(5), holds, host_seams=seams)
    assert paused.action.value == "PAUSED" and "budget of host is at the tick's reserve" in paused.reason
    assert (forge.requests, holds.calls, source.reads) == ([], 0, [])
    assert tick(checkout, source, forge, at(61), holds, host_seams=seams).action.value != "PAUSED"
    assert forge.requests


def test_s114_9_a_paused_bucket_reads_nothing_until_its_probe_shows_room(checkout: Git, tmp_path: Path) -> None:
    source, forge, holds = Source(), Forge(), Holds()
    first(checkout, source, forge)
    folder = tmp_path / "host"
    save_host_pause(folder, HostPause(End.GITHUB_LIMIT, "s1", at(1), at(60), bucket=HOST))
    probes = Probes(host=rate_of(rate_text(0, 0, at(60)), Budget(0, LIMIT, at(60), at(1))))
    seams = HostSeams(folder, probes, lambda _: 10**12)
    forge.head = "h2"
    paused = tick(checkout, source, forge, at(5), holds, host_seams=seams)
    assert paused.action.value == "PAUSED" and (forge.requests, holds.calls) == ([], 0)
    probes.rates[HOST] = rate_of(rate_text(10, 10, at(60)), Budget(10, LIMIT, at(60), at(1)))
    assert tick(checkout, source, forge, at(15), holds, host_seams=seams).action.value != "PAUSED"
    assert bucket_held(seams, HOST, at(15), False) is None


# -- S-114-10: the watch names the bucket


def test_s114_10_the_watch_prints_one_row_per_paused_bucket(ws: ModuleType, tmp_path: Path) -> None:
    folder, resets = tmp_path / "host", NOW + dt.timedelta(minutes=40)
    save_host_pause(folder, HostPause(End.GITHUB_LIMIT, "s1", NOW, resets, bucket=APP))
    save_host_pause(folder, HostPause(End.GITHUB_LIMIT, "s2", NOW, None, NOW, bucket=HOST))  # lifted: no row
    rows = ws.host_paused_rows(host_pauses(folder))
    assert [(r.state, r.subject) for r in rows] == [("GATE_PAUSED", "github_limit")]
    assert rows[0].detail == (
        f"until gh api rate_limit shows room, {resets:%Y-%m-%d %H:%M} UTC by the clock: "
        f"GitHub's rate limit stopped session s1 on {APP}"
    )
    (folder / "github_limit" / "host.json").write_text((folder / "github_limit" / f"{APP}.json").read_text())
    with pytest.raises(ws.Refused):
        ws.host_paused_rows(host_pauses(folder))


def test_s114_3_a_sandboxed_session_may_write_the_ledger_and_no_other_host_state(tmp_path: Path) -> None:
    home, ledger_folder = tmp_path / "home", tmp_path / "state" / "shipmill" / "host" / "github"
    root = tmp_path / "repo"
    where = Where(home, root, root / ".git", root, root / ".git" / "shipmill", "romamo/demo", ledger_folder)
    scope = write_scope(where, SandboxConfig())
    assert ledger_folder in scope and ledger_folder.parent not in scope
    assert ledger_folder not in write_scope(dataclasses.replace(where, ledger=None), SandboxConfig())


def test_s114_1_an_owner_with_an_underscore_is_a_bucket() -> None:
    assert Bucket.app(1, "Acme_short").name == "app-1-acme_short"


def test_s114_2_a_ledger_that_cant_be_written_holds_no_call_back(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocked = tmp_path / "host"
    blocked.write_text("a file where the folder would be")
    found = Ledger(blocked / "github")
    gh = FakeGh([rate_text(4000, 4000, NOW + dt.timedelta(hours=1))])
    assert through(found, gh, WRITE, FakeClock()) == 0 and gh.calls == [WRITE]  # a write without its turn
    assert "gh runs without it" in capsys.readouterr().err


def test_s114_6_a_call_whose_gh_read_its_stdin_is_not_run_again(tmp_path: Path) -> None:
    refused = Ran(1, "secondary rate limit")
    gh = FakeGh([rate_text(4000, 4000, NOW + dt.timedelta(hours=1))], [refused, Ran(0, "")])
    piped = ["gh", "issue", "comment", "7", "--body-file", "-"]
    assert through(ledger(tmp_path), gh, piped, FakeClock()) == 1 and gh.calls == [piped]


def test_s114_7_a_write_waits_for_a_held_turn_at_most_turn_wait_then_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    found = ledger(tmp_path)
    found.folder.mkdir(parents=True)
    with found.lock_path(APP).open("a+") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)  # a hung write elsewhere on the host
        fake = FakeClock()
        gh = FakeGh([rate_text(4000, 4000, NOW + dt.timedelta(hours=1))])
        assert through(found, gh, WRITE, fake) == 0 and gh.calls == [WRITE]
    assert sum(fake.slept) >= TURN_WAIT.total_seconds()
    assert "runs without its turn" in capsys.readouterr().err


def test_s114_8_a_dry_runs_probe_saves_no_record(tmp_path: Path) -> None:
    fake = tmp_path / "gh"
    rate_limit = {"limit": LIMIT, "remaining": 1, "used": LIMIT - 1, "resetAt": NOW.isoformat()}
    answer = "HTTP/2.0 200 OK\n\n" + json.dumps({"data": {"rateLimit": rate_limit}})
    gql = tmp_path / "gql"
    gql.write_text(answer)
    fake.write_text(
        f"#!/bin/sh\nif [ \"$2\" = graphql ]; then cat '{gql}'; exit 0; fi\necho '{rate_text(1, 1, NOW)}'\n"
    )
    fake.chmod(0o700)
    probe = rate_probe(lambda bucket: {"PATH": "/usr/bin:/bin"}, str(fake), None)
    assert probe(HOST) == Rate(True, None)
    saved = rate_probe(lambda bucket: {"PATH": "/usr/bin:/bin"}, str(fake), ledger(tmp_path))
    assert saved(HOST) is not None and ledger(tmp_path).load(HOST) is not None
    assert not (tmp_path / "none").exists()


@pytest.mark.parametrize(
    "argv",
    [
        ["gh", "issue", "close", "5", "--comment", "done"],
        ["gh", "pr", "merge", "5", "--squash", "--delete-branch"],
        ["gh", "api", "--paginate", "-X", "POST", "repos/o/r/x"],
    ],
)
def test_s114_6_a_write_of_several_requests_runs_once_after_the_secondary_limit(
    tmp_path: Path, argv: list[str]
) -> None:
    refused = Ran(1, "HTTP 403: You have exceeded a secondary rate limit")
    gh = FakeGh([rate_text(4000, 4000, NOW + dt.timedelta(hours=1))], [refused, Ran(0, "")])
    fake = FakeClock()
    assert through(ledger(tmp_path), gh, argv, fake) == 1 and gh.calls == [argv] and fake.slept == []
