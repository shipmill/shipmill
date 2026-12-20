"""Spec 143: what every domain operation shares. An operation checks every rule before any
write and returns a `Done`, or raises `Refused` naming each rule that failed with its stable
`Code`. The CLI renders either as text or, with `--json`, as one JSON object (`as_json`); the
gate and later adapters call the operations in process. Nothing here knows one family of
operations: the relay family lives in `answer.py`, `decision_note.py`, and `moves.py`.

Spec 158 (S-158-23): every `Done` names the items its operation wrote on (`touched`), and each
adapter that runs an operation hands the `Done` to `settle`, which drops those items' rows from
the item cache through `model.ItemSource.forget`; no operation deletes a row itself. Section 11
(D-217): a `Done` names its writes too (`wrote`), which `settle` applies to the cache first, so a
row and the kept listing follow the write and only what no change updated is dropped"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from shipmill.errors import ReleaseError
from shipmill.model import CHANGES, Change, ItemRef, ItemWrites


class Code(StrEnum):
    """Every refusal's stable code (S-143-1): never renamed, and a retired one never reused"""

    NOT_MAINTAINER = "NOT_MAINTAINER"
    NO_OPEN_QUESTION = "NO_OPEN_QUESTION"
    OPEN_QUESTION = "OPEN_QUESTION"
    NO_SUCH_OPTION = "NO_SUCH_OPTION"
    BAD_ARGUMENTS = "BAD_ARGUMENTS"
    NOT_THIS_KIND = "NOT_THIS_KIND"
    ITEM_CLOSED = "ITEM_CLOSED"
    UNCLEAR_ANSWER = "UNCLEAR_ANSWER"
    GOAL_NOT_OPEN = "GOAL_NOT_OPEN"
    MOVE_CONFLICT = "MOVE_CONFLICT"
    NOT_READ_BACK = "NOT_READ_BACK"
    NO_DECIDED_COMMENT = "NO_DECIDED_COMMENT"
    RELAY_BY_OPERATION = "RELAY_BY_OPERATION"
    NOT_OPEN = "NOT_OPEN"
    ALREADY_LINKED = "ALREADY_LINKED"
    LINK_CYCLE = "LINK_CYCLE"
    OTHER_REPO = "OTHER_REPO"
    PROPOSAL_DECLINED = "PROPOSAL_DECLINED"
    PROPOSAL_UNKNOWN = "PROPOSAL_UNKNOWN"
    PROPOSAL_STALE = "PROPOSAL_STALE"
    MAINTAINER_MOVE = "MAINTAINER_MOVE"
    LEVEL_PROPOSES = "LEVEL_PROPOSES"
    LINK_REFUSED = "LINK_REFUSED"
    WAIT_BY_OPERATION = "WAIT_BY_OPERATION"
    MENTION = "MENTION"
    MARKER_IN_TEXT = "MARKER_IN_TEXT"
    TOO_LONG = "TOO_LONG"
    LEAK = "LEAK"
    CYCLE = "CYCLE"
    CROSS_REPO = "CROSS_REPO"
    ISSUE_ON_PULL_REQUEST = "ISSUE_ON_PULL_REQUEST"
    WAITS_ON_ITSELF = "WAITS_ON_ITSELF"
    WAITED_CLOSED = "WAITED_CLOSED"
    SHORT_HEAD = "SHORT_HEAD"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    LEVELS_UNREADABLE = "LEVELS_UNREADABLE"
    MERGE_OTHER_REPO = "MERGE_OTHER_REPO"
    DECISION_LABELLED = "DECISION_LABELLED"
    ZONE_NEVER = "ZONE_NEVER"
    GATE_NO_VERDICT = "GATE_NO_VERDICT"
    GATE_NOT_READY = "GATE_NOT_READY"
    GATE_QUEUED = "GATE_QUEUED"
    HEAD_MOVED = "HEAD_MOVED"
    QUESTION_BY_OPERATION = "QUESTION_BY_OPERATION"
    DECIDED_BY_OPERATION = "DECIDED_BY_OPERATION"
    VERDICT_BY_OPERATION = "VERDICT_BY_OPERATION"
    SPEC_FOR_BY_OPERATION = "SPEC_FOR_BY_OPERATION"
    WRITER_BY_OPERATION = "WRITER_BY_OPERATION"
    UNKNOWN_ZONE = "UNKNOWN_ZONE"
    ASKED_BEFORE = "ASKED_BEFORE"
    CHECKS_PENDING = "CHECKS_PENDING"
    CHECKS_FAILED = "CHECKS_FAILED"
    ADVISORY = "ADVISORY"
    NOT_NOTIFY = "NOT_NOTIFY"
    FILES_UNREADABLE = "FILES_UNREADABLE"
    RECORD_MARKER = "RECORD_MARKER"
    MARKER_MALFORMED = "MARKER_MALFORMED"
    # spec 154's pr_gate.py part: each condition that keeps a pull request from READY, in --json only
    HEAD_CHECK_FAILED = "HEAD_CHECK_FAILED"
    HEAD_CHECK_PENDING = "HEAD_CHECK_PENDING"
    NO_CHECKS = "NO_CHECKS"
    MERGEABILITY_PENDING = "MERGEABILITY_PENDING"
    PR_CLOSED = "PR_CLOSED"
    HEAD_CONFLICTS = "HEAD_CONFLICTS"
    BASE_CHECK_FAILED = "BASE_CHECK_FAILED"
    BASE_CHECK_RERUNNING = "BASE_CHECK_RERUNNING"
    PLAN_REFUSED = "PLAN_REFUSED"
    SERVES_OTHER_GOAL = "SERVES_OTHER_GOAL"
    CLOSES_PART_OF = "CLOSES_PART_OF"
    CLOSES_CHECKED_ISSUE = "CLOSES_CHECKED_ISSUE"
    CLOSES_PULL_REQUEST = "CLOSES_PULL_REQUEST"
    DEPENDABOT_NUMBER = "DEPENDABOT_NUMBER"
    SPEC_NO_ISSUE = "SPEC_NO_ISSUE"
    APPROVED_SPEC_CHANGED = "APPROVED_SPEC_CHANGED"
    ZONE_ASK = "ZONE_ASK"
    DIRECTION_EDIT = "DIRECTION_EDIT"
    PROTECTED_AREA = "PROTECTED_AREA"
    ISSUE_QUESTION_OPEN = "ISSUE_QUESTION_OPEN"
    ANSWER_DIFFERS = "ANSWER_DIFFERS"
    ANSWER_NOT_RECOMMENDED = "ANSWER_NOT_RECOMMENDED"
    RELAY_UNCOUNTED = "RELAY_UNCOUNTED"
    QUESTION_NO_HEAD = "QUESTION_NO_HEAD"
    ACCEPTED_SPEC_UNDECIDED = "ACCEPTED_SPEC_UNDECIDED"
    FILE_OUTSIDE = "FILE_OUTSIDE"
    ALLOWANCE_UNREADABLE = "ALLOWANCE_UNREADABLE"
    ALLOWANCE_CUT_OFF = "ALLOWANCE_CUT_OFF"
    ALLOWANCE_EDITED = "ALLOWANCE_EDITED"
    VETO_OPEN = "VETO_OPEN"
    VETO_CUT_OFF = "VETO_CUT_OFF"
    UNREAD_TEXT = "UNREAD_TEXT"
    LEGACY_TEXT = "LEGACY_TEXT"
    UNREVIEWED_HEAD = "UNREVIEWED_HEAD"
    REVIEW_REFUSES = "REVIEW_REFUSES"
    REVIEW_UNCONFIRMED = "REVIEW_UNCONFIRMED"
    REVIEW_NO_WRITER = "REVIEW_NO_WRITER"
    COMMITS_UNREAD = "COMMITS_UNREAD"
    REVIEWER_PUSHED = "REVIEWER_PUSHED"
    COMMIT_WITHOUT_SESSION = "COMMIT_WITHOUT_SESSION"
    BEHIND_BASE = "BEHIND_BASE"
    REVERT_HELD = "REVERT_HELD"
    INCIDENT_HOLDS = "INCIDENT_HOLDS"
    WINDOW_CLOSED = "WINDOW_CLOSED"
    WINDOW_SPACING = "WINDOW_SPACING"
    FORK_FIRST = "FORK_FIRST"
    DRAFT_OWN = "DRAFT_OWN"
    DRAFT_PERSON = "DRAFT_PERSON"
    TEXT_EDITED = "TEXT_EDITED"
    PLAN_INCOMPLETE = "PLAN_INCOMPLETE"
    SERVES_UNLISTED = "SERVES_UNLISTED"
    DIRECTION_UNREADABLE = "DIRECTION_UNREADABLE"
    ORIGIN_SESSION = "ORIGIN_SESSION"
    FAILED = "FAILED"


