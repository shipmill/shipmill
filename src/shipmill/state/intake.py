"""Where a repo's product feedback stands: which requests no opportunity groups yet, and
where each opportunity issue is in the maintainer's accept or decline.

Usage: intake_state.py <owner/repo> [--config PATH] [--label opportunity]
                       [--accepted-label planned] [--marker "Triage:"] [--skip-label L]...
                       [--category C]... [--json] [--bot-login LOGIN]
                       [--plans [--wip N] [--tool SPEC] [--role NAME=FILLER[,FILLER...]]...
                                [--stable-tag-regex REGEX]]

An opportunity's or a request's row whose issue carries a decision note (spec 144), read by
triage_state.py's decided_note from the comments read here, gets `decided` on its --json line
(by, choice, until, at) and "decided: <choice>; until <condition>" in its text note: the
maintainer's choice with no question, whose declined or deferred work intake doesn't propose
again before its condition holds.

Feedback is an open issue, or an open discussion when the repo enables Discussions, that:
  - carries none of SKIP_LABELS (bug, roadmap, and shipmill's own labels, goal-plan,
    goal-proposal, and project among them, so a plan issue, a request for one, a proposed
    goal, or a project head is never feedback), no --skip-label (repeatable, added to SKIP_LABELS), and not --label
  - is not a filed plan item: its body opens with the plan-item pair (spec 160,
    `plan-item plan=#P work=W-n`, under its `item` pair) and the agent marker, by an OWNER,
    MEMBER, or COLLABORATOR or the --bot-login (D-16; an outsider's copy changes nothing)
  - is not triage's by its labels, as triage_state.py reads them: not labelled human or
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

When the current directory has docs/product.md (spec 111), the direction is read as --plans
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
opportunity itself. The first line (text) or the first JSON line is the [autonomy] intake
level from the shipmill config (.github/shipmill.toml in the current directory; none
means the default, propose).

With [agents] outcomes = N (spec 101), the product's outcomes in flight are counted: every
open --label issue of the product's repos, whatever it reads (OPPORTUNITY_OPEN, ACCEPTED,
HANDED_OFF), each once. The product is the repo alone without [product] (or with standalone);
in its home ([product] repos), the home and every listed repo; in a component ([product]
home), the home and every repo the home lists, the limit read from the home's config on its
default branch (a component that sets the key itself is refused). Other repos are read with
`shipmill gh --product <repo> api graphql`, one call per owner, and a count that fails exits 2
naming the step and the repo. The text output's second line is then `outcomes in flight: K
of N (product <owner/home>)`, and --json's first line gains "outcomes": {"limit": N,
"in_flight": K, "room": R}, R being N - K and never below 0. Without the key nothing is
counted and both outputs are as before (a component still reads its home's config to know).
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
config on its default branch) has no limit either: output and exit code are as before, with
one `note:` line on stderr naming the failed read and the home.

With --projects (spec 106), a row per project head after the plan rows: an issue labelled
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
With --json each has kind "project", state, holder, check, and parts {"open", "closed"}. With
[agents] projects = N, the product's heads reading active or in focus are counted, the product
read as for [agents] outcomes; the text output then prints `projects active: K of N (product
<owner/home>)` after the outcomes line, and --json's first line gains "projects": {"limit": N,
"active": K, "room": R}. While a plan of the product reads PLAN_OVERDUE, --json's first line
also carries "overdue": ["<owner/repo>#P", ...], so a held head can name what it waits for.

With --goals (spec 106), a row per goal after those: GOAL_PROPOSED for an open goal-proposal
issue by a trusted author or the --bot-login, then per goal of kind goal GOAL_MET, GOAL_DROPPED,
GOAL_PLANNED (an accepted plan open, or a project head of one of its plans), or GOAL_WRITTEN
(held by the agent while a plan is due or waits for room, by nobody when none is due);
GOAL_OVERDUE, an action, for a written or planned goal past its date or with its release
tagged, until the --bot-login's goal-review issue names that goal and horizon. With --json each
has kind "goal-state", goal, number, state, holder, and by.

With --json, each NEW_FEEDBACK and ACCEPTED line, each ACCEPTED_INTO, GOAL_PROPOSAL_DUE,
GOAL_PROPOSED, and NEEDS_GOAL line (spec 106), and each GOAL_GONE and DECLINE_RECHECK line
(spec 111), also has (spec 074): author, the opener's
login (a Bot's ending [bot], as --bot-login spells it) or null when GitHub returns none;
association, the opener's author association, null for a discussion; and handed, the
createdAt of the issue's newest trusted triage comment, as feedback reads it, when its
verdict is opportunity (triage's hand-off), else null, and null for an ACCEPTED
opportunity. The text output has none of them.

With --plans (spec 028), the goals of the direction come next, read with
`uvx shipmill==<version> product show --json --local` (one read a run, spec 111's too) of the current
directory's checkout as its origin/HEAD has it, the working tree's without one (#2270: a working
tree that lags the default branch reads no older direction)
(--local: the repo's own goals, never a component's product home's, spec 071)
(the version in the plugin's .claude-plugin/plugin.json, spec 031, run once more with
`--refresh-package shipmill` when uv finds no such version, #597; --tool runs `uvx --from
<tool> shipmill` instead), and a goal with no open plan issue (an issue labelled goal-plan whose body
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
                    `triage_state.py --wip N` reports no room left; the note is the
                    trigger and "waits for room". A request never waits
Spec 027's report is `retro gather <repo> --goals --checkout <the current directory>
--json` (github-ship-watch's, with the --bot-login as --bot), run once, and only when a goal
reaches the stalled and no-work triggers; a gather that fails (a checkout without
origin/HEAD among its causes), a report without the direction, a goal it leaves out, or one
it lists malformed exits 2, never read as not stalled (#1764).
With --stale-report FILE (#2021; the gate's sweep passed
<git rev-parse --git-common-dir>/shipmill/goal-report.json until D-165 took the goal report
out of the gate, and no shipmill read passes it now), each report
that reads well is kept in FILE, and a gather that fails reads the kept report instead,
printing one stderr line `goal report stale:
retro gather --goals failed with exit N (<its last line>); read the report kept at <time>`;
a kept report that is missing, another repo's, malformed, or older than 7 days exits 2 as above.
With --plans and --goals together (spec 110), that report is read on every run whose direction
lists a goal, still once, and --json prints after every other line one line per goal of the
direction, in its order, with kind "goal-report": goal, goal_kind (its kind, or null), status
(met, not met, no data, or no measure), value_text (metrics.py's text for the value, null for
no measure), met_weeks, stalled, weeks_unserved, and ended (its state: met, dropped, or null).
A report that can't be read exits 2 as above, never a line reading no data; the text output
prints none of these lines.
With --no-goal-triggers beside --plans (#1866), no goal's PLAN_DUE or PLAN_WAITS row is read,
so spec 027's report never is, nor the room under --wip, and no goal-report line prints; each
plan issue's row, the opportunity rows, and the project rows read as without it. With --goals
too it prints the goal proposals' GOAL_PROPOSED rows alone, as a goal's own state reads its
triggers; watch_state.py's --open-items and its --item read of a number pass it.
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
with --json the row has follows (P) and missing: the outcome's `Still missing:` list items
in order, empty for `- nothing`.

Then one row per plan issue: an issue labelled goal-plan whose body opens with the plan pair
(its goal, revision and Work ids read from the pair alone, never from the body's sections), or
that the --bot-login opened; one with no well-formed plan pair reads no row (a malformed pair
is the triage read's MARKER_MALFORMED, spec 160 section 3). Its answer is the newest
comment newer than its newest revision (the opening body, or the newest comment the
--bot-login opened with a plan-revised pair, `plan-revised rev=<k>`, with a rev higher than
the revision before it) from an OWNER,
MEMBER, or COLLABORATOR other than the --bot-login; a triage comment (--marker) and a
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
Any other plan closed as completed, or as a duplicate, reads nothing. With --json, each plan row has
goal, kind (goal for a goal's row, plan for a plan issue's), number, state, title, note, and
author: the plan issue's opener, a Bot's login ending [bot] as --bot-login spells it, or
null on a goal's row (watch_state.py's trust filter reads it, D-16); and association: the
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
(PLAN_HELD and HELD are no action), 2 on bad input (an
issue with more than 100 labels, a malformed config or goals, an existing item naming no
issue) or a gh failure. Needs the gh CLI, authenticated, and with --plans uvx and git.

Spec 148 (S-148-6): the logic skills/product-intake/scripts/intake_state.py held, moved as it
was; that file keeps the guard and a shim that hands its readers this module, and `shipmill state
intake` calls main in process. A caller in the package runs it in process with in_process, which
gives its reads a checkout and an environment of their own and changes neither this process's
current directory nor its environment.
"""

