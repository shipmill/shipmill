"""#2670: the session's gh helper follows docs/retry-policy.md (D-174), as `shipmill gh` does
since #2490. A read runs through gh_call.run, its output captured and written once; a write runs
once, and one that failed on a transient error says it may have gone through. A stand-in gh on
disk answers `api rate_limit` and fails its first FAILS other runs with ERROR on stderr,
counting every run"""

import datetime as dt
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from shipmill.github_budget import BUDGET_ENV, Priority, Ran, call, main, run_by_policy

from .test_github_budget import APP, NOW, FakeClock, ledger, rate_text

GH = """#!/bin/sh
if [ "$1 $2" = "api rate_limit" ]; then cat "$RATE"; exit 0; fi
n=$(cat "$RECORD/count" 2>/dev/null || echo 0)
n=$((n + 1))
echo "$n" > "$RECORD/count"
if [ "$n" -le "$FAILS" ]; then
  printf '%s' "$OUT"
  echo "$ERROR" >&2
  exit 1
fi
echo "#7 open"
"""
RERUN = "transient GitHub API error: rerun"
UNSURE = "may have gone through"
SECONDARY = "HTTP 403: You have exceeded a secondary rate limit"


@pytest.fixture
def gh(tmp_path: Path) -> Path:
    path = tmp_path / "gh"
    path.write_text(GH, encoding="utf-8")
    path.chmod(0o700)
    return path


def env(tmp_path: Path, fails: int, error: str, out: str = "") -> dict[str, str]:
    rate = tmp_path / "rate.json"
    rate.write_text(rate_text(4000, 4000, dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)), encoding="utf-8")
    return {
        "RECORD": str(tmp_path),
        "RATE": str(rate),
        "PATH": "/usr/bin:/bin",
        "FAILS": str(fails),
        "ERROR": error,
        "OUT": out,
        "XDG_STATE_HOME": str(tmp_path / "state"),
    }


def runs(tmp_path: Path) -> int:
    return int((tmp_path / "count").read_text(encoding="utf-8"))


def no_terminal() -> bool:
    return False


@pytest.mark.parametrize("error", ["HTTP 502: Bad Gateway (https://api.github.com/graphql)", "read: connection reset"])
def test_2670_a_read_meeting_one_transient_error_succeeds_on_its_rerun_and_prints_once(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str], error: str
) -> None:
    waits: list[float] = []
    ran = run_by_policy(
        [str(gh), "issue", "view", "7"], env(tmp_path, 1, error, "partial"), pause=waits.append, terminal=no_terminal
    )
    assert ran.code == 0
    assert runs(tmp_path) == 2
    assert waits == [5.0]  # GH_PAUSE
    out, err = capsys.readouterr()
    assert out == "#7 open\n"  # the failed run's partial output is never written
    assert err == ""


def test_2670_a_read_failing_twice_ends_its_error_naming_the_rerun(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    waits: list[float] = []
    ran = run_by_policy([str(gh), "pr", "list"], env(tmp_path, 2, "HTTP 503"), pause=waits.append, terminal=no_terminal)
    assert (ran.code, runs(tmp_path), waits) == (1, 2, [5.0])
    out, err = capsys.readouterr()
    assert out == ""
    assert err.endswith(RERUN)  # as written, so a gh_call.run that wraps the helper runs it no third time
    assert ran.stderr is not None and ran.stderr.endswith(RERUN)


def test_2670_a_read_refused_for_a_missing_item_is_not_run_again(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    waits: list[float] = []
    ran = run_by_policy(
        [str(gh), "issue", "view", "7"],
        env(tmp_path, 1, "HTTP 404: Not Found"),
        pause=waits.append,
        terminal=no_terminal,
    )
    assert (ran.code, runs(tmp_path), waits) == (1, 1, [])
    assert "HTTP 404" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        ["issue", "comment", "7", "--body", "done"],
        ["api", "repos/o/r/issues/7/comments", "-f", "body=done"],
        ["pr", "merge", "7", "--squash"],
        ["api", "graphql", "-F", "query=@add-comment.graphql"],  # a mutation from a file
    ],
)
def test_2670_a_write_meeting_a_transient_error_runs_once_and_says_it_may_have_gone_through(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str], args: list[str]
) -> None:
    waits: list[float] = []
    ran = run_by_policy(
        [str(gh), *args], env(tmp_path, 1, "HTTP 502: Bad Gateway"), pause=waits.append, terminal=no_terminal
    )
    assert ran.code == 1  # gh's own exit code
    assert runs(tmp_path) == 1  # never run twice
    assert waits == []
    err = capsys.readouterr().err
    assert "HTTP 502: Bad Gateway" in err  # gh's error, as it came
    assert UNSURE in err and "gh issue view" in err and "gh pr view" in err


