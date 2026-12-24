"""Where an accepted plan's filing stands on GitHub (specs 028, 096, 097 and 106), the accepted plans'
reads made beside each other (#1995).

Lifted from `state/intake.py` (spec 169, slice 15), which imports each name back.
"""

import datetime as dt
from collections.abc import Callable
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import EXISTING_REF, OPPORTUNITY_ITEM
from shipmill.domain.items import item_text
from shipmill.domain.items.goal_state_rows import GOAL_PROPOSAL_LABEL
from shipmill.domain.items.intake_text import IntakeStopped, fail
from shipmill.domain.items.item_rules import PROJECT_LABEL
from shipmill.domain.items.item_text import UTC
from shipmill.domain.items.plan_answers import HoldReader, is_plan, newest_plans
from shipmill.domain.items.plan_rows import FilingReader, PlanRow, plan_rows_read, plan_state
from shipmill.domain.reference import ItemRef
from shipmill.forge.goal_plan import filed_plan
from shipmill.forge.graphql_pages import Runner
from shipmill.forge.intake_queries import PARENT_FIELDS
from shipmill.forge.intake_runs import repository, split_repo

# How a closed item closed, as a plan's PLAN_DONE note names it (spec 097)
CLOSED_AS = {"COMPLETED": "completed", "NOT_PLANNED": "not planned", "DUPLICATE": "duplicate"}
FILED_KINDS = ("feature", "fix")


# Makes the pool the filing reads run on, given how many run at once
type Pools = Callable[[int], Executor]


def plan_issue_rows(
    plan_issues: list[dict[str, Any]],
    *,
    bot_login: str | None,
    filing: FilingReader,
    maintainers: frozenset[str] = frozenset(),
    holds: HoldReader | None = None,
    now: dt.datetime | None = None,
    plan_reads: int = 1,
    pools: Pools = ThreadPoolExecutor,
) -> list[PlanRow]:
    """Each plan issue's row, in plan_issues' order. With plan_reads above 1 (#1995), the
    accepted plans' filing reads start at once, up to plan_reads beside each other, and the
    rows are still built one after another, each taking its plan's read (filings_ahead) from a pool pools makes"""
    when = now or dt.datetime.now(UTC)
    newest = {issue["number"] for issue in newest_plans(plan_issues, bot_login).values()}
    ahead = filings_ahead(plan_issues, newest, bot_login=bot_login, maintainers=maintainers) if plan_reads > 1 else []

    def rows_read(reader: FilingReader) -> list[PlanRow]:
        return plan_rows_read(
            plan_issues,
            newest,
            bot_login=bot_login,
            filing=reader,
            maintainers=maintainers,
            holds=holds,
            now=when,
        )

    if len(ahead) < 2:
        return rows_read(filing)
    pool = pools(min(plan_reads, len(ahead)))
    try:
        return rows_read(Prefiled(filing, ahead, pool))
    finally:  # a failed run's reads still running finish unseen; those not started never start
        pool.shutdown(wait=True, cancel_futures=True)


class _AtFiling(Exception):
    """filings_ahead's stop at a plan's filing read, with the arguments plan_state reads it with"""

    def __init__(self, issue: dict[str, Any], plan: Any) -> None:
        super().__init__(issue["number"])
        self.issue = issue
        self.plan = plan


class _AtHold(Exception):
    """filings_ahead's stop at a held plan: its hold is read in the serial pass alone"""


def filings_ahead(
    plan_issues: list[dict[str, Any]],
    newest: set[Any],
    *,
    bot_login: str | None,
    maintainers: frozenset[str],
) -> list[tuple[dict[str, Any], Any]]:
    """#1995: the accepted plans whose filing plan_state reads, each with its arguments, in the
    order plan_state reads them. plan_state reads nothing but the filing and the hold, so it is
    run up to the filing, a hold stopping it unread. A plan plan_state fails on ends the list,
    its error dropped: the serial pass fails there with it, and reads no plan after it"""
    found: list[tuple[dict[str, Any], Any]] = []

    def at_filing(issue: dict[str, Any], plan: Any) -> tuple[str, str]:
        raise _AtFiling(issue, plan)

    def at_hold(hold: Any) -> Any:
        raise _AtHold()

    def state(issue: dict[str, Any]) -> None:
        plan_state(
            issue,
            bot_login=bot_login,
            filing=at_filing,
            maintainers=maintainers,
            newest=issue["number"] in newest,
            holds=at_hold,
        )

    for issue in plan_issues:
        if not is_plan(issue, bot_login):
            continue
        try:
            state(issue)
        except _AtFiling as stop:
            found.append((stop.issue, stop.plan))
        except _AtHold:
            continue
        except IntakeStopped:
            break
    return found


