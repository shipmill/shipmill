"""The reads of the goal rows (S-106-5): which release horizons are tagged, and which overdue goals the
App's reviews name.

Lifted from `state/intake.py` (spec 169, slice 15), which imports each name back.
"""

import json
from typing import Any

from shipmill.domain.items.goal_state_rows import GoalRow, goal_rows
from shipmill.domain.items.intake_text import by_login
from shipmill.domain.items.plan_rows import Goal, PlanRow
from shipmill.domain.items.project_rows import ProjectRow
from shipmill.domain.marks import plan_marks
from shipmill.forge.graphql_pages import Runner
from shipmill.forge.intake_queries import GOAL_REVIEWS
from shipmill.forge.intake_runs import paged, repository, split_repo


def release_tagged(repo: str, releases: list[str], run: Runner) -> set[str]:
    """S-106-5: the release horizons with a tag of that version on the forge, `X.Y.Z` or
    `vX.Y.Z` (a stable version, no pre-release), read with one query for them all"""
    if not releases:
        return set()
    owner, name = split_repo(repo)
    parts = []
    for i, release in enumerate(releases):
        bare = release.removeprefix("v")
        refs = (f"refs/tags/{bare}", f"refs/tags/v{bare}")
        parts += [f"t{i}a: ref(qualifiedName: {json.dumps(refs[0])}) {{ name }}"]
        parts += [f"t{i}b: ref(qualifiedName: {json.dumps(refs[1])}) {{ name }}"]
    query = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { " + " ".join(parts)
    data = repository(run, query + " } }", {"owner": owner, "name": name})
    return {r for i, r in enumerate(releases) if data.get(f"t{i}a") or data.get(f"t{i}b")}


def reviewed(repo: str, bot_login: str | None, run: Runner) -> set[tuple[str, str]]:
    """S-106-5: each (goal, horizon) a goal-review issue the --bot-login opened with the
    goal-overdue pair names (spec 160): the date, or `release` for the next release (the pair
    names no version, so one review answers whichever release horizon the goal has); anyone
    else's counts for nothing"""
    owner, name = split_repo(repo)
    issues, _ = paged(run, GOAL_REVIEWS, {"owner": owner, "name": name}, "issues")
    found: set[tuple[str, str]] = set()
    for issue in issues:
        marker = plan_marks.overdue(issue.get("body") or "") if by_login(issue, bot_login) else None
        if marker is not None:
            found.add((marker.goal, marker.horizon))
    return found


def goal_state_rows(
    repo: str,
    direction: list[Goal],
    planned: list[PlanRow],
    heads: list[ProjectRow],
    open_issues: list[dict[str, Any]],
    bot_login: str | None,
    checked: set[str],
    run: Runner,
    triggers: bool = True,
) -> list[GoalRow]:
    """--goals' rows: goal_rows on the release tags and the goal reviews, read for them. A goal's
    own state reads its triggers' rows, so without triggers (--no-goal-triggers, #1866) the
    goal proposals' rows alone, with no read"""
    if not triggers:
        return goal_rows([], planned, heads, open_issues, bot_login, set(), set())
    releases = sorted({g.by for g in direction if g.kind == "goal" and g.by is not None and g.past is None})
    tagged = release_tagged(repo, releases, run)
    reviews = reviewed(repo, bot_login, run)
    return goal_rows(direction, planned, heads, open_issues, bot_login, tagged, reviews, frozenset(checked))
