"""Spec 169 slice 19 (S-169-30): the watch's rows of the direction's goals: the plans and the project
heads that need a session (specs 028, 096 to 098, 106 and 111), the plans waiting on the maintainer's
answer, the filed plans whose items have another parent, and spec 110's goal report with the direction
proposals it makes due. Each rule takes `state intake`'s rows; none shows an issue's text (D-16).
Lifted from `state/watch.py`.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from shipmill.domain.gate.watch_facts import WatchRefused, by_bot, trusted_row
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_tiers import skill_fix
from shipmill.domain.grammar import ANOTHER_PARENT, DATE, REPLACED_BY, TITLE_NOISE
from shipmill.domain.items.intake_answers import GOAL_ASKED
from shipmill.domain.items.intake_shown import GoalReportShown, GoalStateShown, HeadShown, IntakeRow, PlanShown

# state intake's plan states that need a session, in its order
PLAN_ACTION = (
    "PLAN_DUE",
    "PLAN_ANSWERED",
    "PLAN_ACCEPTED",
    "PLAN_DONE",
    "PLAN_HOLD_MET",
    "PLAN_REPLACED",
)
PLAN_OVERDUE = "PLAN_OVERDUE"  # spec 106: an open plan past its answer date, still the maintainer's
# #1680: the report-only row of the plans waiting on the maintainer's answer, state intake's PLAN_OPEN,
# and the fix `queue` asks of one (its ASKED[PLAN]; tests/test_status_plan_waits.py keeps the two equal)
PLAN_OPEN = "PLAN_OPEN"
PLAN_OPEN_FIX = "answer the goal plan"
# #1724: the report-only row of the accepted plans read PLAN_FILED whose kept items of this repo have
# another parent (D-114, so none is the plan's child), each `#N(another parent: #a, #b)` from its note
PLAN_FILED = "PLAN_FILED"
# spec 096: a PLAN_OPEN note once the session asked about an unclear accept; the plan's question is
# NEEDS_DECISION's then, never the PLAN_OPEN row's
UNCLEAR_ACCEPT_ASKED = "unclear accept asked"
# #2100: the note of an accepted plan whose body was edited after the accept, its answer date after it
EDITED_AFTER_ACCEPT = "edited after accept"
GOAL_ACTION = ("GOAL_OVERDUE",)
PROJECT_ACTION = ("PROJECT_START_DUE", "PROJECT_IDLE", "PROJECT_STOP_DUE")
# GOAL_PROPOSAL_DUE opens the goal proposal, NEEDS_GOAL's session asks once which goal it serves;
# spec 111's GOAL_GONE and DECLINE_RECHECK name an id the direction no longer lists
OPPORTUNITY_ACTION = ("GOAL_PROPOSAL_DUE", "NEEDS_GOAL", "GOAL_GONE", "DECLINE_RECHECK")
OPPORTUNITY_GOAL_STATES = frozenset({*OPPORTUNITY_ACTION, "ACCEPTED_INTO", "GOAL_PROPOSED"})
# every state the PLANS row lists, in its order
PLANS_ACTION = (*PLAN_ACTION, *GOAL_ACTION, *OPPORTUNITY_ACTION, *PROJECT_ACTION)
# S-149-8: the sweep's row of the waiting plans' answer dates
PLAN_STATE = "PLAN_STATE"
SWEPT_PLANS = (PLAN_OPEN, PLAN_STATE)  # the rows of waiting plans the sweep prints beside its own, no tier's
# spec 110: the full report's goals row, report-only, and the goals due for a direction proposal
GOALS = "GOALS"
DIRECTION_DUE = "DIRECTION_DUE"
GOAL_MEASURED = frozenset({"met", "not met", "no data"})  # a goal with a measure line (spec 027)
# spec 027's thresholds, as state intake passes them to its report: the N of a Direction title
MET_WEEKS = 4
STALLED_WEEKS = 3


@dataclass(frozen=True)
class IntakeShown:
    """What the watch reads of one `state intake` answer; observe is its [autonomy] intake level observe"""

    observe: bool = False
    rows: tuple[IntakeRow, ...] = ()
    plans: tuple[PlanShown, ...] = ()
    heads: tuple[HeadShown, ...] = ()
    goals: tuple[GoalStateShown, ...] = ()
    reports: tuple[GoalReportShown, ...] = ()


@dataclass(frozen=True)
class Plans:
    """What the plan rows add to the report"""

    rows: list[WatchRow]  # PLANS, one row for every plan state that needs a session
    untrusted: frozenset[int]  # with trusted_only, the open plan issues the --bot-login didn't open


def number_of(plan: PlanShown) -> int:
    """A plan issue's number, which only a goal's own row lacks"""
    if plan.number is None:
        raise WatchRefused(f"state intake gave a plan of {plan.goal} in {plan.state} without its number")
    return plan.number


def opener_trusted(row: IntakeRow, bot_login: str | None) -> bool:
    """D-16's trust in a feedback row's opener: an OWNER, MEMBER, or COLLABORATOR, or the --bot-login"""
    return trusted_row(row.association, row.author) or by_bot(row.author, bot_login)


def plan_trusted(plan: PlanShown, bot_login: str | None, trusted_only: bool) -> bool:
    """Whether a plan issue is trusted as `queue` trusts an item (D-16): one the --bot-login opened, or
    with trusted_only off an OWNER's, MEMBER's, or COLLABORATOR's"""
    return by_bot(plan.author, bot_login) or (not trusted_only and trusted_row(plan.association, plan.author))


