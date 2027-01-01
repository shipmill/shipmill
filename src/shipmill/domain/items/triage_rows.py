"""The triage read's lines (S-169-18): the state rule over the open issues one read holds, each
issue's line with what `shipmill status`, the gate and `--patch` read of it, and the room --wip
leaves. It reads no GitHub: `state/triage.py` hands it what `forge` read (OpenRead).
"""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from shipmill.domain.items.answers import Maintainers
from shipmill.domain.items.clause import UNHELD
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_rules import (
    DECISION_LABEL,
    HOLD_AGE,
    HOLD_CLOSED,
    NO_LINKS,
    STATE_ROWS,
    STATES,
    Cycle,
    DirectionIdReads,
    Pulls,
    ReadContext,
    RevisitReads,
    Roles,
    Setup,
    Veto,
    WorkReads,
    assignees,
    checks_facts,
    classify_open,
    decisions_facts,
    found_hold,
    gate_rule,
    handed_to_intake,
    held_by,
    held_rule,
    holds_facts,
    item_roles,
    native_holds,
    opportunity_rule,
    owned_rule,
    parent_facts,
    parked_returns,
    person_item,
    pool_record,
    proposal,
    pulls_read,
    pulls_rule,
    read_state,
    recorded_facts,
    ref_state,
    relation_reads,
    resolve_roles,
    reverts,
    self_found,
    settle,
    stack_base,
    stacked,
    start_hold,
    start_record,
    started_rule,
    window_notes,
)
from shipmill.domain.items.item_text import UTC, Ref, issue_labels, person_facts, ref_of
from shipmill.domain.items.source import ItemSource
from shipmill.domain.items.triage_context import builds_facts, cycles_facts, grouped_in_facts, projects_of
from shipmill.domain.items.triage_patch import check_after_due, issue_links, kept_due, parked_at, window_due
from shipmill.domain.items.triage_text import (
    KEPT_NOTE,
    check_waiting,
    decision_notes,
    direction_issue,
    gated,
    grouped_opportunity,
    kept_open_until,
    open_parent,
    owned_upstream,
    remark_notes,
    spec_files,
    triage_verdict,
    upstream_refs,
)

IN_FLIGHT = ("IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD")  # an open PR does its work: in progress under --wip


def wip_room(
    rows: list[dict[str, Any]],
    wip: int,
    people: frozenset[int] = frozenset(),
    busy: frozenset[int] = frozenset(),
    expedite: frozenset[int] = frozenset(),
) -> dict[str, Any]:
    """How many more issues may start under a WIP limit of ``wip``, counting each issue with
    an open PR as in progress, and the issues ready to start (NEEDS_PR or UNBLOCKED), oldest
    first: build issues are filed in build order. The ``expedite`` ones (spec 070) come first,
    oldest first among them, and count in progress like any other, so they take the next free
    slot and never one past the limit. A person's item (one of ``people``) never counts: the
    limit is on agents' work. ``busy`` are issues whose OFF_MILESTONE hides IN_PROGRESS: they
    count as in progress too"""
    agents = [r for r in rows if r["number"] not in people]
    in_progress = sum(1 for r in agents if r["state"] in IN_FLIGHT or r["number"] in busy)
    ready = sorted(
        (r["number"] for r in agents if r["state"] in ("NEEDS_PR", "UNBLOCKED")), key=lambda n: (n not in expedite, n)
    )
    return {"wip": wip, "in_progress": in_progress, "room": max(wip - in_progress, 0), "ready": ready}


# S-127-3: read from STATES, never kept by hand. ACTION: the states a walk tier hands, which
# make the script exit 1; ORDER: the order the lines print in, then by number, newest first
ACTION = {r.name for r in STATES if r.tier is not None}


ORDER = [r.name for r in STATES]


def row_fields(state: str) -> dict[str, Any]:
    """Spec 127: the tier, place, holder and step of a state's row, for its --json issue line"""
    found = STATE_ROWS[state]
    return {"tier": found.tier, "place": found.place, "holder": found.holder, "step": found.step}


