"""The intake read as its old readers still take it, for the watch, the queue and the moves: the rules
of `domain` and the reads of `forge`, imported back under the names they had here, an input one refuses
ending the run, and `shipmill state intake`'s answer as the JSON lines it printed before spec 169
(answered, in_process). The command is `commands/state_intake.py`, whose docstring is its usage.
"""

import contextlib
import datetime as dt
import functools
import io
import json
import subprocess
import sys
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any, NoReturn

from shipmill import plan_rule, script_commands
from shipmill.domain.items import goal_state_rows as goal_rules
from shipmill.domain.items import intake_answers, intake_rows, intake_text, plan_answers, project_rows
from shipmill.domain.items import plan_rows as plan_rules
from shipmill.domain.items.goal_state_rows import GOAL_PROPOSAL_LABEL as GOAL_PROPOSAL_LABEL
from shipmill.domain.items.goal_state_rows import GOAL_REVIEW_LABEL as GOAL_REVIEW_LABEL
from shipmill.domain.items.goal_state_rows import GoalRow as GoalRow
from shipmill.domain.items.goal_state_rows import horizon_of as horizon_of
from shipmill.domain.items.intake_answers import NEW_GOAL as NEW_GOAL
from shipmill.domain.items.intake_answers import option_texts as option_texts
from shipmill.domain.items.intake_answers import plain as plain
from shipmill.domain.items.intake_answers import served_goals as served_goals
from shipmill.domain.items.intake_rows import DECLINE_RECHECK as DECLINE_RECHECK
from shipmill.domain.items.intake_rows import GOAL_GONE as GOAL_GONE
from shipmill.domain.items.intake_rows import PLACED
from shipmill.domain.items.intake_rows import Accepted as Accepted
from shipmill.domain.items.intake_rows import Intake as Intake
from shipmill.domain.items.intake_rows import evidence as evidence
from shipmill.domain.items.intake_text import IntakeStopped as IntakeStopped
from shipmill.domain.items.intake_text import is_question as is_question
from shipmill.domain.items.intake_text import timestamp
from shipmill.domain.items.item_rules import PROJECT_LABEL as PROJECT_LABEL
from shipmill.domain.items.item_rules import is_check as is_check
from shipmill.domain.items.plan_answers import NOTHING as NOTHING
from shipmill.domain.items.plan_answers import HoldMet as HoldMet
from shipmill.domain.items.plan_answers import accept_of as accept_of
from shipmill.domain.items.plan_answers import goal_check_holds as goal_check_holds
from shipmill.domain.items.plan_answers import own_body as own_body
from shipmill.domain.items.plan_answers import plan_goal as plan_goal
from shipmill.domain.items.plan_answers import plan_pair as plan_pair
from shipmill.domain.items.plan_answers import read_hold as read_hold
from shipmill.domain.items.plan_answers import replaced as replaced
from shipmill.domain.items.plan_answers import revisions
from shipmill.domain.items.plan_answers import still_missing as still_missing
from shipmill.domain.items.plan_answers import unmet as unmet
from shipmill.domain.items.plan_rows import PLAN_ACTION as PLAN_ACTION
from shipmill.domain.items.plan_rows import PLAN_ORDER as PLAN_ORDER
from shipmill.domain.items.plan_rows import Goal as Goal
from shipmill.domain.items.plan_rows import PlanRow as PlanRow
from shipmill.domain.items.plan_rows import ProductPlans as ProductPlans
from shipmill.domain.items.plan_rows import plan_serves as plan_serves
from shipmill.domain.items.project_rows import PROJECT_FOCUS_LABEL as PROJECT_FOCUS_LABEL
from shipmill.domain.items.project_rows import PROJECT_HELD_LABEL as PROJECT_HELD_LABEL
from shipmill.domain.items.project_rows import PROJECT_HOLDERS as PROJECT_HOLDERS
from shipmill.domain.items.project_rows import ProjectRow as ProjectRow
from shipmill.domain.items.project_rows import cleanup_note as cleanup_note
from shipmill.forge import (
    goal_reads,
    intake_reads,
    intake_runs,
    plan_filing,
    plan_reads,
    product_counts,
    project_reads,
)
from shipmill.forge.intake_queries import CLOSED_HEADS as CLOSED_HEADS
from shipmill.forge.intake_queries import COMMENTS as COMMENTS
from shipmill.forge.intake_queries import DISCUSSIONS as DISCUSSIONS
from shipmill.forge.intake_queries import ISSUE_FIELDS as ISSUE_FIELDS
from shipmill.forge.intake_queries import ISSUE_PAGE as ISSUE_PAGE
from shipmill.forge.intake_queries import OLDER_COMMENTS as OLDER_COMMENTS
from shipmill.forge.intake_queries import OLDER_PLAN_COMMENTS as OLDER_PLAN_COMMENTS
from shipmill.forge.intake_queries import OPEN_HEADS as OPEN_HEADS
from shipmill.forge.intake_queries import PROJECT_PARTS as PROJECT_PARTS
from shipmill.forge.intake_queries import PROJECT_SUBS as PROJECT_SUBS
from shipmill.forge.intake_queries import TAG_NODES as TAG_NODES
from shipmill.forge.intake_runs import UNREADABLE as UNREADABLE
from shipmill.forge.intake_runs import GhStopped as GhStopped
from shipmill.forge.intake_runs import graphql_answer as graphql_answer
from shipmill.plan_rule import PLAN_ANSWERS as PLAN_ANSWERS
from shipmill.plan_rule import Answer as Answer
from shipmill.plan_rule import keyed_line as keyed_line
from shipmill.plan_rule import reading_answer as reading_answer
from shipmill.plan_rule import relay_answer as relay_answer