def test_2670_a_write_refused_by_github_says_nothing_more(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [str(gh), "issue", "comment", "7", "--body", "x"]
    ran = run_by_policy(args, env(tmp_path, 1, "HTTP 422"), terminal=no_terminal)
    assert (ran.code, runs(tmp_path)) == (1, 1)
    assert UNSURE not in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        ["api", "--paginate", "repos/o/r/issues"],  # streams page by page
        ["api", "-X", "GET", "search/issues", "--input", "-"],  # its stdin went to the first run
        ["run", "watch", "9"],
        ["pr", "checks", "7", "--watch"],
    ],
)
def test_2670_a_streaming_read_or_one_reading_stdin_runs_once_as_before(
    tmp_path: Path, gh: Path, args: list[str]
) -> None:
    waits: list[float] = []
    ran = run_by_policy([str(gh), *args], env(tmp_path, 1, "HTTP 502"), pause=waits.append, terminal=no_terminal)
    assert (ran.code, runs(tmp_path), waits) == (1, 1, [])


def test_2670_from_a_terminal_a_read_runs_once_as_before(tmp_path: Path, gh: Path) -> None:
    waits: list[float] = []
    ran = run_by_policy(
        [str(gh), "issue", "view", "7"], env(tmp_path, 1, "HTTP 502"), pause=waits.append, terminal=lambda: True
    )
    assert (ran.code, runs(tmp_path), waits) == (1, 1, [])


def test_2670_a_read_the_budget_already_waited_on_gets_no_second_wait(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """S-011-23: the secondary limit's 403 is the budget's to wait on (60 s), never the rerun's 5 s"""
    fake = FakeClock()

    def run(argv: Sequence[str], given: Mapping[str, str]) -> Ran:
        return run_by_policy(argv, given, pause=fake.sleep, terminal=no_terminal)

    def probe() -> str:
        return rate_text(4000, 4000, NOW + dt.timedelta(hours=1))

    argv = [str(gh), "issue", "view", "7"]
    code = call(ledger(tmp_path), APP, Priority.SESSION, argv, env(tmp_path, 1, SECONDARY), run, probe, fake.clock())
    assert (code, runs(tmp_path), fake.slept) == (0, 2, [60])
    assert capsys.readouterr().out == "#7 open\n"


def test_2670_a_call_inside_another_runs_gh_as_given(tmp_path: Path, gh: Path) -> None:
    """S-114-3: the outer call's helper runs the read by the policy; the inner one runs it once"""
    given = {**env(tmp_path, 1, "HTTP 502"), BUDGET_ENV: APP.name}
    code = main(["run", "--bucket", APP.name, "--priority", "session", "--", str(gh), "issue", "view", "7"], given)
    assert (code, runs(tmp_path)) == (1, 1)


def test_2670_the_session_helper_reruns_a_transient_read_and_flags_an_unsure_write(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    waits: list[float] = []
    head = ["run", "--bucket", APP.name, "--priority", "session", "--", str(gh)]
    code = main([*head, "issue", "view", "7"], env(tmp_path, 1, "HTTP 502"), pause=waits.append, terminal=no_terminal)
    assert (code, runs(tmp_path), waits) == (0, 2, [5.0])
    assert capsys.readouterr().out == "#7 open\n"
    (tmp_path / "count").unlink()
    code = main([*head, "issue", "comment", "7", "--body", "x"], env(tmp_path, 1, "HTTP 502"), terminal=no_terminal)
    assert (code, runs(tmp_path)) == (1, 1)
    assert UNSURE in capsys.readouterr().err
