"""The merge gate's verdict of one pull request: its words and exit codes, their rank, the reasons
found and the word they make (`Gate`), and the head's checks as GitHub's rollup gives them. Pure: each
reason comes from the read that found it, a text, with its code as `ops.gate_reason.Reason`"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from shipmill.domain.grammar import CHECK_TIME

GREEN = {"SUCCESS", "NEUTRAL", "SKIPPED"}
READY, FAILED, PENDING, BLOCKED, NEEDS_DECISION, REFUSED, MAINTAINER_ONLY, DRAFT = 0, 1, 3, 4, 5, 6, 7, 8
UNREVIEWED = 9  # an agent's code PR no review record covers (spec 055)
QUEUED = 10  # a held PR outside the land window or inside its spacing (spec 056)
VERDICT_NAMES = {
    READY: "READY",
    FAILED: "FAILED",
    PENDING: "PENDING",
    QUEUED: "QUEUED",
    BLOCKED: "BLOCKED",
    NEEDS_DECISION: "NEEDS_DECISION",
    REFUSED: "REFUSED",
    MAINTAINER_ONLY: "MAINTAINER_ONLY",
    DRAFT: "DRAFT",
    UNREVIEWED: "UNREVIEWED",
}
# the worst verdict last: MAINTAINER_ONLY ranks above NEEDS_DECISION and below REFUSED (spec 030); DRAFT
# ranks above BLOCKED and below the verdicts that ask something of the maintainer (D-52, kept by D-67);
# QUEUED (spec 056) and UNREVIEWED (spec 055) rank between PENDING and BLOCKED, QUEUED first: it
# only waits, an unreviewed PR waits on a review
RANK = (READY, FAILED, PENDING, QUEUED, UNREVIEWED, BLOCKED, DRAFT, NEEDS_DECISION, MAINTAINER_ONLY, REFUSED)
# a base check that finished so is not red: the PR's green, and a run cancelled or gone stale (D-75)
NOT_RED = GREEN | {"CANCELLED", "STALE"}


class GateError(Exception):
    """A state the gate can't judge: it stops with exit 2 and the message"""


@dataclass(frozen=True)
class Check:
    name: str
    done: bool
    conclusion: str
    # a pending check's own word, its pending line's suffix (#1014): queued, running since HH:MM
    # UTC, or a status context's pending; a queued check waits, it isn't stalled
    waits: str = ""


@dataclass(frozen=True)
class Gate:
    number: int
    state: str
    mergeable: str
    base: str
    head: str  # the full headRefOid it judged, the verdict line's head= for --match-head-commit (#1017)
    checks: tuple[Check, ...]
    refused: tuple[str, ...] = ()  # why an agent's PR is refused for its plan, or any PR for its closers (D-76)
    asks: tuple[str, ...] = ()  # why the PR waits on the maintainer
    never: tuple[str, ...] = ()  # the never zones: only the maintainer merges it, by hand (spec 030)
    notices: tuple[str, ...] = ()  # the notify zones: decided without waiting, the verdict kept
    draft: bool = False  # a person's is theirs until marked ready (D-67)
    spec: tuple[str, ...] = ()  # why a spec PR is refused: it names no open feature issue (spec 053)
    own: bool = False  # a draft the --bot-login authored: a gate session marks it ready (D-67, #914)
    base_red: tuple[str, ...] = ()  # the base head's failed checks the PR doesn't repair (D-75)
    base_repairs: tuple[str, ...] = ()  # the ones it repairs (repairs_of), for the reviewer to check
    base_pending: tuple[str, ...] = ()  # the base head's checks rerunning after a failure, not green yet (#1310)
    unreviewed: str = ""  # why an agent's code PR that reads READY otherwise has no review record (spec 055)
    queued: tuple[str, ...] = ()  # why a held PR waits for the land window or its spacing (spec 056)
    vetoes: tuple[str, ...] = ()  # the unhandled vetoes of a decision taken at notify (D-48, #1309)
    # a text owed a reading with none bound, or a malformed marker line, on it or its issues (S-160-13)
    unread: tuple[str, ...] = ()
    spec_asks: tuple[str, ...] = ()  # the approved specs it changes past format: the answer lifts them (#1311)
    revert: str = ""  # why the App's revert PR waits for a person below [autonomy] revert = "act" (spec 079)
    incidents: tuple[str, ...] = ()  # the open incidents on the latest deploy that hold it (#1481)
    files: tuple[str, ...] = ()  # an agent's changed files its issues don't allow, or why that can't be read (spec 085)
    carried: str = ""  # the answer carried over a rebase that only brought main's changes (S-055-20, D-108)
    behind: str = ""  # why an otherwise READY head lacks its base branch's current tip (#1944)
    questions: tuple[str, ...] = ()  # the issues it names that wait on their question: only it lifts them (#1942)
    # --park: how a MAINTAINER_ONLY PR (#2341), or a reviewed one with no checks in a repo without
    # pull-request CI (#2712), was parked for the maintainer
    parked: str = ""

    @property
    def verdict(self) -> int:
        if self.state != "OPEN":
            return BLOCKED
        if self.draft:
            return DRAFT
        if self.mergeable == "CONFLICTING" or self.vetoes or self.unread:
            return BLOCKED
        if self.refused or self.spec:
            return REFUSED
        if self.never:
            return MAINTAINER_ONLY
        if self.asks or self.spec_asks or self.files or self.questions:
            return NEEDS_DECISION
        if self.base_red or any(c.done and c.conclusion not in GREEN for c in self.checks):
            return FAILED
        if (
            not self.checks
            or any(not c.done for c in self.checks)
            or self.mergeable != "MERGEABLE"
            or self.base_pending
        ):
            return PENDING
        if self.unreviewed:
            return UNREVIEWED
        if self.behind or self.revert or self.incidents:  # only an otherwise READY PR carries them (#1944, spec 079)
            return BLOCKED
        if self.queued:  # QUEUED only takes READY's place (spec 056)
            return QUEUED
        return READY


