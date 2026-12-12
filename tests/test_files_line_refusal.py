"""#2708: in a repo whose config has [agents], `shipmill gh` posts no `Triage: **implement**` or
`Proposed plan:` verdict holding a `Files:` line pr_gate.py can't read for the issue's allowed files
(spec 085), so the gate never holds the pull request on a verdict nobody checked when it was written"""

import io
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from shipmill.cli import main
from shipmill.decision_label import files_line_problem
from shipmill.errors import ReleaseError
from shipmill.pr_plan import _gate

from .conftest import guarded_home
from .test_app import FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, Runner, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .test_needs_decision_zone import HOST_IDENTITY


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


IMPLEMENT = "Triage: **implement**. Serves: Q-1.\n\nVerified on `main`.\n\n"
PLAN_LEAD = "<!-- shipmill:needs-decision -->\n<!-- shipmill:zone fix -->\nProposed plan: fix the reader.\n\n"
AGENT = "\n<!-- shipmill:agent -->\n"
HEAD = f"\n<!-- shipmill:head {'a' * 40} -->\n"  # a question on a pull request names its head (#1484)
FORM = "- Files: `{path}`, `{glob}`"

BARE_LIST = f"{IMPLEMENT}Files:\n- `src/a.py`\n- `tests/test_a.py`\n{AGENT}"  # #2705's verdict
UNQUOTED = f"{IMPLEMENT}- Files: src/a.py, tests/test_a.py\n{AGENT}"
EMPTY = f"{IMPLEMENT}- Files: ` `\n{AGENT}"
ABSOLUTE = f"{IMPLEMENT}- Files: `/etc/a.py`\n{AGENT}"
PARENT = f"{IMPLEMENT}- Files: `src/../a.py`\n{AGENT}"
SECOND_BAD = f"{IMPLEMENT}- Files: `src/a.py`\n* Files:\n{AGENT}"
PLAN_BARE = f"{PLAN_LEAD}Files:\n- `src/a.py`\n{HEAD}{AGENT}"

GOOD = f"{IMPLEMENT}- Files: `src/a.py`, `tests/**`\n{AGENT}"
NO_FILES = f"{IMPLEMENT}- The fix is small.\n{AGENT}"
FENCED = f"{IMPLEMENT}The issue wrote:\n\n```markdown\nFiles:\n- `src/a.py`\n```\n\n- Files: `src/a.py`\n{AGENT}"
MID_SENTENCE = f"{IMPLEMENT}Its Files: line named no path, so the gate held it.\n{AGENT}"
NOT_A_VERDICT = "The verdict below lists its files under a bare line.\n\nFiles:\n- `src/a.py`\n"
VERDICT_BELOW_TEXT = f"Looked again.\n{IMPLEMENT}Files:\n- `src/a.py`\n"  # the allowing line is the first
PLAN_GOOD = f"{PLAN_LEAD}- Files: `src/a.py`\n{HEAD}{AGENT}"

REFUSED = [
    (BARE_LIST, "names no path in backticks"),
    (UNQUOTED, "names no path in backticks"),
    (EMPTY, "names an empty path"),
    (ABSOLUTE, "names an absolute path, `/etc/a.py`"),
    (PARENT, "names a path holding `..`, `src/../a.py`"),
    (SECOND_BAD, "names no path in backticks"),
    (PLAN_BARE, "names no path in backticks"),
]
REFUSED_IDS = ["bare-list", "unquoted", "empty", "absolute", "parent", "second-line", "proposed-plan"]
PASSING = [GOOD, NO_FILES, FENCED, MID_SENTENCE, NOT_A_VERDICT, VERDICT_BELOW_TEXT, PLAN_GOOD]
PASSING_IDS = ["good", "no-files-line", "fenced", "mid-sentence", "not-a-verdict", "verdict-below-text", "plan-good"]


def _how(tmp_path: Path, how: str, body: str) -> list[str]:
    """args writing body as how says"""
    path = tmp_path / "body.md"
    path.write_text(body, encoding="utf-8")
    given: dict[str, list[str]] = {
        "issue-comment": ["issue", "comment", "5", "--body-file", str(path)],
        "issue-comment-inline": ["issue", "comment", "5", "--body", body],
        "issue-create": ["issue", "create", "--title", "t", "--body-file", str(path)],
        "pr-comment": ["pr", "comment", "5", "--body-file", str(path)],
    }
    return given[how]


HOWS = ["issue-comment", "issue-comment-inline", "issue-create", "pr-comment"]


def _gh(
    root: Path, tmp_path: Path, host: Host, args: list[str], runner: Runner, api: MintApi, app: bool, read: str = ""
) -> int:
    """args through shipmill gh, as the App when app; gh's reads answer read"""
    leading = ["--app-key", str(key_file(tmp_path))] if app else []
    return main(
        ["--repo", str(root), "gh", *leading, *args],
        api=api,
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
        gh_feed=lambda argv, env, fed: runner(argv, env),
        gh_capture=lambda argv, env: (0, read),
        stdin=io.StringIO(""),
    )


