"""The command's tick behind the old gate's parameters, as the golden cases call it (spec 173), and its report as
the old gate's return, which the cases' own asserts read. Slice 22 deletes this file"""

import dataclasses
from dataclasses import replace
from typing import Any

from shipmill import gate as old
from shipmill.commands.gate import Plugin, Prechecker, Tick, tick
from shipmill.domain.gate.decision import TickDecision
from shipmill.domain.gate.tick_report import TickReport
from shipmill.github_auth import GitHubAuth
from shipmill.hooks import HookTest
from shipmill.policy.agents import Mode
from shipmill.policy.refused_key import RefusedKey
from shipmill.reconcile.deciding import NO_WALK
from shipmill.reconcile.state_read import StateRead

TAKEN = {f.name for f in dataclasses.fields(Tick) if f.init}


def given_as_tick(**given: Any) -> Tick:
    """What a case gives the old gate, as the command's: None is the same as nothing given"""
    given = {name: value for name, value in given.items() if value is not None}
    if unknown := sorted(set(given) - TAKEN):
        raise TypeError(f"the command's tick takes no {unknown}")
    findings = given["findings"]

    def source(read: StateRead) -> Any:
        return old.as_source(findings(read))

    checks = given.pop("precheck", None)
    if checks is not None:
        given["precheck"] = Prechecker(checks.transport, checks.workflows, checks.branch, checks.queued)
    return Tick(**given | {"findings": source})


def gate(**given: Any) -> TickReport:
    return tick(given_as_tick(**given))


def _decision(found: TickDecision) -> old.Decision:
    """The old gate's record of v2's decision, for `--json` and the lines until slice 18 has v2's"""
    facts, handing, walk, checks = found.facts, found.handing, found.walk, found.checks
    said = None if walk is None else walk.said
    work = () if walk is None or walk.taken is None else (walk.taken,)
    mode = None if facts.headless is None else Mode.HEADLESS if facts.headless else Mode.INTERACTIVE
    decision = old.Decision(
        found.action,
        found.reason,
        work if handing is None else (handing.item,),
        identity=found.writes_as,
        asks_as=found.asks_as,
        mode=mode,
        detached=facts.detached,
        dead=facts.dead,
        credential=facts.credential,
        loaded=checks.plugin.raw if isinstance(checks.plugin, Plugin) else None,
        hooks=checks.hooks if isinstance(checks.hooks, HookTest) else None,
        auth=checks.login,
        github=checks.github if isinstance(checks.github, GitHubAuth) else None,
        running=found.running,
        in_flight=found.in_flight,
    )
    if handing is not None:
        decision = replace(
            decision,
            stop=handing.finished,
            tier=handing.tier,
            subjects=handing.subjects,
            idle=handing.idle,
            more=handing.more,
        )
    if walk is None or said is None:
        return decision
    return replace(
        decision,
        walk=None if said.run is NO_WALK else said.run,
        decisions=walk.asked,
        upgrades=said.upgrades,
        permissions=said.permissions,
        cache_error=walk.unkept,
        questions=said.questions,
        wip=said.wip,
        held=said.held,
        rows=walk.rows,
        listing=walk.listing,
        items=walk.items,
    )


def as_old(report: TickReport) -> tuple[old.Decision, str | None, tuple[Any, ...], tuple[Any, ...]]:
    """The old gate's return, which the cases' own asserts read"""
    decision = _decision(report.decision)
    one, told, beside, launch = report.launch.chosen, report.told, report.beside, report.launch
    shown = replace(
        decision,
        verify=one.verify,
        sandbox_grant=one.grant,
        follow=one.follow,
        starts=tuple(old.SessionStart(begun.session, begun.at) for begun in launch.begun),
        ready=launch.ready,
        denied=beside.denied,
        live=beside.live,
        not_taken=beside.not_taken,
        items=beside.items,
        refused=tuple(one for one in told.refused if isinstance(one, RefusedKey)),
        reads_as=told.reads_as,
        sandbox_refused=beside.sandbox_refused,
        switched=told.switched,
        walk=report.walk,
        prune=report.prune,
        catch_up=report.catch_up,
        history_error=report.history_error,
    )
    return shown, one.session, report.waiting, report.pruned
