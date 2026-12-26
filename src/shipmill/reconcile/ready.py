"""The checks right before a launch (spec 173, slice 16): Claude's login, GitHub, a hand-off still due, the plugin
and its hooks. One that fails stops the launch and may pause the host for every gate (D-167). What passes is
`Ready`, which the launch step starts sessions from"""

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from functools import partial
from typing import Protocol

from shipmill.domain.gate.change_check import Changes, Source
from shipmill.domain.gate.credential import ClaudeAuth
from shipmill.domain.gate.decision import PluginRead, TickDecision
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.item_identity import cut, subjects
from shipmill.domain.gate.launch_preflight import (
    GitHubVerdict,
    HookVerdict,
    LaunchRefusal,
    dead_again,
    github_stops,
    hooks_stop,
    login_stops,
)
from shipmill.domain.gate.watch_row import ISSUES, WatchRow

HANDOFF_DUE = f"{ISSUES} HANDOFF_DUE"


class Preflights[Identity](Protocol):
    """What a launch asks first. Each gives None where the gate has no such check"""

    def login(self) -> ClaudeAuth | None: ...

    def note_login(self, passes: bool) -> None:
        """#500: a failing login is one episode on record until a tick passes"""
        ...

    def github(self, identity: Identity | None) -> GitHubVerdict | None: ...

    def plugin(self) -> PluginRead | None: ...

    def hooks(self) -> HookVerdict | None: ...

    def prepare(self, identity: Identity | None) -> None:
        """The App's environment for a session, refused when it can't be made"""
        ...

    def pause_host(self, refused: LaunchRefusal) -> None:
        """#2492: a refusal that is the host's pauses it, the first gate to find it writing the pause"""
        ...


@dataclass(frozen=True, slots=True)
class Launching[Identity]:
    """What the checks go by"""

    preflights: Preflights[Identity]
    timed: Callable[[str], AbstractContextManager[None]]
    headless: bool
    identity: Identity | None

    def refused(self, decision: TickDecision) -> None:
        checks = decision.checks
        plugin = None if checks.plugin is None else checks.plugin.loads()
        self.preflights.pause_host(LaunchRefusal(decision.action, checks.login, checks.github, checks.hooks, plugin))


def signed_in[Identity](step: Launching[Identity], decision: TickDecision) -> TickDecision:
    """#500, spec 048: a launch asks whether Claude Code signs in here, then whether the identity its session
    writes with reaches the repo. Any other decision asks nothing"""
    if decision.action is not Action.LAUNCH:
        return decision
    with step.timed("preflights"):
        after = _asked(step, decision)
    if after.action is not Action.LAUNCH:
        step.refused(after)
    return after


def _asked[Identity](step: Launching[Identity], decision: TickDecision) -> TickDecision:
    login = step.preflights.login()
    checks = replace(decision.checks, login=login)
    if login is not None:
        step.preflights.note_login(login.ok)
        stop = login_stops(login)
        if stop is not None:
            return decision.stopped(stop.action, stop.reason, checks)
    github = step.preflights.github(step.identity)
    checks = replace(checks, github=github)
    stop = None if github is None else github_stops(github)
    return replace(decision, checks=checks) if stop is None else decision.stopped(stop.action, stop.reason, checks)


def self_tested[Identity](step: Launching[Identity], decision: TickDecision) -> TickDecision:
    """Spec 031, S-026-16: the plugin a session would load, read and reported, then the self-test of its hooks,
    whose failure stops a headless launch"""
    with step.timed("preflights"):
        plugin = step.preflights.plugin()
        hooks = step.preflights.hooks()
    checks = replace(decision.checks, plugin=plugin, hooks=hooks)
    stop = None if hooks is None else hooks_stop(hooks, step.headless)
    return replace(decision, checks=checks) if stop is None else decision.stopped(stop.action, stop.reason, checks)


def still_due(decision: TickDecision, read: Callable[[], Sequence[WatchRow]]) -> TickDecision:
    """S-061-12, S-061-13: a hand-off is read again right before its launch, and cut to the subjects still due.
    With none, QUIET, and nothing is recorded, so the next tick walks again"""
    handing = decision.handing
    if decision.action is not Action.LAUNCH or handing is None or handing.item.kind != HANDOFF_DUE:
        return decision
    numbers = subjects(handing.item) or ()
    due = {n for row in read() if row.kind == HANDOFF_DUE for n in subjects(row) or ()}
    still = tuple(n for n in numbers if n in due)
    if len(still) == len(numbers) and still:
        return decision
    if not still:
        named = " ".join(f"#{n}" for n in numbers)
        reason = f"HANDOFF_DUE {named} read again: no longer due; the next tick walks again"
        return replace(decision, action=Action.QUIET, reason=reason, handing=None, writes_as=None, asks_as=None)
    idle = tuple((n, days) for n, days in handing.idle if n in still)
    return replace(decision, handing=replace(handing, item=cut(handing.item, still), subjects=still, idle=idle))


def after_death(decision: TickDecision) -> TickDecision:
    """#500: a launch after a session that ended dead says so; its session still starts"""
    stop = dead_again(decision.facts.dead, 1) if decision.action is Action.LAUNCH else None
    return decision if stop is None else replace(decision, action=stop.action, reason=stop.reason)


def shown[Identity](
    step: Launching[Identity], decision: TickDecision, source: Source, changes: Changes
) -> TickDecision:
    """A dry run's launch: every check read, and nothing started"""
    return after_death(still_due(self_tested(step, decision), partial(source.tier, 6, changes)))
