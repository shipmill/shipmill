"""#2119: a single-page gh api read runs with --include, its stdout unchanged, and a read
GitHub refused for a rate limit waits as its headers say, up to a minute (spec 011, S-011-21
to S-011-23)"""

import email.utils
import importlib.util
import json
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import gh_call as bridge
from shipmill import github_budget

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "github-ship-watch" / "scripts"
READ = ["gh", "api", "repos/o/r/issues/4", "--jq", ".title"]
NOW = 1_800_000_000.0
LIMITED = "gh: API rate limit exceeded for installation ID 1 (HTTP 403)"
SECONDARY = "gh: You have exceeded a secondary rate limit (HTTP 403)"


@pytest.fixture(scope="module")
def gc() -> ModuleType:
    return bridge.module()


Answer = tuple[int, int | None, dict[str, str], str]  # exit, status, headers, stderr


class Answers:
    """Each call's answer, in order, as an injected runner that answers as spawn does after
    --include; what it ran and how long it paused"""

    def __init__(self, gc: ModuleType, *answers: Answer) -> None:
        self.gc = gc
        self.answers = list(answers)
        self.ran: list[list[str]] = []
        self.paused: list[float] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.ran.append(cmd)
        code, status, headers, err = self.answers.pop(0)
        found: subprocess.CompletedProcess[str] = self.gc.Response(
            cmd, code, '"t"' if code == 0 else '{"message":"x"}', err, status, headers
        )
        return found

    def pause(self, seconds: float) -> None:
        self.paused.append(seconds)


def run(gc: ModuleType, cmd: list[str], answers: Answers) -> subprocess.CompletedProcess[str]:
    found: subprocess.CompletedProcess[str] = gc.run(cmd, execute=answers, pause=answers.pause, clock=lambda: NOW)
    return found


OK: Answer = (0, 200, {"x-ratelimit-remaining": "4000"}, "")


def spent(reset_in: float) -> Answer:
    """A refusal for the primary limit, its reset reset_in seconds from NOW"""
    return 1, 403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(NOW + reset_in))}, LIMITED


# S-011-21: --include on a single-page gh api read only, its stdout reaching the caller unchanged


@pytest.mark.parametrize(
    "cmd",
    [
        ["gh", "api", "repos/o/r"],
        ["gh", "api", "repos/o/r/pulls/4", "--jq", ".head.sha"],
        ["/opt/homebrew/bin/gh", "api", "repos/o/r", "-H", "Accept: application/vnd.github.raw"],
        ["gh", "api", "-X", "GET", "search/issues", "-f", "q=repo:o/r is:open"],
        ["gh", "api", "--method=get", "search/issues", "-f", "q=x"],
    ],
    ids=["plain", "jq", "by path", "-X GET with a field", "--method=get"],
)
def test_s011_21_a_single_page_api_read_runs_with_include(gc: ModuleType, cmd: list[str]) -> None:
    assert gc.includes(cmd)
    assert gc.included(cmd) == [cmd[0], "api", "--include", *cmd[2:]]


@pytest.mark.parametrize(
    "cmd",
    [
        ["gh", "api", "--paginate", "repos/o/r/issues", "--jq", ".[]"],
        ["gh", "api", "--paginate=true", "repos/o/r/issues"],
        ["gh", "api", "-i", "repos/o/r"],
        ["gh", "api", "--include", "repos/o/r"],
        ["gh", "api", "--silent", "repos/o/r"],
        ["gh", "api", "--verbose", "repos/o/r"],
        ["gh", "api", "graphql", "-f", "query={ viewer { login } }"],
        ["gh", "api", "repos/o/r/issues/4/comments", "-f", "body=x"],
        ["gh", "api", "repos/o/r/issues/4/comments", "--raw-field=body=x"],
        ["gh", "api", "repos/o/r/issues/4/comments", "--input", "body.json"],
        ["gh", "api", "-X", "POST", "repos/o/r/issues/4/labels"],
        ["gh", "api", "-X", "GET", "-X", "PATCH", "repos/o/r/issues/4"],
        ["gh", "api", "--method", "DELETE", "repos/o/r/issues/4/labels/x"],
        ["gh", "pr", "list", "-R", "o/r"],
        ["git", "api", "x"],
    ],
    ids=[
        "paginate",
        "paginate=",
        "-i",
        "--include",
        "silent",
        "verbose",
        "graphql",
        "field",
        "raw-field",
        "input",
        "POST",
        "last -X",
        "DELETE",
        "pr list",
        "git",
    ],
)
def test_s011_21_no_include_on_a_mutation_a_paginated_read_or_a_shaped_one(gc: ModuleType, cmd: list[str]) -> None:
    assert not gc.includes(cmd)
    assert gc.included(cmd) == cmd


