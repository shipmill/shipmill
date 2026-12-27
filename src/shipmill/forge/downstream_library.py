"""The library's repository for `downstream start` and `downstream collect` (spec 032): the pull request, its
checks, and the start of the collect run, each through the workflow's own token"""

import json
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import SHA
from shipmill.domain.release.downstream import (
    WORKFLOW,
    CheckRun,
    Conclusion,
    Pull,
    Status,
    Written,
    declares_sha,
)
from shipmill.forge.workflow_writer import WorkflowWriter

CALLER = Path(".github") / "workflows" / WORKFLOW
CHECKS_APP = "github-actions"  # the App a workflow's own token writes checks as


def parse_pull(found: Any, number: int) -> Pull:
    """GitHub's `GET /repos/<repo>/pulls/<N>` answer; anything else is refused"""

    def refuse(what: str) -> ShipmillError:
        return ShipmillError(f"GitHub's answer for pull request #{number} has {what}")

    if not isinstance(found, dict) or found.get("number") != number:
        raise refuse("no matching number")
    head, base = found.get("head"), found.get("base")
    if not isinstance(head, dict) or not isinstance(base, dict):
        raise refuse("no head or base")
    sha = head.get("sha")
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise refuse("no full head SHA")
    head_repo = head.get("repo")  # null once the fork is deleted
    if head_repo is not None and (not isinstance(head_repo, dict) or not isinstance(head_repo.get("full_name"), str)):
        raise refuse("a head repository without a full_name")
    base_repo = base.get("repo")
    if (
        not isinstance(base_repo, dict)
        or not isinstance(base_repo.get("full_name"), str)
        or not isinstance(base_repo.get("default_branch"), str)
        or not base_repo["default_branch"]
    ):
        raise refuse("a base repository without a full_name or a default_branch")
    return Pull(
        number,
        sha,
        None if head_repo is None else str(head_repo["full_name"]),
        str(base_repo["full_name"]),
        str(base_repo["default_branch"]),
    )


def parse_check(found: dict[str, Any]) -> Written:
    """A check run from GitHub's API, its id and name read already; anything else is refused"""
    name = str(found["name"])

    def text(value: object, what: str) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ShipmillError(f"GitHub's check run {name} has a {what} that isn't a string")
        return value

    output = found.get("output")
    if output is not None and not isinstance(output, dict):
        raise ShipmillError(f"GitHub's check run {name} has an output that isn't an object")
    shown = output or {}
    try:
        status = Status(str(found.get("status")))
        raw = found.get("conclusion")
        conclusion = None if raw is None else Conclusion(str(raw))
    except ValueError:
        raise ShipmillError(
            f"GitHub's check run {name} has status {found.get('status')!r} and conclusion {found.get('conclusion')!r}"
        ) from None
    check = CheckRun(
        name,
        status,
        conclusion,
        text(shown.get("title"), "title"),
        text(shown.get("summary"), "summary"),
        text(found.get("external_id"), "external_id"),
        text(found.get("details_url"), "details_url"),
    )
    return Written(int(found["id"]), check)


def payload(check: CheckRun) -> dict[str, object]:
    """The body of GitHub's create and update calls, without the head SHA"""
    body: dict[str, object] = {
        "name": check.name,
        "status": str(check.status),
        "output": {"title": check.title, "summary": check.summary},
    }
    if check.conclusion is not None:
        body["conclusion"] = str(check.conclusion)
    if check.external_id:
        body["external_id"] = check.external_id
    if check.details_url:
        body["details_url"] = check.details_url
    return body


def _json(text: str, what: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise ShipmillError(f"gh printed no JSON for {what}") from None


class GhLibrary:
    """`ops.downstream_checks.Library` on the workflow's own repo. A body goes on stdin, never in argv"""

    def __init__(self, writer: WorkflowWriter) -> None:
        self._writer = writer
        self._api = f"repos/{writer.repo}"

    def pull(self, number: int) -> Pull:
        return parse_pull(_json(self._writer.read("api", f"{self._api}/pulls/{number}"), f"#{number}"), number)

    def read_check(self, sha: str, name: str) -> Written | None:
        text = self._writer.read(
            "api", "-X", "GET", f"{self._api}/commits/{sha}/check-runs",
            "-f", f"check_name={name}", "-f", "filter=all", "-f", "per_page=100",
        )  # fmt: skip
        found = _json(text, f"the checks of {sha}")
        runs = found.get("check_runs") if isinstance(found, dict) else None
        if not isinstance(runs, list):
            raise ShipmillError(f"gh api printed no check_runs for {sha}")
        ours: list[dict[str, Any]] = []
        for run in runs:
            app = run.get("app") if isinstance(run, dict) else None
            if not isinstance(app, dict) or not isinstance(run.get("id"), int):
                raise ShipmillError(f"gh api printed a check run without an id or an app for {sha}")
            if run.get("name") == name and app.get("slug") == CHECKS_APP:
                ours.append(run)
        return parse_check(max(ours, key=lambda run: int(run["id"]))) if ours else None

    def create_check(self, sha: str, check: CheckRun) -> int:
        body = json.dumps({**payload(check), "head_sha": sha})
        text = self._writer.write(["api", "-X", "POST", f"{self._api}/check-runs", "--input", "-"], body)
        found = _json(text, f"the check {check.name}")
        if not isinstance(found, dict) or not isinstance(found.get("id"), int):
            raise ShipmillError(f"gh api printed no id for the check {check.name}")
        return int(found["id"])

    def update_check(self, check_id: int, check: CheckRun) -> None:
        args = ["api", "-X", "PATCH", f"{self._api}/check-runs/{check_id}", "--input", "-"]
        self._writer.write(args, json.dumps(payload(check)))

    def dispatch_collect(self, ref: str, pr: int, sha: str) -> None:
        # the checkout is the default branch's, the ref collect runs on: its caller says whether
        # the dispatch takes sha, which a caller written before the input refuses (S-032-20)
        caller = self._writer.top / CALLER
        if not caller.is_file():
            raise ShipmillError(f"no {CALLER} in the checkout at {self._writer.top} to dispatch collect on")
        pin = ["-f", f"sha={sha}"] if declares_sha(caller.read_text(encoding="utf-8")) else []
        fields = ["-f", f"pr={pr}", *pin, "-f", f"collect={sha}"]
        self._writer.write(["workflow", "run", WORKFLOW, "-R", self._writer.repo, "--ref", ref, *fields])
