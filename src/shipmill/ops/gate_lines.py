"""How the merge gate says a verdict: the lines of a pull request and the coded refusals beside them
(spec 154), both from one list of its conditions. A kept verdict stores both (spec 159)"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from shipmill.domain.gate.merge_verdict import (
    DRAFT,
    GREEN,
    NEEDS_DECISION,
    PENDING,
    QUEUED,
    RANK,
    UNREVIEWED,
    VERDICT_NAMES,
    Gate,
)
from shipmill.ops.gate_reason import Reason
from shipmill.ops.refusal import Code, Next, Refusal

NO_CHECKS = "none ran on {sha7}; a repository that runs no CI on pull requests stays PENDING"  # D-75, #1776
OWN_DRAFT = (  # #914
    "the App's own, no session owns it: once nothing it waits on is open, mark it ready"
    " (gh pr ready {number}, through shipmill gh) and run the gate again (D-67)"
)
PERSON_DRAFT = "left to its author until marked ready (D-67)"

WAITS = (Code.HEAD_CHECK_PENDING, Code.MERGEABILITY_PENDING, Code.BASE_CHECK_RERUNNING)
MAINTAINERS = (
    Code.PR_CLOSED,
    Code.APPROVED_SPEC_CHANGED,
    Code.ZONE_NEVER,
    Code.ZONE_ASK,
    Code.DIRECTION_EDIT,
    Code.PROTECTED_AREA,
    Code.ISSUE_QUESTION_OPEN,
    Code.FILE_OUTSIDE,
    Code.ALLOWANCE_UNREADABLE,
    Code.ALLOWANCE_CUT_OFF,
    Code.ALLOWANCE_EDITED,
    Code.VETO_CUT_OFF,
    Code.COMMITS_UNREAD,
    Code.COMMIT_WITHOUT_SESSION,
    Code.REVERT_HELD,
    Code.DRAFT_PERSON,
)
STEPS = {**dict.fromkeys(WAITS, Next.YOU), **dict.fromkeys(MAINTAINERS, Next.MAINTAINER)}
"""Who takes the step after a refusal: a gate session where a code isn't here"""


@dataclass(frozen=True, slots=True)
class Condition:
    """The reasons of one kind, as their lines name it, and the code of one that brings none of its own; None
    for a line that refuses nothing"""

    kind: str
    reasons: Sequence[str]
    code: Code | None = None


def conditions(gate: Gate) -> list[Condition]:
    """What the lines under the verdict line say, in their order"""
    failed = [f"{c.name} ({c.conclusion})" for c in gate.checks if c.done and c.conclusion not in GREEN]
    pending = [f"{c.name} ({c.waits})" for c in gate.checks if not c.done]
    unchecked = not gate.checks and gate.verdict == PENDING
    draft = OWN_DRAFT.format(number=gate.number) if gate.own else PERSON_DRAFT
    return [
        Condition("failed", failed, Code.HEAD_CHECK_FAILED),
        Condition("pending", pending, Code.HEAD_CHECK_PENDING),
        Condition("no checks", [NO_CHECKS.format(sha7=gate.head[:7])] if unchecked else [], Code.NO_CHECKS),
        Condition("base: red", gate.base_red, Code.BASE_CHECK_FAILED),
        Condition("base: repairs", gate.base_repairs),
        Condition("base: pending", gate.base_pending, Code.BASE_CHECK_RERUNNING),
        Condition("refused", gate.refused, Code.PLAN_REFUSED),
        Condition("spec", gate.spec, Code.SPEC_NO_ISSUE),
        Condition("spec", gate.spec_asks, Code.APPROVED_SPEC_CHANGED),
        Condition("maintainer-only", gate.never, Code.ZONE_NEVER),
        Condition("parked", _one(gate.parked)),
        Condition("needs-decision", gate.asks, Code.ZONE_ASK),
        Condition("needs-decision", gate.questions, Code.ISSUE_QUESTION_OPEN),
        Condition("files", gate.files, Code.FILE_OUTSIDE),
        Condition("accepted", _one(gate.carried)),
        Condition("notify", gate.notices),
        Condition("decided", gate.vetoes, Code.VETO_OPEN),
        Condition("unread", gate.unread, Code.UNREAD_TEXT),
        Condition("unreviewed", _one(gate.unreviewed, gate.verdict == UNREVIEWED), Code.UNREVIEWED_HEAD),
        Condition("behind", _one(gate.behind), Code.BEHIND_BASE),
        Condition("revert", _one(gate.revert), Code.REVERT_HELD),
        Condition("incident", gate.incidents, Code.INCIDENT_HOLDS),
        Condition("queued", gate.queued if gate.verdict == QUEUED else (), Code.WINDOW_CLOSED),
        Condition("draft", _one(draft, gate.verdict == DRAFT), Code.DRAFT_OWN if gate.own else Code.DRAFT_PERSON),
    ]


