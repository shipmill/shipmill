"""`shipmill script plans` (spec 028, S-169-27): a goal's plan, the body of its plan issue. `check FILE`
checks a body in a file against the grammar of product-intake's references/plan.md
(`domain.items.goal_plan`) and the checkout's direction, before it is posted; `items owner/repo#N` lists a
plan issue's Work items with the issues filed for them. It reads no settings and writes nothing"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import cli_command, ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import goal_plan
from shipmill.domain.items.goal_plan import Goals, PlanItem, WorkKind
from shipmill.domain.reference import ItemRef
from shipmill.forge import gh_call, permission
from shipmill.forge.goal_plan import Carrier, ask, filed_plan
from shipmill.forge.graphql_pages import Runner
from shipmill.policy import direction
from shipmill.policy.direction import Text
from shipmill.store.checkout import working_tree

NAME = "script plans"
HELP = "a goal's plan: `check FILE` checks its body, `items owner/repo#N` lists its items and their issues (spec 028)"


class Action(StrEnum):
    CHECK = "check"
    ITEMS = "items"


class Outcome(StrEnum):
    WELL_FORMED = "well formed"
    BROKEN = "broken"


@dataclass(frozen=True, slots=True)
class Broken:
    """A rule the plan's body breaks: the file as it was given, the line, and the rule"""

    file: str
    line: int
    rule: str


@dataclass(frozen=True, slots=True)
class PlanCheck(ops.Result):
    """Whether a plan's body follows the grammar, and each rule it breaks"""

    outcome: Outcome
    problems: tuple[Broken, ...]


@dataclass(frozen=True, slots=True)
class WorkItem:
    """A Work item of a plan, the issue filed for it (None for none), and whether that issue is linked
    under the plan (None with no issue)"""

    id: str
    kind: WorkKind
    text: str
    after: tuple[str, ...]
    issue: int | None
    linked: bool | None

    @classmethod
    def of(cls, item: PlanItem, carrier: Carrier | None) -> WorkItem:
        issue, linked = (None, None) if carrier is None else (carrier.number, carrier.linked)
        return cls(item.id, item.kind, item.text, item.after, issue, linked)


@dataclass(frozen=True, slots=True)
class PlanItems(ops.Result):
    """A plan issue's Work items, in their order"""

    plan: ItemRef
    items: tuple[WorkItem, ...]


def goals_of(text: Text) -> Goals:
    """The goals of the direction whose files text gives, each with its kind; refused with every rule
    the direction breaks"""
    reading = direction.read(text)
    if reading.direction is None:
        said = "\n".join(str(problem) for problem in reading.problems)
        fix = f"fix it, then run `{cli_command()} product check`"
        raise ops.refuse(ops.Code.DIRECTION_UNREADABLE, f"a plan's goal is one the direction lists:\n{said}", fix)
    return {str(goal.id): None if goal.form is None else goal.form.kind for goal in reading.direction.goals}


def check(file: str, body: str, goals: Goals) -> PlanCheck:
    """The body of file against the grammar and the direction's goals"""
    _, problems = goal_plan.read(body, goals)
    broken = tuple(Broken(file, problem.line, problem.rule) for problem in problems)
    return PlanCheck(NAME, Outcome.BROKEN if broken else Outcome.WELL_FORMED, broken)


def read(plan: ItemRef, bot_login: str | None, graphql: Runner = ask, gh: permission.Read = gh_call.run) -> PlanItems:
    """The plan issue's items, each with the issue filed for it. graphql runs the reads, gh the read of
    an author's permission"""
    with permission.reading(plan.repo, gh):  # D-223: an outsider by association is asked once this run
        filed = filed_plan(plan, bot_login, graphql)
    return PlanItems(NAME, plan, tuple(WorkItem.of(item, carrier) for item, carrier in filed.items))


def body_of(file: Path) -> str:
    if not file.is_file():
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"no file {file}")
    try:
        return file.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"{file} is not UTF-8 text: {exc}") from exc


def run(argv: Sequence[str], graphql: Runner = ask, gh: permission.Read = gh_call.run) -> PlanCheck | PlanItems:
    parser = arguments(NAME, "Check a goal's plan before it is posted, or list a plan issue's items and their issues.")
    parser.add_argument("action", type=Action, choices=list(Action), help="check a body, or list a plan's items")
    parser.add_argument("plan", metavar="FILE | owner/repo#N", help="check: the body's file; items: the plan issue")
    parser.add_argument("--root", type=Path, help="check: the checkout holding docs/product.md (default: --repo's)")
    parser.add_argument("--bot-login", metavar="LOGIN", help="items: the App's <slug>[bot], whose issues count too")
    args = parser.parse_args(argv)
    if args.action is Action.CHECK:
        if args.bot_login is not None:
            parser.error("--bot-login is for items")
        body = body_of(Path(args.plan))
        return check(args.plan, body, goals_of(working_tree(args.root or args.repo)))
    if args.root is not None:
        parser.error("--root is for check")
    try:
        plan = ItemRef.parse(args.plan)
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"a plan is named owner/repo#N: {exc}") from exc
    return read(plan, args.bot_login, graphql, gh)
