"""The command's tick behind the old gate's parameters, as the golden cases call it (spec 173). Slice 22 deletes
this file"""

import dataclasses
import datetime as dt
from collections.abc import Callable, Sequence
from typing import Any

from shipmill.commands.gate import Prechecker, PrunedTrees, Tick, tick
from shipmill.domain.gate.change_check import Source
from shipmill.domain.gate.tick_report import TickReport
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.host.claude_session import Claude
from shipmill.host.git import Git
from shipmill.policy.agents import AgentsConfig
from shipmill.policy.autonomy import Hold
from shipmill.reconcile.state_read import StateRead
from shipmill.reconcile.walk import Rows

TAKEN = {f.name for f in dataclasses.fields(Tick) if f.init}


def given_as_tick(**given: Any) -> Tick:
    """What a case gives the old gate, as the command's: None is the same as nothing given"""
    given = {name: value for name, value in given.items() if value is not None}
    if unknown := sorted(set(given) - TAKEN):
        raise TypeError(f"the command's tick takes no {unknown}")
    findings = given["findings"]

    def source(read: StateRead) -> Any:
        found = findings(read)
        return Rows(tuple(found)) if isinstance(found, Sequence) else found

    checks = given.pop("precheck", None)
    if checks is not None:
        given["precheck"] = Prechecker(checks.transport, checks.workflows, checks.branch, checks.queued)
    return Tick(**given | {"findings": source})


def gate(
    git: Git,
    repo: str,
    config: Callable[[], AgentsConfig],
    claude: Claude,
    findings: Callable[[StateRead], Source | Sequence[WatchRow]],
    now: dt.datetime,
    hold: Callable[[], Hold],
    worktrees: PrunedTrees,
    **given: Any,
) -> TickReport:
    asked = given_as_tick(
        git=git,
        repo=repo,
        config=config,
        claude=claude,
        findings=findings,
        now=now,
        hold=hold,
        worktrees=worktrees,
        **given,
    )
    return tick(asked)
