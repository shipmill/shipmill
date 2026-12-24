"""`shipmill state intake` (specs 028, 101, 106, 110, 111 and 169): where a repo's product feedback stands:
which requests no opportunity groups yet, and where each opportunity issue is in the maintainer's accept or
decline; with --plans, --projects and --goals, where its goals' plans, its projects and its goals stand too.

An opportunity's or a request's row whose issue carries a decision note (spec 144), from the
comments read here, has `decided` (by, choice, until, at) and "decided: <choice>; until <condition>"
in its text note: the maintainer's choice with no question, whose declined or deferred work intake doesn't propose
again before its condition holds.

Feedback is an open issue, or an open discussion when the repo enables Discussions, that:
  - carries none of SKIP_LABELS (bug, roadmap, and shipmill's own labels, goal-plan,
    goal-proposal, and project among them, so a plan issue, a request for one, a proposed
    goal, or a project head is never feedback), no --skip-label (repeatable, added to SKIP_LABELS), and not --label
  - is not a filed plan item: its body opens with the plan-item pair (spec 160,
    `plan-item plan=#P work=W-n`, under its `item` pair) and the agent marker, by an OWNER,
    MEMBER, or COLLABORATOR or the --bot-login (D-16; an outsider's copy changes nothing)
  - is not triage's by its labels, as state triage reads them: not labelled human or
    role:<name> (a person's item; compared case-insensitively), whatever its comments say,
    nor postponed with a triage comment by an OWNER, MEMBER, or COLLABORATOR or the
    --bot-login (it reads POSTPONED there; with none it reads NEW, #1766)
  - has no triage verdict of implement, feature, duplicate, won't fix, or postponed: the
    verdict is the word of the verdict marker opening the newest comment (spec 160,
    `verdict word=implement`) by an OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-16;
    anyone else's reads as absent), so a bug, a contract change, or postponed work stays with
    triage; a newer verdict, such as triage's opportunity hand-off, makes it feedback again
  - for a discussion, sits in a --category (default: any category but Announcements)

An opportunity is an issue labelled --label, open or closed. Its members are the issues
and discussions its "## Evidence" section links: #N, owner/repo#N of this repo, or a
github.com link to an issue or a discussion. A member stays a member after it closes.

For each opportunity:
  OPPORTUNITY_OPEN  open: waiting for the maintainer to accept or decline it
  ACCEPTED          open and labelled --accepted-label, and its newest trusted triage
                    comment (as feedback reads it, D-16) is intake's own
                    (verdict word=opportunity) or there is none: hand it to
                    github-issue-triage's spec gate as a feature
  HANDED_OFF        accepted, and triage gave it a newer trusted verdict (feature, with its
                    spec PR on a hold line): triage owns it now
  DECLINED          closed as not planned. The note is the reason: that of the oldest
                    comment from an hour before the close on that gives one, a relay's
                    `reason`, or a person's comment whose reading (spec 160 section 3) is
                    answer=decline, its `why=` as written, else the non-goal its `reason=`
                    names; a comment's prose gives none, so a later comment on the closed
                    issue doesn't replace it. Its members
                    read as declined and are never proposed again
  NO_REASON         closed as not planned with no such comment: the reason isn't recorded
  DONE              closed as completed
  MERGED            closed as a duplicate of another opportunity; it groups nothing, so its
                    members read NEW_FEEDBACK until the surviving opportunity lists them

When the checkout has docs/product.md (spec 111), the direction is read as --plans
reads it below, once a run and only when an opportunity names an id, and two action states
read over an opportunity's own (a product home's `<owner/home> G-n` or `N-n` is not read):
  GOAL_GONE         OPPORTUNITY_OPEN, ACCEPTED, or ACCEPTED_INTO, and its body's `Serves:`
                    names a goal the direction no longer lists, noted `serves G-n, which the
                    direction no longer lists`, or records as dropped, noted `serves G-n,
                    which the direction records as dropped`. Once a comment by the
                    --bot-login is a needs-decision question rechecking G-n, its marker
                    <!-- shipmill:needs-decision to=<login> recheck=G-n --> (anyone else's
                    is none), it reads its own state, noted `asked about G-n`
  DECLINE_RECHECK   DECLINED, and its reason names a non-goal N-n the direction no longer
                    lists, noted `declined on N-n, which the direction no longer lists`; it
                    reads DECLINED again once a comment by the --bot-login after the close
                    is a question rechecking N-n, its marker's recheck=N-n. Its members still
                    read as declined
Without docs/product.md neither is read, and nothing more runs.

For feedback and members:
  NEW_FEEDBACK      feedback that no opportunity lists (a MERGED one aside)
  OVERLAP           listed by more than one opportunity that is open or declined

Each opportunity's evidence: its members, and the thumbs-up reactions on them and on the
opportunity itself. `autonomy` is the [autonomy] intake level of the shipmill config: the checkout's
.github/shipmill.toml, or --config's file, read strictly before any call; none means the default, propose.

With [agents] outcomes = N (spec 101), the product's outcomes in flight are counted: every
open --label issue of the product's repos, whatever it reads (OPPORTUNITY_OPEN, ACCEPTED,
HANDED_OFF), each once. The product is the repo alone without [product] (or with standalone);
in its home ([product] repos), the home and every listed repo; in a component ([product]
home), the home and every repo the home lists, the limit read from the home's config on its
default branch, those two keys alone (a component that sets the key itself is refused). Other repos are read with
`shipmill gh --product <repo> api graphql`, one call per owner, and a count that fails is refused
naming the step and the repo. `outcomes` is then the
home, the limit, how many are in flight, and the room: the limit less those, never below 0. Without the
key nothing is counted and it is null (a component still reads its home's config to know).
With the key, a request issue is held when its newest comment that opens with the
`intake-held` pair (spec 160) carries the agent marker (D-62), is by the --bot-login or an
OWNER, MEMBER, or COLLABORATOR (D-16), and is newer than its newest trusted triage comment:
  HELD              a held request while the room is 0, noted `held since <date>` (the held
                    comment's, UTC); no action, so it never sets exit 1
A held request reads NEW_FEEDBACK noted `held since <date>` once the room is above 0, and
NEW_FEEDBACK noted `asked by name`, whatever the room, when a reply newer than the held
comment, by an OWNER, MEMBER, or COLLABORATOR other than the --bot-login, with no agent
marker, has a reading of answer=propose (spec 160 section 3; a typed `propose` alone asks
nothing). NEW_FEEDBACK and
HELD rows print held requests first, oldest held comment first, then the rest as before. A
discussion is never held: its comments aren't read.
A component whose home's config can't be read (no read token, a home that doesn't list it, no
config on its default branch) has no limit either, with one line in `notes` naming the failed read
and the home.

With --projects (spec 106), `heads` has a row per project head: an issue labelled
project, opened by an OWNER, MEMBER, or COLLABORATOR or the --bot-login, or labelled project by
someone other than its opener; one per open head and per head closed within 30 days.
PROJECT_HELD (labelled held, or no check issue), PROJECT_ACTIVE (its check issue, the sub-issue
titled `Check: ` with a `## Check` section, open, and a part open or none filed), PROJECT_FOCUS
(active and labelled focus), PROJECT_CLOSING (its check issue open and every part, the head's
other sub-issues and the check issue's, closed; the note its unchecked `## Cleanup` lines or
`no cleanup listed`), PROJECT_CLOSED (closed as completed), PROJECT_STOPPED (closed as not
planned with the --bot-login's comment opening with the `project-stopped` pair, its note
the pair's `reason`; spec 160). Over an open head's state, two actions (exit 1):
PROJECT_STOP_DUE when the newest trusted reply read is a stop: a person's whose reading is
answer=stop with its `why=` (spec 160 section 3; a typed `stop: <reason>` alone stops nothing),
or a relay naming a maintainer, with --role, of answer=stop with its `reason=`;
PROJECT_IDLE for an active, in-focus, or closing head whose
tree (its comments, check issue, parts, and the pull requests closing them) has had no update
for 14 days and no needs-decision question by the --bot-login since.
Each has state, holder, check, and parts (open, closed). With
[agents] projects = N, the product's heads reading active or in focus are counted, the product
read as for [agents] outcomes, and `projects` is the home, the limit, how many are active, and the
room. `overdue` names each plan of the product that reads PLAN_OVERDUE, as owner/repo#P, so a held head
can name what it waits for.

With --goals (spec 106), `goals` has a row per goal: GOAL_PROPOSED for an open goal-proposal
issue by a trusted author or the --bot-login, then per goal of kind goal GOAL_MET, GOAL_DROPPED,
GOAL_PLANNED (an accepted plan open, or a project head of one of its plans), or GOAL_WRITTEN
(held by the agent while a plan is due or waits for room, by nobody when none is due);
GOAL_OVERDUE, an action, for a written or planned goal past its date or with its release
tagged, until the --bot-login's goal-review issue names that goal and horizon. Each has
goal, number, state, holder, and by.

Each NEW_FEEDBACK and ACCEPTED row, each ACCEPTED_INTO, GOAL_PROPOSAL_DUE,
GOAL_PROPOSED, and NEEDS_GOAL row (spec 106), and each GOAL_GONE and DECLINE_RECHECK row
(spec 111), also has (spec 074), null on any other: author, the opener's
login (a Bot's ending [bot], as --bot-login spells it) or null when GitHub returns none;
association, the opener's author association, null for a discussion; and handed, the
createdAt of the issue's newest trusted triage comment, as feedback reads it, when its
verdict is opportunity (triage's hand-off), else null, and null for an ACCEPTED
opportunity. The text has none of them.

With --plans (spec 028), `plans` starts with the goals of the direction, read once a run (spec 111's
recheck too) from the checkout as its origin/HEAD has it, the working tree's without one (#2270: a working
tree that lags the default branch reads no older direction): the repo's own goals, never a component's
product home's (spec 071). A goal with no open plan issue (an issue labelled goal-plan whose body
opens with the plan pair, spec 160's `plan goal=G-n rev=k work=W-1,...`, and carries the agent
marker) reads:
  PLAN_DUE          a trigger holds; the note is the trigger:
                    requested in #N  an open issue labelled goal-plan without the plan
                                     marker, opened by an OWNER, MEMBER, or COLLABORATOR,
                                     whose title names one goal id, a listed one; an
                                     issue opened by anyone else is never a request
                    no-work          nothing open serves the goal: no spec in docs/specs/
                                     at the default branch's head with status draft or
                                     approved whose serves: line names it, no open issue
                                     whose newest trusted triage comment names it in
                                     `Serves:`,
                                     no open pull request whose `## Plan` names it in
                                     `Serves:`, no open opportunity whose body names it in
                                     `Serves:`, and no open plan item (an issue whose
                                     body opens with the plan-item pair naming plan #P,
                                     opened by an OWNER, MEMBER, or COLLABORATOR or the
                                     --bot-login, under plan #P of the goal); never for a
                                     goal whose newest plan was closed as not planned or
                                     reads PLAN_DONE (spec 097: the outcome comes first),
                                     nor for a goal whose measure spec 027's report reads
                                     met
                    stalled          spec 027's report says the goal is stalled, whatever
                                     serves it and after a declined plan too
  PLAN_WAITS        with --wip N, a no-work or stalled trigger holds while
                    state triage under --wip N has no room left; the note is the
                    trigger and "waits for room". A request never waits
Spec 027's report is `script retro gather`'s goals on the checkout, with the --bot-login as --bot, read
once, and only when a goal reaches the stalled and no-work triggers; one that fails (a checkout without
origin/HEAD among its causes), or one without the direction, refuses the read, never read as not
stalled (#1764).
With --plans and --goals together (spec 110), that report is read on every run whose direction
lists a goal, still once, and `reports` has a row per goal of the
direction, in its order: goal, goal_kind (its kind, or null), status
(met, not met, no data, or no measure), value_text (metrics.py's text for the value, null for
no measure), met_weeks, stalled, weeks_unserved, and ended (its state: met, dropped, or null).
A report that can't be read refuses the read as above, never a row reading no data; the text
has none of these rows.
With --no-goal-triggers beside --plans (#1866), no goal's PLAN_DUE or PLAN_WAITS row is read,
so spec 027's report never is, nor the room under --wip, and `reports` is null; each
plan issue's row, the opportunity rows, and the project rows read as without it. With --goals
too it gives the goal proposals' GOAL_PROPOSED rows alone, as a goal's own state reads its
triggers; the watch's --open-items and its --item read of a number pass it.
A goal the direction records as met or dropped (its `state`, spec 106) reads no trigger, not
even a request's. A goal whose `kind` is measure (spec 105, a standing measure) is planned only on request:
it reads `requested in #N` alone, or `opportunity #<n> accepted` for an opportunity a trusted
accept naming G-<n> (its reading's or relay's answer=accept goal=G-<n>) accepted into it
(#2324, the same request), never a no-work or stalled PLAN_DUE
or PLAN_WAITS. A goal
of kind goal, or with no kind (null, or absent from an older shipmill), reads every trigger.
A goal with an open plan issue reads nothing, whatever its trigger; nor does a goal no
trigger holds for. When the goal's newest plan was closed as completed with a trusted outcome
after its last close (spec 097), its PLAN_DUE and PLAN_WAITS notes end `; follows #P`, and
the row has follows (P) and missing: the outcome's `Still missing:` list items
in order, empty for `- nothing`.

Then one row per plan issue: an issue labelled goal-plan whose body opens with the plan pair
(its goal, revision and Work ids read from the pair alone, never from the body's sections), or
that the --bot-login opened; one with no well-formed plan pair reads no row (a malformed pair
is the triage read's MARKER_MALFORMED, spec 160 section 3). Its answer is the newest
comment newer than its newest revision (the opening body, or the newest comment the
--bot-login opened with a plan-revised pair, `plan-revised rev=<k>`, with a rev higher than
the revision before it) from an OWNER,
MEMBER, or COLLABORATOR other than the --bot-login; a triage comment and a
comment whose first line is a shipmill marker are the sessions' own and never an answer,
and no other comment, reaction, or label is read, save one: a comment by the --bot-login
that opens with a relay marker (spec 160 section 2, Relayed answers) naming a maintainer the
--role flags give in its by= (--role maintainer=<login>, as `shipmill roles --flags` prints
them; without them no relay counts) is that maintainer's answer, read from its keys alone:
answer=accept|decline|hold|edit, works= or except=, until=, item= or release=, and reason= (a
send-back is answer=edit whatever its reason says; a relay with no plan answer is none). A
person's answer read once (spec 160 section 3) is its reading's keys, the same ones and
answer_by=, from the readings comment by the --bot-login whose `read of=<the comment>` is
bound to its edited time; a reading with no answer= answers nothing. A person's comment no
reading covers answers nothing (spec 160 section 3): the forms below are what its reading's
keys record, never its text:
  PLAN_OPEN         open, with no answer; or its answer is an accept older than the
                    body's last edit, noted "edited after accept"; or its answer is an
                    unclear accept and a needs-decision question by the --bot-login (its
                    <!-- shipmill:needs-decision to=<login> --> marker) is newer, noted "unclear accept asked";
                    or (spec 098) its answer is a hold whose condition was met and a
                    comment by the --bot-login whose first line is
                    <!-- shipmill:plan-recheck --> is newer than the hold and its met_at,
                    noted "hold met: <what>"; or a hold whose rest is not one condition,
                    noted "hold not read: <the first line>", or names an item GitHub answers
                    null for, noted "hold not read: <ref> can't be read"
  PLAN_HELD         (spec 098) open, the answer's first line is `hold until <condition>`
                    (any case, an optional final period), the condition exactly one of
                    YYYY-MM-DD (met at 00:00 UTC that day), #N or owner/repo#N (met once
                    that issue or pull request closed, one read per held plan), or
                    `release` (met once a tag matching --stable-tag-regex, default vX.Y.Z,
                    was created after the hold), and it isn't met; noted "until <condition>"
                    as written. A hold is never an edit, and a body edit leaves it as it is
  PLAN_HOLD_MET     (spec 098) a hold whose condition was met and no re-check is newer;
                    noted "hold met: <date | ref closed | tag>; re-check due"
  PLAN_ANSWERED     open, and the answer's first line starts with `decline` (any case;
                    noted "decline"), starts with the word `accept` but is none of the
                    accept forms (noted "unclear accept: <rule>", spec 096), or is anything
                    else (noted "edit"; `accepted` and `acceptable` start no accept)
  PLAN_ACCEPTED     open, the answer's first line is an accept (spec 096): `accept`,
                    `accept W-1, W-3` (keeps those), or `accept except W-2` (drops those),
                    any case, ids separated by commas, spaces, or both, an optional final
                    period, the ids those of the `plan` pair's `work=`; and a kept feature or
                    fix item has no issue carrying its plan-item marker (as `script plans
                    items` reads it), or one's issue was filed and isn't yet the plan's sub-issue
                    ("not linked: #n"), or the Milestone names a title and a kept filed item or a
                    kept existing item of this repo isn't in it, or a kept existing item of
                    this repo, open or closed, has no parent, so it isn't yet the plan's
                    sub-issue (D-114, "not linked: #n"), or a kept item of this repo is
                    still the sub-issue of a CLOSED issue of this repo labelled
                    goal-proposal and opened by an OWNER, MEMBER, or COLLABORATOR or the
                    --bot-login, so it moves under the plan (#2300, "move from #p: #n");
                    the note names them, then "another parent: #n" for a kept existing item
                    whose parent is any other issue (named, never holding the plan), then
                    `dropped: <ids>` after a partial accept
  PLAN_FILED        accepted, and none holds, and a kept item's issue of this repo (a
                    filed item's, or an existing item here) is still open; the note names
                    "another parent: #n" and the dropped ids too
  PLAN_DONE         (spec 097) accepted, none holds, and every such issue is closed,
                    noted "work closed: W-1 #a completed, W-2 #b not planned, ..." (an
                    existing item of another repo is not read, and a dropped item never
                    counts; the note names the dropped ids too); or the goal's newest plan
                    is closed as completed with no outcome comment at or after its last
                    close, noted "closed without an outcome". An outcome comment is one
                    the --bot-login opened with the plan-outcome pair, `plan-outcome
                    goal_check=holds|fails|unknown` (spec 160); anyone else's counts for
                    nothing
  PLAN_DECLINED     closed as not planned; the note is the reason: the rest of the newest
                    answer starting with `decline`, else the first comment from an hour
                    before the close on, as for an opportunity
Any other plan closed as completed, or as a duplicate, reads nothing. Each plan row has
goal, kind (goal for a goal's row, plan for a plan issue's), number, state, title, note, and
author: the plan issue's opener, a Bot's login ending [bot] as --bot-login spells it, or
null on a goal's row (the watch's trust filter reads it, D-16); and association: the
opener's author association, null on a goal's row (#1680). A PLAN_ACCEPTED or PLAN_FILED row
also has kept and dropped, the ids in Work order (dropped empty for a full accept), and a
PLAN_DUE row has dropped: each item an earlier plan of the goal, open or closed as completed,
dropped by its newest answer, as {"plan": P, "id": "W-n", "text": ...} (spec 096); the
comments of a plan closed as completed are paged back to its first for it. A PLAN_HELD row,
a PLAN_HOLD_MET row, and a PLAN_OPEN row whose hold was met have hold: {"until": the
condition as written, "met_at": ISO 8601 UTC, the date's 00:00, the item's closedAt, or the
tag's time, null while not met} (spec 098); no other row has it.

Exit 0 when nothing needs action, 1 when any row is NEW_FEEDBACK, ACCEPTED, NO_REASON,
OVERLAP, GOAL_GONE, DECLINE_RECHECK, PLAN_DUE, PLAN_ANSWERED, PLAN_ACCEPTED, PLAN_DONE, or PLAN_HOLD_MET
(PLAN_HELD and HELD are no action). Bad input (an issue with more than 100 labels, a malformed config
or direction, an existing item naming no issue) or a gh failure is refused with exit 2. Needs the gh CLI,
authenticated, git, and uvx where the product's other repos are read.

--marker is read by nothing since spec 160."""

