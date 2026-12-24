"""A report's GraphQL reads, page by page: a page GitHub refuses for its resource limits is asked
again at half the size, a cursor that doesn't advance is refused, and independent reads run a few at
once (#2256). GitHub's rate limits are waited out by the budget every `gh_call.run` goes through
(spec 155), so nothing here waits"""

import json
import subprocess
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.measures.measured import Node
from shipmill.forge import gh_call

PAGE_INFO = "pageInfo { hasNextPage endCursor }"

MIN_PAGE = 10
"""The smallest page asked for: one GitHub still refuses fails the read"""

RESOURCE_LIMITS = "RESOURCE_LIMITS_EXCEEDED"

REPORT_PRIORITY = {"SHIPMILL_GH_PRIORITY": "report"}  # spec 114: a report's gh goes last on its bucket

type Variables = dict[str, str | int]
type Runner = Callable[[str, Variables], dict[str, Any]]
"""Runs one GraphQL query with its variables and returns the parsed JSON response"""
type Sizes = dict[str, int]
"""Each query's page size in one read, which a refused page halves"""


class ResourceLimitsExceeded(Exception):
    """GitHub rejected a query as too costly to run; a smaller page may fit"""


def resource_limited(response: dict[str, Any]) -> bool:
    """Every error is GitHub's resource limit, so a smaller page may succeed; any other error is real"""
    errors = response.get("errors")
    return bool(errors) and all(isinstance(e, dict) and e.get("type") == RESOURCE_LIMITS for e in errors or ())


def run_process(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return gh_call.run(cmd, env=gh_call.environ_with(REPORT_PRIORITY))


def gh_graphql(
    query: str,
    variables: Variables,
    run: Callable[[list[str]], subprocess.CompletedProcess[str]] = run_process,
) -> dict[str, Any]:
    """The default runner: one ``gh api graphql`` call; the budget waits out GitHub's secondary
    limit (spec 155)"""
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        # -F sends an int as a number; -f keeps a string a string (a cursor, a numeric repo name)
        cmd += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    proc = run(cmd)
    if proc.returncode != 0:
        # gh exits 1 on a resource limit, with the response on stdout: hand it back to be retried smaller
        try:
            rejected = json.loads(proc.stdout)
        except ValueError:
            rejected = None
        if isinstance(rejected, dict) and resource_limited(rejected):
            return rejected
        raise ShipmillError(proc.stderr.strip() or f"gh api graphql exited {proc.returncode}")
    response: dict[str, Any] = json.loads(proc.stdout)
    return response


def repository(run: Runner, query: str, variables: Variables) -> dict[str, Any]:
    response = run(query, variables)
    if resource_limited(response):
        raise ResourceLimitsExceeded
    if response.get("errors"):
        raise ShipmillError(f"GitHub GraphQL errors: {json.dumps(response['errors'])}")
    data = (response.get("data") or {}).get("repository")
    if data is None:
        raise ShipmillError(f"no repository {variables['owner']}/{variables['name']} in the GraphQL response")
    result: dict[str, Any] = data
    return result


def advance(cursor: str | None, seen: set[str], what: str) -> str:
    """The next page's cursor; a missing or repeated one would page forever"""
    if not cursor or cursor in seen:
        raise ShipmillError(f"GitHub reported more {what}, but the page cursor did not advance ({cursor!r})")
    seen.add(cursor)
    return cursor


def sized(run: Runner, query: str, variables: Variables, sizes: Sizes, what: str) -> dict[str, Any]:
    """``repository`` at the query's page size, halving it while GitHub rejects the page for
    its resource limits. The smaller size sticks for the query's later pages, and a cursor
    from a bigger page stays valid. A page rejected at MIN_PAGE fails with one line"""
    while True:
        size = sizes[query]
        try:
            return repository(run, query, {**variables, "size": size})
        except ResourceLimitsExceeded:
            if size <= MIN_PAGE:
                raise ShipmillError(
                    f"{variables['owner']}/{variables['name']}: GitHub's resource limits rejected "
                    f"{what} even at {size} per page"
                ) from None
            sizes[query] = max(size // 2, MIN_PAGE)


def dig(data: dict[str, Any], path: Sequence[str], what: str) -> dict[str, Any]:
    for key in path:
        if data.get(key) is None:
            raise ShipmillError(f"GitHub returned no {key} for {what}")
        data = data[key]
    return data


def pages(
    run: Runner,
    query: str,
    base: Variables,
    sizes: Sizes,
    path: Sequence[str],
    what: str,
    done: Callable[[Node], bool] | None = None,
) -> list[Node]:
    """Every node of the connection at path, paging forwards; paging stops after a page
    holding a node that ``done`` accepts (the list is ordered, so the rest is older)"""
    nodes: list[Node] = []
    seen: set[str] = set()
    variables = dict(base)
    while True:
        connection = dig(sized(run, query, variables, sizes, what), path, what)
        nodes += connection["nodes"]
        if not connection["pageInfo"]["hasNextPage"] or (done and any(done(n) for n in connection["nodes"])):
            return nodes
        variables["cursor"] = advance(connection["pageInfo"]["endCursor"], seen, what)


READS = 6
"""The reads one report has open at once (#2256), well under GitHub's concurrency limit"""


def each[Item, Found](read: Callable[[Item], Found], items: Sequence[Item], reads: int = READS) -> list[Found]:
    """read(item) for every item, up to reads at once, its results in the items' order (#2256).
    The first failure in that order is raised, as a serial read raises it, once every read
    started has ended; the reads not yet started are dropped. Fewer than two items read serially"""
    if len(items) < 2 or reads < 2:
        return [read(item) for item in items]
    with ThreadPoolExecutor(max_workers=min(reads, len(items))) as pool:
        started = [pool.submit(read, item) for item in items]
        try:
            return [future.result() for future in started]
        finally:  # after a failure, the reads not started yet never start; a done one ignores it
            for future in started:
                future.cancel()