import argparse
import concurrent.futures
import contextlib
import datetime as dt
import functools
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import tomllib
import traceback
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn

from shipmill import model, plan_rule, thread_output
from shipmill.domain.grammar import GOAL_NAMED
from shipmill.domain.grammar import STABLE_TAG as STABLE
from shipmill.domain.items import goal_state_rows as goal_rules
from shipmill.domain.items import intake_answers, intake_rows, intake_text, plan_answers, project_rows
from shipmill.domain.items import plan_rows as plan_rules
from shipmill.domain.items.goal_state_rows import GOAL_ACTION, goal_json, goal_report_json, show_goal
from shipmill.domain.items.goal_state_rows import GOAL_PROPOSAL_LABEL as GOAL_PROPOSAL_LABEL
from shipmill.domain.items.goal_state_rows import GOAL_REVIEW_LABEL as GOAL_REVIEW_LABEL
from shipmill.domain.items.goal_state_rows import GoalRow as GoalRow
from shipmill.domain.items.goal_state_rows import horizon_of as horizon_of
from shipmill.domain.items.intake_answers import NEW_GOAL as NEW_GOAL
from shipmill.domain.items.intake_answers import option_texts as option_texts
from shipmill.domain.items.intake_answers import plain as plain
from shipmill.domain.items.intake_answers import served_goals as served_goals
from shipmill.domain.items.intake_rows import (
    ACTION,
    SKIP_LABELS,
    Item,
    accepted_into,
    json_row,
    show,
    skip_labels,
    with_decided,
)
from shipmill.domain.items.intake_rows import DECLINE_RECHECK as DECLINE_RECHECK
from shipmill.domain.items.intake_rows import GOAL_GONE as GOAL_GONE
from shipmill.domain.items.intake_rows import Accepted as Accepted
from shipmill.domain.items.intake_rows import Intake as Intake
from shipmill.domain.items.intake_rows import evidence as evidence
from shipmill.domain.items.intake_text import IntakeStopped as IntakeStopped
from shipmill.domain.items.intake_text import is_question as is_question
from shipmill.domain.items.intake_text import timestamp
from shipmill.domain.items.item_rules import PROJECT_LABEL as PROJECT_LABEL
from shipmill.domain.items.item_rules import is_check as is_check
from shipmill.domain.items.item_text import UTC
from shipmill.domain.items.label_registry import GOAL_PLAN as PLAN_LABEL
from shipmill.domain.items.plan_answers import NOTHING as NOTHING
from shipmill.domain.items.plan_answers import HoldMet as HoldMet
from shipmill.domain.items.plan_answers import accept_of as accept_of
from shipmill.domain.items.plan_answers import goal_check_holds as goal_check_holds
from shipmill.domain.items.plan_answers import own_body as own_body
from shipmill.domain.items.plan_answers import plan_goal as plan_goal
from shipmill.domain.items.plan_answers import plan_pair as plan_pair
from shipmill.domain.items.plan_answers import read_hold as read_hold
from shipmill.domain.items.plan_answers import replaced as replaced
from shipmill.domain.items.plan_answers import revisions
from shipmill.domain.items.plan_answers import still_missing as still_missing
from shipmill.domain.items.plan_answers import unmet as unmet
from shipmill.domain.items.plan_rows import PLAN_ACTION as PLAN_ACTION
from shipmill.domain.items.plan_rows import PLAN_ORDER as PLAN_ORDER
from shipmill.domain.items.plan_rows import (
    REPORT_STATUSES,
    GoalReport,
    ReportReader,
    RoomReader,
    overdue_waits,
    plan_json,
    show_plan,
)
from shipmill.domain.items.plan_rows import Goal as Goal
from shipmill.domain.items.plan_rows import PlanRow as PlanRow
from shipmill.domain.items.plan_rows import ProductPlans as ProductPlans
from shipmill.domain.items.plan_rows import plan_serves as plan_serves
from shipmill.domain.items.project_rows import (
    PROJECT_ACTION,
    Outcomes,
    Product,
    Projects,
    project_json,
    show_project,
    start_due,
    started_heads,
)
from shipmill.domain.items.project_rows import PROJECT_FOCUS_LABEL as PROJECT_FOCUS_LABEL
from shipmill.domain.items.project_rows import PROJECT_HELD_LABEL as PROJECT_HELD_LABEL
from shipmill.domain.items.project_rows import PROJECT_HOLDERS as PROJECT_HOLDERS
from shipmill.domain.items.project_rows import ProjectRow as ProjectRow
from shipmill.domain.items.project_rows import cleanup_note as cleanup_note
from shipmill.forge import (
    goal_reads,
    intake_reads,
    intake_runs,
    permission,
    plan_filing,
    plan_reads,
    product_counts,
    project_reads,
)
from shipmill.forge.graphql_pages import Variables
from shipmill.forge.intake_queries import (
    ACCEPTED_OPPORTUNITIES,
    OPEN_ISSUES,
    OPEN_PLAN_ISSUES,
    OPPORTUNITIES,
    PLAN_ISSUES,
    PULLS,
)
from shipmill.forge.intake_queries import CLOSED_HEADS as CLOSED_HEADS
from shipmill.forge.intake_queries import COMMENTS as COMMENTS
from shipmill.forge.intake_queries import DISCUSSIONS as DISCUSSIONS
from shipmill.forge.intake_queries import ISSUE_FIELDS as ISSUE_FIELDS
from shipmill.forge.intake_queries import ISSUE_PAGE as ISSUE_PAGE
from shipmill.forge.intake_queries import OLDER_COMMENTS as OLDER_COMMENTS
from shipmill.forge.intake_queries import OLDER_PLAN_COMMENTS as OLDER_PLAN_COMMENTS
from shipmill.forge.intake_queries import OPEN_HEADS as OPEN_HEADS
from shipmill.forge.intake_queries import PROJECT_PARTS as PROJECT_PARTS
from shipmill.forge.intake_queries import PROJECT_SUBS as PROJECT_SUBS
from shipmill.forge.intake_queries import TAG_NODES as TAG_NODES
from shipmill.forge.intake_runs import UNREADABLE as UNREADABLE
from shipmill.forge.intake_runs import Ahead, paged, split_repo, unreadable
from shipmill.forge.intake_runs import GhStopped as GhStopped
from shipmill.forge.intake_runs import graphql_answer as graphql_answer
from shipmill.forge.plan_reads import GoalsReader
from shipmill.forge.product_counts import Unreadable, outcomes_in_flight, product_plan_issues
from shipmill.forge.project_reads import head_reads
from shipmill.forge.triage_answers import graphql_cmd
from shipmill.plan_rule import PLAN_ANSWERS as PLAN_ANSWERS
from shipmill.plan_rule import Answer as Answer
from shipmill.plan_rule import keyed_line as keyed_line
from shipmill.plan_rule import reading_answer as reading_answer
from shipmill.plan_rule import relay_answer as relay_answer
from shipmill.script_commands import SCRIPT, STATE, child, child_failure

CONFIG = Path(".github/shipmill.toml")
INTAKE_LEVELS = ("observe", "propose")  # shipmill's autonomy: intake never acts
OUTCOMES_CEILING = 100  # spec 101: [agents] outcomes' ceiling, wip's (src/shipmill/agents.py's _MAX_WIP)
PLAIN_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
# The product home's config on its default branch (HEAD), read in a component (spec 101)
HOME_CONFIG = (
    "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) "
    '{ object(expression: "HEAD:.github/shipmill.toml") { ... on Blob { text } } } }'
)
DIRECTION_FILE = Path("docs/product.md")
# triage_state.py's command in a child, in the run's place (S-148-9: no path to a script)
TRIAGE_STATE = child(STATE, "triage")
# Spec 027's report, run as `shipmill script retro gather` in a child that imports the package this one is in
RETRO = (*child(SCRIPT, "retro"), "gather")
# The --role flags, as triage_state.py takes them (spec 036): only the maintainer's logins are read here
MAINTAINER = "maintainer"
ROLE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,44}")
USER = model.PERSON  # a role is filled by people, never an App's bot
# An organization's login in @org/team keeps the sign-up grammar: the shapes GitHub serves past it
# (#2926) are users' logins, which model.LOGIN reads (#2934)
TEAM = re.compile(r"@" + r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}" + r"/[A-Za-z0-9][A-Za-z0-9_-]{0,99}")


def fail(message: str) -> NoReturn:
    sys.stderr.write(f"error: {message}\n")
    raise SystemExit(2)