# each code's rule source; a refusal may name a narrower one of the same rule. FAILED alone has none
RULES: dict[Code, str | None] = {
    Code.NOT_MAINTAINER: "D-68",
    Code.NO_OPEN_QUESTION: "S-055-5",
    Code.OPEN_QUESTION: "S-144-2",
    Code.NO_SUCH_OPTION: "S-107-3",
    Code.BAD_ARGUMENTS: "S-107-8",
    Code.NOT_THIS_KIND: "S-107-8",
    Code.ITEM_CLOSED: "S-108-3",
    Code.UNCLEAR_ANSWER: "S-107-5",
    Code.GOAL_NOT_OPEN: "D-173",
    Code.MOVE_CONFLICT: "S-108-4",
    Code.NOT_READ_BACK: "D-93",
    Code.NO_DECIDED_COMMENT: "D-103",
    Code.RELAY_BY_OPERATION: "S-143-8",
    Code.NOT_OPEN: "S-145-5",
    Code.ALREADY_LINKED: "S-145-5",
    Code.LINK_CYCLE: "S-145-5",
    Code.OTHER_REPO: "S-145-5",
    Code.PROPOSAL_DECLINED: "S-145-12",
    Code.PROPOSAL_UNKNOWN: "S-145-10",
    Code.PROPOSAL_STALE: "S-145-10",
    Code.MAINTAINER_MOVE: "S-145-8",
    Code.LEVEL_PROPOSES: "S-145-9",
    Code.LINK_REFUSED: "S-145-10",
    Code.WAIT_BY_OPERATION: "S-147-10",
    Code.MENTION: "D-61",
    Code.MARKER_IN_TEXT: "S-090-4",
    Code.TOO_LONG: "S-050-5",
    Code.LEAK: "D-94",
    Code.CYCLE: "S-041-11",
    Code.CROSS_REPO: "S-038-11",
    Code.ISSUE_ON_PULL_REQUEST: "S-017-9",
    Code.WAITS_ON_ITSELF: "S-041-11",
    Code.WAITED_CLOSED: "D-111",
    Code.SHORT_HEAD: "S-030-24",
    Code.METHOD_NOT_ALLOWED: "S-072-6",
    Code.LEVELS_UNREADABLE: "S-030-13",
    Code.MERGE_OTHER_REPO: "S-030-13",
    Code.DECISION_LABELLED: "S-030-23",
    Code.ZONE_NEVER: "D-48",
    Code.GATE_NO_VERDICT: "S-055-3",
    Code.GATE_NOT_READY: "S-055-1",
    Code.GATE_QUEUED: "S-056-8",
    Code.HEAD_MOVED: "S-055-2",
    Code.QUESTION_BY_OPERATION: "S-150-12",
    Code.DECIDED_BY_OPERATION: "S-150-12",
    Code.VERDICT_BY_OPERATION: "S-150-12",
    Code.SPEC_FOR_BY_OPERATION: "S-160-3",
    Code.WRITER_BY_OPERATION: "S-160-3",
    Code.UNKNOWN_ZONE: "D-130",
    Code.ASKED_BEFORE: "D-182",
    Code.CHECKS_PENDING: "S-150-2",
    Code.CHECKS_FAILED: "S-150-2",
    Code.ADVISORY: "D-104",
    Code.NOT_NOTIFY: "S-150-8",
    Code.FILES_UNREADABLE: "D-177",
    Code.RECORD_MARKER: "S-150-11",
    Code.MARKER_MALFORMED: "S-160-7",
    Code.HEAD_CHECK_FAILED: "S-154-5",
    Code.HEAD_CHECK_PENDING: "S-154-5",
    Code.NO_CHECKS: "S-154-5",
    Code.MERGEABILITY_PENDING: "S-154-5",
    Code.PR_CLOSED: "S-154-5",
    Code.HEAD_CONFLICTS: "S-154-5",
    Code.BASE_CHECK_FAILED: "D-75",
    Code.BASE_CHECK_RERUNNING: "D-75",
    Code.PLAN_REFUSED: "S-024-7",
    Code.SERVES_OTHER_GOAL: "S-154-5",
    Code.CLOSES_PART_OF: "D-79",
    Code.CLOSES_CHECKED_ISSUE: "D-79",
    Code.CLOSES_PULL_REQUEST: "S-154-5",
    Code.DEPENDABOT_NUMBER: "S-154-5",
    Code.SPEC_NO_ISSUE: "S-053-9",
    Code.APPROVED_SPEC_CHANGED: "D-81",
    Code.ZONE_ASK: "D-48",
    Code.DIRECTION_EDIT: "D-34",
    Code.PROTECTED_AREA: "D-34",
    Code.ISSUE_QUESTION_OPEN: "S-154-5",
    Code.ANSWER_DIFFERS: "S-055-5",
    Code.ANSWER_NOT_RECOMMENDED: "S-055-5",
    Code.RELAY_UNCOUNTED: "D-93",
    Code.QUESTION_NO_HEAD: "S-055-5",
    Code.ACCEPTED_SPEC_UNDECIDED: "S-067-8",
    Code.FILE_OUTSIDE: "S-085-4",
    Code.ALLOWANCE_UNREADABLE: "S-085-8",
    Code.ALLOWANCE_CUT_OFF: "S-085-8",
    Code.ALLOWANCE_EDITED: "D-106",
    Code.VETO_OPEN: "D-48",
    Code.VETO_CUT_OFF: "S-154-5",
    Code.UNREAD_TEXT: "S-160-13",
    Code.LEGACY_TEXT: "S-160-34",
    Code.UNREVIEWED_HEAD: "D-132",
    Code.REVIEW_REFUSES: "S-075-7",
    Code.REVIEW_UNCONFIRMED: "S-075-7",
    Code.REVIEW_NO_WRITER: "S-118-11",
    Code.COMMITS_UNREAD: "S-118-13",
    Code.REVIEWER_PUSHED: "S-118-9",
    Code.COMMIT_WITHOUT_SESSION: "S-118-12",
    Code.BEHIND_BASE: "D-119",
    Code.REVERT_HELD: "S-079-12",
    Code.INCIDENT_HOLDS: "S-154-5",
    Code.WINDOW_CLOSED: "S-056-4",
    Code.WINDOW_SPACING: "S-056-5",
    Code.FORK_FIRST: "D-218",
    Code.DRAFT_OWN: "D-67",
    Code.DRAFT_PERSON: "D-67",
    Code.TEXT_EDITED: "S-160-10",
    Code.PLAN_INCOMPLETE: "S-055-17",
    Code.SERVES_UNLISTED: "S-055-17",
    Code.DIRECTION_UNREADABLE: "S-055-17",
    Code.ORIGIN_SESSION: "S-119-5",
    Code.FAILED: None,
}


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
            raise ReleaseError(f"a refusal's code is a Code; got {self.code!r}")
        if self.rule is not None and self.code is Code.FAILED:
            raise ReleaseError("a FAILED refusal names no rule")

    @property
    def source(self) -> str | None:
        return self.rule if self.rule is not None else RULES[self.code]

    def as_dict(self) -> dict[str, str | None]:
        return {
            "code": self.code.value,
            "rule": self.source,
            "message": self.message,
            "fix": self.fix,
            "next": self.next.value,
        }