import argparse
import datetime as dt
import functools
import re
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.commands.product_show import ProductShow
from shipmill.commands.product_show import read as show
from shipmill.commands.script_metrics import Counted
from shipmill.commands.script_retro_gather import Asked as ReportAsked
from shipmill.commands.script_retro_gather import read as gather
from shipmill.commands.state_triage import Asked as TriageAsked
from shipmill.commands.state_triage import read as triage
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items import intake_rows, plan_rows
from shipmill.domain.items.goal_state_rows import GOAL_ACTION, GoalRow, goal_json, goal_report_json
from shipmill.domain.items.intake_rows import ACTION, SKIP_LABELS, DirectionIds, Item, json_row
from shipmill.domain.items.intake_text import labels
from shipmill.domain.items.item_rules import Setup, maintainers_of
from shipmill.domain.items.label_registry import GOAL_PLAN
from shipmill.domain.items.plan_answers import HoldReader
from shipmill.domain.items.plan_rows import PLAN_ACTION, Goal, GoalReport, PlanRow, plan_json
from shipmill.domain.items.project_rows import (
    PROJECT_ACTION,
    Outcomes,
    Product,
    ProjectRow,
    Projects,
    project_json,
    start_due,
    started_heads,
)
from shipmill.forge import gh_call, intake_ahead, permission
from shipmill.forge.goal_reads import goal_state_rows
from shipmill.forge.graphql_pages import Variables
from shipmill.forge.intake_queries import OPEN_PLAN_ISSUES
from shipmill.forge.intake_reads import accepted_reads, fetch
from shipmill.forge.intake_runs import Ahead, graphql_or_unreadable, paged, split_repo
from shipmill.forge.plan_reads import fetch_plans, gh_holds
from shipmill.forge.product_counts import Unreadable, outcomes_in_flight, product_plan_issues, projects_active
from shipmill.forge.product_gh import ProductGh
from shipmill.forge.project_reads import fetch_projects
from shipmill.policy import goal_report, product_limits, role_table
from shipmill.policy.agents import ProductConfig
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.direction import DIRECTION
from shipmill.policy.product_limits import Limit
from shipmill.policy.table import CONFIG_PATH
from shipmill.store import checkout