@contextlib.contextmanager
def failing() -> Iterator[None]:
    """A lifted rule's or read's refusal (intake_text.IntakeStopped) as this read's fail: its line
    on stderr, or gh's own for a gh run that failed, and exit 2"""
    try:
        yield
    except IntakeStopped as stopped:
        sys.stderr.write(stopped.said)
        raise SystemExit(2) from None


def refusing[**Params, Found](lifted: Callable[Params, Found]) -> Callable[Params, Found]:
    """A lifted function as its callers from outside this module took it when it lived here: input
    it refuses ends the run (failing)"""

    @functools.wraps(lifted)
    def called(*args: Params.args, **kwargs: Params.kwargs) -> Found:
        with failing():
            return lifted(*args, **kwargs)

    return called


def past_marker[Found](lifted: Callable[..., Found], at: int | None = None) -> Callable[..., Found]:
    """refusing, for a lifted function whose callers hand it the `--marker` prefix, by name or as
    their argument number `at`: nothing reads it since spec 160, so the lifted function takes none"""
    guarded = refusing(lifted)

    @functools.wraps(lifted)
    def called(*args: Any, **kwargs: Any) -> Found:
        if at is not None and len(args) > at:
            args = (*args[:at], *args[at + 1 :])
        kwargs.pop("marker", None)
        return guarded(*args, **kwargs)

    return called


accept_goal = past_marker(intake_answers.accept_goal, 1)
accept_named = past_marker(intake_answers.accept_named, 1)
accepted_reads = refusing(intake_reads.accepted_reads)
asked_by_name = refusing(intake_rows.asked_by_name)
complete_plan_comments = refusing(plan_reads.complete_plan_comments)
dated = past_marker(plan_rules.dated, 4)
decline_reason = past_marker(intake_answers.decline_reason, 1)
direction_asked = refusing(intake_rows.direction_asked)
direction_recheck = refusing(intake_rows.direction_recheck)
dropped_items = past_marker(plan_rules.dropped_items, 2)
existing_milestones = refusing(plan_filing.existing_milestones)
fetch = past_marker(intake_reads.fetch)
fetch_plans = past_marker(plan_reads.fetch_plans)
fetch_projects = past_marker(project_reads.fetch_projects, 4)
gh_filing = refusing(plan_filing.gh_filing)
gh_holds = refusing(plan_reads.gh_holds)
goal_rows = refusing(goal_rules.goal_rows)
goal_state_rows = refusing(goal_reads.goal_state_rows)
heads_query = refusing(product_counts.heads_query)
held_row = refusing(plan_answers.held_row)
is_plan = refusing(plan_answers.is_plan)
labels = refusing(intake_text.labels)
member_thumbs = refusing(intake_reads.member_thumbs)
opportunity_goals = past_marker(intake_rows.opportunity_goals, 4)
opportunity_state = past_marker(intake_rows.opportunity_state, 2)
own_text = past_marker(intake_text.own_text, 1)
plan_answer = past_marker(plan_answers.plan_answer, 2)
plan_issue_rows = past_marker(plan_filing.plan_issue_rows)
plan_outcome = refusing(plan_answers.plan_outcome)
plan_rows = past_marker(plan_rules.plan_rows)
plan_state = past_marker(plan_rules.plan_state)
project_action = past_marker(project_rows.project_action, 4)
project_row = refusing(project_rows.project_row)
projects_active = refusing(product_counts.projects_active)
read_product_plans = past_marker(plan_rules.read_product_plans, 3)
relayed_answer = past_marker(intake_answers.relayed_answer, 2)
release_tagged = refusing(goal_reads.release_tagged)
repository = refusing(intake_runs.repository)
reviewed = refusing(goal_reads.reviewed)
rows = refusing(intake_rows.rows)
said_of = past_marker(plan_answers.said_of, 2)
stop_reason = past_marker(intake_answers.stop_reason, 2)
tree_updated = refusing(project_rows.tree_updated)


def gh_call_module() -> ModuleType:
    """shipmill.scripts.gh_call, the one way shipmill's scripts run gh, a read that failed on a
    transient error run once more (S-011-11, #2117): the one a skill script registered as
    shipmill_gh_call, else the package's, registered under that name (S-148-4)"""
    loaded = sys.modules.get("shipmill_gh_call")
    if loaded is not None:
        return loaded
    from shipmill.scripts import gh_call as module

    sys.modules["shipmill_gh_call"] = module
    return module


gh_call = gh_call_module()


@dataclass(frozen=True)
class Place:
    """Where a run reads (spec 148): the folder its relative paths name and every child it runs
    starts in, and the environment each child runs with. None is this process's own, as a
    script's run had; in_process sets one for its run alone"""

    cwd: Path | None = None
    env: Mapping[str, str] | None = None
    pools: list[concurrent.futures.ThreadPoolExecutor] | None = None  # joined before the run ends


PLACE = Place()  # this process's own between runs: no run's place outlives it
IN_PROCESS = threading.Lock()  # one in-process run at a time, since its place is the module's


def read_folder() -> Path:
    """The folder the run reads, the current directory as a script's run read it"""
    return Path.cwd() if PLACE.cwd is None else PLACE.cwd


def local(path: Path) -> Path:
    """A path as the run reads it: a relative one under read_folder()"""
    return path if PLACE.cwd is None or path.is_absolute() else PLACE.cwd / path


def run_gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """gh's run, its output captured; what it says is read by graphql_answer, in the main thread"""
    proc: subprocess.CompletedProcess[str] = gh_call.run(cmd, PLACE.cwd, PLACE.env)
    return proc


@refusing
def gh_graphql_unreadable(query: str, variables: Variables) -> dict[str, Any]:
    """gh_graphql for a held plan's item (spec 098): a failed call whose answer is data with only
    NOT_FOUND or FORBIDDEN errors, as GitHub gives for an item or repository the token can't
    read, is that answer; every other failure still exits 2"""
    proc = run_gh(graphql_cmd(query, variables))
    if proc.returncode != 0:
        try:
            answer = json.loads(proc.stdout)
        except ValueError:
            answer = None
        problems = answer.get("errors") if isinstance(answer, dict) else None
        if isinstance(answer, dict) and isinstance(problems, list) and problems and unreadable(problems):
            return answer
        raise GhStopped(proc.stderr)
    response: dict[str, Any] = json.loads(proc.stdout)
    return response


def verdict(body: str, marker: str) -> str | None:
    """A triage comment's verdict, lowercased: its first bold phrase, else its first word;
    None for a comment that isn't a triage comment"""
    text = body.lstrip()
    if not text.startswith(marker):
        return None
    rest = text[len(marker) :].strip()
    bold = re.match(r"\*\*([^*]+)\*\*", rest)
    if bold:
        return bold.group(1).strip().lower()
    return rest.split(maxsplit=1)[0].lower() if rest else ""


# -- goal plans (spec 028): which goals a plan is due for


GOAL_KINDS = ("goal", "measure")  # spec 105: a goal's kind in `product show --json`, or null
GOAL_ENDS = ("met", "dropped")  # spec 106: a goal's state in `product show --json`, or null


def parse_goals(text: str) -> list[Goal]:
    """`shipmill product show --section goals --json`'s output, strictly; a goal's `kind`
    (spec 105) is `goal`, `measure`, or null, and its `state` (spec 106) `met`, `dropped`, or
    null; either absent reads as null, as a pinned shipmill before those specs prints it"""
    try:
        record = json.loads(text)
    except json.JSONDecodeError as exc:
        fail(f"shipmill product show printed no JSON: {exc}")
    listed = record.get("goals") if isinstance(record, dict) else None
    if not isinstance(listed, list):
        fail("shipmill product show --json printed no `goals` list")
    goals: list[Goal] = []
    for entry in listed:
        ident = entry.get("id") if isinstance(entry, dict) else None
        text_ = entry.get("text") if isinstance(entry, dict) else None
        if not isinstance(ident, str) or not GOAL_NAMED.fullmatch(ident) or not isinstance(text_, str):
            fail(f"shipmill product show --json listed a goal that isn't an id and a text: {entry!r}")
        kind = entry.get("kind")
        if kind is not None and kind not in GOAL_KINDS:
            fail(f"shipmill product show --json listed a goal whose kind isn't goal, measure, or null: {entry!r}")
        state = entry.get("state")
        if state is not None and state not in GOAL_ENDS:
            fail(f"shipmill product show --json listed a goal whose state isn't met, dropped, or null: {entry!r}")
        by, past = entry.get("by"), entry.get("past")
        horizon = None
        if by is not None:
            values = list(by.values()) if isinstance(by, dict) and set(by) in ({"date"}, {"release"}) else []
            if len(values) != 1 or not isinstance(values[0], str) or not values[0]:
                fail(f"shipmill product show --json listed a goal whose by isn't a date or a release: {entry!r}")
            horizon = values[0]
        if past is not None and not isinstance(past, bool):
            fail(f"shipmill product show --json listed a goal whose past isn't true, false, or null: {entry!r}")
        goals.append(Goal(ident, text_, kind, state, horizon, past))
    return goals


