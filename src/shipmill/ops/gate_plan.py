"""The merge gate's check of a plan against its issues' verdicts (#1767): its `Serves:` names one of the
goals each verdict serves"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from shipmill.domain.gate.merge_verdict import moment
from shipmill.domain.items.pull_plan import served
from shipmill.domain.marks import verdicts
from shipmill.domain.measures.thread_answers import trusted
from shipmill.ops.gate_reason import Reason
from shipmill.ops.gate_thread import comments_of
from shipmill.ops.refusal import Code

SERVES_MISSED = "`Serves:` names {serves}, but the triage verdict on #{issue} serves {goals}: name one of its goals"


def verdict_goals(
    node: Mapping[str, Any] | None, issue: int, opened: datetime, bot_login: str | None
) -> tuple[str, ...]:
    """The goals the issue's newest trusted verdict serves, given before the pull request opened, as its
    allowed files are; none for a verdict naming no goal (a bug fix) or a number that is no issue"""
    if node is None or node.get("__typename") != "Issue":
        return ()
    bots = frozenset({bot_login} if bot_login else ())
    found = [
        read
        for c in comments_of(node, f"#{issue}")[0]
        if (read := verdicts.read(c["body"], verdicts.REPO)) is not None
        and trusted(c, bots)
        and moment(c["createdAt"], f"a comment of #{issue}'s createdAt") < opened
    ]
    return tuple(goal.goal for goal in found[-1].serves) if found else ()


def serves_missed(
    serves: str | None,
    nodes: Mapping[int, Mapping[str, Any] | None],
    opened: datetime,
    bot_login: str | None,
    ids: frozenset[str],
) -> tuple[Reason, ...]:
    """A refusal for each named issue, its thread in nodes, whose verdict's goals the direction still lists
    (ids) and serves, the plan's own line, names none of; none for a plan `plan_problems` refuses for its `Serves:`"""
    if serves is None:
        return ()
    found = []
    for issue, node in nodes.items():
        goals = [goal for goal in verdict_goals(node, issue, opened, bot_login) if goal in ids]
        if goals and not {*served(serves)}.intersection(goals):
            missed = SERVES_MISSED.format(serves=serves, issue=issue, goals=", ".join(goals))
            found.append(Reason(Code.SERVES_OTHER_GOAL, missed))
    return tuple(found)
