"""The Actions runs a drift report counts (spec 078): each bucket's, and the default branch with its
workflow files"""

import datetime as dt
import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.measures.measured import Node, Window
from shipmill.forge import gh_call
from shipmill.forge.graphql_pages import Runner, repository
from shipmill.policy import requires

LISTED = 1000  # the most runs the API lists for one filtered query

PER_PAGE = 100

GH_FIX = "check `gh auth status` and the repo's name, then run it again"

REPO = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    defaultBranchRef { name }
    workflows: object(expression: "HEAD:.github/workflows") { ... on Tree { entries { name type } } }
  }
}
"""

type Command = Callable[[list[str]], subprocess.CompletedProcess[str]]
"""Runs one command (gh's arguments after `gh`) and returns its finished process"""


def run_command(args: list[str]) -> subprocess.CompletedProcess[str]:
    return gh_call.run(["gh", *args])


@dataclass(frozen=True, slots=True)
class DefaultBranch:
    """The default branch and the paths of its workflow files"""

    name: str
    workflows: frozenset[str]


def default_branch(graphql: Runner, repo: RepoName) -> DefaultBranch:
    owner, _, name = repo.value.partition("/")
    held = repository(graphql, REPO, {"owner": owner, "name": name})
    if not held.get("defaultBranchRef"):
        raise ShipmillError(f"{repo} has no default branch")
    entries = (held.get("workflows") or {}).get("entries") or []
    files = frozenset(f".github/workflows/{e['name']}" for e in entries if e.get("type") == "blob")
    return DefaultBranch(held["defaultBranchRef"]["name"], files)


def iso(moment: dt.datetime) -> str:
    return moment.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def gh_json(command: Command, args: list[str]) -> Any:
    proc = command(args)
    if proc.returncode != 0:
        raise ShipmillError(f"gh {' '.join(args[:4])}: {proc.stderr.strip()}", GH_FIX)
    try:
        return json.loads(proc.stdout)
    except ValueError:
        raise ShipmillError(f"gh {' '.join(args[:4])} printed no JSON", GH_FIX) from None


def listed(command: Command, repo: RepoName, window: Window) -> list[Node] | None:
    """Every workflow run created in the window (both ends included, as a `Window`),
    None when the API counts more than it lists"""
    created = f"created={iso(window.start)}..{iso(window.end)}"
    found: list[Node] = []
    page = 1
    while True:
        args = ["api", "-X", "GET", f"repos/{repo}/actions/runs", "-f", created, "-f", f"per_page={PER_PAGE}"]
        body = gh_json(command, [*args, "-f", f"page={page}"])
        if not isinstance(body, dict) or not isinstance(body.get("workflow_runs"), list):
            raise ShipmillError(f"gh api repos/{repo}/actions/runs returned no workflow_runs", GH_FIX)
        total = body.get("total_count")
        if not isinstance(total, int):
            raise ShipmillError(f"gh api repos/{repo}/actions/runs returned no total_count", GH_FIX)
        if total > LISTED:
            return None
        runs = body["workflow_runs"]
        found += runs
        if not runs or len(found) >= total or page * PER_PAGE >= LISTED:
            return found
        page += 1


def bucket_runs(command: Command, repo: RepoName, window: Window) -> list[Node]:
    """The bucket's runs, read whole or, past what the API lists, day by day"""
    whole = listed(command, repo, window)
    if whole is not None:
        return whole
    seen: dict[Any, Node] = {}
    start = window.start
    while start < window.end:
        day = Window(start, min(start + dt.timedelta(days=1), window.end))
        runs = listed(command, repo, day)
        if runs is None:
            raise ShipmillError(
                f"{repo} has more than {LISTED:,} workflow runs created from {iso(day.start)} to {iso(day.end)},"
                f" more than GitHub lists for one query, so they can't be counted",
                f"take ci_pass_rate and flaky_reruns out of [trends] series in {requires.FILE}",
            )
        for r in runs:
            seen[r.get("id")] = r  # the day ends overlap: a run on a boundary is listed twice
        start = day.end
    return list(seen.values())