BODY = '{"title":"HTTP/1.1 200 OK\\nServer: no"}\n'


@pytest.mark.parametrize(
    ("stdout", "status", "headers", "body"),
    [
        (
            "HTTP/2.0 200 OK\r\nContent-Type: application/json\r\nX-Ratelimit-Remaining: 4999\r\n\r\n" + BODY,
            200,
            {"content-type": "application/json", "x-ratelimit-remaining": "4999"},
            BODY,
        ),
        (
            "HTTP/2.0 429 Too Many Requests\nRetry-After: 30\n\n" + BODY,
            429,
            {"retry-after": "30"},
            BODY,
        ),
        (
            "HTTP/1.1 200 OK\nX-A: b\n\nHTTP/1.1 200 OK\nServer: looks like a header\n\nrest",
            200,
            {"x-a": "b"},
            "HTTP/1.1 200 OK\nServer: looks like a header\n\nrest",
        ),
        ("HTTP/2 204 No Content\nX-A: b\n\n", 204, {"x-a": "b"}, ""),
        (
            'HTTP/2.0 200 OK\r\nLink: <https://x?page=2>; rel="next"\r\n\r\n[]',
            200,
            {"link": '<https://x?page=2>; rel="next"'},
            "[]",
        ),
        (BODY, None, {}, BODY),
        ("", None, {}, ""),
    ],
    ids=[
        "CRLF",
        "HTTP/2.0 429",
        "a body that looks like a header block",
        "204",
        "colon in a value",
        "no status line",
        "empty",
    ],
)
def test_s011_21_the_status_and_headers_come_off_stdout(
    gc: ModuleType, stdout: str, status: int | None, headers: dict[str, str], body: str
) -> None:
    assert gc.split_response(stdout) == (status, headers, body)


def test_s011_21_a_header_line_without_a_name_fails(gc: ModuleType) -> None:
    with pytest.raises(ValueError, match="header line"):
        gc.split_response("HTTP/2.0 200 OK\nno colon here\n\n{}")


def include_gh(folder: Path) -> Path:
    """A gh that logs its args to $FAKE_GH_LOG and answers as gh api --include does: the
    status line, CRLF headers, an empty line, then a body that starts like a header block"""
    folder.mkdir(parents=True, exist_ok=True)
    gh = folder / "gh"
    gh.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "with open(os.environ['FAKE_GH_LOG'], 'a', encoding='utf-8') as out:\n"
        "    out.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        'body = \'HTTP/1.1 200 OK\\r\\nX-Not: a header\\r\\n\\r\\n{"n": "é"}\\n\'\n'
        "if '--include' in sys.argv:\n"
        "    sys.stdout.write('HTTP/2.0 200 OK\\r\\nX-Ratelimit-Remaining: 4999\\r\\n\\r\\n')\n"
        "sys.stdout.write(body)\n",
        encoding="utf-8",
    )
    gh.chmod(0o755)
    return gh


def test_s011_21_spawn_hands_the_caller_the_body_as_gh_without_include_prints_it(
    gc: ModuleType, tmp_path: Path
) -> None:
    gh = include_gh(tmp_path / "bin")
    log = tmp_path / "log"
    env = {"PATH": "/usr/bin:/bin", "FAKE_GH_LOG": str(log)}
    read = [str(gh), "api", "repos/o/r/contents/x"]
    graphql = [str(gh), "api", "graphql", "-f", "query={ viewer { login } }"]
    plain = subprocess.run(read, env=env, capture_output=True, text=True, encoding="utf-8", check=True)
    got = gc.spawn(read, env=env)
    other = gc.spawn(graphql, env=env)
    assert got.stdout == plain.stdout and got.args == read  # byte for byte, as gh printed it without --include
    assert (got.status, got.headers) == (200, {"x-ratelimit-remaining": "4999"})
    assert other.stdout == plain.stdout and not hasattr(other, "headers")
    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert calls == [read[1:], ["api", "--include", *read[2:]], graphql[1:]]


