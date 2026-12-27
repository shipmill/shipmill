"""What `shipmill gate` prints: a tick's report as lines a person reads in the gate's log (spec 173, slice 18),
and the listing of `gate --dry-run --walk` in its two views (S-141-6; lifted from `walk.py`, slice 15)"""

import datetime as dt
from collections.abc import Sequence

from shipmill.commands.gate import Gated
from shipmill.domain.gate.credential import CredentialKind
from shipmill.domain.gate.gate_records import Action, refused_suffix
from shipmill.domain.gate.listing import LISTING_VIEWS, Listed
from shipmill.domain.gate.tick_answer import work
from shipmill.domain.gate.tick_report import TickReport
from shipmill.domain.gate.walk_records import counted
from shipmill.domain.items.holder import LINES, PRECEDENCE
from shipmill.domain.items.walk import Placement, Reading
from shipmill.views.base import Exits, View

RUNS_AS = {CredentialKind.TOKEN_FILE: " as token file", CredentialKind.API_KEY: " as API key file"}
"""What a launch says of a credential that is no login: its kind, never its value or path (S-035, S-100-16)"""


def stamped(found: Sequence[str], when: dt.datetime) -> list[str]:
    """S-113-7: each line starts with its UTC time, so a line of the log has its place in the day"""
    stamp = when.astimezone(dt.UTC).isoformat(timespec="seconds")
    return [f"{stamp} {line}" for line in found]


def tick_lines(report: TickReport, dry_run: bool, view: str = LISTING_VIEWS[0]) -> list[str]:
    """The decision's line, then what goes with it, each indented, then a dry run's listing"""
    told = [*_known(report, dry_run), *_checked(report), *_launched(report, dry_run), *_after(report, dry_run)]
    walk = report.decision.walk
    listing = [] if walk is None or walk.listing is None else lines(walk.listing, view)
    return [decided(report), *(f"  {line}" for line in told), *listing]


def decided(report: TickReport) -> str:
    """The first line, its parts in the order the log's readers know: the action and reason, whom a launch writes
    as and runs as, the config keys the tick ran without (S-052-10), what a sandbox refused and an item opened in
    it (S-087-14, S-087-22), what a sweep proposed (S-047-10, S-060-8), the check of [agents] verify (S-064-6),
    whose budget it read on when the App's failed (S-093-9), a sweep's back-off (S-112-16) and its pre-check"""
    decision, told, walk, run = report.decision, report.told, report.decision.walk, report.walk
    launch, boxed = report.launch.chosen, report.beside.sandbox_refused
    who = "" if decision.writes_as is None else f" as {decision.writes_as}"
    if decision.action is Action.LAUNCH:
        who += RUNS_AS.get(decision.facts.credential, "")
    parts = [] if boxed is None else [boxed.line()]
    parts += launch.grant
    if walk is not None:
        parts += [said for said in (walk.said.upgrades, walk.said.permissions) if said is not None]
    parts += [] if launch.verify is None else [f"verify: {launch.verify}"]
    if told.reads_as is not None and told.reads_as.fell_back:
        parts.append(f"reads as host: {told.reads_as.why}")
    parts += [] if run is None or run.backoff is None else [run.backoff.line()]
    checked = "" if run is None or run.precheck is None else run.precheck.line()
    beside = "".join(f"; {part}" for part in parts)
    return f"{decision.action.value}: {decision.reason}{who}{refused_suffix(told.refused)}{beside}{checked}"


def _known(report: TickReport, dry_run: bool) -> list[str]:
    """What the tick knew before its checks: the version it runs as (D-164), what the last session was denied
    (S-095-7), the session that died, unless the decision names it, and the sessions that wait"""
    decision, facts = report.decision, report.decision.facts
    found = [] if report.told.switched is None else [report.told.switched.line()]
    found += report.beside.denied
    if facts.dead is not None and decision.action not in (Action.SESSION_DEAD, Action.QUIET):
        found.append(facts.dead.line())
    found += [] if facts.detached is None else [facts.detached.line()]
    if decision.asks_as is not None:
        found.append(f"no app_id: needs-decision comments post as {decision.asks_as}, so GitHub won't notify you")
    return found + [one.line(dry_run) for one in report.waiting]


def _checked(report: TickReport) -> list[str]:
    """What the checks before a launch found and did not stop it for"""
    checks = report.decision.checks
    found = [] if checks.plugin is None else checks.plugin.lines()
    found += [] if checks.github is None else [f"warning: {notice}" for notice in checks.github.notices]
    hooks = checks.hooks
    if hooks is not None and not hooks.ok and report.decision.action is not Action.HOOKS_FAILED:
        verb = "couldn't run" if hooks.unread else "failed"
        found.append(f"hooks self-test {verb}, the session starts anyway: {hooks.line()}")
    return found


