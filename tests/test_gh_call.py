"""#2117: every shipmill script runs gh through one module, gh_call.py, which runs a read that
failed on a transient error once more (spec 011, S-011-11)"""

import functools
import importlib.util
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import commands, status
from shipmill import gh_call as bridge
from shipmill.commands import entry
from shipmill.github import GhCli, Missing
from shipmill.scripts import failed_tests
from shipmill.scripts import gh_call as gc_module
from shipmill.state import intake, setup, triage

from .in_process import script_run

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
READ = ["gh", "run", "list", "-R", "o/r", "--json", "url"]

TRANSIENT_ERRORS = [
    "gh: Server Error (HTTP 502)",
    "HTTP 503: Service Unavailable (https://api.github.com/graphql)",
    'Post "https://api.github.com/graphql": net/http: TLS handshake timeout',
    "read tcp 10.0.0.2:51234->140.82.112.6:443: read: connection reset by peer",
    'Get "https://api.github.com/repos/o/r": dial tcp: connect: connection refused',
    'Get "https://api.github.com/repos/o/r": context deadline exceeded',
    "error: unexpected EOF",
]
STEADY_ERRORS = [
    "HTTP 401: Bad credentials (https://api.github.com/graphql)\nTry authenticating with:  gh auth login",
    "gh: Not Found (HTTP 404)",
    "GraphQL: Could not resolve to a Repository with the name 'o/r'. (repository)",
    "To get started with GitHub CLI, please run:  gh auth login",
    "gh: Resource not accessible by integration (HTTP 403)",
    "gh: You have exceeded a secondary rate limit (HTTP 403)",
    "gh: API rate limit exceeded for installation (HTTP 403)",
]


@pytest.fixture(scope="module")
def gc() -> ModuleType:
    return bridge.module()


class Answers:
    """Each call's (exit, stderr), in order, as an injected runner; what it ran and how long
    it paused"""

    def __init__(self, *answers: tuple[int, str]) -> None:
        self.answers = list(answers)
        self.ran: list[list[str]] = []
        self.paused: list[float] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.ran.append(cmd)
        code, err = self.answers.pop(0)
        return subprocess.CompletedProcess(cmd, code, "[]" if code == 0 else "", err)

    def pause(self, seconds: float) -> None:
        self.paused.append(seconds)


def run(gc: ModuleType, cmd: list[str], answers: Answers) -> subprocess.CompletedProcess[str]:
    found: subprocess.CompletedProcess[str] = gc.run(cmd, execute=answers, pause=answers.pause)
    return found


# S-011-11, through the shared module


@pytest.mark.parametrize("error", TRANSIENT_ERRORS)
def test_s011_11_a_transient_gh_read_failure_is_run_once_more(gc: ModuleType, error: str) -> None:
    answers = Answers((1, error), (0, ""))
    assert run(gc, READ, answers).stdout == "[]"
    assert answers.ran == [READ, READ]
    assert answers.paused == [gc.GH_PAUSE]  # one short pause, injected: no real sleep


@pytest.mark.parametrize("error", TRANSIENT_ERRORS)
def test_s011_11_a_second_transient_failure_ends_with_rerun(gc: ModuleType, error: str) -> None:
    answers = Answers((1, error), (1, error))
    proc = run(gc, READ, answers)
    assert proc.returncode == 1 and len(answers.ran) == 2
    assert "\n" not in proc.stderr and proc.stderr.endswith("; transient GitHub API error: rerun")


@pytest.mark.parametrize("error", STEADY_ERRORS)
def test_s011_11_an_auth_or_not_found_failure_is_not_retried(gc: ModuleType, error: str) -> None:
    answers = Answers((1, error))
    proc = run(gc, READ, answers)
    assert (len(answers.ran), answers.paused) == (1, [])
    assert proc.stderr == error  # as gh gave it


