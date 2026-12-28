"""The App on a library's downstreams (spec 032): it starts their workflows and reads the runs, with a token
minted for each downstream's repository alone (D-14). A token is never printed, stored or quoted in a message"""

import datetime as dt
import json
import urllib.parse
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import default_key
from shipmill.domain.gate.app_permissions import Access, Permission
from shipmill.domain.gate.app_tokens import AppToken
from shipmill.domain.grammar import run_named
from shipmill.domain.release.downstream import SERVER, DispatchRefused, Run, RunConclusion, one_line
from shipmill.forge.app_api import Answer, Api, jwt
from shipmill.forge.app_installation import Lacks, NotInstalled, app_slug, installation
from shipmill.forge.app_tokens import mint
from shipmill.host.app_key import Signer, check_key
from shipmill.policy.downstream import Downstream

type Clock = Callable[[], dt.datetime]

# what the App needs on a downstream: start its workflow, and read which branch is its default
DISPATCH_PERMISSIONS = (
    Permission("actions", "Actions", Access.WRITE),
    Permission("metadata", "Metadata", Access.READ),
)
# what collect needs on a downstream: read its workflow runs and their jobs, never write
READ_PERMISSIONS = (
    Permission("actions", "Actions", Access.READ),
    Permission("metadata", "Metadata", Access.READ),
)


def not_installed(app_id: int, repo: str) -> str:
    return f"the App {app_id} is not installed on {repo}, or lacks Actions: read and write"


def no_workflow(d: Downstream, ref: str) -> str:
    return f"{d.workflow} doesn't exist on {ref} in {d.repo}, or has no workflow_dispatch trigger"


class AppDispatcher:
    """Dispatches as the App: each downstream gets its own token, minted for app_id and limited
    to that downstream's repository and to DISPATCH_PERMISSIONS (D-14)"""

    def __init__(self, app_id: int, key: Path, signer: Signer, api: Api, clock: Clock) -> None:
        self.app_id = app_id
        self.key = key
        self.signer = signer
        self.api = api
        self.clock = clock

    def dispatch(self, downstream: Downstream, inputs: Mapping[str, str]) -> DispatchRefused | None:
        d = downstream
        try:
            token = mint(self.app_id, d.repo, self.key, self.clock(), self.signer, self.api, DISPATCH_PERMISSIONS)
        except NotInstalled:
            return DispatchRefused(404, not_installed(self.app_id, d.repo))
        except Lacks:
            return DispatchRefused(403, not_installed(self.app_id, d.repo))
        ref = d.ref
        if ref is None:
            path = f"/repos/{d.repo}"
            answer = self.api.get(path, token.value)
            if answer.status in {403, 404}:
                return DispatchRefused(answer.status, not_installed(self.app_id, d.repo))
            ref = default_branch(answer.status, answer.body, path)
        path = f"/repos/{d.repo}/actions/workflows/{urllib.parse.quote(d.workflow)}/dispatches"
        answer = self.api.post(path, token.value, {"ref": ref, "inputs": dict(inputs)})
        if answer.status == 204:
            return None
        if answer.status == 403:
            return DispatchRefused(403, not_installed(self.app_id, d.repo))
        if answer.status in {404, 422}:  # 422: the workflow has no workflow_dispatch trigger, or other inputs
            return DispatchRefused(answer.status, no_workflow(d, ref))
        raise ShipmillError(f"POST {path} answered {answer.status}: {answer.body.strip()[:300]}")


def default_branch(status: int, body: str, path: str) -> str:
    if status != 200:
        raise ShipmillError(f"GET {path} answered {status}: {body.strip()[:300]}")
    try:
        found = json.loads(body)
    except json.JSONDecodeError:
        raise ShipmillError(f"GET {path} answered without JSON") from None
    branch = found.get("default_branch") if isinstance(found, dict) else None
    if not isinstance(branch, str) or not branch:
        raise ShipmillError(f"GET {path} gave no default_branch")
    return branch


def key_problem(app_id: int, key: Path, signer: Signer, api: Api, clock: Clock) -> Callable[[], str | None]:
    """What is wrong with the App's key, or None: missing or readable by others, empty, not a
    private key openssl signs with, or not App app_id's (GitHub refuses its JWT). The key's
    bytes are never read; openssl signs with its path"""

    def problem() -> str | None:
        try:
            check_key(key)
            if key.stat().st_size == 0:
                return f"the App private key {key} is empty; set SHIPMILL_DOWNSTREAM_KEY to App {app_id}'s key"
            app_slug(app_id, jwt(app_id, key, clock(), signer), api)
        except ShipmillError as exc:
            return str(exc)
        return None

    return problem


def _object(answer: Answer, path: str) -> dict[str, Any]:
    if answer.status != 200:
        raise ShipmillError(f"GET {path} answered {answer.status}: {answer.body.strip()[:300]}")
    try:
        found = json.loads(answer.body)
    except json.JSONDecodeError:
        raise ShipmillError(f"GET {path} answered without JSON") from None
    if not isinstance(found, dict):
        raise ShipmillError(f"GET {path} answered with JSON that is not an object")
    return found


