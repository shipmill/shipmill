"""#2490: `shipmill gh` follows docs/retry-policy.md (D-174). A read runs through gh_call.run,
its output captured and written once; a write runs once, and one that failed on a transient
error says it may have gone through. A stand-in gh on disk fails its first FAILS runs with
ERROR on stderr, counting every run"""

from pathlib import Path

import pytest

from shipmill.app_gh import feed_gh, run_gh

GH = """#!/bin/sh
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


@pytest.fixture
def gh(tmp_path: Path) -> Path:
    path = tmp_path / "gh"
    path.write_text(GH, encoding="utf-8")
    path.chmod(0o700)
    return path


def env(tmp_path: Path, fails: int, error: str, out: str = "") -> dict[str, str]:
    return {"RECORD": str(tmp_path), "PATH": "/usr/bin:/bin", "FAILS": str(fails), "ERROR": error, "OUT": out}


def runs(tmp_path: Path) -> int:
    return int((tmp_path / "count").read_text(encoding="utf-8"))


def no_terminal() -> bool:
    return False


@pytest.mark.parametrize("error", ["HTTP 502: Bad Gateway (https://api.github.com/graphql)", "read: connection reset"])
def test_2490_a_read_meeting_one_transient_error_succeeds_on_its_rerun_and_prints_once(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str], error: str
) -> None:
    waits: list[float] = []
    code = run_gh(
        [str(gh), "issue", "view", "7"], env(tmp_path, 1, error, "partial"), pause=waits.append, terminal=no_terminal
    )
    assert code == 0
    assert runs(tmp_path) == 2
    assert waits == [5.0]  # GH_PAUSE
    out, err = capsys.readouterr()
    assert out == "#7 open\n"  # the failed run's partial output is never written
    assert err == ""


def test_2490_a_read_failing_twice_ends_its_error_naming_the_rerun(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    waits: list[float] = []
    code = run_gh([str(gh), "pr", "list"], env(tmp_path, 2, "HTTP 503"), pause=waits.append, terminal=no_terminal)
    assert code == 1
    assert runs(tmp_path) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert err.rstrip().endswith(RERUN)


def test_2490_a_read_refused_for_a_bad_query_is_not_run_again(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    waits: list[float] = []
    code = run_gh(
        [str(gh), "issue", "view", "7"],
        env(tmp_path, 1, "HTTP 404: Not Found"),
        pause=waits.append,
        terminal=no_terminal,
    )
    assert (code, runs(tmp_path), waits) == (1, 1, [])
    assert "HTTP 404" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        ["issue", "comment", "7", "--body", "done"],
        ["api", "repos/o/r/issues/7/comments", "-f", "body=done"],
        ["pr", "merge", "7", "--squash"],
        ["api", "graphql", "-F", "query=@add-comment.graphql"],  # a mutation from a file
        ["api", "graphql", "-f", "query=# add a comment\nmutation { addComment }"],
    ],
)
def test_2490_a_write_meeting_a_transient_error_runs_once_and_says_it_may_have_gone_through(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str], args: list[str]
) -> None:
    waits: list[float] = []
    code = run_gh([str(gh), *args], env(tmp_path, 1, "HTTP 502: Bad Gateway"), pause=waits.append, terminal=no_terminal)
    assert code == 1  # gh's own exit code
    assert runs(tmp_path) == 1  # never run twice
    assert waits == []
    err = capsys.readouterr().err
    assert "HTTP 502: Bad Gateway" in err  # gh's error, as it came
    assert UNSURE in err and "gh issue view" in err and "gh pr view" in err


def test_2490_a_write_refused_by_github_says_nothing_more(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run_gh([str(gh), "issue", "comment", "7", "--body", "x"], env(tmp_path, 1, "HTTP 422"), terminal=no_terminal)
    assert (code, runs(tmp_path)) == (1, 1)
    assert UNSURE not in capsys.readouterr().err


def test_2490_a_write_fed_its_stdin_says_it_may_have_gone_through(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [str(gh), "issue", "comment", "7", "--body-file", "-"]
    code = feed_gh(args, env(tmp_path, 1, "unexpected EOF"), b"done", terminal=no_terminal)
    assert (code, runs(tmp_path)) == (1, 1)
    err = capsys.readouterr().err
    assert "unexpected EOF" in err and UNSURE in err


def test_2490_a_rate_limited_read_the_budget_already_waited_on_gets_no_second_wait(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """S-011-23: the budget shim's line on stderr means it already ran the call again"""
    out = "HTTP/2.0 429 Too Many Requests\nRetry-After: 30\n\n{}"
    error = "GitHub's secondary limit refused gh on app-1/o; HTTP 429"
    waits: list[float] = []
    code = run_gh(
        [str(gh), "api", "repos/o/r/issues"], env(tmp_path, 1, error, out), pause=waits.append, terminal=no_terminal
    )
    assert (code, runs(tmp_path), waits) == (1, 1, [])


def test_2490_a_rate_limited_read_waits_as_github_says_and_runs_once_more(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = "HTTP/2.0 429 Too Many Requests\nRetry-After: 30\n\n{}"
    waits: list[float] = []
    code = run_gh(
        [str(gh), "api", "repos/o/r/issues"],
        env(tmp_path, 1, "HTTP 429", out),
        pause=waits.append,
        terminal=no_terminal,
    )
    assert (code, runs(tmp_path), waits) == (0, 2, [30])
    assert capsys.readouterr().out == "#7 open\n"


@pytest.mark.parametrize(
    "args",
    [
        ["api", "--paginate", "repos/o/r/issues"],  # streams page by page
        ["api", "-X", "GET", "search/issues", "--input", "-"],  # its stdin went to the first run
        ["run", "watch", "9"],
        ["pr", "checks", "7", "--watch"],
    ],
)
def test_2490_a_streaming_read_or_one_reading_stdin_runs_once_as_before(
    tmp_path: Path, gh: Path, args: list[str]
) -> None:
    waits: list[float] = []
    code = run_gh([str(gh), *args], env(tmp_path, 1, "HTTP 502"), pause=waits.append, terminal=no_terminal)
    assert (code, runs(tmp_path), waits) == (1, 1, [])


def test_2490_from_a_terminal_a_read_runs_once_as_before(tmp_path: Path, gh: Path) -> None:
    """gh prints its tables, colours, and prompts to a terminal: shipmill gh leaves its stdio alone"""
    waits: list[float] = []
    code = run_gh(
        [str(gh), "issue", "view", "7"], env(tmp_path, 1, "HTTP 502"), pause=waits.append, terminal=lambda: True
    )
    assert (code, runs(tmp_path), waits) == (1, 1, [])