def shipmill_command(tool: str | None, plugin: Path | None = None) -> list[str]:
    """How the CLI runs: `uvx shipmill==<version>`, the version in the plugin's own
    .claude-plugin/plugin.json (spec 031), or `uvx --from <tool> shipmill` with --tool. It is
    github-ship-watch's watch_state.py's shipmill_cli; a broken plugin.json exits 2 naming it"""
    ws = watch_module()
    try:
        found: list[str] = ws.shipmill_cli(tool, plugin or ws.PLUGIN_JSON)
    except ws.Refused as refused:
        fail(str(refused).removeprefix("error: "))
    return found


def watch_module() -> ModuleType:
    """github-ship-watch's watch_state.py's logic: the package's shipmill.state.watch (S-148-7),
    loading no file"""
    return importlib.import_module("shipmill.state.watch")


def run_uvx(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=PLACE.cwd, env=PLACE.env)


PRODUCT_SHOW = ("product", "show", "--json", "--local")  # the direction's read, after the CLI's command
DIRECTION_TREE = ("docs/product.md", "docs/product")  # the direction and its moved sections' files
DIRECTION_CONFIG = ".github/shipmill.toml"  # a component's [product] home, which its serves lines need (spec 071)
GIT_SYMLINK = "120000"  # the git mode of a symbolic link, whose blob is the link's target


def product_show(at: Path | None) -> list[str]:
    """PRODUCT_SHOW's arguments: of the folder direction_at_origin copied the direction into,
    or, given none, of the checkout in the current directory"""
    return [*PRODUCT_SHOW, *([] if at is None else ["--repo", str(at)])]


def run_git(checkout: Path, *args: str) -> subprocess.CompletedProcess[str]:
    cmd = ["git", "-C", str(checkout), *args]
    return subprocess.run(
        cmd, capture_output=True, text=True, check=False, encoding="utf-8", cwd=PLACE.cwd, env=PLACE.env
    )


def direction_at_origin(
    checkout: Path,
    folder: Path,
    git: Callable[..., subprocess.CompletedProcess[str]] = run_git,
    config: Path | None = None,
) -> Path | None:
    """#2270: the direction as the default branch has it: docs/product.md and docs/product/**
    at the checkout's origin/HEAD, copied into folder for `product show --repo` to read, so a
    checkout whose working tree lags the default branch (a main copy another worktree's fetch
    moved past, as retro.py's snapshot reads it, #1876) never reads an older direction, whose
    missing goal dropped a plan of it from the rows. None, and the working tree's direction
    read as before, where origin/HEAD names no commit (outside a git checkout, or a clone that
    never set it) or its commit has no docs/product.md. The commit's .github/shipmill.toml comes
    along, so a component's serves lines read beside the [product] home they need (spec 071);
    with config, --config's file (the config shipmill gate's tick read once, #2502), that file
    comes along instead, and git reads no config. A git failure past that exits 2, as does an
    entry the copy can't write inside folder"""
    head = git(checkout, "rev-parse", "--verify", "--quiet", "origin/HEAD^{commit}")
    commit = head.stdout.strip()
    if head.returncode != 0 or re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit) is None:
        return None
    paths = DIRECTION_TREE if config is not None else (*DIRECTION_TREE, DIRECTION_CONFIG)
    listed = git(checkout, "ls-tree", "-r", "-z", "--full-tree", commit, "--", *paths)
    if listed.returncode != 0:
        fail(f"git ls-tree in {checkout}: {listed.stderr.strip()}")
    modes: dict[str, str] = {}  # each entry's "<mode> <type> <object>\t<name>", by name
    for entry in filter(None, listed.stdout.split("\0")):
        meta, _, name = entry.partition("\t")
        if name.endswith(".md") or name == DIRECTION_CONFIG:
            modes[name] = meta.split(" ", 1)[0]
    if DIRECTION_TREE[0] not in modes:
        return None
    for name, mode in modes.items():
        shown = git(checkout, "show", f"{commit}:{name}")
        if shown.returncode != 0:
            fail(f"git show {commit}:{name} in {checkout}: {shown.stderr.strip()}")
        path = copy_target(folder, name, commit)
        try:
            if mode == GIT_SYMLINK:  # a link stays a link, which product show follows as in the checkout (spec 034)
                path.symlink_to(shown.stdout)
            else:
                path.write_text(shown.stdout, encoding="utf-8")
        except OSError as error:  # a name clash, or a platform that makes no links
            fail(f"can't copy {name} at {commit} into {folder}: {error}")
    if config is not None:  # #2502: the gate's read, never git's again
        try:
            copy_target(folder, DIRECTION_CONFIG, commit).write_text(
                config.read_text(encoding="utf-8"), encoding="utf-8"
            )
        except (OSError, UnicodeDecodeError) as error:
            fail(f"can't copy --config {config} into {folder}: {error}")
    return folder


def copy_target(folder: Path, name: str, commit: str) -> Path:
    """folder / name, its parent folders made, for direction_at_origin's copy of the entry
    name: exits 2 where a folder on its way or the path itself is a link (one the copy made
    for an earlier entry), or its parent resolves outside folder (a tree entry named ..), so a
    link at origin/HEAD never takes a write outside the copy"""
    path = folder / name
    escape = f"{name} at {commit} reaches outside {folder}"
    *parents, _ = Path(name).parts
    for depth in range(1, len(parents) + 1):
        if folder.joinpath(*parents[:depth]).is_symlink():
            fail(f"{escape}: {'/'.join(parents[:depth])} is a link")
    if path.is_symlink():
        fail(f"{escape}: it is a link already")
    if not path.parent.resolve().is_relative_to(folder.resolve()):  # before mkdir makes a folder there
        fail(escape)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:  # a folder's name a file holds
        fail(f"can't copy {name} at {commit} into {folder}: {error}")
    return path


def served(
    cmd: list[str],
    future: concurrent.futures.Future[subprocess.CompletedProcess[str]],
    execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = run_uvx,
) -> Callable[[list[str]], subprocess.CompletedProcess[str]]:
    """execute, whose first run of cmd takes future's result (#1979): the direction's read,
    started ahead, read where the serial run read it; an exception its run raised is raised
    there, and a retry (#597) or any other command runs as execute runs it"""
    pending = [future]

    def run(given: list[str]) -> subprocess.CompletedProcess[str]:
        if pending and given == cmd:
            return pending.pop().result()
        return execute(given)

    return run


def uvx_direction(
    tool: str | None,
    execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = run_uvx,
    at: Path | None = None,
) -> Callable[[], str]:
    """The direction of the checkout in the current directory, `shipmill product show --json
    --local`'s output, of the folder at when given (direction_at_origin's, #2270), run the
    first time it is called and never again in the run: --plans and
    --goals read its goals, and spec 111's recheck its goals and non-goals, from the one read.
    --local, so a component never reads its product home's here, and a home it can't read doesn't
    stop it (spec 071, #1417). A pinned shipmill uv finds no version of runs once more with its
    index refreshed, as watch_state.py's pinned does (#597); no uvx or a failed run exits 2"""
    cache: list[str] = []

    def read() -> str:
        if not cache:
            cmd = [*shipmill_command(tool), *product_show(at)]
            try:
                proc: subprocess.CompletedProcess[str] = watch_module().pinned(cmd, execute)
            except FileNotFoundError:
                fail("uvx is not on PATH: intake reads the direction with `shipmill product show`")
            if proc.returncode != 0:
                fail(f"shipmill product show failed with exit {proc.returncode}: {child_failure(proc)}")
            cache.append(proc.stdout)
        return cache[0]

    return read


def uvx_goals(
    tool: str | None,
    execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = run_uvx,
    direction: Callable[[], str] | None = None,
) -> GoalsReader:
    """The default goals reader: parse_goals on ``direction`` (uvx_direction's read, by default
    a new one), so it reads only the checkout's own goals"""
    read = direction or uvx_direction(tool, execute)
    return lambda: parse_goals(read())


