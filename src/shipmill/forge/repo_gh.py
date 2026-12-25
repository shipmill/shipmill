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
from shipmill.forge.call_ledger import host_ledger
from shipmill.forge.call_path import call

type Run = Callable[[list[str]], subprocess.CompletedProcess[str]]
"""Runs one gh command"""

INSTALL = "install the GitHub CLI (https://cli.github.com) and put it on PATH"
HELD = 50
"""The open issues of a label read at most"""


class RepoGh:
    """The reads of one checkout's repo, by the host's gh login or the token in the environment.
    run stands in for gh"""

    def __init__(self, root: Path, run: Run | None = None, environ: Mapping[str, str] = os.environ) -> None:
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
        done = self._run(["gh", *args])
        if done.returncode != 0:
            said = (done.stderr or done.stdout).strip()[:500]
            raise ShipmillError(f"gh {' '.join(args[:3])} failed: {said}")
        return done.stdout

    def _json(self, *args: str) -> Any:
        text = self.read(*args)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            raise ShipmillError(f"gh {' '.join(args[:3])} printed no JSON: {text.strip()[:200]!r}") from None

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
