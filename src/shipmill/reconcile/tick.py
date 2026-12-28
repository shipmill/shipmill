"""One tick of the gate, up to the launch (spec 173, slice 16): the order of its steps and nothing else. Each step
either ends the tick or hands on what it found. The first half reads GitHub only for the pre-check and the hold;
the second half refreshes the checkout, reads the state and walks it. A step that writes says so on its port, and a
dry run's ports write nothing

The order holds for reasons a case each proves: a running session renews its claims before the host's own pauses are
read, a stalled one is stopped only where no hold is on (D-15), an ended one's claims are released before its
credential's pause decides, unless its end paused the host"""

from dataclasses import replace
from functools import cache

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision import TickDecision, TickFacts, TickWalk, WalkSaid
from shipmill.reconcile.deciding import NO_WALK, Ready, walk_and_decide
from shipmill.reconcile.opening import Found, Opened, before_reads, open_tick, paused_early
from shipmill.reconcile.pausing import refused_by_limit
from shipmill.reconcile.running import (
    Holding,
)
from shipmill.reconcile.settling import settle_config, settle_sessions
from shipmill.reconcile.tick_ports import Ended, Given, Ports


def tick(ports: Ports, given: Given) -> Ended | Ready:
    """The whole tick up to its launch. The settings are read at most twice, each time only when a step asks: once
    for the steps before the refresh, which may move the config, and once after it (R-3)"""
    before = replace(ports, settings=cache(ports.settings))
    opened = open_tick(before, given)
    if isinstance(opened, Ended):
        return opened
    found = steps(before, ports, given, opened)
    kept = opened.step.past.kept
    return walked_past(found, kept[0], opened) if kept and isinstance(found, Ended) else found


def walked_past(found: Ended, first: Holding, opened: Opened) -> Ended:
    """#3220: whatever ended a dry run with --walk that went on past a running session, it prints the RUNNING a
    real tick stops at, with the listing when its walk made one"""
    walk = found.decision.walk
    listing = None if walk is None else walk.listing
    shown = None if listing is None else TickWalk(WalkSaid(NO_WALK), listing=listing)
    return Ended(TickDecision(first.action, first.reason, TickFacts(opened.kind), first.running, shown), found.waiting)


def steps(before: Ports, ports: Ports, given: Given, opened: Opened) -> Ended | Ready:
    """A GitHub call the limit refuses ends the tick PAUSED, never ERROR (S-155-12), and leaves precheck.json as the
    tick found it, so the next one walks again (#2200)"""
    found: Found | Ended | None = None
    try:
        found = before_reads(before, given, opened)
        return found if isinstance(found, Ended) else settled_on(before, ports, given, opened, found)
    except ShipmillError as exc:
        reason = refused_by_limit(before.pauses, exc)
        if reason is None:
            raise
        if isinstance(found, Found) and found.precheck is not None:
            ports.keep_precheck(found.precheck.kept)
        return paused_early(before, given, opened, reason)


def settled_on(before: Ports, ports: Ports, given: Given, opened: Opened, found: Found) -> Ended | Ready:
    lived = settle_sessions(before, given, opened, found)
    if isinstance(lived, Ended):
        return lived
    settled = settle_config(ports, given, opened, found, lived)
    if isinstance(settled, Ended):
        return settled
    return walk_and_decide(ports, given, opened, found, settled)
