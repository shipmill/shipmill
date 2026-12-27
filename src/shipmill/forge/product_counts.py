"""What a product's other repos hold (specs 101 and 106), read through `shipmill gh --product`: the open
opportunities, the active projects and the open plans.

Lifted from `state/intake.py` (spec 169, slice 15).
"""

import json
from collections.abc import Mapping
from functools import partial
from typing import Any, Protocol

from shipmill.domain.items.intake_text import fail
from shipmill.domain.items.item_rules import PROJECT_LABEL
from shipmill.domain.items.label_registry import GOAL_PLAN as PLAN_LABEL
from shipmill.domain.items.project_rows import Outcomes, Product, ProjectRow, Projects, is_head, project_row
from shipmill.forge.intake_queries import COUNT_FIELDS, OPEN_PLAN_ISSUES, PRODUCT_HEADS
from shipmill.forge.intake_runs import split_repo
from shipmill.forge.project_reads import work_in_full
from shipmill.forge.whole_reads import to_end


class Unreadable(Exception):
    """A `shipmill gh --product` read that failed, its message naming the step and the repo"""


class ProductReads(Protocol):
    """Runs one GraphQL query through `shipmill gh --product <via>` and gives its data; a read that
    fails raises Unreadable naming the step"""

    def graphql(self, via: str, query: str, variables: dict[str, str], step: str) -> dict[str, Any]: ...


def count_query(repos: list[str]) -> str:
    """One query that counts each repo's open issues labelled $label"""
    parts = []
    for i, repo in enumerate(repos):
        owner, name = split_repo(repo)
        where = f"owner: {json.dumps(owner)}, name: {json.dumps(name)}"
        parts.append(f"r{i}: repository({where}) {{ issues(labels: [$label], states: OPEN) {{ totalCount }} }}")
    return "query($label: String!) { " + " ".join(parts) + " }"


def outcomes_in_flight(product: Product, local_open: int, label: str, gh: ProductReads) -> Outcomes | None:
    """The product's open opportunities (spec 101): the checkout's own, local_open, as fetch read
    them, and every other repo's, counted with one `shipmill gh --product` per owner, its repo the
    home when the owner's repos include it, else the owner's first. Open is all that counts:
    OPPORTUNITY_OPEN, ACCEPTED, and HANDED_OFF, an expedite or fixed-date one like any other.
    None without a limit, and then nothing is read"""
    if product.limit is None:
        return None
    owners: dict[str, list[str]] = {}
    for repo in product.repos[1:]:
        owners.setdefault(repo.partition("/")[0].lower(), []).append(repo)
    total = local_open
    for group in owners.values():
        via = next((r for r in group if r.lower() == product.home.lower()), group[0])
        step = f"counting the open opportunities of {', '.join(group)}"
        try:
            data = gh.graphql(via, count_query(group), {"label": label}, step)
        except Unreadable as failed:
            fail(str(failed))
        for i, repo in enumerate(group):
            count = ((data.get(f"r{i}") or {}).get("issues") or {}).get("totalCount")
            if not isinstance(count, int) or isinstance(count, bool):
                fail(f"{step}: GitHub returned no open issue count for {repo}")
            total += count
    return Outcomes(product.home, product.limit, total)


def heads_query(repos: list[str]) -> str:
    """One query that reads each repo's open heads, as fetch_projects reads them"""
    parts = []
    for i, repo in enumerate(repos):
        owner, name = split_repo(repo)
        where = f"owner: {json.dumps(owner)}, name: {json.dumps(name)}"
        connection = f'issues(labels: ["{PROJECT_LABEL}"], states: OPEN, first: {PRODUCT_HEADS})'
        parts.append(f"r{i}: repository({where}) {{ {connection} {{ totalCount nodes {{ {COUNT_FIELDS} }} }} }}")
    return "query { " + " ".join(parts) + " }"


def head_page(gh: ProductReads, via: str, repo: str, step: str, query: str, cursor: str) -> dict[str, Any]:
    """The repository a follow-up query on one head of repo reads at cursor (#3738, work_in_full)"""
    owner, name = split_repo(repo)
    try:
        data = gh.graphql(via, query, {"owner": owner, "name": name, "cursor": cursor}, step)
    except Unreadable as failed:
        fail(str(failed))
    return data.get("repository") or {}


def projects_active(
    product: Product,
    local: list[ProjectRow],
    gh: ProductReads,
    bot_login: str | None,
    seen: dict[str, list[ProjectRow]] | None = None,
) -> Projects | None:
    """S-106-28: the product's heads reading active or in focus: the checkout's own, local, and
    every other repo's, read with one `shipmill gh --product` per owner (its repo the home when
    the owner's repos include it, else the owner's first) and read as fetch_projects reads them, a head's
    linked pull requests past the first page by a query more on that head (#3738).
    A read that fails exits 2 naming the repos, never counted as empty. None without a limit,
    and then nothing is read. seen, when given, gets each other repo's heads (spec 106's start
    order reads them)"""
    if product.limit is None:
        return None
    owners: dict[str, list[str]] = {}
    for repo in product.repos[1:]:
        owners.setdefault(repo.partition("/")[0].lower(), []).append(repo)
    total = sum(1 for r in local if r.counted)
    for group in owners.values():
        via = next((r for r in group if r.lower() == product.home.lower()), group[0])
        step = f"counting the active projects of {', '.join(group)}"
        try:
            data = gh.graphql(via, heads_query(group), {}, step)
        except Unreadable as failed:
            fail(str(failed))
        for i, repo in enumerate(group):
            issues = (data.get(f"r{i}") or {}).get("issues")
            if not isinstance(issues, dict) or not isinstance(issues.get("totalCount"), int):
                fail(f"{step}: GitHub returned no open heads for {repo}")
            if issues["totalCount"] > len(issues.get("nodes") or []):
                fail(f"{step}: {repo} has {issues['totalCount']} open heads, more than intake_state.py reads")
            for head in issues.get("nodes") or []:
                if is_head(head, bot_login):  # an issue that is no head costs no follow-up query
                    work_in_full(head, repo, partial(head_page, gh, via, repo, step))
                read = project_row(head, bot_login)
                if read is not None and seen is not None:
                    seen.setdefault(repo, []).append(read)
                if read is not None and read.counted:
                    total += 1
    return Projects(product.home, product.limit, total)


def open_plans_page(gh: ProductReads, repo: str, base: Mapping[str, str], cursor: str | None) -> dict[str, Any]:
    """One page of a repo's open plan issues, the first without a cursor"""
    step = f"reading the open plans of {repo}"
    try:
        data = gh.graphql(repo, OPEN_PLAN_ISSUES, {**base, **({"cursor": cursor} if cursor else {})}, step)
    except Unreadable as failed:
        fail(str(failed))
    issues = (data.get("repository") or {}).get("issues")
    if not isinstance(issues, dict):
        fail(f"{step}: GitHub returned no issues for {repo}")
    return issues


def product_plan_issues(
    product: Product, here: list[dict[str, Any]], gh: ProductReads
) -> dict[str, list[dict[str, Any]]]:
    """The open plan issues of every repo of the product: the checkout's own, here, and every
    other repo's through `shipmill gh --product`, a query a page; a read that fails exits 2
    naming the repo"""
    found = {product.repos[0]: here}
    for repo in product.repos[1:]:
        owner, name = split_repo(repo)
        page = partial(open_plans_page, gh, repo, {"owner": owner, "name": name, "label": PLAN_LABEL})
        found[repo] = to_end(page(None), page, f"open plans of {repo}")
    return found