def fail(message: str) -> NoReturn:
    sys.stderr.write(f"error: {message}\n")
    raise SystemExit(2)


@contextlib.contextmanager
def failing() -> Iterator[None]:
    """A lifted rule's or read's refusal (intake_text.IntakeStopped) as this read's fail: its line
    on stderr, or gh's own for a gh run that failed, and exit 2"""
    try:
        yield
    except IntakeStopped as stopped:
        sys.stderr.write(stopped.said)
        raise SystemExit(2) from None


def refusing[**Params, Found](lifted: Callable[Params, Found]) -> Callable[Params, Found]:
    """A lifted function as its callers from outside this module took it when it lived here: input
    it refuses ends the run (failing)"""

    @functools.wraps(lifted)
    def called(*args: Params.args, **kwargs: Params.kwargs) -> Found:
        with failing():
            return lifted(*args, **kwargs)

    return called


def past_marker[Found](lifted: Callable[..., Found], at: int | None = None) -> Callable[..., Found]:
    """refusing, for a lifted function whose callers hand it the `--marker` prefix, by name or as
    their argument number `at`: nothing reads it since spec 160, so the lifted function takes none"""
    guarded = refusing(lifted)

    @functools.wraps(lifted)
    def called(*args: Any, **kwargs: Any) -> Found:
        if at is not None and len(args) > at:
            args = (*args[:at], *args[at + 1 :])
        kwargs.pop("marker", None)
        return guarded(*args, **kwargs)

    return called


accept_goal = past_marker(intake_answers.accept_goal, 1)
accept_named = past_marker(intake_answers.accept_named, 1)
accepted_reads = refusing(intake_reads.accepted_reads)
asked_by_name = refusing(intake_rows.asked_by_name)
complete_plan_comments = refusing(plan_reads.complete_plan_comments)
dated = past_marker(plan_rules.dated, 4)
decline_reason = past_marker(intake_answers.decline_reason, 1)
direction_asked = refusing(intake_rows.direction_asked)
direction_recheck = refusing(intake_rows.direction_recheck)
dropped_items = past_marker(plan_rules.dropped_items, 2)
existing_milestones = refusing(plan_filing.existing_milestones)
fetch = past_marker(intake_reads.fetch)
fetch_plans = past_marker(plan_reads.fetch_plans)
fetch_projects = past_marker(project_reads.fetch_projects, 4)
gh_filing = refusing(plan_filing.gh_filing)
gh_holds = refusing(plan_reads.gh_holds)
goal_rows = refusing(goal_rules.goal_rows)
goal_state_rows = refusing(goal_reads.goal_state_rows)
heads_query = refusing(product_counts.heads_query)
held_row = refusing(plan_answers.held_row)
is_plan = refusing(plan_answers.is_plan)
labels = refusing(intake_text.labels)
member_thumbs = refusing(intake_reads.member_thumbs)
opportunity_goals = past_marker(intake_rows.opportunity_goals, 4)
opportunity_state = past_marker(intake_rows.opportunity_state, 2)
own_text = past_marker(intake_text.own_text, 1)
plan_answer = past_marker(plan_answers.plan_answer, 2)
plan_issue_rows = past_marker(plan_filing.plan_issue_rows)
plan_outcome = refusing(plan_answers.plan_outcome)
plan_rows = past_marker(plan_rules.plan_rows)
plan_state = past_marker(plan_rules.plan_state)
project_action = past_marker(project_rows.project_action, 4)
project_row = refusing(project_rows.project_row)
projects_active = refusing(product_counts.projects_active)
read_product_plans = past_marker(plan_rules.read_product_plans, 3)
relayed_answer = past_marker(intake_answers.relayed_answer, 2)
release_tagged = refusing(goal_reads.release_tagged)
repository = refusing(intake_runs.repository)
reviewed = refusing(goal_reads.reviewed)
rows = refusing(intake_rows.rows)
said_of = past_marker(plan_answers.said_of, 2)
stop_reason = past_marker(intake_answers.stop_reason, 2)
tree_updated = refusing(project_rows.tree_updated)