@dataclass(frozen=True)
class OpenRead:
    """What one triage read holds of the repo's open issues: each issue's node, its facts (None
    where the model refuses them, which read by the node's text), the source of the items the read
    relates to them, the relations one issue's own read gave, the flags' Setup, and when it was read"""

    repo: tuple[str, str]
    issues: list[dict[str, Any]]
    facts: Mapping[int, ItemFacts | None]
    items: ItemSource
    relations: Callable[[dict[str, Any]], ItemSource]
    setup: Setup
    now: dt.datetime

    def builds(self) -> dict[int, str | None]:
        """Spec 067: each build issue's spec file"""
        return builds_facts(self.issues, self.repo, self.items)

    def opportunities(self) -> dict[int, Ref | None]:
        """#2054, #2924: the opportunity each grouped request names, from its facts, or its text
        when they are refused"""
        bot = self.setup.bot_login
        found: dict[int, Ref | None] = {}
        for issue in self.issues:
            facts = self.facts[issue["number"]]
            found[issue["number"]] = (
                grouped_opportunity(issue, self.setup.marker, bot, self.repo)
                if facts is None
                else opportunity_rule(facts, bot)
            )
        return found

    def native(self) -> dict[Ref, tuple[str, str, str | None]]:
        """The forge's relations of the open issues, which came with their states"""
        return {r: h for issue in self.issues for r, h in native_holds(issue).items()}

    def named(self) -> set[Ref]:
        """The items the open issues' holds name, whose states the read asks for"""
        bot = self.setup.bot_login
        refs = {r for issue in self.issues for r in upstream_refs(issue, self.repo, bot)}
        # S-160-23: what a body's reading and the issue's own waits-on comments say it depends on,
        # from its facts; an issue whose facts are refused is gated by its text, and its reading is
        # never bound (readable_facts)
        refs |= {ref_of(r) for facts in self.facts.values() if facts is not None for r in recorded_facts(facts, bot)}
        # Spec 079: the reverts the --bot-login reopened an issue over, whose state decides its reading
        return refs | {(*self.repo, r) for issue in self.issues for r in reverts(issue, bot).values()}

    def gate_of(self, issue: dict[str, Any], maintainers: Maintainers) -> tuple[str, str] | None:
        """#2915, S-158-6: the gate reads each issue's facts, never its node's text; an issue whose
        facts the model refuses reads by its text instead, and the read goes on"""
        setup, facts = self.setup, self.facts[issue["number"]]
        bot, home = setup.bot_login, setup.home
        if facts is None:
            verdict = gated(issue, bot, setup.trusted_only, home, maintainers, setup.incident, setup.app_unread)
            return owned_upstream(verdict, issue, self.repo, home, bot)
        return owned_rule(
            gate_rule(facts, bot, setup.trusted_only, home, maintainers, setup.incident, setup.app_unread),
            facts,
            home,
            bot,
        )


@dataclass(frozen=True)
class States:
    """What the read learned of the items the open issues name: each one's state and close time,
    which are issues, and which opportunity is planned"""

    states: dict[Ref, str]
    closes: dict[Ref, str]
    issues: frozenset[Ref]
    planned: frozenset[Ref]


@dataclass(frozen=True)
class RepoFacts:
    """What the rules read of the repo beyond its issues, as the read holds it"""

    stable: tuple[dt.datetime, str] | None
    revisits: RevisitReads
    ids: DirectionIdReads | None
    work: WorkReads


@dataclass
class OpenRows:
    """The open issues' lines, and what the read keeps beside them: with --patch, each printed
    reading (kept), each IN_PROGRESS issue's stack base (S-130-11), each agents' issue --wip
    counts in progress (flight, S-130-9), the people's items, and those whose OFF_MILESTONE hides
    work in progress (busy)"""

    rows: list[dict[str, Any]] = field(default_factory=list)
    kept: dict[int, dict[str, Any]] = field(default_factory=dict)
    bases: dict[int, int] = field(default_factory=dict)
    flight: set[int] = field(default_factory=set)
    people: set[int] = field(default_factory=set)
    busy: set[int] = field(default_factory=set)