class Refused(ReleaseError):
    """An operation's refusal: every rule that failed, in one call. A ReleaseError, so the CLI
    exits 2 and the gate's tick record keeps the first refusal's fix (spec 048)"""

    def __init__(self, refusals: Sequence[Refusal]) -> None:
        if not refusals:
            raise ReleaseError("a refusal names at least one rule")
        self.refusals = tuple(refusals)
        super().__init__("; ".join(r.message for r in self.refusals), self.refusals[0].fix)

    def lines(self) -> list[str]:
        """Each refusal as its stderr line reads without --json: `<CODE>: <message>`"""
        return [f"{r.code.value}: {r.message}" for r in self.refusals]


def refuse(code: Code, message: str, fix: str | None = None, next: Next = Next.YOU, rule: str | None = None) -> Refused:
    """One refusal, ready to raise"""
    return Refused([Refusal(code, message, fix, next, rule)])


def collect(*refusals: Refusal | None) -> None:
    """Raise every refusal given, in one Refused; nothing when all are None"""
    found = [r for r in refusals if r is not None]
    if found:
        raise Refused(found)


@dataclass(frozen=True, slots=True)
class Done:
    """An operation's result: the comment it wrote (None on a dry run), whether needs-decision
    came off, on a dry run the lines it would write, and the keys one operation adds, such as
    progress's `created` and wait's `link` (spec 147). touched names every item the operation
    wrote on, none on a dry run (S-158-23); wrote names each write as a `model.Change`, in the
    order made, none on a dry run (spec 158 section 11); both stay out of the JSON object"""

    comment: str | None
    dry_run: bool
    label_removed: bool
    lines: tuple[str, ...] = ()
    extra: tuple[tuple[str, object], ...] = ()
    touched: tuple[ItemRef, ...] = field(kw_only=True)
    wrote: tuple[Change, ...] = field(kw_only=True, default=())

    def __post_init__(self) -> None:
        if not isinstance(self.touched, tuple) or not all(isinstance(ref, ItemRef) for ref in self.touched):
            raise ReleaseError(f"Done.touched holds ItemRefs alone, not {self.touched!r}")
        if self.dry_run and self.touched:
            raise ReleaseError(f"a dry run writes nothing, so it touches nothing, not {self.touched!r}")
        checked(self.wrote, "Done.wrote")
        if self.dry_run and self.wrote:
            raise ReleaseError(f"a dry run writes nothing, so it names no change, not {self.wrote!r}")

    def as_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "comment": self.comment,
            "dry_run": self.dry_run,
            "label_removed": self.label_removed,
            **dict(self.extra),
        }
        if self.dry_run:
            result["lines"] = list(self.lines)
        return result