def _instant(value: object, path: str) -> dt.datetime:
    if isinstance(value, str):
        try:
            found = dt.datetime.fromisoformat(value)
        except ValueError:
            found = None
        if found is not None and found.tzinfo is not None:
            return found
    raise ShipmillError(f"GET {path} gave a run with created_at {value!r}, not a time with an offset")


def _conclusion(value: object, path: str) -> RunConclusion:
    try:
        return RunConclusion(str(value))
    except ValueError:
        raise ShipmillError(f"GET {path} gave the conclusion {value!r}, which shipmill doesn't know") from None


class AppRuns:
    """Reads the downstream runs as the App: a token per downstream repository, minted for
    app_id, limited to that repository and to READ_PERMISSIONS, and minted again before it
    expires"""

    def __init__(self, app_id: int, key: Path, signer: Signer, api: Api, clock: Clock) -> None:
        self.app_id = app_id
        self.key = key
        self.signer = signer
        self.api = api
        self.clock = clock
        self._tokens: dict[str, AppToken] = {}

    def _token(self, repo: str) -> AppToken | DispatchRefused:
        now = self.clock()
        held = self._tokens.get(repo)
        if held is not None and held.reusable(repo, self.app_id, now):
            return held
        try:
            token = mint(self.app_id, repo, self.key, now, self.signer, self.api, READ_PERMISSIONS)
        except NotInstalled:
            return DispatchRefused(404, not_installed(self.app_id, repo))
        except Lacks:
            return DispatchRefused(403, not_installed(self.app_id, repo))
        self._tokens[repo] = token
        return token

    def find(self, downstream: Downstream, sid: str, since: dt.datetime) -> Run | DispatchRefused | None:
        d = downstream
        token = self._token(d.repo)
        if isinstance(token, DispatchRefused):
            return token
        created = since.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        query = urllib.parse.urlencode({"event": "workflow_dispatch", "created": f">={created}", "per_page": "100"})
        path = f"/repos/{d.repo}/actions/workflows/{urllib.parse.quote(d.workflow)}/runs?{query}"
        answer = self.api.get(path, token.value)
        if answer.status == 403:
            return DispatchRefused(403, not_installed(self.app_id, d.repo))
        if answer.status == 404:
            return DispatchRefused(404, no_workflow(d, d.ref if d.ref is not None else "its default branch"))
        runs = _object(answer, path).get("workflow_runs")
        if not isinstance(runs, list):
            raise ShipmillError(f"GET {path} gave no workflow_runs")
        carries = run_named(sid)
        matched: list[dict[str, Any]] = []
        for run in runs:
            if not isinstance(run, dict) or not isinstance(run.get("id"), int):
                raise ShipmillError(f"GET {path} gave a run without an id")
            title = run.get("display_title")
            if not isinstance(title, str):
                raise ShipmillError(f"GET {path} gave run {run['id']} without a display_title")
            if carries.search(title) and _instant(run.get("created_at"), path) >= since:
                matched.append(run)
        if not matched:
            return None
        newest = max(matched, key=lambda run: int(run["id"]))
        run_id = int(newest["id"])
        status = newest.get("status")
        if not isinstance(status, str):
            raise ShipmillError(f"GET {path} gave run {run_id} without a status")
        conclusion = _conclusion(newest.get("conclusion"), path) if status == "completed" else None
        return Run(run_id, f"{SERVER}/{d.repo}/actions/runs/{run_id}", conclusion)

    def failed_jobs(self, downstream: Downstream, run: Run) -> tuple[str, ...]:
        d = downstream
        token = self._token(d.repo)
        if isinstance(token, DispatchRefused):
            raise ShipmillError(f"shipmill can't read the jobs of {run.url}: {token.fix}")
        path = f"/repos/{d.repo}/actions/runs/{run.id}/jobs?filter=latest&per_page=100"
        jobs = _object(self.api.get(path, token.value), path).get("jobs")
        if not isinstance(jobs, list):
            raise ShipmillError(f"GET {path} gave no jobs")
        failed = []
        for job in jobs:
            if not isinstance(job, dict) or not isinstance(job.get("name"), str):
                raise ShipmillError(f"GET {path} gave a job without a name")
            raw = job.get("conclusion")
            if raw is not None and _conclusion(raw, path).failed:
                failed.append(one_line(str(job["name"])))
        return tuple(failed)


type Installed = Callable[[str], None]
"""Raises NotInstalled or Lacks when the App can't start a run on the repo"""


def app_on_host(
    key: Path | None, home: Path, signer: Signer, api: Api, clock: Clock
) -> Callable[[int], Installed | None]:
    """doctor's look at the App on each downstream: given [downstream] app_id, a check of its
    installation on a repo, or None when the key isn't on the host (no key passed and none at
    the default path app.py names). The check asks for DISPATCH_PERMISSIONS, which cover the
    reads collect makes; the key's bytes are never read. A key passed that isn't a file only
    its owner can read raises ShipmillError at once, never a WARN per downstream"""

    def probe(app_id: int) -> Installed | None:
        path = key if key is not None else default_key(app_id, home)
        if key is None and not path.exists():
            return None
        if key is not None:
            check_key(key)

        def installed(repo: str) -> None:
            installation(app_id, repo, jwt(app_id, check_key(path), clock(), signer), api, DISPATCH_PERMISSIONS)

        return installed

    return probe
