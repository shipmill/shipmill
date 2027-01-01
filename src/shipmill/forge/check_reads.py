"""One commit's checks from GitHub as `domain.gate.check_entries` reads them: a pull request's rollup as
`gh pr view` prints it, a commit status and a check run of the REST API, and a branch's head with every
attempt of its checks"""

import json
import urllib.parse
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from shipmill.domain.gate.check_entries import (
    CheckEntry,
    by_workflow,
    head_entries,
    release_job,
    released,
    shares_a_name,
)
from shipmill.domain.gate.merge_verdict import GateError, moment
from shipmill.domain.grammar import SHORT_OID

type Api = Callable[[list[str]], str]
"""`gh api`'s output for its arguments, `{owner}/{repo}` filled in with the repo read"""


@dataclass(frozen=True, slots=True)
class HeadChecks:
    """A branch's head commit and the newest run of each of its checks"""

    sha: str
    entries: tuple[CheckEntry, ...]


def started_at(raw: object) -> datetime | None:
    """When a check started; None when it hasn't (missing, or gh's zero time for a queued run)"""
    if raw is None or raw == "":
        return None
    started = moment(raw, "a check's startedAt")
    return None if started.year == 1 else started


def rollup_entry(node: dict[str, Any]) -> CheckEntry:
    """A rollup's CheckRun (status, conclusion) or StatusContext (state)"""
    started = started_at(node.get("startedAt"))
    if "state" in node and "status" not in node:
        return CheckEntry(str(node.get("context", "?")), str(node["state"]), started=started, commit_status=True)
    return CheckEntry(
        str(node.get("name", "?")),
        str(node.get("conclusion") or ""),
        str(node.get("status", "")),
        str(node.get("workflowName") or ""),
        started,
    )


def rollup_entries(rollup: Iterable[dict[str, Any]] | None) -> list[CheckEntry]:
    return [rollup_entry(node) for node in rollup or ()]


def status_entry(status: object, branch: str) -> CheckEntry:
    """A commit status, with its target URL"""
    if not isinstance(status, dict) or not all(isinstance(status.get(k), str) for k in ("context", "state")):
        raise GateError(f"a commit status on {branch}'s head is not {{context, state}}: {status!r}")
    return CheckEntry(
        status["context"],
        status["state"].upper(),
        started=started_at(status.get("created_at")),
        urls=(str(status.get("target_url") or ""),),
        commit_status=True,
    )


def suite_of(number: object) -> str:
    """A check suite as an entry's group"""
    return f"suite {number}"


def run_entry(run: object, branch: str) -> CheckEntry:
    """A check run, grouped by its check suite, with its id (an Actions job's), its app and its URLs"""
    suite = run.get("check_suite") if isinstance(run, dict) else None
    if (
        not isinstance(run, dict)
        or not isinstance(run.get("id"), int)
        or not all(isinstance(run.get(k), str) for k in ("name", "status"))
        or not isinstance(suite, dict)
        or not isinstance(suite.get("id"), int)
    ):
        raise GateError(f"a check run on {branch}'s head is not {{id, name, status, check_suite}}: {run!r}")
    app = run.get("app")
    app_id = app.get("id") if isinstance(app, dict) else None
    return CheckEntry(
        run["name"],
        str(run.get("conclusion") or "").upper(),
        run["status"].upper(),
        suite_of(suite["id"]),
        started_at(run.get("started_at")),
        tuple(str(run.get(k) or "") for k in ("html_url", "details_url")),
        id=run["id"],
        app=app_id if isinstance(app_id, int) else None,
    )


def head_checks(branch: str, read: Api) -> HeadChecks:
    """A branch's head and its checks: one read of the commit's statuses, which names the commit, then one
    of its check runs, every page and every attempt (filter=all; the default lists only the latest)"""
    ref = urllib.parse.quote(branch, safe="")
    combined = json.loads(read([f"repos/{{owner}}/{{repo}}/commits/{ref}/status?per_page=100"]))
    sha = combined.get("sha") if isinstance(combined, dict) else None
    statuses = combined.get("statuses") if isinstance(combined, dict) else None
    if not isinstance(sha, str) or not SHORT_OID.fullmatch(sha) or not isinstance(statuses, list):
        raise GateError(f"the status of {branch}'s head is not a combined status: {combined!r}")
    if len(statuses) < int(combined.get("total_count") or 0):
        raise GateError(f"{branch}@{sha[:7]} has more than 100 commit statuses; the gate judges no partial list")
    entries = [status_entry(s, branch) for s in statuses]
    path = f"repos/{{owner}}/{{repo}}/commits/{sha}/check-runs?per_page=100&filter=all"
    lines = read(["--paginate", path, "--jq", ".check_runs[]"]).splitlines()
    entries += [run_entry(json.loads(line), branch) for line in lines if line.strip()]
    if shares_a_name(entries):
        entries = by_workflow(entries, workflows_of(sha, branch, read))
    return HeadChecks(sha, tuple(head_entries(entries)))


def workflows_of(sha: str, branch: str, read: Api) -> dict[str, tuple[str, str]]:
    """Each check suite of a commit's workflow runs, as an entry's group, and its workflow's path and the
    event that started it (#3958); read only when a check run's name is in two suites, as only then is a run
    to be replaced"""
    path = f"repos/{{owner}}/{{repo}}/actions/runs?head_sha={sha}&per_page=100"
    workflows: dict[str, tuple[str, str]] = {}
    for line in read(["--paginate", path, "--jq", ".workflow_runs[]"]).splitlines():
        if not line.strip():
            continue
        run = json.loads(line)
        suite = run.get("check_suite_id") if isinstance(run, dict) else None
        event = run.get("event", "") if isinstance(run, dict) else None
        if not isinstance(suite, int) or not isinstance(run.get("path"), str) or not run["path"]:
            raise GateError(f"a workflow run on {branch}'s head is not {{check_suite_id, path}}: {run!r}")
        if not isinstance(event, str):
            raise GateError(f"a workflow run on {branch}'s head names no event: {run!r}")
        workflows[suite_of(suite)] = (run["path"], event)
    return workflows


def not_released(
    entries: Sequence[CheckEntry], dispatched: Callable[[], frozenset[str]], read: Api
) -> tuple[CheckEntry, ...]:
    """The head's checks but each failed job of a lane's release workflow or an environment's deploy
    workflow dispatched (#1485, #2198), and each of shipmill's own prepare and land jobs in a run of the
    release workflow, whatever started it (#3600); github-ship-watch reports its failure. A failed job's
    workflow run is read, once, only when the config names such a workflow or the job is one of shipmill's"""
    failed = [e for e in entries if e.red and e.workflow_run is not None]
    workflows = dispatched() if failed else frozenset()
    runs = sorted({run for e in failed if (run := e.workflow_run) is not None and (workflows or release_job(e.name))})
    started = {run: _started(run, read) for run in runs}
    return tuple(e for e in entries if not (e.red and e.workflow_run in started and _left_out(e, started, workflows)))


def _left_out(entry: CheckEntry, started: dict[int, tuple[object, object]], workflows: frozenset[str]) -> bool:
    run = entry.workflow_run
    return run is not None and released(entry.name, *started[run], workflows)


def _started(run: int, read: Api) -> tuple[object, object]:
    """What started a workflow run and its workflow's path"""
    data = json.loads(read([f"repos/{{owner}}/{{repo}}/actions/runs/{run}"]))
    if not isinstance(data, dict):
        raise GateError(f"workflow run {run} is not an object: {str(data)[:200]}")
    return data.get("event"), data.get("path")
