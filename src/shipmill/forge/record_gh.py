"""What the production record (spec 083) reads of GitHub, `ops.area_record.RecordReads` over gh: the issues of
a label with who opened them, and an environment's deployments, which `shipmill operate` reads too"""

import datetime as dt
import json
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import quote

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.labelled_issue import AuthoredIssue, LabelledIssue
from shipmill.domain.release.deployment import Deployment, DeploymentState, DeploymentStatus
from shipmill.forge.repo_gh import Read, read_json

PAGE = 100
"""The newest deployments and statuses read: one page"""


class RecordGh:
    def __init__(self, read: Read) -> None:
        self._read = read

    def _page(self, route: str, *fields: str) -> Any:
        named = [a for field in (*fields, f"per_page={PAGE}") for a in ("-f", field)]
        return read_json(self._read, "api", "-X", "GET", f"repos/{{owner}}/{{repo}}/{route}", *named)

    def authored_issues(self, label: str) -> list[AuthoredIssue]:
        """Every issue with the label, open and closed, with who opened it, across the listing's
        pages, newest first (spec 083)"""
        where = f"repos/{{owner}}/{{repo}}/issues?labels={quote(label, safe='')}&state=all&per_page=100"
        listed = self._read("api", "--paginate", where, "--jq", ".[]")
        return authored_of([json.loads(line) for line in listed.splitlines() if line.strip()])

    def deployments(self, environment: str) -> list[Deployment]:
        """The environment's deployments, newest first"""
        found = self._page("deployments", f"environment={environment}")
        deployments = [Deployment(int(d["id"]), str(d["ref"]), str(d["sha"]), _time(d["created_at"])) for d in found]
        return sorted(deployments, key=lambda d: d.id, reverse=True)

    def deployment_statuses(self, deployment: int) -> list[DeploymentStatus]:
        """The deployment's statuses, oldest first"""
        statuses = [
            DeploymentStatus(
                int(s["id"]),
                DeploymentState(s["state"]),
                _time(s["created_at"]),
                s["description"] or "",
                _environment_url(s, deployment),
            )
            for s in self._page(f"deployments/{deployment}/statuses")
        ]
        return sorted(statuses, key=lambda s: s.id)


def authored_of(entries: Sequence[Any]) -> list[AuthoredIssue]:
    """The issues of a REST issues listing, newest first; a pull request it lists is skipped,
    and an entry without a readable number, title, body, author, or association stops it"""
    found = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ShipmillError(f"GitHub listed {str(entry)[:300]}, not an issue")
        if "pull_request" in entry:
            continue
        number, title, body = entry.get("number"), entry.get("title"), entry.get("body")
        user, association = entry.get("user"), entry.get("author_association")
        kind = user.get("type") if isinstance(user, dict) else None
        closed = entry.get("closed_at")
        if (
            not isinstance(number, int)
            or isinstance(number, bool)
            or not isinstance(title, str)
            or not (body is None or isinstance(body, str))
            or not isinstance(kind, str)
            or not isinstance(association, str)
            or not (closed is None or isinstance(closed, str))
        ):
            raise ShipmillError(
                f"GitHub listed an issue without a number, title, body, author, and association: {str(entry)[:300]}"
            )
        issue = LabelledIssue(number, title, body or "", None if closed is None else _time(closed))
        name = user.get("login") if isinstance(user, dict) else None
        found.append(AuthoredIssue(issue, kind == "Bot", association, name if isinstance(name, str) else None))
    return sorted(found, key=lambda a: a.issue.number, reverse=True)


def _environment_url(status: Mapping[str, Any], deployment: int) -> str:
    """A deployment status's environment_url: GitHub sends "" or null when none was set"""
    url = status.get("environment_url")
    if url is not None and not isinstance(url, str):
        raise ShipmillError(f"GitHub sent deployment {deployment} a status whose environment_url is {url!r}")
    return url or ""


def _time(text: str) -> dt.datetime:
    when = dt.datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ShipmillError(f"GitHub sent a time without a zone: {text!r}")
    return when
