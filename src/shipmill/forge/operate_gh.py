"""What `shipmill operate` reads and writes on GitHub: `ops.operate_hub.OperateHub`, over gh. The caller picks the
token: the workflow's, or the App's for a proposal, a deploy and a rollback (S-174-13)"""

import datetime as dt
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.deployment import Deployment, DeploymentState, DeploymentStatus, StartedRun
from shipmill.domain.release.rollback_mark import RollbackMark, read_mark
from shipmill.forge.record_gh import RecordGh
from shipmill.forge.release_writes import Calls, ProposalGh
from shipmill.forge.repo_gh import RepoGh, read_json

PAGE = 100
"""The newest deployments, statuses, runs or labelled issues read: one page"""

MARKS = """query($owner: String!, $name: String!, $environment: String!) {
  repository(owner: $owner, name: $name) {
    deployments(environments: [$environment], first: 100, orderBy: {field: CREATED_AT, direction: DESC}) {
      nodes { databaseId statuses(first: 100) { nodes { description createdAt } } }
    }
  }
}"""


@dataclass(frozen=True, slots=True)
class LabelledIssue:
    """An issue with the incident label; closed_at is None while it is open"""

    number: int
    title: str
    body: str
    closed_at: dt.datetime | None

    @property
    def closed(self) -> bool:
        return self.closed_at is not None


class DryCalls:
    """gh for a dry run: its reads run anywhere gh is signed in, and it can't write"""

    def __init__(self, gh: RepoGh) -> None:
        self._gh = gh

    def read(self, *args: str) -> str:
        return self._gh.read(*args)

    def write(self, args: Sequence[str], stdin: str | None = None) -> str:
        raise ValueError(f"a dry run asked for a write: gh {' '.join(args[:4])}")


class OperateGh(ProposalGh):
    """changelog is the policy's path of it, which a cut body links"""

    def __init__(self, calls: Calls, changelog: str) -> None:
        super().__init__(calls, changelog)
        self._calls = calls
        self._record = RecordGh(calls.read)

    def _json(self, *args: str) -> Any:
        return read_json(self._calls.read, *args)

    def _page(self, route: str, *fields: str) -> Any:
        named = [a for field in (*fields, f"per_page={PAGE}") for a in ("-f", field)]
        return self._json("api", "-X", "GET", f"repos/{{owner}}/{{repo}}/{route}", *named)

    def open_issues(self, label: str) -> list[str]:
        return self._reads.open_issues(label)

    def labelled_issues(self, label: str) -> list[LabelledIssue]:
        fields = "number,title,body,state,closedAt"
        found = self._json(
            "issue", "list", "--label", label, "--state", "all", "--json", fields, "--limit", str(PAGE)
        )  # fmt: skip
        issues = [
            LabelledIssue(
                int(i["number"]),
                str(i["title"]),
                str(i["body"]),
                None if i["state"] == "OPEN" else _time(i["closedAt"]),
            )
            for i in found
        ]
        return sorted(issues, key=lambda i: i.number, reverse=True)

    def comment_issue(self, number: int, body: str) -> None:
        route = f"repos/{{owner}}/{{repo}}/issues/{number}/comments"
        self._calls.write(["api", route, "-F", "body=@-"], self._sent(body))

    def pull_body(self, number: int) -> str:
        """'' for a number that names an issue, which anyone may file; a body GitHub gives no text for is
        refused (spec 084)"""
        found = self._json("api", f"repos/{{owner}}/{{repo}}/issues/{number}")
        if not isinstance(found, dict) or found.get("number") != number:
            raise ShipmillError(f"gh api of #{number} gave no such item")
        if found.get("pull_request") is None:
            return ""
        body = found.get("body", 0)  # null for a pull request without a description
        if body is not None and not isinstance(body, str):
            raise ShipmillError(f"gh api of #{number} gave no readable body")
        return body or ""

    def deployments(self, environment: str) -> list[Deployment]:
        return self._record.deployments(environment)

    def deployment_statuses(self, deployment: int) -> list[DeploymentStatus]:
        return self._record.deployment_statuses(deployment)

    def rollback_marks(self, environment: str) -> list[RollbackMark]:
        named = ["-F", "owner={owner}", "-F", "name={repo}", "-f", f"environment={environment}"]
        found = self._json("api", "graphql", *named, "-f", f"query={MARKS}")
        try:
            marks = [
                read_mark(int(d["databaseId"]), s["description"] or "", _time(s["createdAt"]))
                for d in found["data"]["repository"]["deployments"]["nodes"]
                for s in d["statuses"]["nodes"]
            ]
        except (KeyError, TypeError, ValueError) as exc:
            raise ShipmillError(
                f"gh api graphql gave no readable deployments of {environment}: {str(found)[:200]}"
            ) from exc
        return sorted((m for m in marks if m is not None), key=lambda m: (m.deployment, m.at), reverse=True)

    def create_deployment_status(self, deployment: int, state: DeploymentState, description: str) -> None:
        # auto_inactive=false: a status on an older deployment never retires the one that runs
        route = f"repos/{{owner}}/{{repo}}/deployments/{deployment}/statuses"
        fields = ["-f", f"state={state}", "-f", f"description={description}", "-F", "auto_inactive=false"]
        self._calls.write(["api", "-X", "POST", route, *fields])

    def workflow_runs(self, workflow: str, ref: str) -> list[StartedRun]:
        found = self._page(f"actions/workflows/{workflow}/runs", f"branch={ref}")
        runs = [
            StartedRun(
                int(r["id"]),
                str(r["status"]),
                _time(r["created_at"]),
                conclusion=str(r.get("conclusion") or ""),  # null until the run ends
                url=str(r.get("html_url") or ""),
            )
            for r in found["workflow_runs"]
        ]
        return sorted(runs, key=lambda r: r.id, reverse=True)

    def dispatch(self, workflow: str, ref: str, tag: str | None, inputs: Mapping[str, str] | None = None) -> str | None:
        fields = [*([f"tag={tag}"] if tag is not None else []), *(f"{k}={v}" for k, v in (inputs or {}).items())]
        named = [a for field in fields for a in ("-f", field)]
        out = self._calls.write(["workflow", "run", workflow, "--ref", ref, *named])
        found = re.search(r"https://\S+/actions/runs/\d+", out)  # gh prints the run's URL when GitHub returns it
        return found[0] if found else None

    def move_branch(self, branch: str, sha: str) -> None:
        # PATCH moves a branch that exists, by force; GitHub answers 422 "Reference does not exist" for one
        # that doesn't yet, which POST then creates
        refs = "repos/{owner}/{repo}/git/refs"
        try:
            self._calls.write(
                ["api", "-X", "PATCH", f"{refs}/heads/{branch}", "--input", "-"],
                json.dumps({"sha": sha, "force": True}),
            )
        except ShipmillError as exc:
            if not (re.search(r"\bHTTP 422\b", str(exc)) and "Reference does not exist" in str(exc)):
                raise
            created = json.dumps({"ref": f"refs/heads/{branch}", "sha": sha})
            self._calls.write(["api", "-X", "POST", refs, "--input", "-"], created)


def _time(text: str) -> dt.datetime:
    when = dt.datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ShipmillError(f"GitHub sent a time without a zone: {text!r}")
    return when