class Prefiled:
    """A filing reader whose reads filings_ahead found start at once on pool (#1995), each in a
    worker that runs the filing reader. The serial pass's call for a plan takes its read: it
    returns the answer or raises what the read raised, as the read would have in the serial run,
    so the first failure in the plans' order stops the run with its own message and no other's.
    A call whose plan wasn't read ahead reads it then"""

    def __init__(self, filing: FilingReader, ahead: list[tuple[dict[str, Any], Any]], pool: Executor) -> None:
        self.filing = filing
        self.started: dict[Any, tuple[Any, Future[tuple[str, str]]]] = {}
        for issue, plan in ahead:
            self.started[issue["number"]] = (plan, pool.submit(self.filing, issue, plan))

    def __call__(self, issue: dict[str, Any], plan: Any) -> tuple[str, str]:
        found = self.started.pop(issue["number"], None)
        if found is None or found[0] != plan:
            return self.filing(issue, plan)
        return found[1].result()


def existing_milestones(run: Runner, owner: str, name: str, numbers: list[int]) -> dict[int, str | None]:
    """The milestone title of each issue of this repo, 50 to a query"""
    found: dict[int, str | None] = {}
    for start in range(0, len(numbers), 50):
        chunk = numbers[start : start + 50]
        parts = " ".join(f"e{n}: issue(number: {n}) {{ milestone {{ title }} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = repository(run, query, {"owner": owner, "name": name})
        for n in chunk:
            node = data.get(f"e{n}")
            if node is None:
                fail(f"no issue #{n} in {owner}/{name}, which a plan names as an existing item")
            title = (node.get("milestone") or {}).get("title")
            found[n] = None if title is None else str(title)
    return found


def closed_proposal(parent: dict[str, Any], bot_login: str | None) -> bool:
    """#2300: a parent read by existing_parents that is a CLOSED issue labelled goal-proposal,
    opened by an OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-16): its goal landed, so
    an accepted plan's item still under it moves under the plan (refining D-114)"""
    if parent.get("state") != "CLOSED" or not item_text.by_trusted(parent, bot_login):
        return False
    found = parent.get("labels") or {}
    if (found.get("pageInfo") or {}).get("hasNextPage"):
        fail(f"bad input: issue #{parent.get('number')} has more than 100 labels, which intake_state.py does not page")
    return GOAL_PROPOSAL_LABEL in {str(n.get("name")) for n in found.get("nodes") or []}


def existing_parents(
    run: Runner, owner: str, name: str, numbers: list[int], bot_login: str | None = None
) -> dict[int, tuple[str, int, bool] | None]:
    """The parent of each issue of this repo, as (owner/name in lower case, number, whether it
    is a closed goal proposal of this repo by a trusted author, #2300), or None with none, 50 to
    a query (D-114)"""
    found: dict[int, tuple[str, int, bool] | None] = {}
    here = f"{owner}/{name}".lower()
    for start in range(0, len(numbers), 50):
        chunk = numbers[start : start + 50]
        parts = " ".join(f"p{n}: issue(number: {n}) {{ parent {{ {PARENT_FIELDS} }} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = repository(run, query, {"owner": owner, "name": name})
        for n in chunk:
            node = data.get(f"p{n}")
            if node is None:
                fail(f"no issue #{n} in {owner}/{name}, which a plan names as an existing item")
            parent = node.get("parent")
            if parent is None:
                found[n] = None
                continue
            repo = str((parent.get("repository") or {}).get("nameWithOwner") or "")
            if not repo or not isinstance(parent.get("number"), int):
                fail(f"#{n} in {owner}/{name} has a parent with no repository or number")
            moved = repo.lower() == here and closed_proposal(parent, bot_login)
            found[n] = (repo.lower(), int(parent["number"]), moved)
    return found


def closed_states(run: Runner, owner: str, name: str, numbers: list[int]) -> dict[int, str | None]:
    """How each issue of this repo closed, 50 to a query (spec 097): `completed`, `not
    planned`, `duplicate`, or `closed` with no reason given; None while it is open"""
    found: dict[int, str | None] = {}
    for start in range(0, len(numbers), 50):
        chunk = numbers[start : start + 50]
        parts = " ".join(f"s{n}: issue(number: {n}) {{ state stateReason }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = repository(run, query, {"owner": owner, "name": name})
        for n in chunk:
            node = data.get(f"s{n}")
            if node is None:
                fail(f"no issue #{n} in {owner}/{name}, which a plan's item names")
            reason = str(node.get("stateReason") or "")
            found[n] = None if node.get("state") != "CLOSED" else CLOSED_AS.get(reason, "closed")
    return found


def gh_filing(
    repo: str, bot_login: str | None, run: Runner, opportunities: dict[int, set[str]] | None = None
) -> FilingReader:
    """The default filing reader: the plan's items (goal_plan.filed_plan), and the existing items' milestones and
    parents (D-114); once the plan reads filed, how its items' issues closed (spec 097). A
    feature item whose text starts `#N`, N an opportunity of this repo (opportunities, by its
    labels), files no issue (S-106-23): the opportunity is its carrier, linked as the plan's
    sub-issue and labelled `project`, the note naming one not yet labelled"""
    owner, name = split_repo(repo)
    opportunities = opportunities or {}

    def opportunity(item: Any) -> int | None:
        named = OPPORTUNITY_ITEM.match(item.text) if item.kind == "feature" else None
        return int(named.group(1)) if named is not None and int(named.group(1)) in opportunities else None

    def read(issue: dict[str, Any], kept: tuple[str, ...]) -> tuple[str, str]:
        # the Work items' kinds, texts and Milestone, which filing acts on, from the body as a
        # writer reads it (spec 160 section 4); a body `script plans check` refuses stops the read
        try:
            # G-15: a dropped item and one an opportunity carries are never filed, so never looked for
            found = filed_plan(
                ItemRef(f"{owner}/{name}", issue["number"]),
                bot_login,
                run,
                wanted=lambda item: item.id in kept and opportunity(item) is None,
            )
        except IntakeStopped:  # gh's own failure, as its runner gave it
            raise
        except ShipmillError as exc:
            fail(str(exc))
        plan = found.plan
        filed = [(item, carrier) for item, carrier in found.items if item.id in kept]  # spec 096: the kept alone
        unfiled = [
            item.id
            for item, carrier in filed
            if item.kind in FILED_KINDS and carrier is None and opportunity(item) is None
        ]
        carried = [carrier for item, carrier in filed if item.kind in FILED_KINDS and carrier is not None]
        # each item's issue of this repo, in Work order: a filed item's carrier, an existing item here
        work: list[tuple[str, int]] = []
        here: list[int] = []
        unlabelled: list[int] = []
        for item, carrier in filed:
            named = opportunity(item) if carrier is None else None
            if named is not None:  # S-106-23: the opportunity is the item's head
                here.append(named)
                work.append((item.id, named))
                if PROJECT_LABEL not in opportunities[named]:
                    unlabelled.append(named)
                continue
            if item.kind in FILED_KINDS and carrier is not None:
                work.append((item.id, carrier.number))
            ref = EXISTING_REF.match(item.text) if item.kind == "existing" else None
            if ref is None:
                continue
            ref_repo = (ref.group(1) or owner, ref.group(2) or name)
            if (ref_repo[0].lower(), ref_repo[1].lower()) == (owner.lower(), name.lower()):  # another repo's: unread
                here.append(int(ref.group(3)))
                work.append((item.id, int(ref.group(3))))
        outside: list[int] = []
        if plan.milestone is not None:
            outside += [c.number for c in carried if c.milestone != plan.milestone]
            titles = existing_milestones(run, owner, name, sorted(set(here)))
            outside += [n for n in sorted(set(here)) if titles[n] != plan.milestone]
        # D-114: each existing item of this repo becomes the plan's sub-issue, open or closed; one
        # with another parent is named and holds nothing, as GitHub gives an issue one parent;
        # one still under its closed goal proposal is owed, moved under the plan (#2300)
        parents = existing_parents(run, owner, name, sorted(set(here)), bot_login) if here else {}
        ours = (f"{owner}/{name}".lower(), int(issue["number"]))
        # a filed item opened and not yet linked (a pass cut off before its link, or a link that
        # exited 2) is filed: linked, never filed again
        unlinked = sorted({c.number for c in carried if not c.linked} | {n for n, p in parents.items() if p is None})
        others = {n: parent for n, parent in parents.items() if parent is not None and parent[:2] != ours}
        elsewhere = [n for n, parent in others.items() if not parent[2]]
        moves: dict[int, list[int]] = {}
        for n, parent in others.items():
            if parent[2]:
                moves.setdefault(parent[1], []).append(n)
        notes = []
        if unfiled:
            notes.append(f"not filed: {', '.join(unfiled)}")
        if outside:
            notes.append(f"not in milestone {plan.milestone}: {', '.join(f'#{n}' for n in sorted(set(outside)))}")
        if unlinked:
            notes.append(f"not linked: {', '.join(f'#{n}' for n in unlinked)}")
        for proposal, moved in sorted(moves.items()):
            notes.append(f"move from #{proposal}: {', '.join(f'#{n}' for n in moved)}")
        if unlabelled:
            notes.append(f"not labelled project: {', '.join(f'#{n}' for n in unlabelled)}")
        other = f"another parent: {', '.join(f'#{n}' for n in elsewhere)}" if elsewhere else ""
        if notes:
            return "PLAN_ACCEPTED", "; ".join([*notes, other] if other else notes)
        closed = closed_states(run, owner, name, sorted({n for _, n in work}))
        if all(closed[n] is not None for _, n in work):
            listed = ", ".join(f"{ident} #{n} {closed[n]}" for ident, n in work)
            return "PLAN_DONE", f"work closed: {listed}" if listed else "work closed: no item of this repository"
        filed_note = f"filed: {', '.join(f'#{c.number}' for c in carried)}" if carried else "nothing to file"
        return "PLAN_FILED", "; ".join([filed_note, other] if other else [filed_note])

    return read