def check_of(entry: dict[str, Any]) -> Check:
    """A CheckRun (status, conclusion) or a StatusContext (state)"""
    if "state" in entry and "status" not in entry:
        state = str(entry["state"])
        pending = state == "PENDING"
        return Check(str(entry.get("context", "?")), not pending, state, "pending" if pending else "")
    status = str(entry.get("status", ""))
    done = status == "COMPLETED"
    return Check(str(entry.get("name", "?")), done, str(entry.get("conclusion") or ""), "" if done else waits_of(entry))


def waits_of(entry: dict[str, Any]) -> str:
    """What a CheckRun not completed does, from its own status and startedAt: running since
    its start, else its status (queued, waiting, ...) lowercased"""
    status = str(entry.get("status", ""))
    if status != "IN_PROGRESS":
        return status.lower() or "pending"
    started = started_of(entry)
    if started is None:
        return "running"
    return f"running since {started.astimezone(UTC).strftime('%H:%M UTC')}"


def started_of(entry: dict[str, Any]) -> datetime | None:
    """When the entry started, as gh gives it for both shapes (a StatusContext's createdAt);
    None when it hasn't (missing, or gh's zero time for a queued run)"""
    raw = entry.get("startedAt")
    if raw is None or raw == "":
        return None
    started = moment(raw, "a check's startedAt")
    return None if started.year == 1 else started


def moment(raw: object, what: str) -> datetime:
    """A GitHub timestamp, with its zone; anything else stops the gate"""
    if not isinstance(raw, str) or CHECK_TIME.fullmatch(raw) is None:
        raise GateError(f"{what} is not a timestamp: {raw!r}")
    try:
        return datetime.fromisoformat(raw)
    except ValueError as error:
        raise GateError(f"{what} is not a timestamp: {raw!r}") from error


def newest_checks(rollup: Iterable[dict[str, Any]]) -> tuple[Check, ...]:
    return tuple(check_of(entry) for entry in newest_entries(rollup))


def key_of(entry: dict[str, Any]) -> tuple[str, ...]:
    """Which check an entry is a run of: a CheckRun's (workflowName, name), a StatusContext's context"""
    if "state" in entry and "status" not in entry:
        return ("status", str(entry.get("context", "?")))
    return ("run", str(entry.get("workflowName") or ""), str(entry.get("name", "?")))


def newest_entries(rollup: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """One check per CheckRun (workflowName, name) or StatusContext context: a head checked
    twice (a PR closed and reopened) lists both runs, and only the newest counts (#962). The
    later start wins; without both starts the later rollup entry does, except that a run
    not started and not done is never replaced by a started one, so a run in flight is
    never hidden behind an older pass wherever the rollup lists it"""
    newest: dict[tuple[str, ...], tuple[datetime | None, dict[str, Any]]] = {}
    for entry in rollup:
        key = key_of(entry)
        started = started_of(entry)
        kept = newest.get(key)
        if kept is None or started is None:
            newest[key] = (started, entry)
        elif kept[0] is None:
            if check_of(kept[1]).done:
                newest[key] = (started, entry)
        elif started >= kept[0]:
            newest[key] = (started, entry)
    return [entry for _, entry in newest.values()]