def triage_room(
    repo: str, bot_login: str | None, command: Sequence[str] = TRIAGE_STATE, config: Path | None = None
) -> RoomReader:
    """The default room reader: `shipmill state triage <repo> --wip N`'s room; config, this run's
    --config, goes on to it (#2502)"""

    def read(wip: int) -> int:
        cmd = [*command, repo, "--wip", str(wip), "--json"]
        cmd += ["--bot-login", bot_login] if bot_login else []
        cmd += ["--config", str(config.absolute())] if config is not None else []
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=PLACE.cwd, env=PLACE.env)
        try:
            answer = json.loads(proc.stdout)
        except json.JSONDecodeError:
            answer = None
        if not isinstance(answer, dict) or answer.get("ok") is not True:  # exit 1 with one is "a row needs action"
            fail(f"shipmill state triage --wip failed with exit {proc.returncode}: {child_failure(proc)}")
        room = answer["room"]["room"] if isinstance(answer.get("room"), dict) else None
        if not isinstance(room, int):
            fail(f"shipmill state triage --wip printed no room: {answer.get('room')!r}")
        return room

    return read


def parse_goal_report(text: str) -> dict[str, GoalReport]:
    """`retro gather --goals --json`'s report per goal (spec 027), strictly: each goal's id,
    its measure's status and value text, the weeks met in a row, whether it is stalled, and the
    weeks unserved. A report that can't be read exits 2 naming why, never read as "not stalled"
    (#1764) nor as "no data" (S-110-2)"""
    try:
        record = json.loads(text)
    except json.JSONDecodeError as exc:
        fail(f"retro gather --goals printed no JSON: {exc}")
    goals = record.get("goals") if isinstance(record, dict) else None
    if not isinstance(goals, dict):
        fail("retro gather --goals --json printed no `goals` report")
    if goals.get("direction") is not True:
        fail("retro gather --goals read no direction (docs/product.md) in the checkout --plans reads")
    listed = goals.get("goals")
    if not isinstance(listed, list):
        fail("retro gather --goals --json printed no `goals` list")
    found: dict[str, GoalReport] = {}
    for entry in listed:
        ident = entry.get("id") if isinstance(entry, dict) else None
        status = entry.get("status") if isinstance(entry, dict) else None
        stalled = entry.get("stalled") if isinstance(entry, dict) else None
        keys = ("value_text", "met_weeks", "weeks_unserved")  # spec 110's, beside the two #1764 reads
        value_text, met_weeks, unserved = (
            (entry.get(k) for k in keys) if isinstance(entry, dict) else (None, None, None)
        )
        well_formed = isinstance(entry, dict) and set(keys) <= set(entry) and status in REPORT_STATUSES
        well_formed &= value_text is None or (isinstance(value_text, str) and status != "no measure")
        if (
            not well_formed
            or not isinstance(ident, str)
            or GOAL_NAMED.fullmatch(ident) is None
            or ident in found
            or not isinstance(stalled, bool)
            or not isinstance(met_weeks, int)
            or not isinstance(unserved, int)
            or not a_count(met_weeks)
            or not a_count(unserved)
        ):
            fail(f"retro gather --goals --json listed a goal it doesn't report as spec 027 says: {entry!r}")
        found[ident] = GoalReport(str(status), stalled, value_text, met_weeks, unserved)
    return found


def a_count(value: object) -> bool:
    """A non-negative int, a bool not among them"""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def retro_report(
    repo: str, bot_login: str | None, checkout: Path, script: Path | tuple[str, ...] = RETRO, stale: Path | None = None
) -> ReportReader:
    """The default report reader: `retro gather <repo> --goals --checkout <checkout> --json`,
    spec 027's report, with the --bot-login as --bot so the App's verdicts count (D-29); a gather
    that fails (a checkout without origin/HEAD, a gh failure) exits 2 naming it. With stale
    (--stale-report FILE, the gate's sweep, #2021), a good report is kept in that file and a
    failed gather reads the kept one, stale, naming its time on stderr; one that is missing,
    another repo's, unreadable, or older than STALE_REPORT_MAX exits 2 as before. script is the
    command, RETRO, or a script file run with this interpreter. A refusal is read off the child's
    stdout, where the command prints it as JSON (#3415)"""
    program = [sys.executable, str(script)] if isinstance(script, Path) else list(script)

    def read() -> dict[str, GoalReport]:
        cmd = [*program, repo, "--goals", "--checkout", str(checkout), "--json"]
        cmd += ["--bot", bot_login] if bot_login else []
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=PLACE.cwd, env=PLACE.env)
        if proc.returncode == 0:
            found = parse_goal_report(proc.stdout)
            if stale is not None:
                keep_report(stale, repo, dt.datetime.now(UTC), proc.stdout)
            return found
        why = child_failure(proc)
        error = f"retro gather --goals failed with exit {proc.returncode}: {why}"
        kept = None if stale is None else kept_report(stale, repo, dt.datetime.now(UTC))
        if kept is None:
            fail(f"{error}; --plans reads spec 027's report from it")
        at, text = kept
        last = (why.splitlines() or [""])[-1][:300]
        sys.stderr.write(f"{STALE_PREFIX} retro gather --goals failed with exit {proc.returncode} ({last}); ")
        sys.stderr.write(f"read the report kept at {at.strftime('%Y-%m-%dT%H:%M:%SZ')}\n")
        return parse_goal_report(text)

    return read


STALE_PREFIX = "goal report stale:"  # #2021: the stderr line a sweep's stale report prints, the gate forwards it
STALE_REPORT_MAX = dt.timedelta(days=7)  # a kept report older than the retro's week is never read


def keep_report(store: Path, repo: str, at: dt.datetime, text: str) -> None:
    """Write the gather's JSON as `{"repo", "at", "report"}`, through a temporary file so a
    reader never sees half of it"""
    data = {"repo": repo.lower(), "at": at.astimezone(UTC).isoformat(), "report": json.loads(text)}
    partial = store.with_name(f"{store.name}.{os.getpid()}.tmp")  # one per writer
    try:
        store.parent.mkdir(parents=True, exist_ok=True)
        partial.write_text(json.dumps(data, sort_keys=True) + "\n", encoding="utf-8")
        partial.replace(store)
    except OSError as exc:  # exit 2, never the traceback's exit 1, which reads as "needs action"
        fail(f"can't keep the goal report in {store}: {exc}")


def kept_report(store: Path, repo: str, now: dt.datetime) -> tuple[dt.datetime, str] | None:
    """The kept report's time and its gather JSON as text; None when there is none, it is
    another repo's, malformed, or older than STALE_REPORT_MAX, so the failed gather exits 2"""
    if not store.is_file():
        return None
    try:
        data = json.loads(store.read_text(encoding="utf-8"))
    except ValueError:  # not JSON
        return None
    if not isinstance(data, dict) or data.get("repo") != repo.lower() or not isinstance(data.get("report"), dict):
        return None
    try:
        at = dt.datetime.fromisoformat(str(data.get("at")))
    except ValueError:
        return None
    if at.tzinfo is None or at > now or now - at > STALE_REPORT_MAX:  # a time ahead of now is no report
        return None
    return at, json.dumps(data["report"])


def maintainer_logins(values: list[str]) -> frozenset[str]:
    """The maintainer's logins, lowercased, from --role NAME=FILLER[,FILLER...] flags checked
    as triage_state.py's parse_roles checks them (one per role, maintainer among them); a
    team is no login and names nobody here. Empty without flags; ValueError names what is wrong"""
    if not values:
        return frozenset()
    roles: dict[str, list[str]] = {}
    for value in values:
        name, sep, fillers = value.partition("=")
        if not sep or not ROLE_NAME.fullmatch(name):
            raise ValueError(
                f"--role wants NAME=FILLER[,FILLER...] with NAME matching {ROLE_NAME.pattern}, got {value!r}"
            )
        if name in roles:
            raise ValueError(f"--role {name} is given twice")
        if not fillers:
            raise ValueError(f"--role {name} has no fillers")
        roles[name] = []
        for filler in fillers.split(","):
            if USER.fullmatch(filler):
                roles[name].append(filler.lower())
            elif not TEAM.fullmatch(filler):
                raise ValueError(f"--role {name}: {filler!r} is neither a GitHub login nor @org/team")
    if MAINTAINER not in roles:
        raise ValueError(f"--role flags must include {MAINTAINER}=FILLER[,FILLER...]")
    return frozenset(roles[MAINTAINER])


def revision_at(issue: dict[str, Any], bot_login: str | None) -> dt.datetime:
    """When the plan's newest revision was written: its opening, or the newest comment the
    --bot-login opened with a plan-revised pair whose rev is higher than the revision before it,
    as plan_answer reads it (plan_rule.answered)"""
    return plan_rule.answered(timestamp(issue["createdAt"]), revisions(issue, bot_login)).since


def recheck_at(issue: dict[str, Any], bot_login: str | None, met: dt.datetime) -> dt.datetime | None:
    """The time of the --bot-login's newest plan-recheck comment after the hold was met (spec
    098), from which a re-checked plan's answer date counts (spec 106); None without one"""
    return plan_rule.recheck_at(revisions(issue, bot_login), met)