NAME = "state intake"
HELP = "where a repo's product feedback, opportunities, goals' plans and projects stand"

STABLE = r"^v?\d+\.\d+\.\d+$"
"""The tags that count as stable releases, unless --stable-tag-regex says otherwise"""

PLAN_READS = 4
"""#1995: the most accepted plans whose filing is read at once: a handful, as each makes up to three
reads one after another, and GitHub's secondary rate limit counts concurrent requests"""


def fields_of(line: Mapping[str, Any]) -> dict[str, Any]:
    """A rule's line as a row's fields: a list a tuple"""
    return {key: tuple(value) if isinstance(value, list) else value for key, value in line.items()}


@dataclass(frozen=True, slots=True)
class IntakeRow:
    """A request, or an opportunity with its members; `author`, `association` and `handed` are null in a
    state that places no opener, and `decided` without a decision note"""

    number: int
    kind: str
    state: str
    title: str
    thumbs: int
    members: tuple[int, ...]
    note: str
    author: str | None = None
    association: str | None = None
    handed: str | None = None
    decided: Mapping[str, object] | None = None


@dataclass(frozen=True, slots=True)
class PlanShown:
    """A goal's plan that is due or waits (`kind` goal), or a plan issue (`kind` plan); what a state
    doesn't have is null"""

    goal: str | None
    kind: str
    number: int | None
    state: str
    title: str
    note: str
    author: str | None
    association: str | None
    kept: tuple[str, ...] | None = None
    dropped: tuple[object, ...] | None = None
    follows: int | None = None
    missing: tuple[str, ...] | None = None
    hold: Mapping[str, object] | None = None
    answer_by: str | None = None


