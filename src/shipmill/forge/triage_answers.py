"""One GraphQL call of the triage read and what its errors mean: a schema with no native relations, an
issue deleted or moved since it was named, GitHub's resource limits, or a failed call.

Lifted from `state/triage.py` (spec 169, slice 7).
"""

import json
import re
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.forge.graphql_pages import Runner, Variables, resource_limited
from shipmill.forge.repo_reads import Execute
from shipmill.forge.triage_queries import NATIVE_SCHEMA


def graphql_cmd(query: str, variables: Variables) -> list[str]:
    """The ``gh api graphql`` command that runs one query with its variables"""
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        # -F sends an int as a number; -f keeps a string a string (a cursor, a numeric repo name)
        cmd += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    return cmd


class NativeUnavailable(Exception):
    """The forge has no blockedBy or subIssues: classify on text holds alone"""


NATIVE_NAME = re.compile(r"\b(?:" + "|".join(NATIVE_SCHEMA) + r")\b")
UNDEFINED = re.compile(r"doesn't exist on type|isn't a defined input type")


def names_native(error: object) -> bool:
    """Whether a GraphQL error is the schema refusing blockedBy or subIssues: an
    undefinedField naming one, or a message saying one "doesn't exist on type". An error on
    one issue's relations (a blocker the token can't read) is not: falling back then would
    read an issue held only natively as ready, so it fails like any other error"""
    if not isinstance(error, dict):
        return False
    extensions = error.get("extensions")
    message = str(error.get("message", ""))
    if isinstance(extensions, dict) and extensions.get("code") == "undefinedField":
        return extensions.get("fieldName") in NATIVE_SCHEMA or NATIVE_NAME.search(message) is not None
    return UNDEFINED.search(message) is not None and NATIVE_NAME.search(message) is not None


def native_refused(response: dict[str, Any]) -> str | None:
    """The first error's first line when every error is the schema refusing blockedBy or
    subIssues (a GitHub Enterprise Server without issue dependencies); None for any other
    response, whose errors are real"""
    errors = response.get("errors")
    if not errors or not isinstance(errors, list) or not all(names_native(e) for e in errors):
        return None
    lines = str(errors[0].get("message", "")).strip().splitlines()
    return lines[0] if lines else json.dumps(errors[0])


# an issue read by number: `i<N>`, and `a<N>` for its reactions (triage_queries, #3486)
NUMBERED_ALIAS = re.compile(r"[ai]\d+")


def gone(error: object) -> bool:
    """A numbered read's error for one alias GitHub can't resolve (spec 103): an issue deleted
    or moved since the read that named it, which drops out as a closed one does"""
    if not isinstance(error, dict) or error.get("type") != "NOT_FOUND":
        return False
    path = error.get("path")
    return (
        isinstance(path, list)
        and len(path) == 2
        and path[0] == "repository"
        and isinstance(path[1], str)
        and NUMBERED_ALIAS.fullmatch(path[1]) is not None
    )


def gone_only(response: dict[str, Any]) -> bool:
    """Whether every error of an answer is one gone() reads, with the repository still there"""
    errors = response.get("errors")
    return isinstance(errors, list) and bool(errors) and all(gone(e) for e in errors)


class GhFailed(ShipmillError):
    """A gh call that failed with no answer to read: its stderr as gh wrote it"""


def gh_graphql(query: str, variables: Variables, execute: Execute) -> dict[str, Any]:
    """One ``gh api graphql`` call, run by ``execute``"""
    proc = execute(graphql_cmd(query, variables))
    if proc.returncode != 0:
        # gh exits 1 on a resource limit, with the response on stdout and its message once
        # per rejected node on stderr: hand the response back to be retried smaller. It
        # exits 1 too on a schema without blockedBy or subIssues: hand that back to be
        # asked again without them
        try:
            rejected = json.loads(proc.stdout)
        except ValueError:
            rejected = None
        if isinstance(rejected, dict) and (
            resource_limited(rejected) or native_refused(rejected) is not None or gone_only(rejected)
        ):
            return rejected
        raise GhFailed(proc.stderr)
    response: dict[str, Any] = json.loads(proc.stdout)
    return response


def native_or_text(run: Runner) -> Runner:
    """``run``, raising NativeUnavailable for an answer that is the schema refusing the native
    relations, so the read asks again for the text holds alone"""

    def asked(query: str, variables: Variables) -> dict[str, Any]:
        response = run(query, variables)
        refused = native_refused(response)
        if refused is not None:
            raise NativeUnavailable(refused)
        return response

    return asked