def answer_date(
    issue: dict[str, Any], since: dt.datetime, bot_login: str | None, marker: str, maintainers: frozenset[str]
) -> dt.date:
    """S-106-7: a plan's answer date, ANSWER_DAYS days after since (its newest revision, or its
    re-check), unless a trusted person's reply newer than since sets another (reply_day); the
    newest such reply counts (plan_rule.answer_day)"""
    return plan_rule.answer_day(said_of(issue, bot_login, marker, maintainers), since)


# #1995: the most accepted plans whose filing is read at once: a handful, as each makes up to
# three reads one after another, and GitHub's secondary rate limit counts concurrent requests
PLAN_READS = 4


# -- the config: [autonomy] intake, read with tomllib


def config_file(given: Path | None) -> Path | None:
    if given is not None:
        if not given.is_file():
            fail(f"no config at {given}")
        return given
    return local(CONFIG) if local(CONFIG).is_file() else None


def config_values(path: Path, table: str, keys: tuple[str, ...]) -> dict[str, object]:
    """The keys a config table sets, of those asked for"""
    return text_values(path.read_text(encoding="utf-8"), path, table, keys)


def text_values(text: str, path: Path | str, table: str, keys: tuple[str, ...]) -> dict[str, object]:
    """The keys a config's text sets in a table, of those asked for; path names it in an error"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        fail(f"{path}: {exc}")
    section = raw.get(table, {})
    if not isinstance(section, dict):
        fail(f"{path}: {table} must be a table")
    return {k: section[k] for k in keys if k in section}


def intake_autonomy(path: Path | None) -> str:
    if path is None:
        return "propose"
    level = config_values(path, "autonomy", ("intake",)).get("intake", "propose")
    if level == "act":
        fail(f"{path}: [autonomy] intake is observe or propose: only the maintainer accepts an opportunity")
    if not isinstance(level, str) or level not in INTAKE_LEVELS:
        fail(f"{path}: [autonomy] intake must be one of {list(INTAKE_LEVELS)}, got {level!r}")
    return level


def outcomes_limit(value: object, where: Path | str, key: str = "outcomes") -> int:
    """[agents] outcomes (or projects, spec 106), checked as src/shipmill/agents.py reads it: an
    integer from 1 to wip's ceiling"""
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= OUTCOMES_CEILING:
        fail(f"{where}: [agents] {key} must be an integer from 1 to {OUTCOMES_CEILING}, got {value!r}")
    return value


def product_repos(value: object, where: Path | str) -> list[str]:
    """[product] repos, each owner/name"""
    if not isinstance(value, list) or not all(isinstance(r, str) and PLAIN_REPO.fullmatch(r) for r in value):
        fail(f"{where}: [product] repos must be a list of owner/name, got {value!r}")
    return list(value)


def unique(repos: list[str]) -> tuple[str, ...]:
    """The repos in order, a repo named twice (in any case) kept once"""
    seen: set[str] = set()
    kept = []
    for repo in repos:
        if repo.lower() not in seen:
            seen.add(repo.lower())
            kept.append(repo)
    return tuple(kept)


# Reads a config from a repo's default branch: its text, or None when it has none; raises
# Unreadable when the read fails
HomeReader = Callable[[str], str | None]


def unlimited(home: str, repo: str, reason: str, key: str = "outcomes") -> Product:
    """A component whose home's config can't be read: no limit, as without the key (S-101-3),
    and one note on stderr naming the failed read so it isn't silent"""
    sys.stderr.write(f"note: no [agents] {key} limit, the home's config is unreadable: {reason}\n")
    return Product(home, (repo,), None)


def product_of(repo: str, path: Path | None, read_home: HomeReader, key: str = "outcomes") -> Product:
    """The product the checkout's config places repo in (spec 101). A lone repo, or one whose
    [product] says standalone, is its own product; in the product's home ([product] repos), the
    home and the repos it lists; in a component ([product] home), the limit and the repos are
    read from the home's config on its default branch, through read_home, and a component that
    sets [agents] outcomes itself is refused, naming the home. A home whose config can't be read
    (read_home raises Unreadable, or the home has none) sets no limit: the run goes on as before
    with one note on stderr (S-101-3). [product] repos is read only with a limit, so a run without
    one reads the config as before. key is the limit's: outcomes, or projects with --projects
    (S-106-28), read the same way"""
    if path is None:
        return Product(repo, (repo,), None)
    product = config_values(path, "product", ("home", "standalone"))
    local = config_values(path, "agents", (key,))
    home = None if product.get("standalone") is True else product.get("home")
    if home is not None:
        if not isinstance(home, str) or not PLAIN_REPO.fullmatch(home):
            fail(f"{path}: [product] home must be owner/name, got {home!r}")
        if key in local:
            fail(f"{path}: [agents] {key} is the product's, set in its home {home}'s {CONFIG}, not in a component")
        where = f"{home}:{CONFIG}"
        try:
            text = read_home(home)
        except Unreadable as failed:
            return unlimited(home, repo, str(failed), key)
        if text is None:
            reason = f"reading the product's limit: GitHub has no {where} on its default branch"
            return unlimited(home, repo, reason, key)
        found = text_values(text, where, "agents", (key,))
        if key not in found:
            return Product(home, (repo,), None)
        limit = outcomes_limit(found[key], where, key)
        listed = product_repos(text_values(text, where, "product", ("repos",)).get("repos", []), where)
        return Product(home, unique([repo, home, *listed]), limit)
    if key not in local:
        return Product(repo, (repo,), None)
    limit = outcomes_limit(local[key], path, key)
    repos: object = (
        [] if product.get("standalone") is True else config_values(path, "product", ("repos",)).get("repos", [])
    )
    return Product(repo, unique([repo, *product_repos(repos, path)]), limit)


class ProductGh:
    """`shipmill gh --product <repo> api graphql` from the checkout, as triage_state.py --home
    runs it (spec 065): `uvx shipmill==<the plugin's version> --repo <the checkout> gh`, run
    once more with uv's index refreshed when uv found no such version (#597), the coordinator's
    token in the home (D-83) and the read token in a component (D-84). A read that fails raises
    Unreadable naming the step and the repo, never reading it as empty: a count exits 2 on it,
    and a component reading its home's limit goes on with none (S-101-3)"""

    def __init__(self, here: Path, execute: Callable[[list[str]], subprocess.CompletedProcess[str]] = run_uvx):
        self.here = here
        self.execute = execute

    def graphql(self, via: str, query: str, variables: dict[str, str], step: str) -> dict[str, Any]:
        top = next((d for d in (self.here, *self.here.parents) if (d / ".git").exists()), self.here)
        cmd = [*shipmill_command(None), "--repo", str(top), "gh", "--product", via, "api", "graphql"]
        cmd += ["-f", f"query={query}"]
        for key, value in variables.items():
            cmd += ["-f", f"{key}={value}"]
        try:
            proc: subprocess.CompletedProcess[str] = watch_module().pinned(cmd, self.execute)
        except FileNotFoundError:
            raise Unreadable(f"{step}: uvx is not on PATH, and {via} is read with `shipmill gh --product`") from None
        said = (proc.stderr or "").strip().splitlines()
        if proc.returncode != 0:
            exited = f"{step}: shipmill gh --product {via} exited {proc.returncode}"
            raise Unreadable(exited + (f": {said[0]}" if said else ""))
        try:
            response = json.loads(proc.stdout)
        except ValueError:
            raise Unreadable(f"{step}: shipmill gh --product {via} printed no JSON: {proc.stdout[:200]!r}") from None
        if not isinstance(response, dict) or response.get("errors"):
            raise Unreadable(f"{step}: shipmill gh --product {via} answered {json.dumps(response)[:300]}")
        data: dict[str, Any] = response.get("data") or {}
        return data

    def home_config(self, home: str) -> str | None:
        """The home's config on its default branch, None when it has none; raises Unreadable
        when the read fails or GitHub returns no such repository to the token"""
        owner, name = split_repo(home)
        step = f"reading the product's limit from {home}:{CONFIG}"
        node = self.graphql(home, HOME_CONFIG, {"owner": owner, "name": name}, step).get("repository")
        if node is None:
            raise Unreadable(f"{step}: GitHub returned no repository {home}")
        blob = node.get("object")
        return None if blob is None else str(blob.get("text") or "")


def first_line(
    autonomy: str, outcomes: Outcomes | None, projects: Projects | None = None, overdue: tuple[str, ...] = ()
) -> dict[str, Any]:
    """--json's first line: the autonomy, and with a limit the outcomes (spec 101) and the
    projects (spec 106); with --projects, the product's overdue plans as owner/repo#P while any
    is (S-106-25: what a held head waits for)"""
    line: dict[str, Any] = {"autonomy": autonomy}
    if outcomes is not None:
        line["outcomes"] = outcomes.json()
    if projects is not None:
        line["projects"] = projects.json()
    if overdue:
        line["overdue"] = list(overdue)
    return line