@dataclass(frozen=True, slots=True)
class HeadShown:
    """A project's head"""

    number: int
    state: str
    title: str
    note: str
    holder: str | None
    check: int | None
    parts: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class GoalStateShown:
    """A goal's state; a goal proposal's row has its issue's number and no goal"""

    goal: str | None
    number: int | None
    state: str
    title: str
    note: str
    holder: str | None
    by: str | None


@dataclass(frozen=True, slots=True)
class GoalReportShown:
    """What spec 027's report reads of one goal"""

    goal: str
    goal_kind: str | None
    status: str
    value_text: str | None
    met_weeks: int
    stalled: bool
    weeks_unserved: int
    ended: str | None


@dataclass(frozen=True, slots=True)
class InFlight:
    """The product's outcomes in flight under [agents] outcomes"""

    home: str
    limit: int
    in_flight: int
    room: int


@dataclass(frozen=True, slots=True)
class Active:
    """The product's active projects under [agents] projects"""

    home: str
    limit: int
    active: int
    room: int


@dataclass(frozen=True, slots=True)
class Intake(ops.Result):
    """The repo's intake, and whether any row needs action. `outcomes` and `projects` are null without
    their limit; `plans`, `heads`, `goals` and `reports` null where not asked"""

    repo: str
    action: bool
    autonomy: Autonomy
    outcomes: InFlight | None
    projects: Active | None
    overdue: tuple[str, ...]
    rows: tuple[IntakeRow, ...]
    plans: tuple[PlanShown, ...] | None
    heads: tuple[HeadShown, ...] | None
    goals: tuple[GoalStateShown, ...] | None
    reports: tuple[GoalReportShown, ...] | None
    notes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Asked:
    """What one intake read is asked: the repo, what counts as feedback, which rows beside it, and whose
    answers count"""

    repo: str
    label: str = "opportunity"
    accepted_label: str = "planned"
    skip_labels: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    bot_login: str | None = None
    maintainers: frozenset[str] = frozenset()
    plans: bool = False
    projects: bool = False
    goals: bool = False
    triggers: bool = True
    wip: int | None = None
    stable: re.Pattern[str] = field(default_factory=lambda: re.compile(STABLE))


