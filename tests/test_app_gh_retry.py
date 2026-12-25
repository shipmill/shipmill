"""#2490: `shipmill gh` follows docs/retry-policy.md (D-174). A read runs through gh_call.run,
its output captured and written once; a write runs once, and one that failed on a transient
error says it may have gone through. A stand-in gh on disk fails its first FAILS runs with
ERROR on stderr, counting every run"""

import sys
from pathlib import Path

import pytest

from shipmill.forge.gh_run import feed_gh, run_gh
from shipmill.github_budget import Priority, write_shim

from .test_github_budget import APP
from .test_github_budget_retry import GH as BUDGETED_GH
from .test_github_budget_retry import env as budgeted_env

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
    """S-155-8 (#3276): feed_gh runs through forge.call, so its comment, fed the stdin it holds,
    is a marked write: after the ambiguous failure it is read back once (the stand-in's answer
    is no list of comments, a read back that fails), and it is not run again"""
    args = [str(gh), "issue", "comment", "7", "--body-file", "-"]
    environ = {**env(tmp_path, 1, "unexpected EOF"), "XDG_STATE_HOME": str(tmp_path / "state")}
    waits: list[float] = []
    code = feed_gh(args, environ, b"done", terminal=no_terminal, pause=waits.append)
    assert (code, runs(tmp_path), waits) == (1, 2, [5.0])  # the write, then its read back after GH_PAUSE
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


# -- #2681: through the session's gh helper, which says it itself, the line comes once -----------


@pytest.fixture
def helper(tmp_path: Path) -> Path:
    """The session's gh helper as a gate writes it (spec 114): the stand-in gh run through
    `python -m shipmill.github_budget run`, which runs it by the retry policy (#2670)"""
    stand_in = tmp_path / "real" / "gh"
    stand_in.parent.mkdir()
    stand_in.write_text(BUDGETED_GH, encoding="utf-8")
    stand_in.chmod(0o700)
    folder = write_shim(tmp_path / "helpers", Path(sys.executable), stand_in, APP, Priority.SESSION)
    return folder / "gh"


def test_2681_a_write_through_the_session_helper_says_it_may_have_gone_through_once(
    tmp_path: Path, helper: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run_gh(
        [str(helper), "issue", "comment", "7", "--body", "done"],
        budgeted_env(tmp_path, 1, "HTTP 502: Bad Gateway"),
        terminal=no_terminal,
    )
    assert code == 1  # gh's own exit code
    assert runs(tmp_path) == 1  # never run twice
    err = capsys.readouterr().err
    assert "HTTP 502: Bad Gateway" in err  # gh's error, as it came
    assert err.count(UNSURE) == 1


def test_2681_a_write_fed_its_stdin_through_the_session_helper_says_it_once(
    tmp_path: Path, helper: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [str(helper), "issue", "comment", "7", "--body-file", "-"]
    code = feed_gh(args, budgeted_env(tmp_path, 1, "unexpected EOF"), b"done", terminal=no_terminal)
    assert (code, runs(tmp_path)) == (1, 1)
    err = capsys.readouterr().err
    assert "unexpected EOF" in err
    assert err.count(UNSURE) == 1


def test_2681_a_write_with_no_helper_still_gets_shipmill_ghs_own_line(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run_gh([str(gh), "issue", "comment", "7", "--body", "x"], env(tmp_path, 1, "HTTP 502"), terminal=no_terminal)
    assert (code, runs(tmp_path)) == (1, 1)
    lines = [line for line in capsys.readouterr().err.splitlines() if UNSURE in line]
    assert len(lines) == 1 and lines[0].startswith("shipmill gh: gh issue comment failed")


def test_2681_a_helper_line_for_another_command_does_not_silence_shipmill_ghs(
    tmp_path: Path, gh: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only the very line the helper says for this write counts, never a loose 'may have gone through'"""
    other = "shipmill: gh pr merge failed on a transient GitHub or network error and was not run again, since it may"
    code = run_gh(
        [str(gh), "issue", "comment", "7", "--body", "x"],
        env(tmp_path, 1, f"HTTP 502\n{other} have gone through"),
        terminal=no_terminal,
    )
    assert code == 1
    assert "shipmill gh: gh issue comment failed" in capsys.readouterr().err
