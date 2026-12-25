"""#3486: a deleted issue asked for by an `a<N>` alias drops out of the triage read instead of failing
it, and the watch reads every open pull request, or refuses a list that may be cut"""

import datetime as dt
import json
import re
import subprocess
from collections.abc import Callable
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.forge import triage_answers, triage_reads, watch_reads
from shipmill.forge.graphql_pages import Runner, Variables

from . import threads

REPO = "o/r"
BOT = "shipmill-o[bot]"
SINCE = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
REACTED: dict[str, Any] = {"reactions": {"nodes": []}}
NO_PAGE = {"hasNextPage": False, "hasPreviousPage": False, "startCursor": None, "endCursor": None}


def gh(repository: dict[str, Any], *errors: dict[str, Any]) -> Runner:
    """The triage read's runner over a gh that prints that repository, exiting 1 when it holds errors"""
    printed = json.dumps({"data": {"repository": repository}, "errors": list(errors)})

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1 if errors else 0, printed, "gh: Could not resolve to an Issue")

    def run(query: str, variables: Variables) -> dict[str, Any]:
        return triage_answers.gh_graphql(query, variables, execute)

    return run


def error(alias: str, kind: str = "NOT_FOUND") -> dict[str, Any]:
    return {"type": kind, "path": ["repository", alias], "message": "Could not resolve to an Issue"}


def test_3486_a_deleted_candidate_drops_out_of_the_reactions_read() -> None:
    run = gh({"a7": REACTED, "a9": None}, error("a9"))
    assert triage_reads.accepted_reads(run, ("o", "r"), [7, 9], True) == {7: REACTED}


def test_3486_a_deleted_held_issue_reads_as_null_in_a_patched_read() -> None:
    inputs = {name: {"pageInfo": NO_PAGE, "nodes": []} for name in ("tags", "milestones", "changed", "pulls")}
    run = gh({**inputs, "a7": REACTED, "a9": None}, error("a9"))
    answer = triage_reads.patch_inputs(run, REPO, SINCE, [7, 9], lambda _tag: True)
    assert (answer["a7"], answer["a9"]) == (REACTED, None)


@pytest.mark.parametrize("found", [error("a9", "FORBIDDEN"), error("tags")], ids=["another error", "another alias"])
def test_3486_any_other_error_still_fails_the_read(found: dict[str, Any]) -> None:
    with pytest.raises(ShipmillError):
        triage_reads.accepted_reads(gh({"a7": REACTED, "a9": None}, found), ("o", "r"), [7, 9], True)


def pulls(count: int, asked: list[list[str]]) -> Callable[[list[str]], str]:
    """gh over a repository with count open pull requests: a list cut at its -L, and each one's texts"""
    thread = threads.with_readings({"comments": {"pageInfo": NO_PAGE, "nodes": []}}, BOT)
    texts = {"body": "", "author": {"__typename": "User", "login": "amy"}, "authorAssociation": "OWNER", **thread}

    def read(cmd: list[str]) -> str:
        asked.append(cmd)
        if cmd[1:3] == ["pr", "list"]:
            return json.dumps([{"number": n} for n in range(1, count + 1)][: int(cmd[cmd.index("-L") + 1])])
        numbers = re.findall(r"pullRequest\(number: (\d+)\)", " ".join(cmd))
        return json.dumps({"data": {"repository": {f"n{n}": {"number": int(n), **texts} for n in numbers}}})

    return read


def test_3486_the_watch_reads_every_open_pull_request() -> None:
    found = watch_reads.listed_prs(pulls(130, []), REPO, BOT, False)
    assert [pr["number"] for pr in found] == list(range(1, 131))


def test_3486_a_list_of_open_pull_requests_that_may_be_cut_is_refused() -> None:
    asked: list[list[str]] = []
    with pytest.raises(WatchRefused, match=r"o/r has 1000\+ open pull requests"):
        watch_reads.listed_prs(pulls(1001, asked), REPO, BOT, False)
    assert len(asked) == 1  # refused before any of their texts is read