type Report = Callable[[], dict[str, GoalReport]]
type Room = Callable[[int], int]


@dataclass(frozen=True, slots=True)
class Sources:
    """What a read takes beside GitHub's own calls, a checkout's by default: spec 027's report and
    the room triage leaves under a limit, each read only when a goal needs it"""

    report: Report | None = None
    room: Room | None = None


def goals_of(shown: ProductShow) -> list[Goal]:
    """The direction's goals as the plan rules read them"""
    return [
        Goal(goal.id, goal.text, goal.kind, goal.state, next(iter((goal.by or {}).values()), None), goal.past)
        for goal in shown.goals or ()
    ]


def triage_room(asked: Asked, root: Path, now: dt.datetime, wip: int) -> int:
    """The room state triage leaves under wip"""
    setup = Setup(bot_login=asked.bot_login)
    room = triage(TriageAsked(asked.repo, setup, asked.stable, wip=wip), root, now).room
    if room is None:
        raise ShipmillError(f"state triage read no room under --wip {wip}")
    return room.room


def report_of(asked: Asked, root: Path) -> dict[str, GoalReport]:
    """Spec 027's report per goal, with the --bot-login's verdicts counted (D-29)"""
    bots = frozenset() if asked.bot_login is None else frozenset({asked.bot_login})
    wanted = ReportAsked(counted=Counted(bots=bots), goals=goal_report.Bounds())
    found = gather(RepoName(asked.repo), wanted, root).goals
    if found is None or not found.direction:
        raise ShipmillError(f"the goals' report read no direction ({DIRECTION}) at the checkout's origin/HEAD")
    return {
        str(goal.id): GoalReport(goal.status, goal.stalled, goal.value_text, goal.met_weeks, goal.weeks_unserved)
        for goal in found.goals
    }


