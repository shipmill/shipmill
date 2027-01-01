"""Spec 169 section 6 (S-169-28): the watch's row, the one type of what `state watch` finds and
`shipmill gate` walks: `WatchRow`, lifted from the watch's `Row` and the gate's `Finding`, which it
replaces, with the vocabulary its states are read by (`ACTION`, `AGENT`, `FIXED`, `EXPEDITABLE`).

The watch makes a row with `made`, which reads `agent` off the state and refuses a row its state
can't carry. A row read back from a file the gate keeps keeps the `agent` it was written with, so
one of another release reads as that release said, and is never refused for a rule of this one.
Its `json()` is the line `state watch --json` prints, and a row is a mapping of that line's keys, so
a result holding rows prints each as that line (#3818).

Beside its detail, a row the watch makes carries what its detail says as fields (#3818): the items
it lists (`named`), and on a PRS_PARKED row whom each pull request waits on (`people`), the ones to
merge (`to_merge`) and the open items each depends on (`waits`), a BOT_FAILED row's failed run
and a RUNS_ACTIVE row's active one (`run`), an ISSUES row's unsplit spec (`spec`), a
PLUGIN_SHADOWING row's finding without its fix (`finding`), an AGENT_SESSION row's holder, the
gate or the session's kind (`who`), and what the session does (`doing`), and a SHIPMILL_VERSION
row's latest release (`latest`), what it says of the plugin's installs without their folders
(`plugin`), the versions that names (`versions`), the install a session loads (`loads`), the
project that session loads as (`session`) and whether that install is older than the latest
release (`behind`). A
reader in this process takes them, never the detail's words; a row read back from a line (`of`)
has none of them.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from shipmill.domain.gate.start_record import Start, start_json
from shipmill.domain.grammar import TRIAGE_STATE

ISSUES = "ISSUES"  # triage's work; in a tier read, one row per triage state, `STATE #N ...` (spec 046)
HELD_ISSUES = "ISSUES_OPEN"  # S-130-11: tier 6's row of the candidates triage reads BLOCKED, no action
# S-130-9: tier 6's row of the agents' issues in progress under [agents] wip, `#N ...` or empty, no action
IN_PROGRESS_ISSUES = "ISSUES_IN_PROGRESS"
PRS_OPEN = "PRS_OPEN"  # the open pull requests: work unless [autonomy] land is observe (S-040-9)
AGENT_DRAFT = "AGENT_DRAFT"  # D-67 (#914): the App's own draft with nothing open on it, a session's to resume
LAND_DUE = "LAND_DUE"  # spec 056: the head of the land window's queue, due to land
NEEDS_DECISION = "NEEDS_DECISION"  # the items waiting on a reply, `#N` only (S-005-9)
FEEDBACK_DUE = "FEEDBACK_DUE"  # spec 074: handed-over requests
BASE_RED = "BASE_RED"  # spec 079: the default branch read anything but GREEN by base_red.py
ACTION = frozenset(
    {
        "BOT_FAILED",
        "BOT_STALLED",
        "BOT_PLAN_FAILED",
        "WORK_BRANCH_STALE",
        "NOT_PUBLISHED",
        "ISSUES",
        "PLANS",
        "OPERATE_FAILED",
        "UNHEALTHY",
        "PROMOTION_DUE",
        "INCIDENT_OPEN",
        "POSTMORTEM_DUE",
        "NEEDS_DECISION",
        "BRANCH_DELETE_OFF",
        "SHIPMILL_OUTDATED",
        "GATE_NO_APP",
        "DIRECTION_MISSING",
        "GATE_SESSIONS_DEAD",
        "GATE_CHECKOUT_MISSING",  # #1155: a gate job's WorkingDirectory is gone, a person adds it back
        "SKILL_SHADOWED",
        "PLUGIN_SHADOWING",
        "UPGRADE_PENDING",
        "DIRECTION_PENDING",
        "CHAIN_NO_GATE",
        "CHAIN_CYCLE",
        "CHAIN_UNREADABLE",
        "MILESTONE_OVERTAKEN",
        "MILESTONE_RELEASED",  # spec 068: a watch pass closes it, as it renames an overtaken one
        "UPSTREAM_DUE",
        "UPSTREAM_ASKED",
        "UPSTREAM_CHILD_UNREADABLE",  # D-243: a person's, since no session can restore the access
        "UPSTREAM_UNREADABLE",
        "VETOED",
        "AGENT_DRAFT",  # D-67: the App's own draft with nothing open on it, a session marks it ready (#914)
        "LAND_DUE",  # spec 056: the land window's queue head, landed where [autonomy] land isn't observe
        # spec 070: an accepted opportunity's class waits on the maintainer's choice, never an agent's
        "CLASS_CONFLICT",
        "FIXED_DATE_AT_RISK",
        "FIXED_DATE_NO_DATE",
        "SPEC_DUE",  # spec 074: accepted opportunities the spec gate hasn't taken
        "FEEDBACK_DUE",  # spec 074: handed-over requests, report-only under [autonomy] intake = "observe"
        "DIRECTION_DUE",  # spec 110: a goal met for 4 weeks or stalled, its Direction proposal not yet open
        BASE_RED,  # spec 079: a red default branch, an agent's row by its reading and [autonomy] revert
    }
)
# the states whose row needs an agent: --json marks each row's "agent" from this, and
# shipmill gate starts a session on those rows (SKILL.md's repair table says what it does)
AGENT = frozenset(
    {
        "BOT_FAILED",
        "BOT_STALLED",
        "WORK_BRANCH_STALE",
        "NOT_PUBLISHED",
        "ISSUES",
        "VETOED",
        "PLANS",
        "OPERATE_FAILED",
        "INCIDENT_OPEN",
        "UPGRADE_PENDING",
        "DIRECTION_PENDING",
        "UPSTREAM_DUE",
        "AGENT_DRAFT",
        "SPEC_DUE",
        "FEEDBACK_DUE",
        "DIRECTION_DUE",  # spec 110: a session opens each due goal's Direction proposal
    }
)
# the states whose every row carries a fix, the one line that clears it (spec 011): every
# action, and the report-only rows a person still has to act on. PRS_OPEN carries one unless
# a gate lands pull requests ([autonomy] land act, land_fix); every other state's fix is None
# (MILESTONE_MISSING: spec 068's create, the maintainer's step, D-32)
FIXED = ACTION | {
    "HOLD",
    "UNTRUSTED",
    "UPSTREAM_UNTRUSTED",
    "PYPI_WAIT",
    "DEPLOYMENTS_FORBIDDEN",
    "MILESTONE_MISSING",
    "DRIFT",  # spec 078: the trends.py command that prints the whole drift report
}
EXPEDITABLE = frozenset({"LAND_DUE", "PRS_OPEN", "AGENT_DRAFT", "ISSUES"})
PRS_PARKED = "PRS_PARKED"  # #853: the pull requests a person's, to merge, or waiting on an open item
BOT_FAILED = "BOT_FAILED"  # the release bot's newest finished run failed: its conclusion and link
RUNS_ACTIVE = "RUNS_ACTIVE"  # a queued or running workflow run, with its link and what its jobs do
PLUGIN_SHADOWING = "PLUGIN_SHADOWING"  # S-039-4: the project- and local-scope installs, as one row
AGENT_SESSION = "AGENT_SESSION"  # a Claude Code session working the repo, the gate's or another
SHIPMILL_VERSION = "SHIPMILL_VERSION"  # shipmill's latest release and the plugin's installs on this host
GATE_HOLDER = "gate"  # an AGENT_SESSION row's who when the gate started the session
FIX_INDENT = " " * 15  # the table's fix line starts under the subject column

type Waits = tuple[tuple[int, tuple[str, ...]], ...]
"""Pull requests by number, each with what it waits on: its people as @login, or its open items"""


@dataclass(frozen=True, slots=True)
class WatchRow(Mapping[str, object]):
    """One finding of the watch. agent is its own verdict that the row needs an agent: shipmill
    gate starts a session on it. fix is the one line that clears it (spec 011), built from trusted
    values only (the repo, numbers, run ids, tags, paths, config keys), never an issue's or a pull
    request's text (D-16), None without. heads, on a PRS_OPEN row only, is each listed pull
    request's head SHA by number (#546), so a push to one is new work. expedite marks a row of
    tier 3 or 6 naming only an expedite outcome's issues or the pull requests closing one
    (S-070-3), which the walk takes before the tier's standard rows. impact, on an ISSUES row, is
    (number, held) for each of its issues that holds open issues (spec 086), most held first,
    which orders tiers 4 and 6; weighed says its read ran the chain walk, so `json()` prints an
    empty impact too, and joins no comparison. start, on a tier 6 ISSUES or ISSUES_OPEN row, is
    (number, Start) for each of its issues that is a candidate for build work (spec 130,
    S-130-11), which the start predicate reads. expedite, impact and start join no fingerprint
    (S-046-13, D-87). named, people, to_merge, waits, run, spec, finding, who, doing, latest,
    plugin, versions, loads, session and behind are what the detail says (#3818), in no
    comparison and no line: the detail is built from them"""

    state: str
    subject: str
    detail: str
    agent: bool
    heads: tuple[tuple[int, str], ...] = ()
    fix: str | None = None
    expedite: bool = False
    impact: tuple[tuple[int, int], ...] = ()
    start: tuple[tuple[int, Start], ...] = ()
    weighed: bool = field(default=False, compare=False, repr=False)
    named: tuple[int, ...] = field(default=(), compare=False, repr=False)
    people: Waits = field(default=(), compare=False, repr=False)
    to_merge: tuple[int, ...] = field(default=(), compare=False, repr=False)
    waits: Waits = field(default=(), compare=False, repr=False)
    run: str = field(default="", compare=False, repr=False)
    spec: str = field(default="", compare=False, repr=False)
    finding: str = field(default="", compare=False, repr=False)
    who: str = field(default="", compare=False, repr=False)
    doing: str = field(default="", compare=False, repr=False)
    latest: str = field(default="", compare=False, repr=False)
    plugin: str = field(default="", compare=False, repr=False)
    versions: tuple[str, ...] = field(default=(), compare=False, repr=False)
    loads: tuple[str, str] | None = field(default=None, compare=False, repr=False)
    session: Path | None = field(default=None, compare=False, repr=False)
    behind: bool = field(default=False, compare=False, repr=False)

    def __getitem__(self, key: str) -> object:
        return self.json()[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self.json())

    def __len__(self) -> int:
        return len(self.json())

    @property
    def report_only(self) -> bool:
        """A FEEDBACK_DUE row read under [autonomy] intake = "observe" (spec 074), the only one
        that is no agent's: no action, and in no --tier or --sweep read"""
        return self.state == FEEDBACK_DUE and not self.agent

    @property
    def action(self) -> bool:
        """Whether the row needs action, so the watch exits 1"""
        return self.state in ACTION and not self.report_only

    def started(self, number: int) -> Start | None:
        """The start record of one of its issues, None without one (S-130-11)"""
        return next((record for n, record in self.start if n == number), None)

    @property
    def held(self) -> int:
        """The most open issues one of the row's issues holds, 0 without impact (spec 086)"""
        return max((held for _, held in self.impact), default=0)

    @property
    def first_by_impact(self) -> tuple[int, int] | None:
        """The row's issue that holds the most, and its count, the lower number on a tie; None
        without impact (spec 086)"""
        return min(self.impact, key=lambda pair: (-pair[1], pair[0]), default=None)

    @property
    def kind(self) -> str:
        """The state, and for an ISSUES row its triage state, the first word of its detail
        (spec 046): what places it in a tier"""
        first = self.detail.split(" ", 1)[0]
        return f"{ISSUES} {first}" if self.state == ISSUES and TRIAGE_STATE.fullmatch(first) else self.state

    def line(self) -> str:
        return f"{self.state} {self.subject}: {self.detail}" if self.detail else f"{self.state} {self.subject}"

    def brief(self) -> str:
        """Kind and subject only: a detail can carry text anyone who edits an issue controls"""
        return f"{self.kind} {self.subject}"

    def text(self) -> str:
        return row_text(self.state, self.subject, self.detail, self.fix)

    @classmethod
    def of(cls, found: Mapping[str, object]) -> WatchRow:
        """The row a `json()` line gave: its state, subject, detail, agent, fix and heads; expedite,
        impact and start, which only the gate's walk reads, are left out, and so are the fields of
        what its detail says (#3818), which no line carries"""
        fix, heads = found.get("fix"), found.get("heads") or {}
        if (fix is not None and not isinstance(fix, str)) or not isinstance(heads, Mapping):
            raise ValueError(f"no row as json() gives one: {dict(found)!r}")
        shas = tuple((int(number), str(sha)) for number, sha in heads.items())
        return cls(str(found["state"]), str(found["subject"]), str(found["detail"]), found["agent"] is True, shas, fix)

    def json(self) -> dict[str, object]:
        """Its line as `state watch --json` prints it: heads, expedite, impact and start only on a
        row that has them"""
        found: dict[str, object] = {
            "state": self.state,
            "subject": self.subject,
            "detail": self.detail,
            "agent": self.agent,
            "fix": self.fix,
        }
        if self.heads:
            found["heads"] = {str(number): sha for number, sha in self.heads}
        if self.expedite:
            found["expedite"] = True
        if self.impact or self.weighed:
            found["impact"] = [[number, held] for number, held in self.impact]
        if self.start:
            found["start"] = start_json(self.start)
        return found


def made(
    state: str,
    subject: str,
    detail: str,
    fix: str | None = None,
    heads: tuple[tuple[int, str], ...] = (),
    report_only: bool = False,
    expedite: bool = False,
    needs_agent: bool = False,
    impact: tuple[tuple[int, int], ...] | None = None,
    start: tuple[tuple[int, Start], ...] = (),
    *,
    named: tuple[int, ...] = (),
    people: Waits = (),
    to_merge: tuple[int, ...] = (),
    waits: Waits = (),
    run: str = "",
    spec: str = "",
    finding: str = "",
    who: str = "",
    doing: str = "",
    latest: str = "",
    plugin: str = "",
    versions: tuple[str, ...] = (),
    loads: tuple[str, str] | None = None,
    session: Path | None = None,
    behind: bool = False,
) -> WatchRow:
    """A row as the watch finds it: an agent's by its state (AGENT), save report_only's, a
    FEEDBACK_DUE under [autonomy] intake = "observe" (spec 074), and needs_agent's, a BASE_RED
    whose reading says so itself (S-079-6). impact None: its read ran no chain walk. named, people,
    to_merge, waits, run, spec, finding, who, doing, latest, plugin, versions, loads, session and
    behind are what its detail says, for a reader in this process (#3818). A row its state can't
    carry is a programming error, a FIXED state without its fix among them"""
    if (people or to_merge or waits) and state != PRS_PARKED:
        raise ValueError(f"only a {PRS_PARKED} row has people, pull requests to merge or waits, not {state}")
    owned: tuple[tuple[object, frozenset[str]], ...] = (
        (run, frozenset({BOT_FAILED, RUNS_ACTIVE})),
        (spec, frozenset({ISSUES})),
        (finding, frozenset({PLUGIN_SHADOWING})),
        (who or doing, frozenset({AGENT_SESSION})),
        (latest or plugin or versions or loads or session or behind, frozenset({SHIPMILL_VERSION})),
    )
    for value, owners in owned:
        if value and state not in owners:
            named_owners = " or ".join(sorted(owners))
            raise ValueError(f"only a {named_owners} row has {value!r} as what its detail says, not {state}")
    if impact is not None and state != ISSUES:
        raise ValueError(f"only an ISSUES row has impact, not {state}")
    if start and state not in (ISSUES, HELD_ISSUES):
        raise ValueError(f"only an ISSUES or {HELD_ISSUES} row has start records, not {state}")
    if state in FIXED and not fix:
        raise ValueError(f"a {state} row needs a fix: {subject} {detail}")
    if needs_agent and state != BASE_RED:
        raise ValueError(f"only a {BASE_RED} row says itself whether it needs an agent, not {state}")
    if heads and state != PRS_OPEN:
        raise ValueError(f"only a {PRS_OPEN} row has heads, not {state}")
    if report_only and state != FEEDBACK_DUE:
        raise ValueError(f"only a {FEEDBACK_DUE} row is report-only by its level, not {state}")
    if expedite and state not in EXPEDITABLE:
        raise ValueError(f"a {state} row is never expedite")
    agent = (state in AGENT and not report_only) or needs_agent
    found = WatchRow(state, subject, detail, agent, heads, fix, expedite, impact or (), start, impact is not None)
    return replace(
        found,
        named=named,
        people=people,
        to_merge=to_merge,
        waits=waits,
        run=run,
        spec=spec,
        finding=finding,
        who=who,
        doing=doing,
        latest=latest,
        plugin=plugin,
        versions=versions,
        loads=loads,
        session=session,
        behind=behind,
    )


def row_text(state: str, subject: str, detail: str, fix: str | None) -> str:
    """A row as the table prints it: its fix on a line of its own, unless the detail ends with it"""
    line = f"{state:<14} {subject:<16} {detail}"
    if fix is None or detail.endswith(fix):
        return line
    return f"{line}\n{FIX_INDENT}fix: {fix}"


@dataclass(frozen=True)
class GateRead:
    """A --tier or --sweep read the gate made in this process (S-148-10): its rows in the order
    the report prints them, and what the read had to say beside them, a line each, tier 6's patch
    drift lines among it (S-103-21)"""

    rows: list[WatchRow]
    stderr: str


class GateReadFailed(Exception):
    """A gate read that raised (S-148-11): the exit code its process would have exited with, and
    why, its traceback last for an uncaught error, as a failed child left them"""

    def __init__(self, code: int, stderr: str) -> None:
        super().__init__(f"exit {code}: {stderr.strip()[-500:]}")
        self.code = code
        self.stderr = stderr
