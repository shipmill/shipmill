"""#3842: every wait of one `shipmill gh` call, its own admission's, its gh helper's and a write's turn
included, ends within SESSION_WAIT of the call's start, under Claude Code's 2 min Bash timeout. What
can't fit exits 75 and says why, a write whose turn doesn't come in time isn't sent, and the call
ledger holds the waits. gh is a stand-in and the clock test_github_budget's fake, whose sleeps move it"""

import datetime as dt
import fcntl
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

import pytest

from shipmill.commands import gh as command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import HOST, Bucket
from shipmill.forge.budget import (
    REFUSED_EXIT,
    Budget,
    BudgetRecord,
    Priority,
    Ran,
    Record,
    call_ran,
    write_shim,
)
from shipmill.forge.call_ledger import CallLedger, CallLine, Result
from shipmill.forge.gh_run import Runs, budget_folder, run_gh

from .conftest import guarded_home
from .test_app_gh import checkout
from .test_app_token import executable
from .test_github_budget import APP, LIMIT, NOW, FakeClock, FakeGh, rate_text
from .test_github_budget_retry import GH as BUDGETED_GH
from .test_github_budget_retry import env as budgeted_env

HOST_IDENTITY = '[agents]\nprompt = "/t"\nidentity = "host"\n'
UNTIL = "SHIPMILL_GH_WAIT_UNTIL"
BOUND = 90.0  # SESSION_WAIT, in seconds
READ = ["issue", "view", "7"]
WRITE = ["issue", "edit", "7", "--add-label", "x"]
SECONDARY = "HTTP 403: You have exceeded a secondary rate limit"


def saved(found: BudgetRecord, remaining: int, reset_in: float, bucket: Bucket = HOST) -> None:
    """The bucket's record as read at NOW, both resources at remaining until reset_in seconds on"""
    budget = Budget(remaining, LIMIT, NOW + dt.timedelta(seconds=reset_in), NOW)
    found.save(Record(bucket, {"core": budget, "graphql": budget}))


def lines(found: BudgetRecord) -> list[CallLine]:
    return list(CallLedger(found.folder / "calls").lines(NOW - dt.timedelta(days=1)))


def waits(line: CallLine) -> list[tuple[float, str]]:
    return [(wait.seconds, wait.why.value) for wait in line.waits]


class Shipmill:
    """`shipmill gh` in a repo whose agents write as the host, its gh a stand-in that records each
    run's environment"""

    def __init__(self, tmp_path: Path, script: str = "#!/bin/sh\nexit 0\n") -> None:
        self.root = checkout(tmp_path, HOST_IDENTITY)
        self.fakes = tmp_path / "fakes"
        self.fakes.mkdir()
        executable(self.fakes / "gh", script)
        self.environ = {"PATH": f"{self.fakes}:/usr/bin:/bin", "XDG_STATE_HOME": str(tmp_path / "state")}
        self.home = guarded_home(tmp_path / "home")
        self.found = BudgetRecord(budget_folder(self.environ, self.home))
        self.fake = FakeClock()
        self.envs: list[Mapping[str, str]] = []

    def ran(self, argv: Sequence[str], env: Mapping[str, str]) -> int:
        self.envs.append(dict(env))
        return 0

    def __call__(self, args: Sequence[str]) -> int:
        place = command.Place(
            environ=self.environ,
            home=self.home,
            private_home=self.home,
            runs=Runs(run=self.ran),
            clock=self.fake.clock(),
        )
        return command.run(["--repo", str(self.root), "--", *args], place).code


# -- shipmill gh's own admission --------------------------------------------------------------------


@pytest.mark.parametrize("args", [READ, WRITE])
def test_3842_a_reset_past_the_bound_exits_75_at_once_and_says_until_when(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], args: list[str]
) -> None:
    gh = Shipmill(tmp_path)
    saved(gh.found, 0, 240)
    assert gh(args) == REFUSED_EXIT
    assert (gh.envs, gh.fake.slept) == ([], [])
    assert (NOW + dt.timedelta(seconds=240)).isoformat(timespec="seconds") in capsys.readouterr().err
    (line,) = lines(gh.found)
    assert (line.result, line.exit, line.runs) == (Result.REFUSED, REFUSED_EXIT, 0)


def test_3842_a_reset_within_the_bound_is_waited_out_and_the_ledger_holds_the_wait(tmp_path: Path) -> None:
    gh = Shipmill(tmp_path)
    saved(gh.found, 0, 40)
    assert gh(READ) == 0
    assert gh.fake.slept == [45.0]
    (line,) = lines(gh.found)
    assert (line.result, line.runs, waits(line)) == (Result.OK, 1, [(45.0, "reserve")])