class Run:
    """One intake read of the checkout at root"""

    def __init__(
        self,
        asked: Asked,
        root: Path,
        settings: policy.Settings | None,
        reads: Ahead,
        sources: Sources,
        now: dt.datetime,
    ) -> None:
        self.asked, self.root, self.settings, self.reads, self.now = asked, root, settings, reads, now
        self.sources = sources
        self.product_gh = ProductGh(root.resolve())
        self.notes: list[str] = []
        self.heads = functools.cache(self._heads)
        self.shown = functools.cache(self._shown)
        self.home_text = functools.cache(self._home_text)

    def _shown(self) -> ProductShow:
        """The checkout's own direction, read at most once"""

        def product() -> ProductConfig | None:
            return None if self.settings is None else self.settings.product

        return show(checkout.newest_direction(self.root, product), self.now.date())

    def _heads(self) -> tuple[ProjectRow, ...]:
        """Spec 106: the heads, read at most once"""
        asked = self.asked
        return tuple(fetch_projects(asked.repo, asked.bot_login, self.now, self.reads, asked.maintainers))

    def _home_text(self, home: str) -> str | Unreadable:
        try:
            return self.product_gh.home_config(home)
        except Unreadable as failed:
            return failed

    def product(self, limit: Limit) -> Product:
        """The product under the limit. A component whose home's config can't be read has none, and a
        note says so (S-101-3)"""
        repo = self.asked.repo
        home = product_limits.home_of(self.settings)
        if home is None:
            return product_limits.own(repo, self.settings, limit)
        text = self.home_text(home)
        if isinstance(text, Unreadable):
            self.notes.append(f"note: no [agents] {limit} limit, the home's config is unreadable: {text}")
            return Product(home, (repo,), None)
        return product_limits.of_home(repo, home, text, f"{home}:{CONFIG_PATH.as_posix()}", limit)

    def report(self) -> dict[str, GoalReport]:
        return report_of(self.asked, self.root) if self.sources.report is None else self.sources.report()

    def room(self, wip: int) -> int:
        if self.sources.room is not None:
            return self.sources.room(wip)
        return triage_room(self.asked, self.root, self.now, wip)

    def intake(self) -> Intake:
        asked = self.asked
        # a direction that can't be read refuses the run before any call
        goals = goals_of(self.shown()) if asked.plans or asked.goals else []
        limit = self.product(Limit.OUTCOMES)
        wanted = intake_ahead.Wanted(
            heads=asked.projects or asked.goals, plans=asked.plans or asked.projects, goals=bool(goals)
        )
        intake_ahead.start(self.reads, asked.repo, asked.label, asked.accepted_label, wanted, self.now)
        autonomy = Autonomy.PROPOSE if self.settings is None else self.settings.autonomy.intake
        read = fetch(
            asked.repo,
            label=asked.label,
            accepted=asked.accepted_label,
            skip=intake_rows.skip_labels(list(asked.skip_labels)),
            categories=set(asked.categories) or None,
            autonomy=autonomy.value,
            bot_login=asked.bot_login,
            run=self.reads,
        )
        mine = sum(1 for issue in read.opportunity_issues if issue["state"] == "OPEN")
        outcomes = outcomes_in_flight(limit, mine, asked.label, self.product_gh)
        found = intake_rows.rows(read, None if outcomes is None else outcomes.room)

        planned: list[PlanRow] = []
        checked: set[str] = set()  # spec 106: goals whose finished plan's check holds
        readings: list[tuple[Goal, GoalReport]] | None = (
            [] if asked.plans and asked.goals and asked.triggers else None
        )  # spec 110: each goal's reading in spec 027's report
        if asked.plans or asked.goals:  # --goals reads the plans to place each goal
            found, planned = self.plans(read, found, goals, checked, readings)
        heads = list(self.heads()) if asked.projects or asked.goals else []
        projects: Projects | None = None
        overdue: tuple[str, ...] = ()
        if asked.plans or asked.projects:
            planned, heads, projects, overdue = self.product_rows(planned, heads, goals)
        states: list[GoalRow] = []
        if asked.goals:
            states = goal_state_rows(
                asked.repo,
                goals,
                planned,
                heads,
                read.open_issues,
                asked.bot_login,
                checked,
                self.reads,
                asked.triggers,
            )
        if (self.root / DIRECTION).is_file():  # spec 111: without the direction nothing more is read (S-111-11)
            found = intake_rows.direction_recheck(found, read, DirectionIds(self.ids), asked.bot_login)
        found = intake_rows.with_decided(found, [*read.opportunity_issues, *read.open_issues], asked.bot_login)
        return self.answer(autonomy, outcomes, projects, overdue, found, planned, heads, states, readings)

    def ids(self) -> tuple[dict[str, str | None], frozenset[str]]:
        """Each goal with its end, and the non-goals, for the recheck (spec 111)"""
        shown = self.shown()
        return {goal.id: goal.state for goal in shown.goals or ()}, frozenset(n.id for n in shown.non_goals or ())

    def holds(self) -> HoldReader:
        def graphql(query: str, variables: Variables) -> dict[str, Any]:
            return graphql_or_unreadable(gh_call.run, query, variables)

        return gh_holds(self.asked.repo, graphql, self.now, self.asked.stable)

    def plans(
        self,
        read: intake_rows.Intake,
        found: list[Item],
        goals: list[Goal],
        checked: set[str],
        readings: list[tuple[Goal, GoalReport]] | None,
    ) -> tuple[list[Item], list[PlanRow]]:
        """The opportunities by the goal each was accepted into (spec 106), and the plan rows"""
        asked = self.asked
        accepted = accepted_reads(asked.repo, asked.accepted_label, self.reads) if goals else {}
        found = intake_rows.opportunity_goals(
            found,
            read,
            goals,
            accepted,
            asked.bot_login,
            asked.maintainers,
            lambda: started_heads(list(self.heads())),  # S-106-32
        )
        planned = fetch_plans(
            asked.repo,
            read,
            goals=lambda: goals,
            bot_login=asked.bot_login,
            wip=asked.wip,
            room=self.room,
            run=self.reads,
            maintainers=asked.maintainers,
            holds=self.holds(),
            now=self.now,
            checked=checked,
            into=intake_rows.accepted_into(found, accepted),
            # every opportunity, open or closed: a plan item's head may close before its plan does
            opportunities={int(i["number"]): labels(i) for i in read.opportunity_issues},
            report=self.report if asked.triggers else None,
            readings=readings,
            triggers=asked.triggers,
            plan_reads=PLAN_READS,
        )
        return found, planned

    def product_rows(
        self, planned: list[PlanRow], heads: list[ProjectRow], goals: list[Goal]
    ) -> tuple[list[PlanRow], list[ProjectRow], Projects | None, tuple[str, ...]]:
        """The rows as the product's other repos change them: a plan waits for an overdue one (S-106-9),
        and a held head starts under the projects limit (S-106-14)"""
        asked = self.asked
        limit = self.product(Limit.PROJECTS)
        others: dict[str, list[ProjectRow]] = {}
        projects = projects_active(limit, heads, self.product_gh, asked.bot_login, others) if asked.projects else None
        owner, name = split_repo(asked.repo)
        here, _ = paged(self.reads, OPEN_PLAN_ISSUES, {"owner": owner, "name": name, "label": GOAL_PLAN}, "issues")
        own = (asked.repo, self.holds(), frozenset(goal.id for goal in goals))
        issues = product_plan_issues(limit, here, self.product_gh)
        plans = plan_rows.read_product_plans(issues, self.now, asked.bot_login, asked.maintainers, own)
        heads = start_due({asked.repo: heads, **others}, asked.repo, projects, plans)
        overdue = plans.overdue if asked.projects else ()
        return plan_rows.overdue_waits(planned, plans.overdue), heads, projects, overdue

    def answer(
        self,
        autonomy: Autonomy,
        outcomes: Outcomes | None,
        projects: Projects | None,
        overdue: tuple[str, ...],
        found: list[Item],
        planned: list[PlanRow],
        heads: list[ProjectRow],
        states: list[GoalRow],
        readings: list[tuple[Goal, GoalReport]] | None,
    ) -> Intake:
        asked = self.asked
        action = (
            any(row.state in ACTION for row in found)
            or (asked.plans and any(row.state in PLAN_ACTION for row in planned))
            or (asked.projects and any(row.state in PROJECT_ACTION for row in heads))
            or any(row.state in GOAL_ACTION for row in states)
        )
        return Intake(
            NAME,
            repo=asked.repo,
            action=action,
            autonomy=autonomy,
            outcomes=None if outcomes is None else InFlight(home=outcomes.home, **outcomes.json()),
            projects=None if projects is None else Active(home=projects.home, **projects.json()),
            overdue=overdue,
            rows=tuple(IntakeRow(**fields_of(json_row(row))) for row in found),
            plans=tuple(PlanShown(**fields_of(plan_json(row))) for row in planned) if asked.plans else None,
            heads=tuple(HeadShown(**kindless(project_json(row))) for row in heads) if asked.projects else None,
            goals=tuple(GoalStateShown(**kindless(goal_json(row))) for row in states) if asked.goals else None,
            reports=None
            if readings is None
            else tuple(GoalReportShown(**kindless(goal_report_json(goal, report))) for goal, report in readings),
            notes=tuple(self.notes),
        )


