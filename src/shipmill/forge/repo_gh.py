"""gh in a checkout, for a read of the checkout's own repo: gh finds the repo from the folder it runs
in. Each call runs by `forge.call`, on the host's budget and in its ledger"""

import json
import os
import shutil
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import LOGIN
from shipmill.domain.release.workflow_run import Forbidden, Missing
from shipmill.forge.call_ledger import host_ledger
from shipmill.forge.call_path import call
from shipmill.forge.gh_output import status_named

type Run = Callable[[list[str]], subprocess.CompletedProcess[str]]
"""Runs one gh command"""
type Read = Callable[..., str]
"""gh's output for its arguments, a failure refused: `RepoGh.read`, or a workflow's `WorkflowWriter.read`"""

INSTALL = "install the GitHub CLI (https://cli.github.com) and put it on PATH"
HELD = 50
"""The open issues of a label read at most"""


class RepoGh:
    """The reads of one checkout's repo, by the host's gh login or the token in the environment.
    run stands in for gh, and gh is the program run: a name on the environment's PATH, or a path"""

    def __init__(
        self, root: Path, run: Run | None = None, environ: Mapping[str, str] = os.environ, gh: str = "gh"
    ) -> None:
        self._program = gh
        self._root = root
        self._environ = environ
        self._run = run or self._call

    def _call(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if shutil.which(cmd[0], path=self._environ.get("PATH", "")) is None:
            raise ShipmillError("gh is not on PATH", INSTALL)
        env = None if self._environ is os.environ else dict(self._environ)
        return call(cmd, self._root, env, folder=lambda given: host_ledger(given, Path.home()).folder.parent)

    def read(self, *args: str) -> str:
        """gh's output"""
        done = self._run([self._program, *args])
        if done.returncode != 0:
            said = (done.stderr or done.stdout).strip()[:500]
            raise ShipmillError(f"gh {' '.join(args[:3])} failed: {said}")
        return done.stdout

    def _json(self, *args: str) -> Any:
        return read_json(self.read, *args)

    def open_issues(self, label: str) -> list[str]:
        """`#N title` of each open issue with the label"""
        found = self._json(
            "issue", "list", "--label", label, "--state", "open", "--json", "number,title", "--limit", str(HELD)
        )
        return [f"#{issue['number']} {issue['title']}" for issue in found]

    def graphql(self, query: str) -> Any:
        """The query's answer, with $owner and $name set to the repo's"""
        return self._json("api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-f", f"query={query}")

    def login(self) -> str:
        """The login gh is signed in as, a person's"""
        login = self.read("api", "user", "-q", ".login").strip()
        if LOGIN.fullmatch(login) is None or login.endswith("[bot]"):
            raise ShipmillError(f"gh api user -q .login printed {login[:100]!r}, not a GitHub login")
        return login


def read_json(read: Read, *args: str) -> Any:
    """gh's output read as JSON; one that is none is refused"""
    text = read(*args)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise ShipmillError(f"gh {' '.join(args[:4])} printed no JSON: {text.strip()[:200]!r}") from None


def by_status(read: Read) -> Read:
    """read, its refusal for the token's permissions a `Forbidden`, and for a record GitHub doesn't have a
    `Missing`"""

    def asked(*args: str) -> str:
        try:
            return read(*args)
        except ShipmillError as exc:
            said = str(exc)
            code = status_named(said)
            if code == 403 and "rate limit" not in said.lower():  # a 403 for a rate limit isn't a permission
                raise Forbidden(said) from None
            if code in (404, 410):
                raise Missing(said) from None
            raise

    return asked