def _launched(report: TickReport, dry_run: bool) -> list[str]:
    decision, launch = report.decision, report.launch.chosen
    found = [item.line() for item in work(report)]
    if dry_run and decision.writes_as is not None:
        found.append(f"would launch as {decision.writes_as}")
    if launch.session is not None:
        found.append(f"launched {launch.session}: {launch.follow or f'claude attach {launch.session}'}")
    return found


def _after(report: TickReport, dry_run: bool) -> list[str]:
    """What ran after the decision and changed nothing of it (D-56): the prune, the journal, the item cache and the
    default branch's catch-up"""
    prune, walk = report.prune, report.decision.walk
    verb = "would prune" if dry_run else "pruned"
    found = [f"{verb} {one.path} ({one.worktree.branch})" for one in report.pruned]
    if prune.due is not None and not prune.due.due and prune.due.at is not None:  # S-045-9: a dry run's alone
        found.append(f"prune due at {prune.due.at.isoformat(timespec='minutes')}")
    found += [] if prune.error is None else [f"prune failed: {prune.error}"]
    found += [] if report.history_error is None else [f"history failed: {report.history_error}"]
    found += [] if walk is None or walk.unkept is None else [walk.unkept]
    caught = None if report.catch_up is None else report.catch_up.line(dry_run)
    return found if caught is None else [*found, caught]


def lines(listed: Listed, view: str) -> list[str]:
    """S-141-6: the repo, its totals, and its open items, then the records by holder or by
    the walk's tier and row; S-149-9: what the walk takes and what an answer frees first,
    right after the decision's line; S-149-11: the holder view groups each record under its
    placed holder, and a line whose holder came through the chain ends ` via #<root>`"""
    if view not in LISTING_VIEWS:
        raise ValueError(f"a listing's view is one of {', '.join(LISTING_VIEWS)}, got {view!r}")
    found = [
        *listed.next.lines(),
        f"{listed.repo}: {counted(listed.issues, 'open issue', 'open issues')},"
        f" {counted(listed.pulls, 'pull request', 'pull requests')}",
        f"  open items: {len(listed.readings)}",
    ]
    behind = {r.number: waiting_behind(r, listed.repo) for r in listed.readings}

    def shown(r: Reading) -> list[str]:
        return reading_lines(r, behind[r.number], listed.placed[r.number])

    if view == "holder":
        for holder in PRECEDENCE:
            label = dict(LINES)[holder]
            held = [r for r in listed.readings if listed.placed[r.number].holder is holder]
            if not held:
                found.append(f"  {label}: none")
                continue
            found.append(f"  {label}")
            lead = sorted((r for r in held if behind[r.number]), key=lambda r: (-len(behind[r.number]), r.number))
            for r in [*lead, *(r for r in held if not behind[r.number])]:
                found += shown(r)
        return found
    placed = sorted((r for r in listed.readings if listed.places[r.number] is not None), key=listed.place)
    heading = None
    for r in placed:
        item = r.item
        if (item.tier, item.row) != heading:
            heading = (item.tier, item.row)
            found.append(f"  tier {item.tier} {item.row}")
        found += shown(r)
    rest = [r for r in listed.readings if listed.places[r.number] is None]
    if rest:
        found.append("  no tier")
        for r in rest:
            found += shown(r)
    return found


def waiting_behind(reading: Reading, repo: str) -> tuple[str, ...]:
    """S-094-7: the issues that wait on an item, its blocks, this repo's as #N first"""
    refs = sorted((w.ref for w in reading.item.blocks), key=lambda r: (r.repo.casefold() != repo.casefold(), r.key))
    return tuple(r.shown(repo) for r in refs)


def reading_lines(reading: Reading, behind: Sequence[str], placement: Placement) -> list[str]:
    """S-141-6: `#N <kind> <walk>: <reason>` with S-094-7's waiters, ending ` via #<root>` when its
    holder came through its chain (S-149-11), and under a pull request whose verdict was read its
    merge gate line and the verdict's lines beneath"""
    waiting = f" [{len(behind)} wait{'s' if len(behind) == 1 else ''} behind it: {', '.join(behind)}]" if behind else ""
    walked = "" if reading.walk is None else f" {reading.walk.value}"
    via = f" via #{placement.root}" if placement.chain else ""
    found = [f"    #{reading.number} {reading.item.kind.value}{walked}: {reading.reason}{waiting}{via}"]
    verdict = reading.verdict
    if verdict is not None:
        head = verdict.get("head")
        sha = head[:7] if isinstance(head, str) else "an unnamed head"
        found.append(f"      merge gate: {verdict['verdict']} at {sha}")
        lines = verdict.get("lines")
        found += [f"        {line.strip()}" for line in (lines if isinstance(lines, list) else [])[1:]]
    return found


def _printed(found: Gated, _asked: tuple[str, ...]) -> list[str]:
    return stamped(tick_lines(found.report, found.dry_run, found.listing), found.printed)


VIEWS = (
    View(
        Gated,
        text=("report", "dry_run", "listing", "printed"),
        exception=_printed,
        exits=Exits("failing", {True: 2, False: 0}),
        record="record",
    ),
)