def test_3842_a_call_that_waits_for_nothing_adds_no_line_of_its_own(tmp_path: Path) -> None:
    gh = Shipmill(tmp_path)
    saved(gh.found, 4000, 3600)
    assert gh(READ) == 0
    assert lines(gh.found) == []


def test_3842_every_gh_of_the_call_is_told_when_its_waits_end(tmp_path: Path) -> None:
    gh = Shipmill(tmp_path)
    assert gh(READ) == 0
    assert [dt.datetime.fromisoformat(env[UNTIL]) for env in gh.envs] == [NOW + dt.timedelta(seconds=BOUND)]


def test_3842_a_session_leaves_a_near_reset_to_its_gh_helper_which_waits_once(tmp_path: Path) -> None:
    gh = Shipmill(tmp_path, "#!/bin/sh\n# Written by shipmill gate (spec 004).\nexit 0\n")
    saved(gh.found, 0, 40)
    assert gh(WRITE) == 0
    assert (len(gh.envs), gh.fake.slept, lines(gh.found)) == (1, [], [])


# -- the gh helper behind it, told when the waits end -----------------------------------------------


def through(
    found: BudgetRecord, gh: FakeGh, args: Sequence[str], fake: FakeClock, ends_in: float = BOUND, read: str = "session"
) -> Ran:
    """The helper's call, at the fake's time, whose waits end ends_in seconds after NOW"""
    until = (NOW + dt.timedelta(seconds=ends_in)).isoformat()
    environ = {"PATH": "/usr/bin", UNTIL: until}
    clock = fake.clock()
    return call_ran(found, APP, Priority(read), ["gh", *args], environ, gh.run, gh.probe, clock, graphql=gh.graphql)


def room() -> str:
    return rate_text(4000, 4000, NOW + dt.timedelta(hours=1))


def ledger(tmp_path: Path) -> BudgetRecord:
    found = BudgetRecord(tmp_path / "host" / "github")
    saved(found, 4000, 3600, APP)
    return found


@contextmanager
def held(found: BudgetRecord) -> Iterator[Callable[[], None]]:
    """Another write holds the bucket's turn until the block ends or what it yields is called"""
    with found.lock_path(APP).open("a+") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        yield lambda: fcntl.flock(holder, fcntl.LOCK_UN)


def test_3842_the_helper_waits_only_for_what_is_left_of_the_calls_bound(tmp_path: Path) -> None:
    found, fake = ledger(tmp_path), FakeClock()
    saved(found, 0, 40, APP)
    gh = FakeGh([room()])
    assert through(found, gh, READ, fake, ends_in=30).code == REFUSED_EXIT
    assert (gh.calls, fake.slept) == ([], [])


def test_3842_a_write_whose_turn_doesnt_come_in_time_isnt_sent_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    found, fake, gh = ledger(tmp_path), FakeClock(), FakeGh([room()])
    with held(found):
        assert through(found, gh, WRITE, fake).code == REFUSED_EXIT
    assert gh.calls == []
    assert sum(fake.slept) == BOUND
    assert "this write was not sent" in capsys.readouterr().err
    (line,) = lines(found)
    assert (line.result, line.runs, waits(line)) == (Result.REFUSED, 0, [(BOUND, "turn")])


def test_3842_a_write_whose_turn_comes_is_sent_once_and_the_ledger_holds_the_wait(tmp_path: Path) -> None:
    found, gh = ledger(tmp_path), FakeGh([room()])
    with held(found) as let_go:

        class Freed(FakeClock):
            def sleep(self, seconds: float) -> None:
                super().sleep(seconds)
                if self.at >= NOW + dt.timedelta(seconds=10):
                    let_go()

        assert through(found, gh, WRITE, Freed()).code == 0
    assert len(gh.calls) == 1
    (line,) = lines(found)
    assert (line.result, waits(line)) == (Result.OK, [(10.0, "turn")])