# S-011-22: a rate-limited read waits as GitHub's headers say, up to a minute, once


@pytest.mark.parametrize(
    ("refused", "wait"),
    [
        ((1, 403, {"retry-after": "30"}, SECONDARY), 30),
        ((1, 429, {"retry-after": "0"}, "gh: HTTP 429"), 0),
        ((1, 429, {"retry-after": "60"}, "gh: HTTP 429"), 60),
        (spent(42), 42),
        (spent(-5), 0),
        ((1, 403, {"retry-after": email.utils.formatdate(NOW + 20, usegmt=True)}, SECONDARY), 20),
    ],
    ids=["Retry-After", "Retry-After 0", "a minute", "reset", "reset passed", "Retry-After date"],
)
def test_s011_22_a_rate_limited_read_waits_then_runs_once_more(gc: ModuleType, refused: Answer, wait: int) -> None:
    answers = Answers(gc, refused, OK)
    proc = run(gc, READ, answers)
    assert (proc.returncode, proc.stdout) == (0, '"t"')
    assert answers.ran == [READ, READ] and answers.paused == [wait]


@pytest.mark.parametrize(
    ("refused", "wait"),
    [((1, 429, {"retry-after": "61"}, "gh: HTTP 429"), 61), (spent(3600), 3600)],
    ids=["Retry-After", "reset"],
)
def test_s011_22_a_longer_wait_fails_at_once_naming_it(gc: ModuleType, refused: Answer, wait: int) -> None:
    answers = Answers(gc, refused)
    proc = run(gc, READ, answers)
    assert proc.returncode == 1 and (len(answers.ran), answers.paused) == (1, [])
    assert "\n" not in proc.stderr and proc.stderr.endswith(f"; rate limited: resets in {wait} s")
    assert proc.stderr.startswith(refused[3])


def test_s011_22_a_second_refusal_fails_naming_its_wait(gc: ModuleType) -> None:
    answers = Answers(gc, spent(10), spent(50))
    proc = run(gc, READ, answers)
    assert (len(answers.ran), answers.paused) == (2, [10])
    assert proc.returncode == 1 and proc.stderr.endswith("; rate limited: resets in 50 s")


@pytest.mark.parametrize(
    "refused",
    [
        (
            1,
            403,
            {"x-ratelimit-remaining": "4000", "x-ratelimit-reset": str(int(NOW + 10))},
            "gh: Forbidden (HTTP 403)",
        ),
        (1, 403, {}, "gh: Resource not accessible by integration (HTTP 403)"),
        (1, 404, {"retry-after": "5"}, "gh: Not Found (HTTP 404)"),
        (1, 429, {"x-ratelimit-remaining": "3"}, "gh: HTTP 429"),
        (1, None, {}, "error connecting to api.github.com"),
    ],
    ids=["403 with budget left", "403 no headers", "404", "429 without a wait", "no answer"],
)
def test_s011_22_a_refusal_that_is_no_rate_limit_is_not_waited_on(gc: ModuleType, refused: Answer) -> None:
    answers = Answers(gc, refused)
    proc = run(gc, READ, answers)
    assert (len(answers.ran), answers.paused) == (1, [])
    assert proc.stderr == refused[3]  # as gh gave it


@pytest.mark.parametrize(
    "cmd",
    [
        ["gh", "api", "-X", "POST", "repos/o/r/issues/4/labels", "-f", "labels[]=x"],
        ["gh", "api", "repos/o/r/issues/4/comments", "-f", "body=x"],
        ["gh", "api", "--method", "PATCH", "repos/o/r/issues/4", "-f", "state=closed"],
        ["gh", "issue", "comment", "4", "-R", "o/r", "--body", "x"],
    ],
    ids=["POST", "field", "PATCH", "issue comment"],
)
def test_s011_22_a_mutation_is_never_run_twice(gc: ModuleType, cmd: list[str]) -> None:
    answers = Answers(gc, (1, 403, {"retry-after": "5"}, SECONDARY))
    assert run(gc, cmd, answers).returncode == 1
    assert (len(answers.ran), answers.paused) == (1, [])


@pytest.mark.parametrize(
    "headers",
    [{"retry-after": "soon"}, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "in a bit"}],
    ids=["Retry-After", "reset"],
)
def test_s011_22_a_malformed_wait_fails(gc: ModuleType, headers: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="GitHub's"):
        run(gc, READ, Answers(gc, (1, 429, headers, "gh: HTTP 429")))


