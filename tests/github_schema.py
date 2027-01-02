"""GitHub's public GraphQL schema, saved under tests/fixtures (issue 4014), and the validator the
GraphQL test feeds each query shipmill sends. The tests never download it: the saved copy is
the schema they check against, and refreshing it is a change of its own, made with

    uv run python -m tests.github_schema

which fetches SOURCE through `gh api` and rewrites SAVED with a first line naming the source and
the day it was fetched. The schema is parsed and built once per process (each xdist worker its
own), by the cached `schema`"""

import datetime as dt
import functools
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from graphql import FieldNode, GraphQLError, GraphQLSchema, build_schema, parse, print_ast, validate

SOURCE = "https://docs.github.com/public/fpt/schema.docs.graphql"
SAVED = Path(__file__).resolve().parent / "fixtures" / "github_schema.graphql"


def header(day: dt.date) -> str:
    """The saved copy's first line: a GraphQL comment naming where and when it was fetched"""
    return f"# GitHub's public GraphQL schema, fetched from {SOURCE} on {day.isoformat()}\n"


@functools.cache
def schema(path: Path = SAVED) -> GraphQLSchema:
    """The saved schema, parsed and built once per process"""
    return build_schema(path.read_text(encoding="utf-8"), assume_valid=True)


def accepted(error: GraphQLError) -> bool:
    """A refusal of graphql-core's that GitHub doesn't make: two fields of one response key whose
    leaf types differ and whose names and arguments match, such as `... on Issue { state } ... on
    PullRequest { state }` (IssueState and PullRequestState). GitHub answers those (relation.ITEM,
    triage's states_query, checked live on 2027-01-01); two different fields, or differing
    arguments, under one key it refuses, and so does this. Under parents of mutually exclusive
    types graphql-core names only the types' conflict, not the fields', so the fields are read from
    the nodes the refusal names, each key's at every depth: `... on Issue { x: title } ... on
    PullRequest { x: number }` is refused"""
    if SHAPE not in error.message or any(reason in error.message for reason in OTHER_REASONS):
        return False
    asked: dict[str, set[tuple[str, tuple[str, ...]]]] = {}
    for node in error.nodes or ():
        if not isinstance(node, FieldNode):
            return False
        arguments = tuple(sorted(print_ast(argument) for argument in node.arguments or ()))
        asked.setdefault((node.alias or node.name).value, set()).add((node.name.value, arguments))
    return bool(asked) and all(len(fields) == 1 for fields in asked.values())


SHAPE = "they return conflicting types"
OTHER_REASONS = ("are different fields", "differing arguments")


def problems(document: str, against: GraphQLSchema | None = None) -> list[str]:
    """What GitHub's schema refuses in one GraphQL document as sent: its syntax, its fields and
    arguments, and its variables' declared types against where they are used; none when it is
    valid"""
    try:
        parsed = parse(document)
    except GraphQLError as error:
        return [error.message]
    return [e.message for e in validate(against or schema(), parsed) if not accepted(e)]


def refresh(fetch: Sequence[str] = ("gh", "api", SOURCE, "--hostname", "docs.github.com", "--method", "GET")) -> None:
    """Fetch the public schema and save it with its header line (the refresh command above)"""
    text = subprocess.run(list(fetch), check=True, capture_output=True, text=True).stdout
    build_schema(text)  # fail fast on a download that isn't a schema
    SAVED.write_text(header(dt.datetime.now(dt.UTC).date()) + text, encoding="utf-8")


if __name__ == "__main__":
    refresh()
    sys.exit(0)