def trusted_plans(shown: IntakeShown, bot_login: str | None, trusted_only: bool) -> list[PlanShown]:
    """The plan issues trusted as PLAN_OPEN's are"""
    return [plan for plan in shown.plans if plan.kind == "plan" and plan_trusted(plan, bot_login, trusted_only)]


def replaced_by(plan: PlanShown) -> int:
    """A PLAN_REPLACED row's newer plan, from its note `by #<new>` (S-106-10)"""
    by = REPLACED_BY.fullmatch(plan.note)
    if by is None:
        raise WatchRefused(f"state intake's plan #{plan.number} reads PLAN_REPLACED and names no newer plan")
    return int(by.group(1))


def plans_rows(shown: IntakeShown, repo: str, bot_login: str | None = None, trusted_only: bool = False) -> Plans:
    """PLANS: each plan state that needs a session (PLAN_ACTION) with its goals (G-n) and plan issues
    (#N), then spec 106's (S-106-26): GOAL_OVERDUE with its goals, GOAL_PROPOSAL_DUE and NEEDS_GOAL with
    their opportunities (one whose goal question waits on the maintainer is in none, #3170), and
    PROJECT_START_DUE, PROJECT_IDLE, and PROJECT_STOP_DUE with their heads. With
    trusted_only, an open plan issue the --bot-login didn't open is in none and in untrusted instead
    (D-16): an unattended session never starts for it. A goal's row (no-work, or a request state intake
    read from a trusted author only) is the direction's, as a goal's state is; an opportunity carries the
    maintainer's accept label, and a head is read only when a trusted author opened or labelled it"""
    listed: dict[str, list[str]] = {}
    untrusted: set[int] = set()
    newer = {number_of(plan) for plan in trusted_plans(shown, bot_login, trusted_only)}

    def add(state: str, token: str) -> None:
        if state in PLANS_ACTION:
            listed.setdefault(state, []).append(token)

    for row in shown.rows:
        if row.kind != "opportunity" or row.state not in OPPORTUNITY_GOAL_STATES:
            continue
        if trusted_only and not opener_trusted(row, bot_login):
            untrusted.add(row.number)  # D-16: an outsider's accepted opportunity starts no session
        elif row.state == "NEEDS_GOAL" and row.note.startswith(GOAL_ASKED):
            continue  # #3170: its question waits on the maintainer, and `queue` lists it
        else:
            add(row.state, f"#{row.number}")
    for plan in shown.plans:
        if plan.kind == "goal":
            add(plan.state, str(plan.goal))
            continue
        if trusted_only and plan.state != "PLAN_DECLINED" and not by_bot(plan.author, bot_login):
            untrusted.add(number_of(plan))
            continue
        if plan.state == "PLAN_REPLACED" and replaced_by(plan) not in newer:
            continue  # D-16: only a trusted plan replaces one, so an outsider's never closes the App's
        add(plan.state, f"#{number_of(plan)}")
    for head in shown.heads:
        add(head.state, f"#{head.number}")
    for goal in shown.goals:
        add(goal.state, str(goal.goal))
    detail = "; ".join(f"{s} {' '.join(listed[s])}" for s in PLANS_ACTION if s in listed)
    rows = [made("PLANS", repo, detail, skill_fix("product-intake", repo))] if detail else []
    return Plans(rows, frozenset(untrusted))