def test_3842_a_limits_wait_and_the_turn_after_it_fit_the_bound_together(tmp_path: Path) -> None:
    """The secondary limit refused the write, so it wasn't performed; its rerun's turn is held"""
    found = ledger(tmp_path)
    with found.lock_path(APP).open("a+") as other:

        class Taken(FakeClock):
            def sleep(self, seconds: float) -> None:
                super().sleep(seconds)
                if seconds == 60.0:  # another write takes the turn while this one waits
                    fcntl.flock(other, fcntl.LOCK_EX)

        fake = Taken()
        gh = FakeGh([room()], [Ran(1, SECONDARY)])
        ran = through(found, gh, WRITE, fake)
    assert (ran.code, len(gh.calls), sum(fake.slept)) == (REFUSED_EXIT, 1, BOUND)
    (line,) = lines(found)
    assert (line.result, waits(line)) == (Result.REFUSED, [(60.0, "secondary"), (30.0, "turn")])


def test_3842_a_write_that_may_have_gone_through_still_says_so_when_its_reruns_turn_doesnt_come(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    found = ledger(tmp_path)
    with found.lock_path(APP).open("a+") as other:

        class Taken(FakeClock):
            def sleep(self, seconds: float) -> None:
                super().sleep(seconds)
                if seconds == 5.0:
                    fcntl.flock(other, fcntl.LOCK_EX)

        gh = FakeGh([room()], [Ran(1, "HTTP 502: Bad Gateway")])
        ran = through(found, gh, WRITE, Taken())
    assert (ran.code, len(gh.calls)) == (1, 1)
    assert "may have gone through" in capsys.readouterr().err
    assert lines(found)[0].result is Result.UNSURE


def test_3842_a_write_never_starts_inside_the_gap_after_the_last_to_make_the_bound(tmp_path: Path) -> None:
    found, fake, gh = ledger(tmp_path), FakeClock(), FakeGh([room()])
    found.lock_path(APP).write_text(NOW.isoformat())
    assert through(found, gh, WRITE, fake, ends_in=0.5).code == REFUSED_EXIT
    assert gh.calls == []


def test_3842_a_malformed_end_of_the_waits_is_refused(tmp_path: Path) -> None:
    found, gh = ledger(tmp_path), FakeGh([room()])
    with pytest.raises(ShipmillError, match=UNTIL):
        call_ran(found, APP, Priority.SESSION, ["gh", *READ], {UNTIL: "soon"}, gh.run, gh.probe, FakeClock().clock())
    assert gh.calls == []


def test_3842_the_real_helper_is_told_through_its_environment(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    """End to end: the helper's own process, its bucket's turn held by this one"""
    real = tmp_path / "real" / "gh"
    real.parent.mkdir()
    executable(real, BUDGETED_GH)
    helper = write_shim(tmp_path / "helpers", Path(sys.executable), real, APP, Priority.SESSION) / "gh"
    environ = budgeted_env(tmp_path, 0, "")
    found = BudgetRecord(budget_folder(environ, tmp_path))
    found.folder.mkdir(parents=True)
    environ[UNTIL] = (dt.datetime.now(dt.UTC) + dt.timedelta(seconds=2)).isoformat()
    with held(found):
        assert run_gh([str(helper), *WRITE], environ, terminal=lambda: False) == REFUSED_EXIT
    assert not (tmp_path / "count").exists()  # gh never ran
    assert "this write was not sent" in capfd.readouterr().err


def test_3842_a_free_turn_is_no_wait_in_the_ledger(tmp_path: Path) -> None:
    found, gh = ledger(tmp_path), FakeGh([room()])
    until = (dt.datetime.now(dt.UTC) + dt.timedelta(seconds=BOUND)).isoformat()
    ran = call_ran(found, APP, Priority.SESSION, ["gh", *WRITE], {UNTIL: until}, gh.run, gh.probe)  # the real clock
    assert (ran.code, waits(lines(found)[0])) == (0, [])


# -- a read outside the budget ----------------------------------------------------------------------


@pytest.mark.parametrize(("left", "slept", "code"), [(20, [], 1), (80, [30], 0)])
def test_3842_a_read_outside_the_budget_waits_for_githubs_limit_only_within_the_bound(
    tmp_path: Path, left: int, slept: list[float], code: int
) -> None:
    """A person's session, whose gh is no helper: gh_call.py's own wait for Retry-After"""
    out = "HTTP/2.0 429 Too Many Requests\nRetry-After: 30\n\n{}"
    gh = tmp_path / "gh"
    executable(gh, BUDGETED_GH)
    environ = budgeted_env(tmp_path, 1, "HTTP 429", out)
    environ[UNTIL] = (dt.datetime.now(dt.UTC) + dt.timedelta(seconds=left)).isoformat()
    paused: list[float] = []
    ran = run_gh([str(gh), "api", "repos/o/r/issues"], environ, pause=paused.append, terminal=lambda: False)
    assert (ran, paused) == (code, slept)