def kindless(line: Mapping[str, Any]) -> dict[str, Any]:
    """A rule's line without the kind its list says already"""
    return {key: value for key, value in fields_of(line).items() if key != "kind"}


def read(
    asked: Asked,
    root: Path,
    now: dt.datetime,
    settings: policy.Settings | None,
    sources: Sources | None = None,
) -> Intake:
    """The repo's intake read as asked, from the checkout at root whose settings are given, None for a
    checkout without a config. What a rule refuses is the command's refusal"""
    with ExitStack() as run:
        # D-223: an author whose association reads as an outsider to this token is asked of the
        # repo's permission read, once each this run
        run.enter_context(permission.reading(asked.repo))
        pool = ThreadPoolExecutor(max_workers=intake_ahead.WORKERS)
        run.callback(pool.shutdown, wait=True, cancel_futures=True)
        return Run(asked, root, settings, Ahead(gh_call.run, pool), sources or Sources(), now).intake()


def run(argv: Sequence[str], now: dt.datetime | None = None, sources: Sources | None = None) -> Intake:
    parser = arguments(NAME, f"Print {HELP}. Exit 1 when a row needs action.")
    parser.add_argument("name", metavar="owner/name", help="the GitHub repo")
    parser.add_argument("--label", default="opportunity", help="the label of opportunity issues")
    parser.add_argument("--accepted-label", default="planned", help="the label the maintainer accepts with")
    parser.add_argument("--marker", default="Triage:", help="prefix of a triage comment; read by nothing (spec 160)")
    parser.add_argument(
        "--skip-label", action="append", default=[], help=f"not feedback, added to {list(SKIP_LABELS)} (repeatable)"
    )
    parser.add_argument("--category", action="append", default=[], help="discussion categories that count (repeatable)")
    parser.add_argument("--plans", action="store_true", help="also report the goals a plan is due for (spec 028)")
    parser.add_argument("--wip", type=int, help="with --plans: no-work plans wait while N issues are in progress")
    parser.add_argument(
        "--projects", action="store_true", help="also report the projects, heads labelled project (spec 106)"
    )
    parser.add_argument(
        "--goals", action="store_true", help="also report each goal's state, and the goal proposals (spec 106)"
    )
    parser.add_argument(
        "--no-goal-triggers",
        action="store_true",
        help="with --plans: no PLAN_DUE or PLAN_WAITS row per goal, so spec 027's report is never read; with"
        " --goals, the goal proposals' rows alone (#1866)",
    )
    parser.add_argument(
        "--bot-login", help="the login shipmill's sessions write as (<slug>[bot]); its triage comments count (D-16)"
    )
    parser.add_argument(
        "--role",
        action="append",
        default=[],
        metavar="NAME=FILLER[,FILLER...]",
        help="with --plans, --projects or --goals: a role's resolved fillers, as `shipmill roles --flags` prints"
        " them; a relayed answer counts only when it names a maintainer (D-68)",
    )
    parser.add_argument(
        "--stable-tag-regex",
        default=STABLE,
        help="with --plans: tags that count as stable releases for a plan held `until release` (spec 098), e.g."
        " '^\\d{4}\\.\\d{2}' for CalVer",
    )
    parser.add_argument(
        "--config",
        type=Path,
        metavar="FILE",
        help="the config the caller read, such as the gate's copy at the landing branch (#2502), read in the"
        " place of the checkout's .github/shipmill.toml; docs/product.md stays the checkout's",
    )
    args = parser.parse_args(argv)
    asked = asked_of(parser, args)
    root: Path = args.repo
    # read strictly before any call: a config that can't be read refuses the read (D-224)
    settings = checkout.settings(root) if args.config is None else checkout.given_settings(args.config)
    return read(asked, root, now or dt.datetime.now(dt.UTC), settings, sources)