def _one(reason: str, said: bool = True) -> Sequence[str]:
    return (reason,) if reason and said else ()


def lines(gate: Gate) -> tuple[str, ...]:
    """The verdict line, then one for each reason under it"""
    pending = sum(not c.done for c in gate.checks)
    green = sum(c.done and c.conclusion in GREEN for c in gate.checks)
    first = (
        f"#{gate.number} {VERDICT_NAMES[gate.verdict]} state={gate.state} mergeable={gate.mergeable} base={gate.base} "
        f"head={gate.head} checks={len(gate.checks)} green={green} pending={pending} "
        f"failed={len(gate.checks) - green - pending}"
    )
    said = [f"  {found.kind}: {reason}" for found in conditions(gate) for reason in found.reasons]
    return tuple("\n".join([first, *said]).split("\n"))


def refusals(gate: Gate, cli: str) -> tuple[Refusal, ...]:
    """S-154-7, S-154-8: every coded condition: first the ones the verdict line names, then one for each line
    under it that refuses something, its message the line's text. A READY pull request has none. cli is the
    shipmill a fix names"""
    n = gate.number
    fixes = {
        **dict.fromkeys(WAITS, f"{cli} script pr-gate {n} --wait"),
        **dict.fromkeys((Code.PLAN_REFUSED, Code.SERVES_OTHER_GOAL), f"{cli} gh pr edit {n} --body-file <file>"),
        Code.SPEC_NO_ISSUE: f"{cli} readings record {n} --of body --edited <time> spec_for=#<issue>",
        Code.BEHIND_BASE: f"{cli} gh pr update-branch {n}",
        Code.DRAFT_OWN: f"{cli} gh pr ready {n}",
    }
    # NO_CHECKS is the maintainer's once --park parked the pull request for it in this run (D-178)
    parked = {Code.NO_CHECKS: Next.MAINTAINER} if gate.verdict == PENDING and gate.parked else {}
    steps = {**STEPS, **parked}

    def refusal(reason: str, default: Code) -> Refusal:
        code = reason.code if isinstance(reason, Reason) else default
        own = reason.fix if isinstance(reason, Reason) else None
        return Refusal(code, str(reason), fixes.get(code) if own is None else own or None, steps.get(code, Next.GATE))

    head = [refusal(reason, code) for code, reason in _named(gate)]
    return (*head, *(refusal(r, c.code) for c in conditions(gate) if c.code is not None for r in c.reasons))


def _named(gate: Gate) -> Iterable[tuple[Code, str]]:
    """What the verdict line itself names: the state, then whether it merges"""
    if gate.state != "OPEN":
        yield Code.PR_CLOSED, f"state={gate.state}: the pull request is not open"
    if gate.mergeable == "CONFLICTING":
        yield Code.HEAD_CONFLICTS, "mergeable=CONFLICTING: the head conflicts with its base"
    if gate.mergeable == "UNKNOWN":
        yield Code.MERGEABILITY_PENDING, "mergeable=UNKNOWN: GitHub hasn't computed whether it merges yet"


def worst(gates: Iterable[Gate]) -> int:
    """The verdict of several pull requests: the one ranked worst"""
    return max((g.verdict for g in gates), key=RANK.index)


def polls(gates: Sequence[Gate]) -> bool:
    """Whether --wait polls again: while the worst verdict is PENDING, or is NEEDS_DECISION and such a pull
    request has a check still pending on its own head, so the question waits for its CI (#1028)"""
    found = worst(gates)
    if found == PENDING:
        return True
    return found == NEEDS_DECISION and any(
        g.verdict == NEEDS_DECISION and any(not c.done for c in g.checks) for g in gates
    )


def held_by_no_checks(gate: Gate) -> bool:
    """#2712: PENDING only for the zero checks on its head: mergeable, no base check rerunning (#1310)"""
    return gate.verdict == PENDING and not gate.checks and gate.mergeable == "MERGEABLE" and not gate.base_pending