class DirectionIds(intake_rows.DirectionIds):
    """intake_rows.DirectionIds over what `shipmill product show --json` prints"""

    def __init__(self, show_direction: Callable[[], str]) -> None:
        def ids() -> tuple[dict[str, str | None], frozenset[str]]:
            text = show_direction()
            return {goal.id: goal.state for goal in parse_goals(text)}, parse_non_goals(text)

        super().__init__(ids)


def parse_non_goals(text: str) -> frozenset[str]:
    """`shipmill product show --json`'s non-goal ids, strictly (spec 111)"""
    try:
        record = json.loads(text)
    except json.JSONDecodeError as exc:
        fail(f"shipmill product show printed no JSON: {exc}")
    listed = record.get("non_goals") if isinstance(record, dict) else None
    if not isinstance(listed, list):
        fail("shipmill product show --json printed no `non_goals` list")
    found: set[str] = set()
    for entry in listed:
        ident = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(ident, str) or re.fullmatch(r"N-[1-9][0-9]*", ident) is None:
            fail(f"shipmill product show --json listed a non-goal without an N-n id: {entry!r}")
        found.add(ident)
    return frozenset(found)


@dataclass(frozen=True)
class Shown:
    """What one run prints, in the order it prints it"""

    autonomy: str
    outcomes: Outcomes | None
    projects: Projects | None
    overdue: tuple[str, ...]
    found: list[Item]
    planned: list[PlanRow]
    heads: list[ProjectRow]
    goal_states: list[GoalRow]
    readings: list[tuple[Goal, GoalReport]]


def output(shown: Shown, as_json: bool) -> list[str]:
    """The run's lines: with --json one JSON line per row, the goal-report lines last
    (S-110-1); the text output prints a table, and no goal-report line"""
    if as_json:
        lines = [json.dumps(first_line(shown.autonomy, shown.outcomes, shown.projects, shown.overdue))]
        lines += [json.dumps(json_row(r), sort_keys=True) for r in shown.found]
        lines += [json.dumps(plan_json(p), sort_keys=True) for p in shown.planned]
        lines += [json.dumps(project_json(h), sort_keys=True) for h in shown.heads]
        lines += [json.dumps(goal_json(g), sort_keys=True) for g in shown.goal_states]
        lines += [json.dumps(goal_report_json(g, r), sort_keys=True) for g, r in shown.readings]
        return lines
    lines = [f"intake autonomy: {shown.autonomy}"]
    if shown.outcomes is not None:
        lines.append(shown.outcomes.line())
    if shown.projects is not None:
        lines.append(shown.projects.line())
    lines += [show(r) for r in shown.found]
    lines += [show_plan(p) for p in shown.planned]
    lines += [show_project(h) for h in shown.heads]
    lines += [show_goal(g) for g in shown.goal_states]
    return lines


AHEAD_READS = 9  # the most reads start_reads starts: a worker each, so none waits for another


def lists_goals(proc: subprocess.CompletedProcess[str]) -> bool:
    """Whether a `shipmill product show --json` run printed a goal, read loosely: it decides only
    whether the plans' reads start ahead (#1979); parse_goals reads the same run strictly, where
    the serial run read it"""
    if proc.returncode != 0:
        return False
    try:
        record = json.loads(proc.stdout)
    except ValueError:
        return False
    goals = record.get("goals") if isinstance(record, dict) else None
    return isinstance(goals, list) and bool(goals)


def start_reads(
    args: argparse.Namespace,
    now: dt.datetime,
    pool: concurrent.futures.ThreadPoolExecutor,
    at: Path | None = None,
) -> tuple[Ahead, Callable[[list[str]], subprocess.CompletedProcess[str]]]:
    """#1979: the reads that take no other read's result start at once, beside each other, each
    only when the run reads it: fetch's open issues and opportunities, the direction's read with
    --plans or --goals (of the folder at, direction_at_origin's, when given, #2270), the heads
    (as of now) with --projects or --goals, and the open plan
    issues with --plans or --projects; once the direction's run is done, and only when it lists
    a goal, accepted_reads' read and fetch_plans' open pull requests and plan issues. Each is
    read where the serial run read it, so a failed one stops the run as it did (Ahead, served).
    The runner and the uvx executor that take their results"""
    owner, name = split_repo(args.repo)
    base: Variables = {"owner": owner, "name": name}
    reads = Ahead(run_gh, pool)
    reads.ahead(OPEN_ISSUES, base, "issues")  # #2287: each with its next pages
    reads.ahead(OPPORTUNITIES, {**base, "label": args.label}, "issues")
    show: concurrent.futures.Future[subprocess.CompletedProcess[str]] | None = None
    cmd: list[str] = []
    if args.plans or args.goals:
        ws = watch_module()
        try:
            cmd = [*ws.shipmill_cli(args.tool, ws.PLUGIN_JSON), *product_show(at)]
        except ws.Refused:
            cmd = []  # not started: uvx_direction refuses it where the serial run did
        show = pool.submit(run_uvx, cmd) if cmd else None
    if args.projects or args.goals:
        for _, query, variables in head_reads(owner, name, now):
            reads.ahead(query, variables, "issues")
    if args.plans or args.projects:
        reads.ahead(OPEN_PLAN_ISSUES, {**base, "label": PLAN_LABEL}, "issues")
    if show is not None and show.exception() is None and lists_goals(show.result()):
        reads.ahead(ACCEPTED_OPPORTUNITIES, {**base, "label": args.accepted_label}, "issues")
        reads.ahead(PULLS, base, "pullRequests")
        reads.ahead(PLAN_ISSUES, {**base, "label": PLAN_LABEL}, "issues")
    return reads, run_uvx if show is None else served(cmd, show)


def main(argv: Sequence[str] | None = None) -> int:
    """The script's run on argv, sys.argv's arguments when None; its usage names intake_state.py,
    as the script's did"""
    parser = argparse.ArgumentParser(prog="intake_state.py", description=(__doc__ or "").splitlines()[0])
    parser.add_argument("repo", help="owner/name")
    parser.add_argument("--config", type=Path, help="the shipmill config (default: .github/shipmill.toml)")
    parser.add_argument("--label", default="opportunity", help="the label of opportunity issues")
    parser.add_argument("--accepted-label", default="planned", help="the label the maintainer accepts with")
    parser.add_argument("--marker", default="Triage:", help="prefix of a triage comment")
    parser.add_argument(
        "--skip-label", action="append", default=[], help=f"not feedback, added to {list(SKIP_LABELS)} (repeatable)"
    )
    parser.add_argument("--category", action="append", help="discussion categories that count (repeatable)")
    parser.add_argument("--json", action="store_true", help="JSON lines instead of a table")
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
        help="with --plans: no PLAN_DUE or PLAN_WAITS row per goal, so spec 027's report (retro gather --goals) "
        "is never read; with --goals, the goal proposals' rows alone (#1866)",
    )
    parser.add_argument(
        "--stale-report",
        type=Path,
        metavar="FILE",
        help="with --plans: keep each good goal report in FILE and read the kept one, stale, when a gather "
        "fails (#2021; the gate's sweep passed it until D-165)",
    )
    parser.add_argument(
        "--bot-login", help="the login shipmill's sessions write as (<slug>[bot]); its triage comments count (D-16)"
    )
    parser.add_argument(
        "--tool", help="with --plans: where uvx gets shipmill (default: shipmill==<the plugin.json version>)"
    )
    parser.add_argument(
        "--role",
        action="append",
        default=[],
        metavar="NAME=FILLER[,FILLER...]",
        help="with --plans: a role's resolved fillers, as `shipmill roles --flags` prints them; a relayed answer "
        "counts only when it names a maintainer (D-68)",
    )
    parser.add_argument(
        "--stable-tag-regex",
        default=STABLE.pattern,
        help="with --plans: tags that count as stable releases for a plan held `until release` (spec 098), "
        "as triage_state.py's flag, e.g. '^\\d{4}\\.\\d{2}' for CalVer",
    )
    args = parser.parse_args(argv)
    # a relative path flag names a file of the folder the run reads, as the script's did
    args.config = None if args.config is None else local(args.config)
    args.stale_report = None if args.stale_report is None else local(args.stale_report)
    if not args.plans and args.wip is not None:
        parser.error("--wip goes with --plans")
    if not args.plans and args.no_goal_triggers:
        parser.error("--no-goal-triggers goes with --plans")
    if args.stale_report is not None and (not args.plans or args.no_goal_triggers):
        parser.error("--stale-report goes with --plans, without --no-goal-triggers")
    if not (args.plans or args.projects or args.goals) and args.role:
        parser.error("--role goes with --plans, --projects, or --goals")
    if args.wip is not None and args.wip < 1:
        parser.error("--wip must be at least 1")
    if args.bot_login is not None and not args.bot_login.strip():
        parser.error("--bot-login must not be empty")
    try:
        maintainers = maintainer_logins(args.role)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        stable = re.compile(args.stable_tag_regex)
    except re.error as exc:
        parser.error(f"--stable-tag-regex: {exc}")
    # D-223: an outsider by association is asked once this run
    with permission.reading(args.repo), failing():
        return intake_run(args, maintainers, stable)