def revision_at(issue: dict[str, Any], bot_login: str | None) -> dt.datetime:
    """When the plan's newest revision was written: its opening, or the newest comment the
    --bot-login opened with a plan-revised pair whose rev is higher than the revision before it,
    as plan_answer reads it (plan_rule.answered)"""
    return plan_rule.answered(timestamp(issue["createdAt"]), revisions(issue, bot_login)).since


def recheck_at(issue: dict[str, Any], bot_login: str | None, met: dt.datetime) -> dt.datetime | None:
    """The time of the --bot-login's newest plan-recheck comment after the hold was met (spec
    098), from which a re-checked plan's answer date counts (spec 106); None without one"""
    return plan_rule.recheck_at(revisions(issue, bot_login), met)


def answer_date(
    issue: dict[str, Any], since: dt.datetime, bot_login: str | None, marker: str, maintainers: frozenset[str]
) -> dt.date:
    """S-106-7: a plan's answer date, ANSWER_DAYS days after since (its newest revision, or its
    re-check), unless a trusted person's reply newer than since sets another (reply_day); the
    newest such reply counts (plan_rule.answer_day)"""
    return plan_rule.answer_day(said_of(issue, bot_login, marker, maintainers), since)


def answered(proc: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    """`shipmill state intake`'s run (spec 169, S-169-26) as its old readers take one: stdout the JSON line
    of the autonomy and the limits, then a line per row without the fields that don't apply to it; stderr
    the notes; a run that gave no result exits 2 (an unexpected failure's 1 is no answer), its stderr why"""
    try:
        answer = json.loads(proc.stdout)
    except ValueError:
        answer = None
    if not isinstance(answer, dict) or not whole(answer) or proc.returncode not in (0, 1):
        why = (script_commands.child_failure(proc) or "it printed no result").rstrip()
        return subprocess.CompletedProcess(proc.args, max(proc.returncode, 2), "", f"{why}\n")
    first, *found = lines(answer)
    out = "".join(f"{line}\n" for line in (json.dumps(first), *(json.dumps(row, sort_keys=True) for row in found)))
    said = "".join(f"{note}\n" for note in answer["notes"])
    return subprocess.CompletedProcess(proc.args, proc.returncode, out, said + (proc.stderr or ""))


ROWS = ("rows", "plans", "heads", "goals", "reports")  # the result's lists, in the order the lines came


def whole(answer: dict[str, Any]) -> bool:
    """Whether the object is the command's result: its autonomy, its rows each with a state or, in the
    goals' report, a status, and its notes, so an answer of another shape is refused and never read as a
    repo with nothing to take in"""
    listed = [answer.get(name, "") for name in ROWS]
    return (
        answer.get("ok") is True
        and isinstance(answer.get("autonomy"), str)
        and isinstance(answer.get("rows"), list)
        and isinstance(answer.get("notes"), list)
        and all(rows is None or isinstance(rows, list) for rows in listed)
        and all(
            isinstance(row, dict) and isinstance(row.get("state", row.get("status")), str)
            for rows in listed
            for row in rows or ()
        )
    )


def lines(answer: dict[str, Any]) -> list[dict[str, Any]]:
    """The result's lines as the script printed them"""
    first: dict[str, Any] = {"autonomy": answer["autonomy"]}
    for name in ("outcomes", "projects"):
        if answer[name] is not None:
            first[name] = {key: value for key, value in answer[name].items() if key != "home"}
    if answer["overdue"]:
        first["overdue"] = answer["overdue"]
    found = [without(row, () if row["state"] in PLACED else OPENER, ("decided",)) for row in answer["rows"]]
    found += [without(row, (), PLAN_OPTIONAL) for row in answer["plans"] or ()]
    found += [{**row, "kind": "project"} for row in answer["heads"] or ()]
    found += [{**row, "kind": "goal-state"} for row in answer["goals"] or ()]
    found += [{**row, "kind": "goal-report"} for row in answer["reports"] or ()]
    return [first, *found]


OPENER = ("author", "association", "handed")  # a request's, which only a PLACED state's line had
PLAN_OPTIONAL = ("kept", "dropped", "follows", "missing", "hold", "answer_by")


def without(row: dict[str, Any], never: tuple[str, ...], null: tuple[str, ...]) -> dict[str, Any]:
    """The row less the fields it never had, and those null where they don't apply"""
    return {k: v for k, v in row.items() if k not in never and not (k in null and v is None)}


def in_process(words: Sequence[str], here: Path | None = None) -> subprocess.CompletedProcess[str]:
    """`shipmill state intake <words>` run in this process on the checkout here, the working folder when
    None, as its old readers take it (answered). Its output is its own, never this process's streams"""
    from shipmill.commands import Found, entry  # noqa: PLC0415 - the runner loads the views, which few callers need

    out, err = io.StringIO(), io.StringIO()
    place = () if here is None else ("--repo", str(here))
    found = Found(("state", "intake"), "state_intake", (*place, *words))
    code = entry.execute(found, out, err)
    ran = ["shipmill", "state", "intake", *words]
    return answered(subprocess.CompletedProcess(ran, code, out.getvalue(), err.getvalue()))
