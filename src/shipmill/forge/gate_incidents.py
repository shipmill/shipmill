"""The merge gate's reads of what holds a repo's landings: the open `shipmill-hold` issues (spec 079), and
the open incidents on each environment's latest deploy (#1481)"""

import json
from dataclasses import dataclass, field
from typing import Any

from shipmill.domain.gate.incident import Deploy, OpenIncident
from shipmill.domain.gate.merge_verdict import GateError, moment
from shipmill.domain.gate.verdict_inputs import unkeyed
from shipmill.forge.gate_gh import api, gh
from shipmill.policy.autonomy import HOLD_LABEL
from shipmill.policy.merge_base import BaseSettings

INCIDENT_LIMIT = 1000
"""The open incidents read; as many stops the gate rather than judging a partial list"""


def _labelled(label: str, number: int, repo: str | None, fields: str, limit: int) -> list[dict[str, Any]]:
    """The open issues with the label"""
    cmd = ["gh", "issue", "list", "--label", label, "--state", "open", "--json", fields, "--limit", str(limit)]
    data = json.loads(gh([*cmd, "-R", repo] if repo else cmd, number))
    if not isinstance(data, list) or not all(isinstance(e, dict) and isinstance(e.get("number"), int) for e in data):
        raise GateError(f"gh issue list --label {label} printed no list of issues: {str(data)[:200]}")
    return data


def open_holds(number: int, repo: str | None) -> list[int]:
    """The open shipmill-hold issues' numbers, oldest first; an input no verdict key names (S-159-3)"""
    unkeyed(f"the open {HOLD_LABEL} issues")
    return sorted(e["number"] for e in _labelled(HOLD_LABEL, number, repo, "number", 100))


def open_incidents(label: str, number: int, repo: str | None) -> list[OpenIncident]:
    """The open issues with the incident label, oldest first"""
    data = _labelled(label, number, repo, "number,title,body,createdAt", INCIDENT_LIMIT)
    if len(data) >= INCIDENT_LIMIT:
        raise GateError(f"{INCIDENT_LIMIT} or more open issues labelled {label}: the gate judges no partial list")
    found = [
        OpenIncident(
            e["number"],
            f"{e.get('title') or ''}\n{e.get('body') or ''}",
            moment(e.get("createdAt"), "an incident's createdAt"),
        )
        for e in data
    ]
    return sorted(found, key=lambda i: i.number)


def latest_deploy(environment: str, number: int, repo: str | None) -> Deploy | None:
    """The environment's newest deployment, whatever its state: GitHub lists them newest first"""
    query = ["-f", f"environment={environment}", "-f", "per_page=1"]
    cmd, env = api(["-X", "GET", "repos/{owner}/{repo}/deployments", *query], repo)
    data = json.loads(gh(cmd, number, env))
    what = f"the deployments of {environment}"
    if not isinstance(data, list) or not all(isinstance(d, dict) for d in data):
        raise GateError(f"{what} are no list of deployments: {str(data)[:200]}")
    if not data:
        return None
    ref, sha = data[0].get("ref"), data[0].get("sha")
    if not isinstance(ref, str) or not isinstance(sha, str):
        raise GateError(f"{what}: a deployment with no ref or sha: {str(data[0])[:200]}")
    started = moment(data[0].get("created_at"), f"{what}: a deployment's created_at")
    return Deploy(environment, ref.removeprefix("refs/tags/"), sha, started)


@dataclass
class Incidents:
    """The latest deploys and the open incidents, each read once a pass, and only for a pull request that
    would otherwise read READY in a repo whose config has [environments]"""

    repo: str | None
    deploys: dict[str, Deploy | None] = field(default_factory=dict)
    open: dict[str, list[OpenIncident]] = field(default_factory=dict)

    def holds(self, settings: BaseSettings, number: int) -> tuple[str, ...]:
        """One line for each open incident on an environment's latest deploy"""
        lines: list[str] = []
        for environment in settings.environments:
            unkeyed(f"{environment}'s latest deployment")  # S-159-3, read now or before
            if environment not in self.deploys:
                self.deploys[environment] = latest_deploy(environment, number, self.repo)
            deploy = self.deploys[environment]
            if deploy is None:
                continue
            label = settings.incident_label
            if label not in self.open:
                self.open[label] = open_incidents(label, number, self.repo)
            lines += [incident.line(deploy) for incident in self.open[label] if incident.on(deploy)]
        return tuple(lines)