@pytest.mark.parametrize("config", [WITH_APP, HOST_IDENTITY], ids=["app", "host"])
@pytest.mark.parametrize("how", HOWS)
@pytest.mark.parametrize(("body", "why"), REFUSED, ids=REFUSED_IDS)
def test_2708_a_verdict_whose_files_line_cant_be_read_exits_2_before_gh(
    tmp_path: Path,
    host: Host,
    config: str,
    how: str,
    body: str,
    why: str,
) -> None:
    root = checkout(tmp_path, config)
    runner, api = Runner(), MintApi()
    with pytest.raises(ReleaseError) as raised:
        _gh(root, tmp_path, host, _how(tmp_path, how, body), runner, api, config == WITH_APP)
    message = str(raised.value)
    assert "is refused" in message and f"`Files:` {why}" in message
    assert "spec 085" in message and FORM in message
    assert (runner.calls, api.posts) == ([], [])  # no token minted, gh never ran


@pytest.mark.parametrize("config", [WITH_APP, HOST_IDENTITY], ids=["app", "host"])
@pytest.mark.parametrize("how", HOWS)
@pytest.mark.parametrize("body", PASSING, ids=PASSING_IDS)
def test_2708_a_readable_or_absent_files_line_and_a_body_that_is_no_verdict_post(
    tmp_path: Path,
    host: Host,
    config: str,
    how: str,
    body: str,
) -> None:
    root = checkout(tmp_path, config)
    runner = Runner(code=0)
    assert _gh(root, tmp_path, host, _how(tmp_path, how, body), runner, MintApi(), config == WITH_APP) == 0
    assert len(runner.calls) == 1


@pytest.mark.parametrize("how", HOWS)
def test_2708_a_repo_without_agents_posts_a_bare_files_list(
    tmp_path: Path,
    host: Host,
    how: str,
) -> None:
    root = checkout(tmp_path, None)
    runner = Runner(code=0)
    args = ["--as-host", *_how(tmp_path, how, BARE_LIST)]
    assert _gh(root, tmp_path, host, args, runner, MintApi(), False) == 0
    assert len(runner.calls) == 1


def test_2708_an_edit_of_a_posted_verdict_is_not_checked(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    runner = Runner(code=0)
    args = ["issue", "edit", "5", "--body", BARE_LIST]
    assert _gh(root, tmp_path, host, args, runner, MintApi(), True, read='{"body": "an issue"}') == 0
    assert len(runner.calls) == 1


# The write-side check and pr_gate.py's allowance reading agree on every input


OPENED = datetime(2026, 1, 1, 10, tzinfo=UTC)


def _thread(body: str) -> dict[str, Any]:
    """An issue thread as pr_gate.py's THREAD reads it: one comment by its owner, before the PR opened"""
    comment = {
        "author": {"login": "romamo", "__typename": "User"},
        "authorAssociation": "OWNER",
        "body": body,
        "createdAt": "2026-01-01T09:00:00Z",
    }
    return {"__typename": "Issue", "comments": {"nodes": [comment], "pageInfo": {"hasPreviousPage": False}}}


@pytest.mark.parametrize(
    "body", [body for body, _ in REFUSED] + PASSING, ids=[f"refused-{i}" for i in REFUSED_IDS] + PASSING_IDS
)
def test_2708_the_write_side_check_refuses_exactly_what_pr_gate_cant_read(body: str) -> None:
    gate = _gate()
    read = gate.allowance(_thread(body), 12, OPENED, "shipmill-demo")
    problem = files_line_problem(body)
    if read.unread:
        assert problem is not None and read.unread == gate.FILES_UNREAD.format(issue=12, why=problem)
    else:
        assert problem is None


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("- Files:", "names no path in backticks"),
        ("Files: `a.py`, ` `", "names an empty path"),
        ("  * Files: `/a.py`", "names an absolute path, `/a.py`"),
        ("+ Files: `a/../b.py`", "names a path holding `..`, `a/../b.py`"),
        ("- Files: `a.py`, `b/**`", ""),
    ],
)
def test_2708_one_files_line_reads_as_pr_gates_files_problem(line: str, why: str) -> None:
    gate = _gate()
    found = gate.metrics().FILES_LINE.match(line)
    assert found is not None
    assert gate.files_problem(gate.metrics().BACKTICKED.findall(found.group("paths"))) == (
        f"`Files:` {why}" if why else ""
    )
    assert files_line_problem(f"{IMPLEMENT}{line}\n") == (f"`Files:` {why}" if why else None)
