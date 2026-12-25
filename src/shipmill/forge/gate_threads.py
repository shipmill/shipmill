"""The merge gate's GraphQL reads of a pull request's thread and of the issues it names"""

import json
from collections.abc import Callable
from typing import Any

from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.verdict_inputs import cut_off
from shipmill.forge.gate_gh import api, gh, repository_of

CLOSING_REFS = "closingIssuesReferences(first: 100) { nodes { number repository { nameWithOwner } } }"
# what the answer is read from (spec 055): a pull request's or an issue's creation and its newest
# comments, and a pull request's force-pushes; the github-pr-triage eval cases record this read
THREAD = (
    "createdAt comments(last: 100) { pageInfo { hasPreviousPage } "
    "nodes { databaseId author { __typename login } authorAssociation body createdAt lastEditedAt url } }"
)
FORCE_PUSHES = (
    "timelineItems(last: 100, itemTypes: [HEAD_REF_FORCE_PUSHED_EVENT]) { pageInfo { hasPreviousPage } "
    "nodes { ... on HeadRefForcePushedEvent { createdAt beforeCommit { oid } } } }"
)
# an issue's thread, and its labels: a needs-decision label holds a pull request naming it (#1942)
OPENED_BY = "author { __typename login } authorAssociation"  # who opened the pull request (S-055-7)
# an issue's thread with its body, which may name the spec it builds, and who wrote it (S-122-7)
ISSUE_BODY = f"{THREAD} body lastEditedAt {OPENED_BY} updatedAt"  # updatedAt: the verdict's key (S-159-1)
ISSUE_THREAD = f"{ISSUE_BODY} labels(first: 100) {{ nodes {{ name }} }}"
# Spec 158: the pull request's facts the thread's read takes too, so the item cache gets them in full
PULL_FACT_FIELDS = (
    "number title body lastEditedAt state closedAt updatedAt labels(first: 100) { nodes { name } } headRefOid "
    "baseRefName isDraft mergeStateStatus isCrossRepository assignees(first: 100) { nodes { login } } "
    "commits(last: 1) { nodes { commit { statusCheckRollup { state } } } } repository { nameWithOwner }"
)
# S-159-1: the base branch's head commit and its check rollup, which a stored verdict's key holds
BASE_REF = "baseRef { target { ... on Commit { oid statusCheckRollup { state } } } }"


def pull_field(number: int) -> str:
    """The GraphQL field of pull request number's thread, and its head branch's name (#1943), with
    its closing references (spec 160 E5), its facts (spec 158) and its base branch's head (spec 159)"""
    return (
        f"pullRequest(number: {number}) {{ headRefName {OPENED_BY} {THREAD} {FORCE_PUSHES} {CLOSING_REFS} "
        f"{PULL_FACT_FIELDS} {BASE_REF} }}"
    )


def thread_read(number: int) -> list[str]:
    """`gh api`'s arguments for the GraphQL read of pull request number's thread"""
    query = (
        "query($owner: String!, $repo: String!) { repository(owner: $owner, name: $repo) { "
        f"{pull_field(number)} }} }}"
    )
    return ["graphql", "-F", "owner={owner}", "-F", "repo={repo}", "-f", f"query={query}"]


def pr_thread(number: int, repo: str | None) -> dict[str, Any]:
    """The pull request's thread, one GraphQL read; a gh failure exits 1, a shape the gate can't
    read stops it"""
    cmd, env = api(thread_read(number), repo)
    answer = json.loads(gh(cmd, number, env))
    data = answer.get("data") if isinstance(answer, dict) else None
    found = data.get("repository") if isinstance(data, dict) else None
    node = found.get("pullRequest") if isinstance(found, dict) else None
    if not isinstance(node, dict):
        raise GateError(f"GitHub's GraphQL gave no thread for #{number}: {answer!r}")
    cut_off(number, node)
    return node


def threads_of(
    number: int, repo: str | None, named: Callable[[dict[str, Any]], list[int]]
) -> tuple[dict[str, Any], dict[int, dict[str, Any] | None]]:
    """The pull request's thread and then, in one more GraphQL read, the threads and labels of the issues
    `named` finds in it, which the veto (#1309), the answer (spec 055) and an issue's open question (#1942)
    read; without such an issue, pr_thread's read alone"""
    thread = pr_thread(number, repo)
    numbers = named(thread)
    if not numbers:
        return thread, {}
    return thread, repository_of(numbers, number, repo, ISSUE_THREAD)[1]