def with_goals(swept: WatchRow | None, full: WatchRow | None, repo: str) -> list[WatchRow]:
    """#3843: the sweep's PLANS row with the goals the full read found due for a plan, which no sweep reads (D-165)"""
    due = []
    for part in [] if full is None else full.detail.split("; "):
        state, *tokens = part.split(" ")
        due += [t for t in tokens if state == "PLAN_DUE" and not t.startswith("#")]
    parts = {} if swept is None else {part.split(" ", 1)[0]: part for part in swept.detail.split("; ")}
    if due:
        parts["PLAN_DUE"] = " ".join([parts.get("PLAN_DUE", "PLAN_DUE"), *due])
    detail = "; ".join(parts[state] for state in PLANS_ACTION if state in parts)
    return [made("PLANS", repo, detail, skill_fix("product-intake", repo))] if detail else []


def waiting_plans(shown: IntakeShown, bot_login: str | None, trusted_only: bool) -> list[PlanShown]:
    """The trusted plan issues whose answer is the maintainer's, PLAN_OVERDUE's among them (spec 106). One
    noted `unclear accept asked` (spec 096) is in none: its question waits, so it is NEEDS_DECISION's; an
    open plan's note ends with its answer date, so it is read by its start"""
    return [
        plan
        for plan in trusted_plans(shown, bot_login, trusted_only)
        if plan.state in (PLAN_OPEN, PLAN_OVERDUE) and not plan.note.startswith(UNCLEAR_ACCEPT_ASKED)
    ]


def plans_waiting(
    shown: IntakeShown, repo: str, bot_login: str | None = None, trusted_only: bool = False
) -> list[WatchRow]:
    """#1680: PLAN_OPEN, waiting_plans as #N, `queue`'s PLAN items. Report-only: no action and no
    agent's, so no session starts for a plan only the maintainer answers"""
    numbers = tuple(number_of(plan) for plan in waiting_plans(shown, bot_login, trusted_only))
    waiting = " ".join(f"#{n}" for n in numbers)
    return [made(PLAN_OPEN, repo, waiting, PLAN_OPEN_FIX, named=numbers)] if waiting else []


def plan_part(plan: PlanShown) -> list[str]:
    """A waiting plan's part of PLAN_STATE, `#N PLAN_OPEN answer_by=<date>`, or PLAN_OVERDUE's, which
    always carries its date (S-106-8), ending ` edited` for a plan whose body was edited after its accept
    (#2100); none for an open plan without a date"""
    if plan.state == PLAN_OPEN and plan.answer_by is None:
        return []
    if plan.answer_by is None or DATE.fullmatch(plan.answer_by) is None:
        raise WatchRefused(f"state intake's plan #{plan.number} reads {plan.state} without its answer date")
    edited = " edited" if plan.note.startswith(EDITED_AFTER_ACCEPT) else ""
    return [f"#{plan.number} {plan.state} answer_by={plan.answer_by}{edited}"]