def checked(wrote: object, what: str) -> tuple[Change, ...]:
    """wrote, when it is a tuple of `model.Change`s; else a ReleaseError naming what holds it"""
    if not isinstance(wrote, tuple) or not all(isinstance(change, CHANGES) for change in wrote):
        raise ReleaseError(f"{what} holds model.Changes alone, not {wrote!r}")
    return wrote


def settle(done: Done, items: ItemWrites) -> Done:
    """S-158-7, S-158-23, spec 158 section 11: the shared path after an operation's writes: apply
    the changes it names to the items' rows and the kept listing (`model.ItemWrites.apply`), then
    drop the rows of the items it wrote on that no change updated, so the next reader reads them
    from GitHub. Every adapter runs it on every `Done` it gets; it reads nothing. The `Done`, as it
    was"""
    updated = items.apply(done.wrote) if done.wrote else frozenset()
    rest = tuple(ref for ref in done.touched if ref not in updated)
    if rest:
        items.forget(rest)
    return done


class Written(ReleaseError):
    """A step after the relay failed: the comment is on the item, so a retry must not write it
    again; --json names it as `written` beside the FAILED refusal. touched names the items it
    wrote on, as `Done.touched` would have, and wrote the writes it made, as `Done.wrote` would
    have, so the adapter settles them all the same (#2934)"""

    def __init__(
        self, message: str, comment: str, *, touched: tuple[ItemRef, ...], wrote: tuple[Change, ...] = ()
    ) -> None:
        super().__init__(message)
        if not touched or not all(isinstance(ref, ItemRef) for ref in touched):
            raise ReleaseError(f"a write names the items it touched, not {touched!r}")
        self.comment = comment
        self.touched = touched
        self.wrote = checked(wrote, "Written.wrote")  # spec 158 section 11: the writes before the failure


def failure(error: ReleaseError) -> Refused:
    """A failure that is no rule's, such as a GitHub read that failed, as the refusal FAILED
    (S-143-5); a Refused as it is"""
    if isinstance(error, Refused):
        return error
    return Refused([Refusal(Code.FAILED, str(error), None, Next.YOU)])


def as_json(operation: str, item: str, outcome: Done | ReleaseError, written: str | None = None) -> str:
    """The one JSON object every operation's --json prints (S-143-2, S-143-3). written, or a
    Written outcome's comment, is the relay a failure after it left on the item: the object then
    carries `written`, its URL, so a caller doesn't post the relay again"""
    if isinstance(outcome, Done):
        return json.dumps({"ok": True, "operation": operation, "item": item, "result": outcome.as_dict()})
    refused = failure(outcome)
    found: dict[str, object] = {
        "ok": False,
        "operation": operation,
        "item": item,
        "refusals": [r.as_dict() for r in refused.refusals],
    }
    comment = outcome.comment if isinstance(outcome, Written) else written
    if comment is not None:
        found["written"] = comment
    return json.dumps(found)
