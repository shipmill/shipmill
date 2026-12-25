"""How the merge gate runs gh and `uvx shipmill`, and the read of the issues a judgment names. A run of
the gate may hand in its own runner and pause (`EXECUTE`, `PAUSE`); a gh that fails stops the gate"""

import contextvars
import json
import subprocess
import time
from collections.abc import Callable
from typing import Any

from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.verdict_inputs import cut_off, read_thread
from shipmill.forge import gh_call

# What runs the gate's gh calls and its `uvx shipmill` calls (classify, window, roles, --park's edit):
# a command and the env it runs with (None: the gate's own) to its result. main's execute sets it for
# its run, so a test runs the gate in-process with a stand-in (#2513); unset, each runs as a process
Execute = Callable[[list[str], "dict[str, str] | None"], "subprocess.CompletedProcess[str]"]
EXECUTE: contextvars.ContextVar[Execute | None] = contextvars.ContextVar("pr_gate_execute", default=None)
# the wait before a transient gh read's rerun: main's pause sets it, so a test waits for none (#3141)
PAUSE: contextvars.ContextVar[Callable[[float], None]] = contextvars.ContextVar("pr_gate_pause", default=time.sleep)


def gh_run(cmd: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """A gh call through gh_call.run, its rerun rules kept, by main's execute when given; its
    ledger line names this script as its caller (S-155-2)"""
    execute = EXECUTE.get()
    if execute is None:
        return gh_call.run(cmd, env=env, pause=PAUSE.get(), caller=gh_call.script_caller("pr_gate.py", env))
    return gh_call.run(cmd, env=env, execute=lambda words: execute(words, env), pause=PAUSE.get())


def tool_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """A `uvx shipmill` call, by main's execute when given, else with the environment a read in this process
    places (`gh_call.environment`: the App's, for the merge's in-process read, S-171-40); FileNotFoundError
    when uvx isn't found"""
    execute = EXECUTE.get()
    if execute is None:
        placed = gh_call.placed(None)
        return subprocess.run(cmd, capture_output=True, text=True, env=None if placed is None else dict(placed))
    return execute(cmd, None)


def gh(cmd: list[str], number: int, env: dict[str, str] | None = None) -> str:
    """gh's output; a failure stops the gate"""
    proc = gh_run(cmd, env)
    if proc.returncode != 0:
        raise GateError(f"gh failed for #{number}: {proc.stderr.strip()}")
    return proc.stdout


def api(args: list[str], repo: str | None) -> tuple[list[str], dict[str, str] | None]:
    """A `gh api` call and its env: gh fills {owner}/{repo} in from GH_REPO, which takes what -R
    takes, else from the cwd's repo, as gh pr view does"""
    cmd = ["gh", "api", *args]
    env = None
    if repo:
        # the place's env, the gate's read token when base_red reads in the watch's process (S-148-12)
        env = {**gh_call.environ(), "GH_REPO": repo}
        named = repo.strip("/").split("/")  # [HOST/]OWNER/NAME: gh api's host is its own
        cmd[2:2] = ["--hostname", named[0]] if len(named) == 3 and all(named) and ":" not in named[0] else []
    return cmd, env


def gh_json(cmd: list[str], number: int, what: str, env: dict[str, str] | None = None) -> Any:
    """gh's output read as JSON (D-218's reads); output that isn't JSON stops the gate"""
    out = gh(cmd, number, env)
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        raise GateError(f"{what} printed no JSON: {out[:200]!r}") from None


def issues_read(numbers: list[int], wanted: str = "state", pull: str = "", on_pull: str = "") -> list[str]:
    """`gh api`'s arguments for the GraphQL read of the numbers, each under the alias i<N>, an issue
    with the wanted fields, and a pull request with the on_pull fields when any are named (#1321),
    after pull (a pullRequest field of the same repository, or nothing)"""
    as_pull = f" ... on PullRequest {{ {on_pull} }}" if on_pull else ""
    fields = " ".join(
        f"i{n}: issueOrPullRequest(number: {n}) {{ __typename ... on Issue {{ {wanted} }}{as_pull} }}" for n in numbers
    )
    query = (
        "query($owner: String!, $repo: String!) { repository(owner: $owner, name: $repo) { nameWithOwner "
        f"{pull + ' ' if pull else ''}{fields} }} }}"
    )
    return ["graphql", "-F", "owner={owner}", "-F", "repo={repo}", "-f", f"query={query}"]


def issues_of(
    numbers: list[int], number: int, repo: str | None, wanted: str = "state", on_pull: str = ""
) -> tuple[str, dict[int, dict[str, Any] | None]]:
    """The repo's owner/name and, for each number, its issue or pull request ({__typename} and, for
    an issue, the wanted fields, for a pull request the on_pull ones), or None for a number the repo
    lacks: one GraphQL read. A NOT_FOUND error for one of the numbers is an answer; any other
    failure stops the gate"""
    found, nodes = repository_of(numbers, number, repo, wanted, on_pull=on_pull)
    return found["nameWithOwner"], nodes


def repository_of(
    numbers: list[int], number: int, repo: str | None, wanted: str = "state", pull: str = "", on_pull: str = ""
) -> tuple[dict[str, Any], dict[int, dict[str, Any] | None]]:
    """issues_of's read, with pull's field too: the repository object GraphQL answers and the
    numbers' nodes"""
    aliases = {f"i{n}": n for n in numbers}
    cmd, env = api(issues_read(numbers, wanted, pull, on_pull), repo)
    proc = gh_run(cmd, env)
    try:
        answer = json.loads(proc.stdout) if proc.stdout.strip() else None
    except json.JSONDecodeError:
        answer = None
    data = answer.get("data") if isinstance(answer, dict) else None
    found = data.get("repository") if isinstance(data, dict) else None
    errors = (answer.get("errors") if isinstance(answer, dict) else None) or []
    missing = all(
        isinstance(e, dict) and e.get("type") == "NOT_FOUND" and e.get("path") in [["repository", a] for a in aliases]
        for e in errors
    )
    if not isinstance(found, dict) or not isinstance(found.get("nameWithOwner"), str) or not missing:
        raise GateError(f"gh failed for #{number}: {proc.stderr.strip() or proc.stdout.strip()}")
    if proc.returncode != 0 and not errors:
        raise GateError(f"gh failed for #{number}: {proc.stderr.strip()}")
    nodes = {n: found.get(alias) for alias, n in aliases.items()}
    for n, node in nodes.items():
        read_thread(n, node)  # S-159-1: an issue the judgment read
    pulled = found.get("pullRequest")
    if isinstance(pulled, dict):
        cut_off(number, pulled)
    return found, nodes
