"""How product intake's GraphQL calls run: one call's answer, a connection's pages, and the reads started
ahead beside each other (#1979).

Lifted from `state/intake.py` (spec 169, slice 15), which imports each name back.
"""

import concurrent.futures
import contextlib
import json
import subprocess
import threading
from typing import Any

from shipmill.domain.items.intake_text import IntakeStopped, fail
from shipmill.forge.graphql_pages import Runner, Variables
from shipmill.forge.repo_reads import Execute
from shipmill.forge.triage_answers import graphql_cmd

UNREADABLE = frozenset({"NOT_FOUND", "FORBIDDEN"})  # chains.py's: no such repo or item, or no access


class GhStopped(IntakeStopped):
    """A gh run that failed, its message gh's own stderr"""

    @property
    def said(self) -> str:
        return str(self)


def graphql_answer(proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    """A ``gh api graphql`` run's answer; a failed run stops intake with gh's stderr"""
    if proc.returncode != 0:
        raise GhStopped(proc.stderr)
    response: dict[str, Any] = json.loads(proc.stdout)
    return response


def graphql_or_unreadable(execute: Execute, query: str, variables: Variables) -> dict[str, Any]:
    """A held plan's item read (spec 098): a failed run whose answer is data with only NOT_FOUND or
    FORBIDDEN errors, as GitHub gives for an item or repository the token can't read, is that answer"""
    proc = execute(graphql_cmd(query, variables))
    if proc.returncode != 0:
        try:
            answer = json.loads(proc.stdout)
        except ValueError:
            answer = None
        problems = answer.get("errors") if isinstance(answer, dict) else None
        if isinstance(answer, dict) and isinstance(problems, list) and problems and unreadable(problems):
            return answer
    return graphql_answer(proc)


class Ahead:
    """A runner whose reads started ahead run beside each other on a pool (#1979). ahead(query,
    variables) starts gh's run at once, in a worker that only runs it; the call that later asks
    for the same read, in the order the serial reads ask, takes its result and reads it with
    graphql_answer, in the main thread, so a failed read stops the run where a serial one would,
    and an exception the run raised is raised there unchanged. Any other
    read runs then. Only the main thread takes a read; an accepted
    plan's filing read, never started ahead here, may run from filings_ahead's worker. #2287: a
    paged read started with its connection's key starts its next page on the worker once its
    page says there is one, as paged asks for it, so the pages of two connections run beside
    each other"""

    def __init__(self, execute: Execute, pool: concurrent.futures.ThreadPoolExecutor) -> None:
        self.execute = execute
        self.pool = pool
        self.lock = threading.Lock()
        self.started: dict[tuple[str, str], concurrent.futures.Future[subprocess.CompletedProcess[str]]] = {}

    @staticmethod
    def key(query: str, variables: Variables) -> tuple[str, str]:
        return query, json.dumps(variables, sort_keys=True)

    def ahead(self, query: str, variables: Variables, pages: str | None = None) -> None:
        """Start a read unless it is started; with pages, the connection paged reads, each next page too"""
        key = self.key(query, variables)
        with self.lock:
            if key not in self.started:
                self.started[key] = self.pool.submit(self.read, query, variables, pages)

    def read(self, query: str, variables: Variables, pages: str | None) -> subprocess.CompletedProcess[str]:
        """gh's run of a read started ahead, on a worker, and its next page's start"""
        proc = self.execute(graphql_cmd(query, variables))
        cursor = None if pages is None else next_cursor(proc, pages)
        if cursor is not None and cursor != variables.get("cursor"):
            # a pool shut down as the run ended refuses the start: no page is asked for then
            with contextlib.suppress(RuntimeError):
                self.ahead(query, {**variables, "cursor": cursor}, pages)
        return proc

    def __call__(self, query: str, variables: Variables) -> dict[str, Any]:
        with self.lock:
            future = self.started.pop(self.key(query, variables), None)
        ran = self.execute(graphql_cmd(query, variables)) if future is None else future.result()
        return graphql_answer(ran)


def next_cursor(proc: subprocess.CompletedProcess[str], key: str) -> str | None:
    """The cursor paged reads the next page of a connection by, read without failing: None for
    a failed run, an answer paged would stop on, or a last page"""
    if proc.returncode != 0:
        return None
    try:
        answer = json.loads(proc.stdout)
    except ValueError:
        return None
    if not isinstance(answer, dict) or answer.get("errors"):
        return None
    data = answer.get("data") if isinstance(answer, dict) else None
    repository = data.get("repository") if isinstance(data, dict) else None
    connection = repository.get(key) if isinstance(repository, dict) else None
    info = connection.get("pageInfo") if isinstance(connection, dict) else None
    if not isinstance(info, dict) or info.get("hasNextPage") is not True:
        return None
    cursor = info.get("endCursor")
    return cursor if isinstance(cursor, str) and cursor else None


def unreadable(errors: list[Any]) -> bool:
    return all(isinstance(e, dict) and e.get("type") in UNREADABLE for e in errors)


def split_repo(repo: str) -> tuple[str, str]:
    owner, _, name = repo.partition("/")
    if not owner or not name or "/" in name:
        fail(f"repo must be owner/name, got {repo!r}")
    return owner, name


def repository(run: Runner, query: str, variables: Variables) -> dict[str, Any]:
    response = run(query, variables)
    if response.get("errors"):
        fail(f"GitHub GraphQL errors: {json.dumps(response['errors'])}")
    data = (response.get("data") or {}).get("repository")
    if data is None:
        fail(f"no repository {variables['owner']}/{variables['name']} in the GraphQL response")
    result: dict[str, Any] = data
    return result


def paged(run: Runner, query: str, variables: Variables, key: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Every node of one connection, oldest first, and the first page's repository fields"""
    first: dict[str, Any] | None = None
    nodes: list[dict[str, Any]] = []
    cursor: str | None = None
    seen: set[str] = set()
    while True:
        data = repository(run, query, {**variables, **({"cursor": cursor} if cursor else {})})
        first = first if first is not None else data
        nodes += data[key]["nodes"]
        info = data[key]["pageInfo"]
        if not info["hasNextPage"]:
            return nodes, first
        cursor = info["endCursor"]
        if not cursor or cursor in seen:
            fail(f"GitHub reported more {key}, but the page cursor did not advance ({cursor!r})")
        seen.add(cursor)
