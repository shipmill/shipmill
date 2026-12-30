"""Spec 143's coded refusals, lifted from `operations.py` into v2's `ops` (spec 166 section 5):
every refusal's stable `Code` with its rule source, who takes the next step, one `Refusal` and
the `Refused` that raises them all in one call.

O-2: `Code.INTERNAL` is the code of an unexpected failure, which exits 1. It is never raised in
a `Refused`, so a `Refused` always exits 2; `FAILED` stays the code of a failed GitHub read
(S-143-5)"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Self

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.window import Hold


class Code(StrEnum):
    """Every refusal's stable code (S-143-1), never renamed, a retired one never reused, with the
    source of its rule, which a refusal may name more narrowly. `FAILED` alone has none"""

    rule: str | None

    def __new__(cls, value: str, rule: str | None = None) -> Self:
        code = str.__new__(cls, value)
        code._value_ = value
        code.rule = rule
        return code

    NOT_MAINTAINER = "NOT_MAINTAINER", "D-68"
    NO_OPEN_QUESTION = "NO_OPEN_QUESTION", "S-055-5"
    OPEN_QUESTION = "OPEN_QUESTION", "S-144-2"
    NO_SUCH_OPTION = "NO_SUCH_OPTION", "S-107-3"
    BAD_ARGUMENTS = "BAD_ARGUMENTS", "S-107-8"
    NOT_THIS_KIND = "NOT_THIS_KIND", "S-107-8"
    ITEM_CLOSED = "ITEM_CLOSED", "S-108-3"
    UNCLEAR_ANSWER = "UNCLEAR_ANSWER", "S-107-5"
    GOAL_NOT_OPEN = "GOAL_NOT_OPEN", "D-173"
    MOVE_CONFLICT = "MOVE_CONFLICT", "S-108-4"
    NOT_READ_BACK = "NOT_READ_BACK", "D-228"
    NO_DECIDED_COMMENT = "NO_DECIDED_COMMENT", "D-230"
    RELAY_BY_OPERATION = "RELAY_BY_OPERATION", "S-143-8"
    NOT_OPEN = "NOT_OPEN", "S-145-5"
    ALREADY_LINKED = "ALREADY_LINKED", "S-145-5"
    LINK_CYCLE = "LINK_CYCLE", "S-145-5"
    OTHER_REPO = "OTHER_REPO", "S-145-5"
    PROPOSAL_DECLINED = "PROPOSAL_DECLINED", "S-145-12"
    PROPOSAL_UNKNOWN = "PROPOSAL_UNKNOWN", "S-145-10"
    PROPOSAL_STALE = "PROPOSAL_STALE", "S-145-10"
    MAINTAINER_MOVE = "MAINTAINER_MOVE", "S-145-8"
    LEVEL_PROPOSES = "LEVEL_PROPOSES", "S-145-9"
    LINK_REFUSED = "LINK_REFUSED", "S-145-10"
    WAIT_BY_OPERATION = "WAIT_BY_OPERATION", "S-147-10"
    MENTION = "MENTION", "D-61"
    MARKER_IN_TEXT = "MARKER_IN_TEXT", "S-090-4"
    TOO_LONG = "TOO_LONG", "S-050-5"
    LEAK = "LEAK", "D-94"
    CYCLE = "CYCLE", "S-041-11"
    CROSS_REPO = "CROSS_REPO", "S-038-11"
    ISSUE_ON_PULL_REQUEST = "ISSUE_ON_PULL_REQUEST", "S-017-9"
    RELATION_REFUSED = "RELATION_REFUSED", "S-160-23"
    UNREAD_BLOCKER = "UNREAD_BLOCKER", "S-126-20"
    PLAN_KEPT = "PLAN_KEPT", "S-160-23"
    PRIVATE_NAMED = "PRIVATE_NAMED", "S-081-18"
    WAITS_ON_ITSELF = "WAITS_ON_ITSELF", "S-041-11"
    WAITED_CLOSED = "WAITED_CLOSED", "D-111"
    SHORT_HEAD = "SHORT_HEAD", "S-030-24"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED", "S-072-6"
    LEVELS_UNREADABLE = "LEVELS_UNREADABLE", "S-030-13"
    MERGE_OTHER_REPO = "MERGE_OTHER_REPO", "S-030-13"
    DECISION_LABELLED = "DECISION_LABELLED", "S-030-23"
    ZONE_NEVER = "ZONE_NEVER", "D-48"
    GATE_NO_VERDICT = "GATE_NO_VERDICT", "S-055-3"
    GATE_NOT_READY = "GATE_NOT_READY", "S-055-1"
    GATE_QUEUED = "GATE_QUEUED", "S-056-8"
    HEAD_MOVED = "HEAD_MOVED", "S-055-2"
    QUESTION_BY_OPERATION = "QUESTION_BY_OPERATION", "S-150-12"
    DECIDED_BY_OPERATION = "DECIDED_BY_OPERATION", "S-150-12"
    VERDICT_BY_OPERATION = "VERDICT_BY_OPERATION", "S-150-12"
    SPEC_FOR_BY_OPERATION = "SPEC_FOR_BY_OPERATION", "S-160-3"
    WRITER_BY_OPERATION = "WRITER_BY_OPERATION", "S-160-3"
    PULL_REQUEST_BY_OPERATION = "PULL_REQUEST_BY_OPERATION", "S-156-8"
    UNKNOWN_ZONE = "UNKNOWN_ZONE", "D-130"
    ASKED_BEFORE = "ASKED_BEFORE", "D-182"
    CHECKS_PENDING = "CHECKS_PENDING", "S-150-2"
    CHECKS_FAILED = "CHECKS_FAILED", "S-150-2"
    ADVISORY = "ADVISORY", "D-104"
    NOT_NOTIFY = "NOT_NOTIFY", "S-150-8"
    FILES_UNREADABLE = "FILES_UNREADABLE", "D-177"
    RECORD_MARKER = "RECORD_MARKER", "S-150-11"
    MARKER_MALFORMED = "MARKER_MALFORMED", "S-160-7"
    # spec 154's pr_gate.py part: each condition that keeps a pull request from READY, in --json only
    HEAD_CHECK_FAILED = "HEAD_CHECK_FAILED", "S-154-5"
    HEAD_CHECK_PENDING = "HEAD_CHECK_PENDING", "S-154-5"
    NO_CHECKS = "NO_CHECKS", "S-154-5"
    MERGEABILITY_PENDING = "MERGEABILITY_PENDING", "S-154-5"
    PR_CLOSED = "PR_CLOSED", "S-154-5"
    HEAD_CONFLICTS = "HEAD_CONFLICTS", "S-154-5"
    BASE_CHECK_FAILED = "BASE_CHECK_FAILED", "D-75"
    BASE_CHECK_RERUNNING = "BASE_CHECK_RERUNNING", "D-75"
    PLAN_REFUSED = "PLAN_REFUSED", "S-024-7"
    SERVES_OTHER_GOAL = "SERVES_OTHER_GOAL", "S-154-5"
    CLOSES_PART_OF = "CLOSES_PART_OF", "D-79"
    CLOSES_CHECKED_ISSUE = "CLOSES_CHECKED_ISSUE", "D-79"
    CLOSES_PULL_REQUEST = "CLOSES_PULL_REQUEST", "S-154-5"
    CLOSES_OTHER_ISSUE = "CLOSES_OTHER_ISSUE", "S-053-15"
    DEPENDABOT_NUMBER = "DEPENDABOT_NUMBER", "S-154-5"
    SPEC_NO_ISSUE = "SPEC_NO_ISSUE", "S-053-9"
    APPROVED_SPEC_CHANGED = "APPROVED_SPEC_CHANGED", "D-81"
    ZONE_ASK = "ZONE_ASK", "D-48"
    DIRECTION_EDIT = "DIRECTION_EDIT", "D-34"
    PROTECTED_AREA = "PROTECTED_AREA", "D-34"
    ISSUE_QUESTION_OPEN = "ISSUE_QUESTION_OPEN", "S-154-5"
    ANSWER_DIFFERS = "ANSWER_DIFFERS", "S-055-5"
    ANSWER_NOT_RECOMMENDED = "ANSWER_NOT_RECOMMENDED", "S-055-5"
    RELAY_UNCOUNTED = "RELAY_UNCOUNTED", "D-228"
    QUESTION_NO_HEAD = "QUESTION_NO_HEAD", "S-055-5"
    ACCEPTED_SPEC_UNDECIDED = "ACCEPTED_SPEC_UNDECIDED", "S-067-8"
    FILE_OUTSIDE = "FILE_OUTSIDE", "S-085-4"
    ALLOWANCE_UNREADABLE = "ALLOWANCE_UNREADABLE", "S-085-8"
    ALLOWANCE_CUT_OFF = "ALLOWANCE_CUT_OFF", "S-085-8"
    ALLOWANCE_EDITED = "ALLOWANCE_EDITED", "D-106"
    VETO_OPEN = "VETO_OPEN", "D-48"
    VETO_CUT_OFF = "VETO_CUT_OFF", "S-154-5"
    UNREAD_TEXT = "UNREAD_TEXT", "S-160-13"
    LEGACY_TEXT = "LEGACY_TEXT", "S-160-34"
    UNREVIEWED_HEAD = "UNREVIEWED_HEAD", "D-132"
    REVIEW_REFUSES = "REVIEW_REFUSES", "S-075-7"
    REVIEW_UNCONFIRMED = "REVIEW_UNCONFIRMED", "S-075-7"
    REVIEW_NO_WRITER = "REVIEW_NO_WRITER", "S-118-11"
    COMMITS_UNREAD = "COMMITS_UNREAD", "S-118-13"
    REVIEWER_PUSHED = "REVIEWER_PUSHED", "S-118-9"
    COMMIT_WITHOUT_SESSION = "COMMIT_WITHOUT_SESSION", "S-118-12"
    BEHIND_BASE = "BEHIND_BASE", "D-119"
    REVERT_HELD = "REVERT_HELD", "S-079-12"
    INCIDENT_HOLDS = "INCIDENT_HOLDS", "S-154-5"
    WINDOW_CLOSED = "WINDOW_CLOSED", "S-056-4"
    WINDOW_SPACING = "WINDOW_SPACING", "S-056-5"
    FORK_FIRST = "FORK_FIRST", "D-219"
    DRAFT_OWN = "DRAFT_OWN", "D-67"
    DRAFT_PERSON = "DRAFT_PERSON", "D-67"
    TEXT_EDITED = "TEXT_EDITED", "S-160-10"
    PLAN_INCOMPLETE = "PLAN_INCOMPLETE", "S-055-17"
    SERVES_UNLISTED = "SERVES_UNLISTED", "S-055-17"
    DIRECTION_UNREADABLE = "DIRECTION_UNREADABLE", "S-055-17"
    ORIGIN_SESSION = "ORIGIN_SESSION", "S-119-5"
    SPEC_UNREADY = "SPEC_UNREADY", "S-053-5"
    BRANCH_TAKEN = "BRANCH_TAKEN", "S-053-6"
    REVERT_OFF = "REVERT_OFF", "S-079-8"
    RUN_NOT_FAILED = "RUN_NOT_FAILED", "S-079-8"
    NOT_REVERTABLE = "NOT_REVERTABLE", "S-079-8"
    ALREADY_REPAIRED = "ALREADY_REPAIRED", "S-079-8"
    REVERT_CONFLICTS = "REVERT_CONFLICTS", "S-079-9"
    APP_ALONE = "APP_ALONE", "S-055-16"
    ACCEPT_IN_GATE = "ACCEPT_IN_GATE", "S-144-8"
    FAILED = "FAILED", None
    INTERNAL = "INTERNAL", "S-166-12"


class Next(StrEnum):
    """Who takes the next step after a refusal (#2622)"""

    YOU = "you"  # the caller runs the fix
    MAINTAINER = "maintainer"  # only the maintainer can clear it
    GATE = "gate"  # a gate session clears it


@dataclass(frozen=True, slots=True)
class Refusal:
    """One rule that failed: its code, the reason in prose, the command that clears it (None when
    nothing the caller runs does), who takes the next step, and the rule's source when narrower
    than its code's"""

    code: Code
    message: str
    fix: str | None = None
    next: Next = Next.YOU
    rule: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.code, Code):
            raise ShipmillError(f"a refusal's code is a Code; got {self.code!r}")
        if self.rule is not None and self.code is Code.FAILED:
            raise ShipmillError("a FAILED refusal names no rule")

    @property
    def source(self) -> str | None:
        return self.rule if self.rule is not None else self.code.rule

    def as_dict(self) -> dict[str, str | None]:
        return {
            "code": self.code.value,
            "rule": self.source,
            "message": self.message,
            "fix": self.fix,
            "next": self.next.value,
        }


