"""The gate's own prune of worktrees (specs 002 and 045; spec 173, slice 17): when it is due, and its record"""

import datetime as dt
from collections.abc import Callable, Sequence
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import PruneDue, PruneRecord, PruneRun
from shipmill.domain.gate.worktrees import Judged, TreeVerdict
from shipmill.ops.limit_report import first_line


class PruneFile(Protocol):
    """prune.json"""

    def prune(self) -> PruneRecord | None: ...

    def keep_prune(self, record: PruneRecord) -> None: ...


def prune_due(last: PruneRecord | None, hours: Callable[[], int], now: dt.datetime) -> PruneDue:
    if last is None:
        return PruneDue(True, None)
    at = last.at + dt.timedelta(hours=hours())
    return PruneDue(now >= at, at)


def prune_step(
    file: PruneFile,
    hours: Callable[[], int],
    judge: Callable[[bool], Sequence[Judged]],
    now: dt.datetime,
    dry_run: bool,
    limited: bool = False,
) -> tuple[PruneRun, tuple[Judged, ...]]:
    """Spec 045: the worktrees a due prune removed, its attempt on record. A dry run judges on the same schedule,
    and removes and writes nothing (S-045-9). A shipmill error is the run's error.
    limited: GitHub's limit paused the tick, so a due prune, which reads GitHub, is left with no attempt on
    record, and the next tick finds it due (S-114-9, #3792)
    judge: every worktree as the prune leaves it, or on a dry run would"""
    try:
        last = file.prune()
        due = prune_due(last, hours, now)
    except ShipmillError as exc:  # nothing ran, and prune.json stays for a person to read
        return PruneRun(False, first_line(exc)), ()
    said = due if dry_run else None
    if limited or not due.due:
        return PruneRun(False, due=said), ()
    try:
        judged = judge(dry_run)
    except ShipmillError as exc:
        error = first_line(exc)
        if not dry_run:
            since = now if last is None or last.failing_since is None else last.failing_since
            file.keep_prune(PruneRecord(now, False, error, since, 0))
        return PruneRun(True, error, said), ()
    gone = TreeVerdict.WOULD_REMOVE if dry_run else TreeVerdict.REMOVED
    pruned = tuple(one for one in judged if one.verdict is gone)
    if not dry_run:
        file.keep_prune(PruneRecord(now, True, None, None, len(pruned)))
    return PruneRun(True, due=said), pruned
