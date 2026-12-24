"""The intake read's calls started early on worker threads (#1979): those that take no other read's
result, each only when the run reads it. Each is taken where the serial run would read it, so a failed
one stops the run there (`intake_runs.Ahead`)"""

import datetime as dt
from dataclasses import dataclass

from shipmill.domain.items.label_registry import GOAL_PLAN
from shipmill.forge.graphql_pages import Variables
from shipmill.forge.intake_queries import (
    ACCEPTED_OPPORTUNITIES,
    OPEN_ISSUES,
    OPEN_PLAN_ISSUES,
    OPPORTUNITIES,
    PLAN_ISSUES,
    PULLS,
)
from shipmill.forge.intake_runs import Ahead, split_repo
from shipmill.forge.project_reads import head_reads

WORKERS = 9
"""The most reads started ahead: a worker each, so none waits for another"""


@dataclass(frozen=True, slots=True)
class Wanted:
    """What a run reads beside the feedback and the opportunities: the heads, the open plans, and the
    goals' own reads, which it makes only when the direction lists a goal"""

    heads: bool
    plans: bool
    goals: bool


def start(reads: Ahead, repo: str, label: str, accepted_label: str, wanted: Wanted, now: dt.datetime) -> None:
    owner, name = split_repo(repo)
    base: Variables = {"owner": owner, "name": name}
    reads.ahead(OPEN_ISSUES, base, "issues")  # #2287: each with its next pages
    reads.ahead(OPPORTUNITIES, {**base, "label": label}, "issues")
    if wanted.heads:
        for _, query, variables in head_reads(owner, name, now):
            reads.ahead(query, variables, "issues")
    if wanted.plans:
        reads.ahead(OPEN_PLAN_ISSUES, {**base, "label": GOAL_PLAN}, "issues")
    if wanted.goals:
        reads.ahead(ACCEPTED_OPPORTUNITIES, {**base, "label": accepted_label}, "issues")
        reads.ahead(PULLS, base, "pullRequests")
        reads.ahead(PLAN_ISSUES, {**base, "label": GOAL_PLAN}, "issues")