def asked_of(parser: argparse.ArgumentParser, args: argparse.Namespace) -> Asked:
    """The flags as one read's question; a value one doesn't take is the parser's error"""
    if not args.plans and args.wip is not None:
        parser.error("--wip goes with --plans")
    if not args.plans and args.no_goal_triggers:
        parser.error("--no-goal-triggers goes with --plans")
    if not (args.plans or args.projects or args.goals) and args.role:
        parser.error("--role goes with --plans, --projects, or --goals")
    if args.wip is not None and args.wip < 1:
        parser.error("--wip must be at least 1")
    if args.bot_login is not None and not args.bot_login.strip():
        parser.error("--bot-login must not be empty")
    try:
        repo = str(RepoName(args.name))
        maintainers = maintainers_of(role_table.parsed(args.role) if args.role else None)
        stable = re.compile(args.stable_tag_regex)
    except ShipmillError as exc:
        parser.error(str(exc))
    except re.error as exc:
        parser.error(f"--stable-tag-regex: {exc}")
    return Asked(
        repo,
        args.label,
        args.accepted_label,
        tuple(args.skip_label),
        tuple(args.category),
        args.bot_login,
        maintainers,
        args.plans,
        args.projects,
        args.goals,
        not args.no_goal_triggers,
        args.wip,
        stable,
    )
