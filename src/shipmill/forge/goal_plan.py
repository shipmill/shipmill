"""A goal's plan issue and the issues filed for its Work items (spec 028), read from GitHub. An
item's issue is the plan's sub-issue whose body opens with the item's plan-item pair: GitHub's
relation, never a search (D10). A feature or fix item no sub-issue carries is then looked for among
the repo's issues labelled `project`: one opened by a trusted author after the plan and carrying the
pair was filed and not linked"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import goal_plan
from shipmill.domain.items.goal_plan import GoalPlan, PlanItem, WorkKind
from shipmill.domain.items.item_text import by_trusted
from shipmill.domain.marks import plan_marks
from shipmill.domain.measures.measured import Node
from shipmill.domain.reference import ItemRef
from shipmill.forge import gh_call
from shipmill.forge.graphql_pages import PAGE_INFO, ResourceLimitsExceeded, Runner, gh_graphql, pages, repository

_NODE = "number body milestone { title } author { __typename login } authorAssociation"

PLAN_QUERY = f"""
query($owner: String!, $name: String!, $number: Int!) {{
  repository(owner: $owner, name: $name) {{
    issue(number: $number) {{
      number body
      planItems: subIssues(first: 100) {{
        pageInfo {{ hasNextPage }} nodes {{ {_NODE} repository {{ nameWithOwner }} }}
      }}
    }}
  }}
}}
"""

FILED_LABEL = "project"
"""The label every filed feature and fix item is opened with (spec 106: a project's head)"""

FILED_QUERY = f"""
query($owner: String!, $name: String!, $size: Int!, $cursor: String) {{
  repository(owner: $owner, name: $name) {{
    filedItems: issues(labels: ["{FILED_LABEL}"], states: [OPEN, CLOSED], first: $size, after: $cursor,
        orderBy: {{ field: CREATED_AT, direction: DESC }}) {{
      {PAGE_INFO} nodes {{ {_NODE} }}
    }}
  }}
}}
"""
FILED_PAGE = 100

ask: Runner = partial(gh_graphql, run=gh_call.run)
"""The default runner: a session waits on this read, so it goes at no report's priority"""


@dataclass(frozen=True, slots=True)
class Carrier:
    """The issue carrying an item's plan-item pair, and the milestone it is in: the plan's sub-issue,
    or, not linked, an issue of the plan's repo labelled `project` (a pass cut off between opening it
    and linking it, or a link that exited 2), which the pass links and never files again"""

    number: int
    milestone: str | None
    linked: bool = True


@dataclass(frozen=True, slots=True)
class FiledPlan:
    """A plan and, in its Work order, each item with the issue carrying it, None for none"""

    plan: GoalPlan
    items: tuple[tuple[PlanItem, Carrier | None], ...]


def filed_plan(
    ref: ItemRef, bot_login: str | None, run: Runner = ask, wanted: Callable[[PlanItem], bool] | None = None
) -> FiledPlan:
    """The plan of issue ref with each item's carrier. The goal isn't checked against the direction
    here. A pair counts only on an issue by an author D-16 trusts or the bot_login (D-29); of two
    issues carrying one item, the older is the item's, a linked one before any unlinked. With wanted, an item it refuses
    (one a partial accept dropped, or one an opportunity carries) is never looked for among the
    `project` issues, so a plan with no item left to find reads none of them (#2991)"""
    owner, name = ref.repo.split("/")
    try:
        issue = repository(run, PLAN_QUERY, {"owner": owner, "name": name, "number": ref.number}).get("issue")
    except ResourceLimitsExceeded:
        raise ShipmillError(f"GitHub's resource limits rejected the read of {ref} and its sub-issues") from None
    if issue is None:
        raise ShipmillError(f"no issue {ref}")
    plan, problems = goal_plan.read(issue.get("body") or "")
    if plan is None:
        raise ShipmillError("\n".join(f"{ref}:{problem.line}: {problem.rule}" for problem in problems))
    subs = issue["planItems"]
    if subs["pageInfo"]["hasNextPage"]:
        raise ShipmillError(f"{ref} has more than 100 sub-issues, which this read does not page")
    here = [n for n in subs["nodes"] if n and _repo_of(n).casefold() == ref.repo.casefold()]
    carriers = _carriers(ref, here, bot_login, linked=True)
    unfiled = {
        item.id
        for item in plan.items
        if item.kind is not WorkKind.EXISTING and item.id not in carriers and (wanted is None or wanted(item))
    }
    if unfiled:
        unlinked = _carriers(ref, _labelled(ref, run), bot_login, linked=False)
        carriers |= {work: carrier for work, carrier in unlinked.items() if work in unfiled}
    return FiledPlan(plan, tuple((item, carriers.get(item.id)) for item in plan.items))


def _repo_of(node: Node) -> str:
    return str((node.get("repository") or {}).get("nameWithOwner") or "")


def _carriers(ref: ItemRef, nodes: Iterable[Node], bot_login: str | None, *, linked: bool) -> dict[str, Carrier]:
    """The oldest of the issues carrying each item of plan ref, by the item's id"""
    found: dict[str, Carrier] = {}
    for node in sorted(nodes, key=lambda node: int(node["number"]), reverse=True):
        filed = plan_marks.item(node.get("body") or "", ref.repo) if by_trusted(node, bot_login) else None
        if filed is not None and filed.plan == ref:
            milestone = (node.get("milestone") or {}).get("title")
            found[filed.work] = Carrier(node["number"], None if milestone is None else str(milestone), linked)
    return found


def _labelled(ref: ItemRef, run: Runner) -> list[Node]:
    """The repo's issues labelled `project`, open or closed, opened after the plan, as a filed item
    is: newest first, paged until a page reaches the plan"""
    owner, name = ref.repo.split("/")
    found = pages(
        run,
        FILED_QUERY,
        {"owner": owner, "name": name},
        {FILED_QUERY: FILED_PAGE},
        ("filedItems",),
        f"the issues labelled {FILED_LABEL}",
        lambda node: bool(node) and node["number"] <= ref.number,
    )
    return [node for node in found if node and node["number"] > ref.number]