def plans_open(
    shown: IntakeShown, repo: str, bot_login: str | None = None, trusted_only: bool = False
) -> list[WatchRow]:
    """S-149-8: PLAN_OPEN, then PLAN_STATE with those plans' answer dates (plan_part). No action and no
    agent's: no tier hands them, and only the maintainer answers"""
    parts = [part for plan in waiting_plans(shown, bot_login, trusted_only) for part in plan_part(plan)]
    dated = [made(PLAN_STATE, repo, "; ".join(parts))] if parts else []
    return plans_waiting(shown, repo, bot_login, trusted_only) + dated


def plans_filed(
    shown: IntakeShown, repo: str, bot_login: str | None = None, trusted_only: bool = False
) -> list[WatchRow]:
    """#1724: PLAN_FILED, the accepted plans read PLAN_FILED whose note names kept items of this repo with
    another parent (D-114: named, never the plan's sub-issues), each `#N(another parent: #a, #b)`; the
    gate's walk reads what such a plan waits on from it. Report-only: no action, no agent's, and in no
    --tier or --sweep read. A note naming another parent in any other form is refused, so no issue's text
    reaches the row"""
    filed: list[str] = []
    for plan in shown.plans:
        if plan.kind != "plan" or plan.state != PLAN_FILED:
            continue
        found = ANOTHER_PARENT.search(plan.note)
        if found is None and "another parent:" in plan.note:
            raise WatchRefused(f"state intake's plan #{plan.number} names another parent in a form it can't have")
        if found is not None and plan_trusted(plan, bot_login, trusted_only):
            filed.append(f"#{number_of(plan)}(another parent: {found.group(1)})")
    return [made(PLAN_FILED, repo, "; ".join(filed))] if filed else []


# -- each goal's measure reading and the direction proposals (spec 110) ----------------------


def goals_row(shown: IntakeShown, repo: str) -> list[WatchRow]:
    """S-110-3: GOALS, one `; `-separated entry per goal in the direction's order: `G-n <status>`,
    ` (<value_text>)` when it has one, `, <K> weeks` when met_weeks is above 0, `, <state>` from the goal's
    spec 106 row in the same run for a goal of kind goal, and `, stalled <N> weeks` when stalled, N its
    weeks_unserved. Report-only (S-110-4): no action, no agent's, no fix, and in no --tier or --sweep read;
    none without a report"""
    states = {g.goal: g.state.removeprefix("GOAL_").lower() for g in shown.goals if g.goal is not None}
    entries: list[str] = []
    for report in shown.reports:
        entry = f"{report.goal} {report.status}"
        entry += "" if report.value_text is None else f" ({report.value_text})"
        entry += f", {report.met_weeks} weeks" if report.met_weeks > 0 else ""
        if report.goal_kind == "goal":
            state = states.get(report.goal)
            if state is None:  # spec 106 gives every goal of kind goal its row in the same run
                raise WatchRefused(f"state intake gave no state for {report.goal}, a goal")
            entry += f", {state}"
        entry += f", stalled {report.weeks_unserved} weeks" if report.stalled else ""
        entries.append(entry)
    return [made(GOALS, repo, "; ".join(entries))] if entries else []


@dataclass(frozen=True, slots=True)
class GoalReading:
    """What a GOALS row says of one goal: its measure's status, the value in words, None without one, and spec 106's
    state of a goal of kind goal (`written`, `planned`, `overdue`), None for a measure"""

    status: str
    value: str | None = None
    state: str | None = None


GOAL_STATUSES = ("not met", "no data", "no measure", "met")
GOAL_WORDS = frozenset({"written", "planned", "overdue", "met", "dropped"})


