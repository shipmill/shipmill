"""Spec 169 slice 19 (S-169-30): the watch's rows of the open issues, from `state triage`'s rows: where
each is placed in the full report (`issue_rows`) and in tiers 4 and 6, the start records the start
predicate reads (S-130-11), the issues in progress under [agents] wip (S-130-9), and the approved specs
no open issue follows (spec 053). Numbers, logins and a spec's own title only, never an issue's text
(D-16). Lifted from `state/watch.py`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.start_record import Start
from shipmill.domain.gate.start_record import start_of as record_of
from shipmill.domain.gate.watch_chains import issue_numbers
from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_questions import Upgrades
from shipmill.domain.gate.watch_row import HELD_ISSUES, ISSUES, NEEDS_DECISION, WatchRow, made
from shipmill.domain.gate.watch_tiers import VETOED, skill_fix
from shipmill.domain.grammar import noted_state
from shipmill.domain.items import item_rules
from shipmill.domain.items.clause import UNHELD
from shipmill.domain.items.issue_origin import AUTHOR_UNKNOWN
from shipmill.domain.items.triage_shown import Room, TriageRow

UNTRUSTED = "UNTRUSTED"
WITH_PERSON = "WITH_PERSON"
DECIDED = "DECIDED"
# state triage's person's item under a closed parent (#1313), and what clears it
STALE_HANDOFF = "STALE_HANDOFF"
STALE_FIX = "close it or say why it still waits on the maintainer"
# S-127-3: read from the item rules' STATES, never kept by hand. TRIAGE_ACTION: the issue states a walk
# tier hands; BY_PULL_REQUEST: the action states handed by a row other than ISSUES (VETOED its own, and
# AGENT_DRAFT the pull request's own row, D-67, #914, the issue listed in ISSUES_OPEN)
TRIAGE_ACTION = frozenset(r.name for r in item_rules.STATES if r.tier is not None)
BY_PULL_REQUEST = frozenset(r.name for r in item_rules.STATES if r.tier is not None and r.row != item_rules.ISSUES_ROW)
# the states tier 4's ISSUES row hands (VETOED has its own row); tier 6's hands every other one it lists
DECIDED_STATES = frozenset(r.name for r in item_rules.STATES if r.tier == 4 and r.row == item_rules.ISSUES_ROW)
SPEC_UNSPLIT = "SPEC_UNSPLIT"  # an ISSUES row's triage state for an approved spec nobody split
HELD_ON = ("BLOCKED", "UNBLOCKED")  # state triage's states whose note names the holds, pull requests too


@dataclass(frozen=True)
class IssuesPlaced:
    """The issue rows, and the numbers of the rows issues and pull requests share"""

    rows: list[WatchRow]
    vetoed: list[int]
    waiting: list[int]
    untrusted: list[int]


def issue_rows(
    repo: str,
    issues: Sequence[TriageRow],
    action: bool,
    upgrades: Upgrades | None = None,
    untrusted_plans: frozenset[int] = frozenset(),
    directions: frozenset[int] = frozenset(),
) -> IssuesPlaced:
    """The rows of the open issues: upgrades' UPGRADE_PENDING first, ISSUES for the states triage's session
    acts on (action: whether state triage reads one), STALE_HANDOFF's own ISSUES row (#1313) and
    ISSUES_OPEN for the rest. An upgrade issue is in none of them, and one waiting on a reply joins
    waiting. An issue read UNTRUSTED (with --trusted-only, an author who is neither trusted nor the
    --bot-login; a config upgrade's issue the release workflow opened is not one, D-267) stays that and nothing else: an
    unattended session never starts for it (D-16). So does each of untrusted_plans (spec 028), whatever it
    reads. directions are the open direction issues (spec 034), shipmill's question: none is in the issue
    rows, and one whose question waits on the maintainer is in waiting"""
    owned = (upgrades.owned if upgrades is not None else frozenset()) | directions
    counts: dict[str, list[int]] = {}
    waits_on: dict[int, list[str]] = {}  # a WITH_PERSON issue's assignees (spec 017) and teams (spec 036)
    untrusted_upgrades = set()
    for issue in issues:
        if issue.number in untrusted_plans:
            continue  # untrusted, and nothing else
        if issue.number in owned and issue.state in (UNTRUSTED, AUTHOR_UNKNOWN):
            untrusted_upgrades.add(issue.number)
        elif issue.number in directions and issue.state == NEEDS_DECISION:
            pass  # its question waits on the maintainer (spec 034)
        elif issue.number in owned:
            continue
        if issue.state == WITH_PERSON:
            waits_on[issue.number] = person_logins(issue)
        counts.setdefault(issue.state, []).append(issue.number)
    held_back = {f"#{n}" for n in untrusted_upgrades}
    rows = [r for r in (upgrades.rows if upgrades is not None else []) if r.subject not in held_back]
    detail = "; ".join(
        f"{s} {' '.join(f'#{n}' for n in numbers)}"
        for s, numbers in sorted(counts.items())
        if s in TRIAGE_ACTION - BY_PULL_REQUEST - {STALE_HANDOFF}  # VETOED has a row of its own
    )
    fix = skill_fix("github-issue-triage", repo)
    if action and detail:
        rows.append(made(ISSUES, repo, detail, fix))
    stale = counts.get(STALE_HANDOFF, [])
    if action and stale:  # #1313: an ISSUES row of its own, its fix saying what clears it
        listed = " ".join(f"#{n}" for n in stale)
        rows.append(made(ISSUES, repo, f"{STALE_HANDOFF} {listed}", f"{STALE_FIX}: {fix}"))
    elsewhere = (TRIAGE_ACTION - BY_PULL_REQUEST) | {VETOED, NEEDS_DECISION, UNTRUSTED}  # rows of their own
    rest = "; ".join(
        f"{s} {' '.join(open_issue(n, waits_on) for n in numbers)}"
        for s, numbers in sorted(counts.items())
        if s not in elsewhere
    )
    if rest:
        rows.append(made(HELD_ISSUES, repo, rest))
    asked = [n for n in (upgrades.waiting if upgrades is not None else []) if n not in untrusted_upgrades]
    return IssuesPlaced(
        rows,
        vetoed=list(counts.get(VETOED, [])),
        waiting=[*counts.get(NEEDS_DECISION, []), *asked],
        untrusted=[*counts.get(UNTRUSTED, []), *untrusted_plans],
    )


def person_logins(issue: TriageRow) -> list[str]:
    """Whom a WITH_PERSON issue waits on, as shown: its assignees as @login, then its teams as @org/team
    (spec 036); one naming neither is refused"""
    found = [*(f"@{login}" for login in issue.assignees or ()), *(issue.teams or ())]
    if not found:
        raise WatchRefused(f"state triage reads #{issue.number} {WITH_PERSON} and names no assignee or team")
    return found


def open_issue(number: int, waits_on: Mapping[int, list[str]]) -> str:
    """An ISSUES_OPEN issue as #N, a person's item with whom it waits on: #N (@a @b @org/team)"""
    people = waits_on.get(number)
    return f"#{number}" if people is None else f"#{number} ({' '.join(people)})"


# -- the tiers' cuts --------------------------------------------------------------------------


def split_issues(rows: Sequence[WatchRow], decided: bool) -> list[WatchRow]:
    """The ISSUES row as one row per triage state, `STATE #N ...`, tier 4's states with
    decided and every other without; any other row as it is"""
    split: list[WatchRow] = []
    for row in rows:
        if row.state != ISSUES:
            split.append(row)
            continue
        for part in row.detail.split("; "):
            if (part.split(" ", 1)[0] in DECIDED_STATES) == decided:
                split.append(made(ISSUES, row.subject, part, row.fix))
    return split


def relayed_numbers(issues: Sequence[TriageRow]) -> frozenset[str]:
    """The issues read DECIDED from an answer relayed from a session (the note ends "relayed"), as #N"""
    return frozenset(
        f"#{i.number}" for i in issues if i.state == DECIDED and i.note.endswith(f", {item_rules.RELAYED}")
    )


def asked_issues(rows: Sequence[WatchRow], issues: Sequence[TriageRow]) -> list[WatchRow]:
    """Tier 4's rows less a DECIDED read from a relay (an issue labelled decided with the
    needs-decision label off reads one too), which tier 6 alone gives, so no tick hands it from
    both tiers (D-58)"""
    relays = relayed_numbers(issues)
    kept: list[WatchRow] = []
    for row in rows:
        state, *numbers = row.detail.split(" ")
        if row.state != ISSUES or state not in DECIDED_STATES:
            kept.append(row)
            continue
        left = [n for n in numbers if n not in relays]
        if left:
            kept.append(made(row.state, row.subject, " ".join([state, *left]), row.fix))
    return kept


def relayed_rows(rows: Sequence[WatchRow], issues: Sequence[TriageRow]) -> list[WatchRow]:
    """Tier 6's DECIDED: the issues read DECIDED from an answer relayed from a session, whose label is off,
    so tier 4 never reads them, as an ISSUES row `DECIDED #N ...`; an issue the placement left out of
    ISSUES stays out"""
    relays = relayed_numbers(issues)
    found: list[WatchRow] = []
    for row in rows:
        for part in row.detail.split("; ") if row.state == ISSUES else []:
            state, *numbers = part.split(" ")
            kept = [n for n in numbers if state in DECIDED_STATES and n in relays]
            if kept:
                found.append(made(ISSUES, row.subject, " ".join([state, *kept]), row.fix))
    return found


def decided_in(rows: Sequence[WatchRow]) -> dict[int, str]:
    """The issues tier 4's ISSUES rows hand, each with its state, as `split_issues` writes them"""
    found: dict[int, str] = {}
    for row in rows:
        for part in row.detail.split("; ") if row.state == ISSUES else []:
            state, *listed = part.split(" ")
            if state in DECIDED_STATES:
                found |= {int(n.removeprefix("#")): state for n in listed}
    return found


# -- build work (spec 130) --------------------------------------------------------------------


def in_flight(issues: Sequence[TriageRow], room: Room | None) -> tuple[int, ...] | None:
    """S-130-9: the issues state triage counts in progress under its --wip, in number order; None
    without the limit. A count its rows don't explain is refused"""
    if room is None:
        return None
    flying = tuple(sorted(i.number for i in issues if i.in_flight))
    if len(flying) != room.in_progress:
        raise WatchRefused(f"state triage counts {room.in_progress} in progress, yet marks {len(flying)}")
    return flying


def start_records(issues: Sequence[TriageRow]) -> dict[int, tuple[str, Start]]:
    """Each candidate's start record (S-130-11) with its issue's state, by number"""
    return {i.number: (i.state, start_of(i.start, i.number)) for i in issues if i.start is not None}


def start_of(value: Mapping[str, object], number: int) -> Start:
    """One start record as state triage gives it: unheld NEEDS_PR or UNBLOCKED, and its holds"""
    if value["unheld"] not in UNHELD or not isinstance(value["holds"], list):
        raise WatchRefused(f"state triage's #{number} has start {str(dict(value))[:200]}")
    try:
        return record_of(str(number), dict(value))
    except ShipmillError as exc:
        raise WatchRefused(f"state triage's #{number} has a malformed hold: {exc}") from None


def with_start(
    rows: Sequence[WatchRow], records: Mapping[int, tuple[str, Start]], skipped: frozenset[int], repo: str
) -> list[WatchRow]:
    """S-130-11: each ISSUES row with the start record of each of its issues that has one, and
    the candidates read BLOCKED, less those no issue row may list (skipped: an untrusted plan, an
    upgrade or a direction issue), in one HELD_ISSUES row `BLOCKED #N ...` with theirs: no action, no
    agent's, so the walk neither hands nor takes it"""
    marked = []
    for row in rows:
        numbers = issue_numbers(row) if row.state == ISSUES else None
        found = tuple((n, records[n][1]) for n in dict.fromkeys(numbers or ()) if n in records)
        marked.append(replace(row, start=found) if found else row)
    held = sorted(n for n, (state, _) in records.items() if state == "BLOCKED" and n not in skipped)
    if held:
        detail = "BLOCKED " + " ".join(f"#{n}" for n in held)
        marked.append(made(HELD_ISSUES, repo, detail, start=tuple((n, records[n][1]) for n in held)))
    return marked


# -- approved specs nobody split (spec 053) ---------------------------------------------------


def linked_specs(issues: Sequence[TriageRow]) -> frozenset[str]:
    """The spec files the open issues' bodies name"""
    return frozenset(path for issue in issues for path in issue.specs or ())


def held_on(issues: Sequence[TriageRow], repo: str, pulls: Sequence[int]) -> bool:
    """Whether an open issue reads BLOCKED or UNBLOCKED on one of the pull requests, as its note names a
    hold: owner/repo#N:<state>"""
    names = [noted_state(repo, n) for n in pulls]
    return any(issue.state in HELD_ON and any(name.search(issue.note) for name in names) for issue in issues)


def unsplit_row(repo: str, spec_id: str, title: str, path: str) -> WatchRow:
    """The ISSUES row SPEC_UNSPLIT of an approved spec that lists no build issue and no open issue follows"""
    said = "approved, no build issues, no open issue follows it"
    detail = f"{SPEC_UNSPLIT} {spec_id} {title} ({path}): {said}"
    return made(ISSUES, path, detail, skill_fix("github-issue-triage", repo), spec=spec_id)  # #3818: its spec