class Refused(ShipmillError):
    """An operation's refusal: every rule that failed, in one call. A `ShipmillError`
    (`errors.ReleaseError`), so the CLI exits 2 and the gate's tick record keeps the first
    refusal's fix (spec 048). It never carries `INTERNAL`, an unexpected failure's code (O-2)"""

    def __init__(self, refusals: Sequence[Refusal]) -> None:
        if not refusals:
            raise ShipmillError("a refusal names at least one rule")
        internal = [r.message for r in refusals if r.code is Code.INTERNAL]
        if internal:
            raise ShipmillError(f"INTERNAL is an unexpected failure's code, never a refusal's: {internal!r}")
        self.refusals = tuple(refusals)
        super().__init__("; ".join(r.message for r in self.refusals), self.refusals[0].fix)

    def lines(self) -> list[str]:
        """Each refusal as its stderr line reads without --json: `<CODE>: <message>`"""
        return [f"{r.code.value}: {r.message}" for r in self.refusals]

    def told(self) -> list[str]:
        """Each refusal as a command that prints its errors as lines tells it (#3841): its `lines` line as it is,
        then `fix: <fix>`, one line for each line of a fix, unless the message already holds the fix, and
        `next: <who>` when the next step isn't the caller's"""
        told: list[str] = []
        for r, line in zip(self.refusals, self.lines(), strict=True):
            told.append(line)
            if r.fix and r.fix not in r.message:
                told.extend(f"fix: {part}" for part in r.fix.splitlines() if part.strip())
            if r.next is not Next.YOU:
                told.append(f"next: {r.next.value}")
        return told


HOLD_CODES = {Hold.CLOSED: Code.WINDOW_CLOSED, Hold.SPACING: Code.WINDOW_SPACING}
"""Spec 056: the code of each hold of the land window, as the merge gate refuses it and as
`items show` applies the window to a kept verdict (spec 159)"""


def refuse(code: Code, message: str, fix: str | None = None, next: Next = Next.YOU, rule: str | None = None) -> Refused:
    """One refusal, ready to raise"""
    return Refused([Refusal(code, message, fix, next, rule)])


def collect(*refusals: Refusal | None) -> None:
    """Raise every refusal given, in one Refused; nothing when all are None"""
    found = [r for r in refusals if r is not None]
    if found:
        raise Refused(found)