# S-011-23: the wait applies once, in one place


def load(name: str) -> ModuleType:
    sys.path.insert(0, str(SCRIPTS))  # retro imports metrics, as when run from its folder
    try:
        spec = importlib.util.spec_from_file_location(f"{name}_for_2119", SCRIPTS / f"{name}.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(SCRIPTS))
    return module


def test_s011_23_the_reads_metrics_and_retro_back_off_never_wait_in_gh_call(gc: ModuleType) -> None:
    """metrics.py and retro.py wait 60, 120, 240 s on a secondary limit (S-112-10) around
    graphql, --paginate and list reads: none runs with --include, so gh_call adds no wait of
    its own even when an answer carries a Retry-After"""
    metrics, retro = load("metrics"), load("retro")
    seen: list[list[str]] = []

    def record(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, '{"data": {}}', "")

    metrics.gh_graphql("query { x }", {"n": 1, "c": "a"}, run=record, sleep=lambda _: None)
    retro.findings_graphql("query { x }", {"n": 1}, run=record, sleep=lambda _: None)
    retro.gh_output(retro.api_list("o/r", "pulls/4/comments"), run=record, sleep=lambda _: None)
    retro.gh_output(["pr", "list", "-R", "o/r", "--json", "number"], run=record, sleep=lambda _: None)
    assert len(seen) == 4 and not any(gc.includes(cmd) for cmd in seen)

    graphql = seen[0]
    refused: Answer = (1, 403, {"retry-after": "60"}, SECONDARY)
    answers = Answers(gc, refused, refused, refused, refused)
    slept: list[float] = []
    proc = metrics.patient(lambda: run(gc, graphql, answers), slept.append)
    assert proc.returncode == 1 and len(answers.ran) == 4
    assert (slept, answers.paused) == ([60, 120, 240], [])  # metrics' waits alone


def shim_stderr(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    """#2234: the stderr the gh shim of spec 114 leaves when every run of a read meets the
    secondary limit, taken from the shim's own retry, so a change to its wording reaches gh_call's
    test; its waits recorded, never slept"""
    slept: list[float] = []

    def refused(argv: Sequence[str], env: Mapping[str, str]) -> github_budget.Ran:
        print(SECONDARY, file=sys.stderr)  # relayed as run_relayed does
        return github_budget.Ran(1, SECONDARY + "\n")

    capsys.readouterr()
    clock = github_budget.Clock(sleep=slept.append)
    ledger = github_budget.Ledger(tmp_path / "host" / "github")
    code = github_budget.call(
        ledger, github_budget.HOST, github_budget.Priority.SESSION, READ, {}, refused, lambda: None, clock
    )
    assert code == 1 and slept == list(github_budget.SECONDARY_WAITS)  # the shim waited, and ran it again
    return capsys.readouterr().err


def test_s011_23_a_read_the_gh_budget_shim_already_waited_on_is_not_waited_on_again(
    gc: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The gh shim of spec 114 runs a read again after a secondary limit's wait (S-114-6) and
    says so on stderr: its last refusal comes back as it came"""
    shim = shim_stderr(tmp_path, capsys)
    answers = Answers(gc, (1, 403, {"retry-after": "30"}, shim))
    proc = run(gc, READ, answers)
    assert (len(answers.ran), answers.paused, proc.stderr) == (1, [], shim)


def test_s011_23_a_runner_that_already_waited_is_not_waited_on_again(gc: ModuleType) -> None:
    """status.py's read wraps the gate's runner, which runs through gh_call too: one wait in
    all"""
    answers = Answers(gc, spent(30), spent(30))

    def inner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return run(gc, cmd, answers)

    proc = gc.run(READ, execute=inner, pause=answers.pause, clock=lambda: NOW)
    assert (len(answers.ran), answers.paused) == (2, [30])
    assert proc.stderr.count("rate limited: resets in") == 1


def test_s011_23_the_wait_is_never_longer_than_a_minute(gc: ModuleType) -> None:
    waits = []
    for reset_in in (59, 60, 61, 600):
        answers = Answers(gc, spent(reset_in), OK)
        run(gc, READ, answers)
        waits.append(answers.paused)
    assert waits == [[59], [60], [], []]
