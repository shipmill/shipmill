"""Whether a login the merge gate meets is the maintainer's, or has write access, by its permission on the
repo, read from GitHub when a rule asks. A judgment that reads one records no verdict (S-159-3)"""

import json
import subprocess

from shipmill.domain import author
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.verdict_inputs import unkeyed
from shipmill.forge.gate_gh import api, gh_run
from shipmill.forge.permission import RepoPermission


class Maintainers:
    """Whether a login a relay names is the maintainer's (spec 055): one [agents.roles] maintainer
    lists, or, when it lists no user, one whose permission on the repo is admin, read from GitHub
    once per login and only when asked; for an answer, a permission that can't be read is no
    maintainer's, the safe side, while the veto's view (vetoing) stops the gate on it (#1569)"""

    def __init__(self, listed: frozenset[str], repo: str | None) -> None:
        self.listed = listed
        self.repo = repo
        self.read: dict[str, bool | None] = {}  # None: the read failed

    def __contains__(self, login: object) -> bool:
        return self.admin_or_unread(login) is True

    def admin_or_unread(self, login: object) -> bool | None:
        """Whether login is the maintainer's, or None when its permission couldn't be read"""
        if not isinstance(login, str):
            return False
        if self.listed:
            return login.lower() in self.listed
        unkeyed(f"@{login}'s permission on the repo")  # S-159-3, read now or before
        if login not in self.read:
            self.read[login] = self.admin(login)
        return self.read[login]

    @property
    def vetoing(self) -> Vetoing:
        return Vetoing(self)

    def admin(self, login: str) -> bool | None:
        """Whether login's permission on the repo is admin; False on a 404, GitHub's answer that it
        is no collaborator; None when the read fails otherwise or its answer isn't one"""
        cmd, env = api([f"repos/{{owner}}/{{repo}}/collaborators/{login}/permission"], self.repo)
        proc = gh_run(cmd, env)
        if proc.returncode != 0:
            return False if "(HTTP 404)" in proc.stderr else None
        try:
            answer = json.loads(proc.stdout)
        except json.JSONDecodeError:
            return None
        if not isinstance(answer, dict) or not isinstance(answer.get("permission"), str):
            return None
        return bool(answer["permission"] == "admin")


class Vetoing:
    """The maintainers as a relayed veto reads them (D-103): a permission that can't be read stops
    the gate instead of dropping the veto, which would let the pull request land (#1569)"""

    def __init__(self, maintainers: Maintainers) -> None:
        self.maintainers = maintainers

    def __contains__(self, login: object) -> bool:
        found = self.maintainers.admin_or_unread(login)
        if found is None:
            raise GateError(
                f"can't read @{login}'s permission on the repo, which a relayed veto names: "
                "it decides whether the veto holds the pull request, so nothing is judged"
            )
        return found


def gate_permission(repo: str | None) -> author.Permission:
    """D-223: the run's permission read, for an author whose association reads NONE or CONTRIBUTOR
    to the gate's token: once per login (forge.permission), through gh_run as every gate read, on
    -R's repo, else the checkout's. Each judgment that consults it read an input no verdict key
    names, so it records nothing (S-159-3)"""

    def read(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        words, env = api(cmd[2:], repo)
        return gh_run(words, env)

    lookup = RepoPermission("{owner}/{repo}", read)

    def asked(login: str) -> str | None:
        unkeyed(f"@{login}'s permission on the repo")
        return lookup(login)

    return asked