def intake_run(args: argparse.Namespace, maintainers: frozenset[str], stable: re.Pattern[str]) -> int:
    """main's run once its arguments are read"""
    config = config_file(args.config)
    autonomy = intake_autonomy(config)
    product_gh = ProductGh(read_folder().resolve())
    product = product_of(args.repo, config, product_gh.home_config)
    now = dt.datetime.now(UTC)  # the heads' read starts ahead, so their `now` is the run's start
    # #2270: the direction at origin/HEAD, copied into a folder removed when the run ends, a failed one's too
    copied = tempfile.TemporaryDirectory(prefix="shipmill-intake-")
    # #2502: with --config (shipmill gate's tick's read, through watch_state.py), git reads no config
    at = direction_at_origin(read_folder().resolve(), Path(copied.name), config=args.config)
    # #1979: the reads that take no other's result start now; the pool's workers are joined at
    # exit, a failed run's too, as concurrent.futures joins them, or as in_process's run ends
    pool = thread_output.Pool(max_workers=AHEAD_READS)  # its workers write into the run's capture (#2879)
    if PLACE.pools is not None:
        PLACE.pools.append(pool)
    reads, execute = start_reads(args, now, pool, at)
    intake = fetch(
        args.repo,
        label=args.label,
        accepted=args.accepted_label,
        marker=args.marker,
        skip=skip_labels(args.skip_label),
        categories=set(args.category) if args.category else None,
        autonomy=autonomy,
        bot_login=args.bot_login,
        run=reads,
    )
    local_open = sum(1 for issue in intake.opportunity_issues if issue["state"] == "OPEN")
    outcomes = outcomes_in_flight(product, local_open, args.label, product_gh)
    found = rows(intake, None if outcomes is None else outcomes.room)
    planned: list[PlanRow] = []
    direction: list[Goal] = []
    checked: set[str] = set()  # spec 106: goals whose finished plan's check holds
    readings: list[tuple[Goal, GoalReport]] = []  # spec 110: each goal's reading in spec 027's report
    read_direction = uvx_direction(args.tool, execute, at)  # read at most once a run, and only when asked for
    triggers = not args.no_goal_triggers  # #1866: without them, spec 027's report is never read
    kept_heads: list[list[ProjectRow]] = []  # spec 106: the heads, read at most once a run

    def read_heads() -> list[ProjectRow]:
        if not kept_heads:
            kept_heads.append(fetch_projects(args.repo, args.bot_login, now, reads, args.marker, maintainers))
        return kept_heads[0]

    if args.plans or args.goals:  # the goals are read once; --goals reads the plans to place each goal
        direction = uvx_goals(args.tool, direction=read_direction)()
        # spec 106: an accepted opportunity names its goal, and its goal's plan takes it
        accepted = accepted_reads(args.repo, args.accepted_label, reads) if direction else {}
        found = opportunity_goals(
            found,
            intake,
            direction,
            accepted,
            args.marker,
            args.bot_login,
            maintainers,
            lambda: started_heads(read_heads()),  # S-106-32
        )
        into = accepted_into(found, accepted)
        # every opportunity, open or closed: a plan item's head may close before its plan does
        named = {int(i["number"]): labels(i) for i in intake.opportunity_issues}
        planned = fetch_plans(
            args.repo,
            intake,
            checked=checked,
            into=into,
            opportunities=named,
            goals=lambda: direction,
            marker=args.marker,
            bot_login=args.bot_login,
            wip=args.wip,
            room=triage_room(args.repo, args.bot_login, config=args.config),
            report=retro_report(args.repo, args.bot_login, read_folder().resolve(), stale=args.stale_report)
            if triggers
            else None,
            readings=readings if args.plans and args.goals and triggers else None,  # spec 110: the goal-report lines
            maintainers=maintainers,
            holds=gh_holds(args.repo, gh_graphql_unreadable, dt.datetime.now(UTC), stable),
            triggers=triggers,
            run=reads,
            pools=thread_output.Pool,  # its workers write into the run's capture (#2879)
            plan_reads=PLAN_READS,  # #1995: the accepted plans' filing reads, beside each other
        )
    heads: list[ProjectRow] = []
    projects = None
    if args.projects or args.goals:  # spec 106: the heads; --goals reads them for a planned goal
        heads = read_heads()
    others: dict[str, list[ProjectRow]] = {}
    overdue: tuple[str, ...] = ()
    if args.plans or args.projects:  # spec 106: the product, as [agents] projects reads it
        limits = product_of(args.repo, config, product_gh.home_config, "projects")
        if args.projects:  # with [agents] projects, the product's active count
            projects = projects_active(limits, heads, product_gh, args.bot_login, others)
        owner, name = split_repo(args.repo)
        here, _ = paged(reads, OPEN_PLAN_ISSUES, {"owner": owner, "name": name, "label": PLAN_LABEL}, "issues")
        when = dt.datetime.now(UTC)
        own = (args.repo, gh_holds(args.repo, gh_graphql_unreadable, when, stable), frozenset(g.id for g in direction))
        issues = product_plan_issues(limits, here, product_gh)
        product_plans = read_product_plans(issues, when, args.bot_login, args.marker, maintainers, own)
        planned = overdue_waits(planned, product_plans.overdue)  # S-106-9
        overdue = product_plans.overdue if args.projects else ()
        heads = start_due({args.repo: heads, **others}, args.repo, projects, product_plans)  # S-106-14
    goal_states: list[GoalRow] = []
    if args.goals:  # spec 106: a row per goal of kind goal, and per goal proposal
        goal_states = goal_state_rows(
            args.repo, direction, planned, heads, intake.open_issues, args.bot_login, checked, reads, triggers
        )
    if local(DIRECTION_FILE).is_file():  # spec 111: without the direction nothing more is read (S-111-11)
        found = direction_recheck(found, intake, DirectionIds(read_direction), args.bot_login)
    planned = planned if args.plans else []
    heads = heads if args.projects else []
    found = with_decided(found, [*intake.opportunity_issues, *intake.open_issues], args.bot_login)
    shown = Shown(autonomy, outcomes, projects, overdue, found, planned, heads, goal_states, readings)
    for line in output(shown, args.json):
        print(line)
    actions = any(r.state in ACTION for r in found) or any(p.state in PLAN_ACTION for p in planned)
    actions = (
        actions or any(h.state in PROJECT_ACTION for h in heads) or any(g.state in GOAL_ACTION for g in goal_states)
    )
    return 1 if actions else 0


def in_process(
    argv: Sequence[str], cwd: Path | None = None, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """S-148-6: intake_state.py's run on argv, in this process, as a caller in the package ran the
    script: reading the folder cwd (relative paths, the children it runs) and running each child
    with env, None for this process's own, and its stdout, stderr and exit code returned as the
    script's process returned them: a SystemExit's code, its message on stderr when it is one, and
    an exception's traceback with exit 1. The run's place is set for it alone and its read pools
    joined before it ends, leaving os.environ, sys.argv and the current directory as they were.
    Only this thread's output and its pools' are taken (thread_output.captured, Pool): a read on
    another thread, the watch's beside it, still writes to its own streams (#2879)"""
    global PLACE
    with IN_PROCESS:
        PLACE = Place(cwd, env, [])
        try:
            with thread_output.captured() as (out, err):
                try:
                    code = main(list(argv))
                except SystemExit as exc:
                    code = exited(exc.code)
                except Exception:  # noqa: BLE001 - a script's uncaught error: its traceback and exit 1
                    traceback.print_exc()
                    code = 1
                finally:
                    for pool in PLACE.pools or []:
                        pool.shutdown(wait=True)
        finally:
            PLACE = Place()
    return subprocess.CompletedProcess(["intake_state.py", *argv], code, out.getvalue(), err.getvalue())


def exited(code: object) -> int:
    """SystemExit's code as the interpreter exits with it: None 0, an int itself, anything else
    written to stderr with exit 1"""
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    print(code, file=sys.stderr)
    return 1