def goal_readings(rows: Sequence[WatchRow]) -> dict[str, GoalReading]:
    """What `goals_row` wrote, read back by goal: a kept row has its detail alone (#3843). An entry in no form it
    writes is refused"""
    found = {}
    for row in rows:
        if row.state != GOALS:
            continue
        for entry in f"; {row.detail}".split("; G-")[1:]:
            number, _, rest = entry.partition(" ")
            status = next((s for s in GOAL_STATUSES if rest.startswith(s)), None)
            if not number.isdecimal() or status is None:
                raise WatchRefused(f"the {GOALS} row's entry is in no form it has: G-{entry}")
            rest = rest.removeprefix(status)
            value = None
            if rest.startswith(" ("):
                value, _, rest = rest.removeprefix(" (").rpartition(")")
            state = next((part for part in rest.split(", ") if part in GOAL_WORDS), None)
            found[f"G-{number}"] = GoalReading(status, value, state)
    return found


def plan_tokens(rows: Sequence[WatchRow]) -> list[tuple[str, str]]:
    """Each goal (`G-n`) and item (`#N`) the PLANS rows list, with the state that lists it"""
    parts = [part.split(" ") for row in rows if row.state == "PLANS" for part in row.detail.split("; ")]
    return [(state, token) for state, *tokens in parts for token in tokens]


def due_goals(reports: Sequence[GoalReportShown]) -> list[tuple[str, str]]:
    """S-110-6: each goal due for a direction proposal, in the direction's order, as (goal, reason): `met
    for 4 weeks` when it has a measure line whose met_weeks reached MET_WEEKS, else `stalled for 3 weeks`
    when it is of kind goal or of no kind and stalled; a standing measure is never due as stalled, a goal
    whose ended is met or dropped is never due, and a goal met and stalled at once is due once, as met (the
    retro's step 4)"""
    due: list[tuple[str, str]] = []
    for report in reports:
        if report.ended is not None:
            continue
        if report.status in GOAL_MEASURED and report.met_weeks >= MET_WEEKS:
            due.append((report.goal, f"met for {MET_WEEKS} weeks"))
        elif report.stalled and report.goal_kind != "measure":
            due.append((report.goal, f"stalled for {STALLED_WEEKS} weeks"))
    return due


def direction_titles(goal: str) -> tuple[str, str]:
    """A goal's two proposal titles, as the retro's step 4 opens them"""
    return f"Direction: {goal} met for {MET_WEEKS} weeks", f"Direction: {goal} stalled for {STALLED_WEEKS} weeks"


def title_key(title: str) -> str:
    """A title without case, punctuation, or extra spacing: `script retro dedupe`'s normal"""
    return " ".join(TITLE_NOISE.sub(" ", title.casefold()).split())


def direction_due_rows(shown: IntakeShown, repo: str, proposed: Callable[[], frozenset[str]]) -> list[WatchRow]:
    """S-110-6, S-110-7: DIRECTION_DUE, `G-1 met for 4 weeks; G-6 stalled for 3 weeks`, each due goal
    (due_goals) but one already proposed: either of its two titles (direction_titles) among proposed, the
    title keys of the Direction issues that count, read once and only when a goal is due. An action and an
    agent's: the session opens each goal's Direction issue. Goal ids only (D-16), so the row is the same
    with --trusted-only"""
    due = due_goals(shown.reports)
    if not due:
        return []
    known = proposed()
    listed = [
        f"{goal} {reason}" for goal, reason in due if not any(title_key(t) in known for t in direction_titles(goal))
    ]
    return [made(DIRECTION_DUE, repo, "; ".join(listed), skill_fix("github-ship-watch", repo))] if listed else []


def direction_due_goals(detail: str) -> tuple[str, ...]:
    """The goals of a DIRECTION_DUE row's detail, as direction_due_rows writes it"""
    return tuple(part.split(" ", 1)[0] for part in detail.split("; "))


def measure_rows(shown: IntakeShown, repo: str, host: bool, proposed: Callable[[], frozenset[str]]) -> list[WatchRow]:
    """Spec 110's rows: GOALS in the full report alone (host), never in a --tier or --sweep read
    (S-110-4), then DIRECTION_DUE. A --tier or --sweep read runs intake without the goal triggers, so it has
    no report and no DIRECTION_DUE (D-165)"""
    return (goals_row(shown, repo) if host else []) + direction_due_rows(shown, repo, proposed)