@pytest.mark.parametrize(
    "cmd",
    [
        ["gh", "issue", "comment", "4", "-R", "o/r", "--body", "x"],
        ["gh", "api", "repos/o/r/issues/4/comments", "-f", "body=x"],
        ["gh", "api", "-X", "POST", "repos/o/r/issues/4/labels"],
        ["gh", "api", "-XPOST", "repos/o/r/issues/4/labels"],
        ["gh", "api", "--method=PATCH", "repos/o/r/issues/4"],
        ["gh", "api", "-X", "GET", "-X", "POST", "repos/o/r/issues/4/labels"],
        ["gh", "api", "repos/o/r/issues/4/comments", "--field=body=x"],
        ["gh", "api", "repos/o/r/issues/4/comments", "--raw-field=body=x"],
        ["gh", "api", "repos/o/r/issues/4/comments", "-fbody=x"],
        ["gh", "api", "repos/o/r/issues/4/comments", "--input=body.json"],
        ["gh", "api", "graphql", "-f", "query=mutation { addComment }"],
        ["git", "fetch", "origin"],
    ],
    ids=[
        "comment",
        "api field",
        "api POST",
        "api -XPOST",
        "api --method=",
        "api last -X",
        "api --field=",
        "api --raw-field=",
        "api -fx",
        "api --input=",
        "graphql mutation",
        "git",
    ],
)
def test_s011_11_only_a_gh_read_is_ever_run_twice(gc: ModuleType, cmd: list[str]) -> None:
    answers = Answers((1, "gh: Server Error (HTTP 502)"))
    assert run(gc, cmd, answers).returncode == 1
    assert len(answers.ran) == 1 and answers.paused == []


def test_s011_11_a_runner_that_already_reran_is_not_run_again(gc: ModuleType) -> None:
    """status.py's read wraps the gate's run_state, which runs through gh_call too: one rerun in
    all, never four calls"""
    answers = Answers((1, "gh: Server Error (HTTP 502)"), (1, "gh: Server Error (HTTP 502)"))

    def inner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        found: subprocess.CompletedProcess[str] = gc.run(cmd, execute=answers, pause=answers.pause)
        return found

    proc = gc.run(READ, execute=inner, pause=answers.pause)
    assert (len(answers.ran), answers.paused) == (2, [gc.GH_PAUSE])
    assert proc.stderr.count("transient GitHub API error: rerun") == 1


def test_s011_11_gh_found_by_its_path_is_still_gh(gc: ModuleType) -> None:
    assert gc.gh_read(["/opt/homebrew/bin/gh", "pr", "view", "4"])
    assert not gc.gh_read(["/usr/bin/ghx", "pr", "view", "4"])


def fake_gh(folder: Path) -> Path:
    """A gh that logs each call to $FAKE_GH_LOG and fails it: with a 502 the first time a
    command is run, with a 404 after"""
    folder.mkdir(parents=True, exist_ok=True)
    gh = folder / "gh"
    gh.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "log = os.environ['FAKE_GH_LOG']\n"
        "args = sys.argv[1:]\n"
        "seen = [json.loads(line) for line in open(log, encoding='utf-8')] if os.path.exists(log) else []\n"
        "with open(log, 'a', encoding='utf-8') as out:\n"
        "    out.write(json.dumps(args) + '\\n')\n"
        "again = args in seen\n"
        "sys.stderr.write('gh: Not Found (HTTP 404)\\n' if again else 'gh: Server Error (HTTP 502)\\n')\n"
        "sys.exit(1)\n",
        encoding="utf-8",
    )
    gh.chmod(0o755)
    return gh


def logged(log: Path) -> list[list[str]]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


# every script family, through the shared module (#2117)


def origin_repo(folder: Path) -> Path:
    """A checkout whose origin is o/r"""
    folder.mkdir()
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    subprocess.run(["git", "-C", str(folder), "remote", "add", "origin", "https://github.com/o/r.git"], check=True)
    return folder


FAMILIES = {
    "github-ship-watch": ["github-ship-watch/scripts/metrics.py", "o/r", "--json"],
    "github-issue-triage": ["github-issue-triage/scripts/triage_state.py", "o/r", "--json"],
    "github-pr-triage": ["github-pr-triage/scripts/failed_tests.py", "123", "-R", "o/r"],
    "product-intake": ["product-intake/scripts/intake_state.py", "o/r", "--plans", "--json"],
    "shipmill-setup": ["shipmill-setup/scripts/setup_state.py", "o/r", "--json"],
}