class OpenRules:
    """The state rule over one triage read's open issues (S-169-18): each issue's state as
    read_state gives it to `domain.items.walk.derive` too, and the line it prints"""

    def __init__(
        self,
        read: OpenRead,
        gates: Mapping[int, tuple[str, str] | None],
        found: States,
        repo_facts: RepoFacts,
        vetoes: Mapping[int, list[Veto]],
        opportunities: Mapping[int, Ref | None],
    ) -> None:
        self.read, self.vetoes, self.opportunities = read, vetoes, opportunities
        setup, issues, repo = read.setup, read.issues, read.repo
        self.gates = gates
        untrusted = {n for n, verdict in gates.items() if verdict is not None and verdict[0] in NO_LINKS}
        self.loops = cycles_facts(issues, repo, untrusted, read.items, setup.bot_login)
        self.windows = window_notes(vetoes)
        self.grouped = grouped_in_facts(issues, repo, read.items)  # #1643: the requests open opportunities name
        projects = projects_of(issues, repo, setup.bot_login, read.items)
        self.held = held_rule(projects)  # spec 106: a held project's issues wait
        self.started = started_rule(projects, repo, found.states)  # #1802: a started project's head and check
        # An issue on a loop that waits on a question breaks the loop: the others wait on it (spec 041)
        self.breakers = {i["number"] for i in issues if i["number"] in self.loops and DECISION_LABEL in issue_labels(i)}
        self.by_number = {int(i["number"]): i for i in issues}
        # #2924: the read's context, which TriageRules gives from facts alone (facts_context)
        self.context = ReadContext(
            repo,
            gates,
            self.loops,
            found.states,
            found.closes,
            found.issues,
            found.planned,
            self.windows,
            self.held,
            self.started,
            opportunities,
            repo_facts.stable,
            repo_facts.revisits,
            repo_facts.ids,
            read.items,
            repo_facts.work,
        )

    def pulls_of(self, issue: dict[str, Any]) -> Pulls:
        """#2920, S-158-6: what the state rule reads of an issue's pull requests, from its facts; an
        issue whose facts the model refuses reads them from its text, as its gate does"""
        facts, bot = self.read.facts[issue["number"]], self.read.setup.bot_login
        return pulls_read(issue, self.read.repo, bot) if facts is None else pulls_rule(facts, bot)

    def cycle_of(self, issue: dict[str, Any]) -> Cycle | None:
        loop = self.loops.get(issue["number"])
        if loop is None:
            return None
        return loop, next((r for r in loop if r[2] in self.breakers - {issue["number"]}), None)

    def state_of(self, issue: dict[str, Any], cycle: Cycle | None) -> tuple[str, str]:
        read, number = self.read, int(issue["number"])
        return read_state(
            read.setup, self.context, number, read.facts[number], issue, read.relations(issue), read.now, cycle
        )

    def classified(self, issue: dict[str, Any], **given: Any) -> tuple[str, str]:
        """classify_open over the issue's facts, with this read's context and ``given``; one whose
        facts are refused reads its text"""
        setup, context, bot = self.read.setup, self.context, self.read.setup.bot_login
        facts = self.read.facts[issue["number"]]
        return classify_open(
            issue,
            setup.postponed,
            context.states,
            context.stable,
            self.read.repo,
            bot,
            context.closes,
            now=self.read.now,
            held_by=None
            if facts is None
            else holds_facts(facts, bot, relation_reads(facts, self.read.relations(issue), HOLD_AGE)),
            pulls=self.pulls_of(issue),
            person=None if facts is None else person_facts(facts, bot, parent_facts(facts, self.read.items, issue)),
            decisions=None if facts is None else decisions_facts(facts, bot, setup.answerers()),
            checks_by=None if facts is None else checks_facts(facts, bot),
            **given,
        )

    def usual(self, issue: dict[str, Any]) -> str:
        """The state an issue off its milestone would read on it"""
        return self.classified(issue, milestone=False, revisits=self.context.revisits)[0]

    def start_of(self, issue: dict[str, Any], state: str, cycle: Cycle | None) -> dict[str, Any] | None:
        """S-130-11: a candidate's start record, from its read without its holds, read as state_of
        reads it but with no veto window and no Revisit on: line, which only a postponed issue,
        never a candidate, reads"""
        read, number = self.read, issue["number"]
        if state not in (*UNHELD, "BLOCKED") or self.gates[number] is not None:
            return None
        holds: list[dict[str, Any]] = []
        unheld = self.classified(
            issue,
            roles=read.setup.roles,
            cycle=cycle,
            home=read.setup.home,
            issues=self.context.issues,
            project=self.held.get(number),
            started=self.started.get(number),
            holds=holds,
        )
        holds += [
            start_hold("veto", (*read.repo, pull), "MERGED", until, who)
            for pull, until, who, _ in self.vetoes.get(number, [])
        ]
        facts = read.facts[number]
        if state == "BLOCKED" and facts is not None and self_found(facts, read.setup, self.context):  # S-165-6
            holds.append(found_hold(facts))
        # #2054: a request whose opportunity closed is triage's to close
        settled = settle(read.setup, self.context, number, facts, issue, unheld, read.now)
        return start_record(state, settled[0], holds)

    def triaged_fields(self, issue: dict[str, Any], note: str) -> dict[str, Any]:
        """A TRIAGED line's own fields (spec 088): what it was triaged as, for shipmill status"""
        setup, number = self.read.setup, issue["number"]
        marker, bot = setup.marker, setup.bot_login
        found: dict[str, Any] = {}
        verdict = triage_verdict(issue, bot)
        if verdict is not None:
            found["verdict"] = verdict
        if verdict in ("opportunity", "plan") and proposal(issue):  # #1643: the maintainer's to accept
            found["proposal"] = True
            # #2266: held on the condition the maintainer named, last in its note; not `kept`,
            # which holds the --patch readings
            held_on = kept_open_until(issue, marker, bot) if verdict == "opportunity" else None
            if held_on is not None:
                found["note"] = f"{note}; {KEPT_NOTE}{held_on}" if note else f"{KEPT_NOTE}{held_on}"
        elif verdict is None and pool_record(issue, bot):  # S-145-16: proposals, not work
            found["proposal"] = True
        elif verdict == "opportunity" and number in self.grouped:  # #1643: intake grouped it
            found["grouped"] = self.grouped[number]
        returns = parked_returns(issue, ("TRIAGED", note), setup.parked_days, bot)
        if returns is not None:  # S-092-15: the day it goes back to triage, for shipmill status --item
            found["parked"] = returns.astimezone(UTC).date().isoformat()
        return found

    def noted_fields(self, issue: dict[str, Any]) -> dict[str, Any]:
        """The fields a line of any state has, each only where the issue says it"""
        bot = self.read.setup.bot_login
        found: dict[str, Any] = {}
        if direction_issue(issue, bot):  # spec 034: github-ship-watch's, never in its issue rows
            found["direction"] = True
        facts = self.read.facts[issue["number"]]
        notes = decision_notes(issue, bot) if facts is None else remark_notes(facts.comments, bot)
        if notes:  # S-144-4: the maintainer's choice with no question, not proposed again
            found["decided"] = notes[-1]
        parent = open_parent(issue)
        if parent is not None:  # spec 094: shipmill queue's parent, with no read of its own
            found["parent"] = parent
        linked = spec_files(issue["body"] or "")
        if linked:  # spec 053: the specs it follows, for github-ship-watch's SPEC_UNSPLIT
            found["specs"] = linked

        def related(field: str) -> list[str]:
            """S-094-18: the targets of the node's blockedBy or subIssues GitHub gave not closed, as
            owner/name#N, each once in the order read; a node read without the field has none"""
            nodes = (issue.get(field) or {}).get("nodes") or []
            named = (n for n in nodes if ref_state({**n, "__typename": "Issue"}) not in HOLD_CLOSED)
            return list(dict.fromkeys(f"{n['repository']['nameWithOwner']}#{n['number']}" for n in named))

        found.update(self.wait_fields(issue["number"], related("blockedBy"), related("subIssues")))
        return found

    def wait_fields(self, number: int, blocked: list[str], children: list[str]) -> dict[str, list[str]]:
        """S-094-18 (D-245): what the one rule of what an open issue waits on reads of it beyond its
        note, for the gate's listing and the tick's items, from what this read already holds: the
        targets of its blocked-by relations and its sub-issues its node read not closed ("blocked_by",
        "sub_issues", given), and its marks' targets (recorded_facts, from its facts) whose state the
        read asked for and found not closed ("depends"), each as owner/name#N in the order read and
        only where it has one. An issue whose facts the model refuses names no marks"""
        found: dict[str, list[str]] = {}
        if blocked:
            found["blocked_by"] = blocked
        facts = self.read.facts[number]
        if facts is not None:
            states = self.context.states
            marks = recorded_facts(facts, self.read.setup.bot_login)
            held = (str(r) for r in marks if states.get(ref_of(r)) not in HOLD_CLOSED)
            depends = [r for r in dict.fromkeys(held) if r not in blocked]
            if depends:
                found["depends"] = depends
        if children:
            found["sub_issues"] = children
        return found

    def person_fields(self, issue: dict[str, Any], state: str) -> dict[str, Any]:
        """Whom a line waits on, for github-ship-watch's ISSUES_OPEN row, and whom it assigns"""
        roles, bot = self.read.setup.roles, self.read.setup.bot_login
        found: dict[str, Any] = {}
        if state == "WITH_PERSON":
            # a parent's check waits on the person its check-waiting comment names (#740)
            waits = None if person_item(issue_labels(issue)) else check_waiting(issue["comments"]["nodes"], bot, None)
            found["assignees"] = assignees(issue) if waits is None else [waits[0]]
        if roles is not None and state == "ASSIGN_DUE":
            found["assign"] = list(resolve_roles(item_roles(issue), roles)[0])
        if roles is not None and state in ("HANDOFF_DUE", "WITH_PERSON") and person_item(issue_labels(issue)):
            # Spec 036: whom the hand-off mentions, its assignees (maybe none) and its roles' teams
            found["assignees"] = assignees(issue)
            found["teams"] = list(resolve_roles(item_roles(issue), roles)[1])
        return found

    def kept_reading(
        self, issue: dict[str, Any], row: dict[str, Any], note: str, cycle: Cycle | None
    ) -> dict[str, Any]:
        """Spec 103: a printed line, its state read with ``note``, with what its reading depends on,
        and when the clock alone changes it"""
        number, setup = int(issue["number"]), self.read.setup
        window = self.windows.get(number)
        # #2054: the opportunity its triage verdict says it was grouped into, Evidence or not
        into = self.opportunities[number]
        links = issue_links(
            issue,
            self.read.repo,
            setup.bot_login,
            self.by_number,
            [] if cycle is None else cycle[0],
            [*self.grouped.get(number, []), *([] if into is None else [into[2]])],
            window,
            self.started.get(number),
            self.held.get(number),
        )
        # the rules that read the node's comments run only where parked_at would read them, as before
        parkable = row["state"] == "TRIAGED" and setup.parked_days != 0
        waits = parkable and (proposal(issue) or handed_to_intake(issue, setup.bot_login))
        parked = parked_at(row["state"], setup.parked_days, issue.get("updatedAt"), waits)
        # spec 133: a check waiting until a time is read again then, with nothing changed on GitHub
        # #3839: a hold with no end of its own (an unread comment, a window that can't be read) is read again
        # by every run, since its start record holds the issue only an hour ahead of the read
        endless = any(waiting is not None for *_, waiting in self.vetoes.get(number, []))
        again = self.read.now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if endless else None
        due = kept_due([window_due(window), parked, check_after_due(row["state"], note), again])
        return {**row, "links": links, "due": due, "updated": issue.get("updatedAt")}

    def rows(self, printed: Sequence[dict[str, Any]], keep: bool) -> OpenRows:
        """The line of each issue of ``printed``, and with ``keep`` its reading as --patch keeps it"""
        found = OpenRows()
        for issue in printed:
            number = int(issue["number"])
            person = person_item(issue_labels(issue))
            if person:
                found.people.add(number)
            cycle = self.cycle_of(issue)
            state, note = self.state_of(issue, cycle)
            if state == "OFF_MILESTONE" and self.usual(issue) in IN_FLIGHT:
                found.busy.add(number)
            if not person and (state in IN_FLIGHT or number in found.busy):
                found.flight.add(number)  # S-130-9: as wip_room counts it
            row: dict[str, Any] = {"number": issue["number"], "state": state, "title": issue["title"], "note": note}
            start = self.start_of(issue, state, cycle)
            if start is not None:  # S-130-11: data for the gate's start predicate, beside the state as read
                row["start"] = start
            base = stack_base(self.pulls_of(issue)) if state == "IN_PROGRESS" else None
            if base is not None:  # S-130-11: the stack base a candidate's blocker names, kept beside the row
                found.bases[number] = base
            if state == "TRIAGED":  # spec 088
                row.update(self.triaged_fields(issue, note))
            row.update(self.noted_fields(issue))
            row.update(self.person_fields(issue, state))
            found.rows.append(row)
            if keep:
                kept = self.kept_reading(issue, row, note, cycle)
                if base is not None:
                    kept["base"] = base
                if number in found.flight:
                    kept["flight"] = True
                found.kept[number] = kept
        return found


def with_stacks(rows: list[dict[str, Any]], bases: Mapping[int, int], repo: tuple[str, str]) -> list[dict[str, Any]]:
    """#3176: each line with the stack its start record may build on, never a sub-issue of its own:
    the repo's open sub-issues of each open parent come from their lines' parent"""
    home = "/".join(repo).casefold()
    children: dict[int, set[int]] = {}
    for r in rows:
        where, _, of = str(r.get("parent") or "").rpartition("#")
        if where.casefold() == home and of.isdigit():
            children.setdefault(int(of), set()).add(int(r["number"]))
    return [stacked(r, bases, repo, children.get(int(r["number"]), set())) for r in rows]


def printed_json(row: dict[str, Any], roles: Roles | None, flight: bool) -> dict[str, Any]:
    """A line as --json prints it: with its state's tier, place, holder and step (spec 127), the
    holder as S-094-4 names it (#2485), and with --wip whether it counts in progress (S-130-9)"""
    flying = {"in_flight": True} if flight else {}
    return {**row, **row_fields(row["state"]), "holder": held_by(row, roles), **flying}
