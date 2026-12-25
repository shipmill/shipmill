"""`gh api` for one repo's branch, as `script base-red` reads it, its independent reads started early
(#2287), and the shape of an answer: a field that isn't what the read needs is an error naming it"""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.forge import gh_call
from shipmill.forge.gate_gh import api
from shipmill.forge.triage_ahead import Ahead

WORKERS = 4
"""The reads started ahead that run at once"""


class BranchReads(Protocol):
    """What a reader of the branch's merges asks of GitHub: `gh api` with `{owner}/{repo}` filled in"""

    owner: str
    name: str

    def json(self, args: list[str]) -> object: ...

    def lines(self, path: str, jq: str) -> list[dict[str, Any]]:
        """Every page's items"""
        ...


class BranchGh:
    """`gh api` for repo. A read the run will ask for may start ahead on a worker (`start`), which only runs
    gh; `text` takes its result where a serial run read it, so every error and its order are the serial
    run's, and one never asked for changes nothing"""

    def __init__(self, repo: str) -> None:
        parts = repo.split("/")
        if len(parts) not in (2, 3) or not all(parts) or any(c.isspace() for c in repo):
            raise ShipmillError(f"{repo!r} is not owner/name")
        self.repo = repo
        self.owner, self.name = parts[-2:]
        self._ahead = Ahead(self._run, ThreadPoolExecutor(max_workers=WORKERS))

    def _run(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        _, env = api([], self.repo)
        return gh_call.run(cmd, env=env)

    def _command(self, args: list[str]) -> list[str]:
        return api(args, self.repo)[0]

    def start(self, args: list[str]) -> None:
        self._ahead.start(self._command(args))

    def start_lines(self, path: str, jq: str) -> None:
        self.start(paged(path, jq))

    def text(self, args: list[str]) -> str:
        proc = self._ahead(self._command(args))
        if proc.returncode != 0:
            raise ShipmillError(f"gh api {' '.join(args)} failed: {proc.stderr.strip()}")
        return proc.stdout

    def json(self, args: list[str]) -> object:
        out = self.text(args)
        try:
            found: object = json.loads(out)
        except json.JSONDecodeError as exc:
            raise ShipmillError(f"gh api {' '.join(args)} printed no JSON: {exc}") from None
        return found

    def lines(self, path: str, jq: str) -> list[dict[str, Any]]:
        """Every page's items, one JSON object a line, as gh --paginate --jq prints them"""
        found = []
        for line in self.text(paged(path, jq)).splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ShipmillError(f"gh api {path} printed no JSON: {exc}") from None
            if not isinstance(item, dict):
                raise ShipmillError(f"gh api {path} printed {item!r}, not an object")
            found.append(item)
        return found


def paged(path: str, jq: str) -> list[str]:
    return ["--paginate", path, "--jq", jq]


def value_of(data: object, key: str, what: str) -> object:
    value = data.get(key) if isinstance(data, dict) else None
    if value is None:
        raise ShipmillError(f"{what} has no {key}: {str(data)[:200]}")
    return value


def int_of(data: object, key: str, what: str) -> int:
    value = value_of(data, key, what)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ShipmillError(f"{what}'s {key} is not a number: {value!r}")
    return value


def str_of(data: object, key: str, what: str) -> str:
    value = value_of(data, key, what)
    if not isinstance(value, str):
        raise ShipmillError(f"{what}'s {key} is not a string: {value!r}")
    return value


def list_of(data: object, key: str, what: str) -> list[object]:
    value = value_of(data, key, what)
    if not isinstance(value, list):
        raise ShipmillError(f"{what}'s {key} is not a list: {str(value)[:200]}")
    return value