def family_run(family: str, checkout: Path) -> subprocess.CompletedProcess[str]:
    """The family's script on its words, its main in this process reading the checkout (#3136)"""
    script, *args = FAMILIES[family]
    if family == "github-issue-triage":
        return script_run(Path(script).name, functools.partial(triage.main, cwd=checkout), *args)
    if family == "product-intake":
        return intake.in_process(args, cwd=checkout)
    if family == "shipmill-setup":  # the checkout its process ran in, which --repo-dir defaults to
        return script_run(Path(script).name, setup.main, *args, "--repo-dir", str(checkout))
    if family == "github-ship-watch":  # moved to shipmill.commands: a failure is JSON on stdout
        return script_run(Path(script).name, metrics, *args)
    return script_run(Path(script).name, failed_tests.main, *args)


def metrics(args: list[str]) -> int:
    """`shipmill script metrics`, as the CLI's runner runs it"""
    found = commands.find(["script", "metrics", *args])
    assert found is not None
    return entry.execute(found, sys.stdout, sys.stderr)


@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_2117_each_script_family_runs_a_502_read_once_more(tmp_path: Path, family: str) -> None:
    gh = fake_gh(tmp_path / "bin")
    log = tmp_path / "log"
    checkout = origin_repo(tmp_path / "checkout")
    env = {**os.environ, "FAKE_GH_LOG": str(log)}

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        """gh the fake, every other command as the script's process ran it, in its checkout"""
        return gc_module.spawn([str(gh), *cmd[1:]] if cmd[0] == "gh" else cmd, checkout, env)

    with gc_module.executing(execute, pause=lambda seconds: None):  # no real sleep before the rerun
        proc = family_run(family, checkout)
    assert proc.returncode != 0, proc.stdout  # the rerun failed too, on a 404
    counts = Counter(tuple(call) for call in logged(log))
    assert set(counts.values()) == {2}, counts  # every read it made, run once more after its 502
    assert "gh: Not Found (HTTP 404)" in proc.stderr + proc.stdout


def test_2117_the_package_runs_a_502_read_once_more(tmp_path: Path) -> None:
    gh = fake_gh(tmp_path / "bin")
    log = tmp_path / "log"
    paused: list[float] = []
    env = {**os.environ, "FAKE_GH_LOG": str(log)}
    cli = GhCli(tmp_path, gh=str(gh), env=env, pause=paused.append, ledger=tmp_path / "host-ledger")
    with pytest.raises(Missing, match=r"HTTP 404"):
        cli.open_issues("bug")
    calls = logged(log)
    assert len(calls) == 2 and calls[0] == calls[1]
    assert paused == [bridge.pause_seconds()]  # its one pause, injected: no real sleep


SHARED = re.compile(r"\bgh_call\.run\(")
OWN_GH = re.compile(r'subprocess\.(?:run|Popen|check_output)\(\s*\[\s*"gh"')


def test_2117_no_skill_script_runs_gh_but_through_gh_call() -> None:
    """precheck.py's change check reads with its own -i and counts a failed read as a change"""
    scripts = sorted(p for p in SKILLS.glob("*/scripts/*.py") if p.name not in ("gh_call.py", "precheck.py"))
    for script in scripts:
        text = script.read_text(encoding="utf-8")
        assert not OWN_GH.search(text), script
        if re.search(r'\["gh", "(?:api|pr|issue|run|repo|label|release)"', text) and script.name != "base_red.py":
            assert SHARED.search(text), f"{script} runs gh without gh_call"


def test_2117_watch_status_and_every_script_share_one_module(gc: ModuleType) -> None:
    spec = importlib.util.spec_from_file_location("gh_call_watch", SKILLS / "github-ship-watch/scripts/watch_state.py")
    assert spec is not None and spec.loader is not None
    watch = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = watch
    spec.loader.exec_module(watch)
    assert watch.gh_call is gc and watch.gh_read is gc.gh_read
    for old in ("GH_TRANSIENT", "GH_CLIENT_ERROR", "GH_PAUSE", "GH_RERUN", "transient", "retried"):
        assert not hasattr(watch, old), old
    assert not hasattr(status, "GH_TRANSIENT") and vars(status)["gh_call"] is bridge
