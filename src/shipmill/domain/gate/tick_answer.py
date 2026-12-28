"""`shipmill gate --json`: a tick's report as a script reads it (specs 004 to 158; spec 173, slice 18). Its keys and
their order are a contract. A key a tick may leave out says so beside it; any other is there, null when it has
nothing to say"""

from shipmill.domain.gate.gate_records import NOT_TAKEN, READS_AS, SWITCHED_KEY, WalkRun, live_keys
from shipmill.domain.gate.tick_report import TickReport
from shipmill.domain.gate.watch_row import WatchRow


def work(report: TickReport) -> tuple[WatchRow, ...]:
    """The item a tick hands, or the first of an UNCHANGED walk"""
    decision = report.decision
    if decision.handing is not None:
        return (decision.handing.item,)
    return () if decision.walk is None or decision.walk.taken is None else (decision.walk.taken,)


def answer(report: TickReport, dry_run: bool) -> dict[str, object]:
    """The report as JSON. stopped is empty on a dry run, which stops nothing, and pruned then holds what a prune
    would remove. identity is the App's bot a launch writes as, null for the host's login"""
    decision, launch, told, beside = report.decision, report.launch.chosen, report.told, report.beside
    facts, checks, walk, items = decision.facts, decision.checks, decision.walk, work(report)
    finished = () if decision.handing is None else decision.handing.finished
    record: dict[str, object] = {
        "action": decision.action.value,
        "reason": decision.reason,
        "work": [item.line() for item in items],
        "stopped": [] if dry_run else list(finished),
        "launched": launch.session,
        "identity": decision.writes_as,
        "waiting": [one.record() for one in report.waiting],
        "pruned": [one.path for one in report.pruned],
        "prune": report.prune.record(),
        "catch_up": None if report.catch_up is None else report.catch_up.record(),
        "mode": None if facts.headless is None else "headless" if facts.headless else "interactive",
        "decisions": [] if walk is None else [one.record() for one in walk.asked],
        "loaded": None if checks.plugin is None else checks.plugin.record(),
        SWITCHED_KEY: None if told.switched is None else told.switched.record(),
        "detached": None if facts.detached is None else facts.detached.record(),
        "hooks": None,  # S-026-16: no tick tests them (#3739); the key stays for its readers
        "auth": facts.credential.value,
        "preflight": None if checks.login is None else checks.login.record(),
        "dead": None if facts.dead is None else facts.dead.record(),
        "walk": None if report.walk is None else walked(report.walk),
        "item": items[0].brief() if items else None,
        "running": None if decision.running is None else decision.running.record(),
        "in_flight": None if decision.in_flight is None else decision.in_flight.record(),
        READS_AS: None if told.reads_as is None else told.reads_as.record(),
        "history_error": report.history_error,
    }
    if walk is not None and walk.said.questions is not None:  # S-120-6: only once the limit is reached
        record["questions"] = walk.said.questions.record()
    if walk is not None and walk.said.held is not None:  # S-130-14: only when the walk held a candidate
        record["held"] = walk.said.held.record()
    if beside.not_taken is not None:  # #2486: only when snapshot.json keeps tier 6's readings
        record[NOT_TAKEN] = beside.not_taken.record()
    record |= live_keys(beside.live)  # S-116-16: only above max_sessions 1
    if walk is not None and walk.listing is not None:  # S-141-1: the listing's keys first, its schema leading
        return walk.listing.record() | record
    return record


def walked(walk: WalkRun) -> dict[str, object]:
    """How far a tick's walk went, with its pre-check when it ran one (S-103-11)"""
    found: dict[str, object] = {
        "change": walk.change,
        "tiers": list(walk.tiers),
        "sweep": walk.sweep,
        "sweep_backoff": None if walk.backoff is None else walk.backoff.record(),
    }
    return found if walk.precheck is None else found | {"precheck": walk.precheck.record()}
