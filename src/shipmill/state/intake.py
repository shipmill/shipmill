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
  DECLINED          closed as not planned. The note is the reason: the first line of the
                    oldest comment from an hour before the close on that isn't a trusted
                    triage comment (anyone else's `Triage:` comment is an ordinary one), so
                    a later comment on the closed issue doesn't replace it. Its members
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
With the key, a request issue is held when its newest comment whose first line is
<!-- shipmill:intake-held --> carries the agent marker (D-62), is by the --bot-login or an
OWNER, MEMBER, or COLLABORATOR (D-16), and is newer than its newest trusted triage comment:
  HELD              a held request while the room is 0, noted `held since <date>` (the held
                    comment's, UTC); no action, so it never sets exit 1
A held request reads NEW_FEEDBACK noted `held since <date>` once the room is above 0, and
NEW_FEEDBACK noted `asked by name`, whatever the room, when a reply newer than the held
comment has the first line `propose` (any case, an optional final period), by an OWNER,
MEMBER, or COLLABORATOR other than the --bot-login, with no agent marker. NEW_FEEDBACK and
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
planned with the --bot-login's `<!-- shipmill:project-stopped -->` comment, its note the
reason on the record's next line). Over an open head's state, two actions (exit 1):
PROJECT_STOP_DUE when the newest trusted reply's first line is `stop: <reason>`, or `stop`
answering the --bot-login's question with the reason on its next line (a relay naming a
maintainer counts, with --role); PROJECT_IDLE for an active, in-focus, or closing head whose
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
Spec 027's report is `retro.py gather <repo> --goals --checkout <the current directory>
--json` (github-ship-watch's, with the --bot-login as --bot), run once, and only when a goal
reaches the stalled and no-work triggers; a gather that fails (a checkout without
origin/HEAD among its causes), a report without the direction, a goal it leaves out, or one
it lists malformed exits 2, never read as not stalled (#1764).
With --stale-report FILE (#2021; the gate's sweep passed
<git rev-parse --git-common-dir>/shipmill/goal-report.json until D-165 took the goal report
out of the gate, and no shipmill read passes it now), each report
that reads well is kept in FILE, and a gather that fails reads the kept report instead,
printing one stderr line `goal report stale:
retro.py gather --goals failed with exit N (<its last line>); read the report kept at <time>`;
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
`accept G-<n>` accepted into it (#2324, the same request), never a no-work or stalled PLAN_DUE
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
reading covers yet is read from its first line, as below, until part 3e reads it unread (D-68):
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
                    period, the ids those of the body's Work section; and a kept feature or
                    fix item has no issue carrying its plan-item marker (as `plans.py items`
                    reads it), or one's issue was filed and isn't yet the plan's sub-issue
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
import contextvars
import datetime as dt
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import tomllib
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn

from shipmill import item_marks, marker_text, model, plan_marks, question_family, readings, thread_output
from shipmill import verdicts as verdict_marks
from shipmill.agent_marker import unsigned
from shipmill.question_family import AGENT_LINE
from shipmill.script_commands import STATE, child
from shipmill.scripts import plans as PLANS

CONFIG = Path(".github/shipmill.toml")
INTAKE_LEVELS = ("observe", "propose")  # shipmill's autonomy: intake never acts
OUTCOMES_CEILING = 100  # spec 101: [agents] outcomes' ceiling, wip's (src/shipmill/agents.py's _MAX_WIP)
PLAIN_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
ARRAY_KEYS = ("repos",)  # the keys the 3.10 reader reads as a one-line array of strings: [product] repos
# The product home's config on its default branch (HEAD), read in a component (spec 101)
HOME_CONFIG = (
    "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) "
    '{ object(expression: "HEAD:.github/shipmill.toml") { ... on Blob { text } } } }'
)
# Labels whose issues are never feedback: bugs, tracking issues, and shipmill's own. Extend
# the list here for every repo, or per run with --skip-label
SKIP_LABELS = (
    "bug",
    "roadmap",
    "shipmill-proposal",
    "shipmill-hold",
    "incident",
    "release-blocker",
    "milestone-proposal",
    "goal-plan",  # a goal's plan, or the maintainer's request for one (spec 028): never a request for a feature
    "project",  # a project head or a filed plan item: the maintainer's accepted work (spec 106, #1774)
    "goal-proposal",  # a proposed goal waits on the maintainer (spec 106, #2047): never a request
)
# Triage's own (#1628), as triage_state.py reads them: an issue labelled postponed (its
# --postponed-label default) with a trusted triage comment reads POSTPONED (#1766), and one labelled human
# or role:<name>, compared case-insensitively, is a person's item (spec 017, spec 036)
POSTPONED_LABEL = "postponed"
HUMAN_LABEL = "human"
ROLE_PREFIX = "role:"
SKIP_CATEGORIES = ("Announcements",)
# A postponed issue is triage's too (spec 074): an unattended pass must not group it
CLOSING_VERDICTS = ("implement", "feature", "duplicate", "won't fix", "postponed")  # verdicts.Verdict's words
OWN_VERDICT = "opportunity"  # intake's triage comment on an opportunity it opens
REASON_WINDOW = dt.timedelta(hours=1)  # "close with comment" posts the comment just before the close
ACTION = {"NEW_FEEDBACK", "ACCEPTED", "NO_REASON", "OVERLAP"}  # HELD is no action (spec 101)
# spec 106: an accepted opportunity's goal; GOAL_PROPOSAL_DUE is an action, ACCEPTED_INTO (its
# goal's plan takes it), GOAL_PROPOSED, and NEEDS_GOAL (the maintainer's answer) are none
ACTION |= {"GOAL_PROPOSAL_DUE"}
# spec 111: an opportunity naming an id the direction no longer lists, read only when the current
# directory has docs/product.md; both are actions until the --bot-login's recheck marker settles them
GOAL_GONE = "GOAL_GONE"
DECLINE_RECHECK = "DECLINE_RECHECK"
ACTION |= {GOAL_GONE, DECLINE_RECHECK}
DIRECTION_FILE = Path("docs/product.md")
GOAL_GONE_FROM = ("OPPORTUNITY_OPEN", "ACCEPTED", "ACCEPTED_INTO")  # a HANDED_OFF one is triage's
# a non-goal id a decline reason names; one after a product home, `<owner/home> N-n`, is the home's (spec 071)
REASON_NON_GOAL = re.compile(r"(?:([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)[ \t]+)?(?<![\w-])(N-[1-9][0-9]*)(?![\w-])")
HELD_MARKER = "<!-- shipmill:intake-held -->"  # spec 101: the first line of intake's held comment
PROPOSE = re.compile(r"^propose\.?$", re.IGNORECASE)  # spec 101: the maintainer asks for a held outcome by name
ORDER = (
    "OVERLAP",
    "NO_REASON",
    "ACCEPTED",
    "NEW_FEEDBACK",
    "HELD",
    "OPPORTUNITY_OPEN",
    "HANDED_OFF",
    "DECLINED",
    "DONE",
    "MERGED",
)
LIVE = {"OPPORTUNITY_OPEN", "ACCEPTED", "HANDED_OFF", "DECLINED", "NO_REASON"}  # an OVERLAP counts these

# #1459: GitHub charges a query its worst-case requests over 100, rounded, at least 1 point: one
# request per connection, times the nodes of the connections it sits in, whatever its own first
# or last. A page of issues with labels and comments nested costs 1 + 2 x ISSUE_PAGE requests, so
# 70 (141) is 1 point where 75 (151) is 2; the nested connections' sizes cost no request, and a
# connection with none nested is 1 request at any size, so those read 100 a page, GitHub's most
ISSUE_PAGE = 70
PAGE = 100
# A comment with its author, so a triage verdict counts only from a trusted one (D-16, #1374)
# databaseId and lastEditedAt bind a person's comment to its reading (spec 160 section 3)
COMMENT_FIELDS = "body createdAt author { __typename login } authorAssociation databaseId lastEditedAt"
COMMENTS = f"comments(last: {PAGE}) {{ pageInfo {{ hasPreviousPage startCursor }} nodes {{ {COMMENT_FIELDS} }} }}"
OLDER = f"comments(last: {PAGE}, before: $cursor) {{ pageInfo {{ hasPreviousPage startCursor }} nodes {{ "
ISSUE_FIELDS = (
    """
        number title url state stateReason closedAt body milestone { title } parent { number }
        author { __typename login } authorAssociation
        labels(first: 100) { pageInfo { hasNextPage } nodes { name } }
        reactions(content: THUMBS_UP) { totalCount }
        """
    + COMMENTS
    + """
"""
)
OPEN_ISSUES = (
    """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    hasDiscussionsEnabled
    issues(states: OPEN, first: """
    + str(ISSUE_PAGE)
    + """, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {"""
    + ISSUE_FIELDS
    + """      }
    }
  }
}
"""
)
OPPORTUNITIES = (
    """
query($owner: String!, $name: String!, $label: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(labels: [$label], first: """
    + str(ISSUE_PAGE)
    + """, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {"""
    + ISSUE_FIELDS
    + """      }
    }
  }
}
"""
)
DISCUSSIONS = (
    """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    discussions(first: """
    + str(PAGE)
    + """, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title url closed category { name } reactions(content: THUMBS_UP) { totalCount }
        author { __typename login }
      }
    }
  }
}
"""
)
OLDER_COMMENTS = (
    """
query($owner: String!, $name: String!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      """
    + OLDER
    + COMMENT_FIELDS
    + """ } }
    }
  }
}
"""
)
REF = re.compile(
    r"https?://github\.com/(?P<o1>[\w.-]+)/(?P<n1>[\w.-]+)/(?:issues|discussions|pull)/(?P<k1>\d+)"
    r"|(?<![\w/#])(?:(?P<o2>[\w.-]+)/(?P<n2>[\w.-]+))?#(?P<k2>\d+)\b"
)
MEMBER_THUMBS = "... on Issue { reactions(content: THUMBS_UP) { totalCount } }"
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*$")
Variables = dict[str, Any]
# Runs one GraphQL query with its variables and returns the parsed JSON response
Runner = Callable[[str, Variables], dict[str, Any]]

# -- goal plans (spec 028)
PLAN_LABEL = "goal-plan"
# triage_state.py's command in a child, in the run's place (S-148-9: no path to a script)
TRIAGE_STATE = child(STATE, "triage")
# Spec 027's report: shipmill.scripts.retro (moved by S-148-9), run in a child process that
# imports the package this one is in, as retro runs metrics (its METRICS_COMMAND): run through
# its skill script with shipmill not installed, the guard made the package importable only by
# appending its parent folder to sys.path, which a child doesn't inherit, so the child appends it too
RETRO_BOOT = (
    "import runpy, sys; sys.path.append(sys.argv.pop(1)); "
    "runpy.run_module('shipmill.scripts.retro', run_name='__main__', alter_sys=True)"
)
RETRO = (sys.executable, "-P", "-c", RETRO_BOOT, str(Path(__file__).resolve().parents[2]))
REPORT_STATUSES = ("met", "not met", "no data", "no measure")  # retro.py's, a goal's measure status
# The legacy plan markers' lines (before spec 160), read by no reader: part 4's migration moves them
# (spec 160 section 6). PLAN_ITEM, WORK_ITEM, PLAN_OPENER, REVISED, OUTCOME_MARKER, RECHECK_MARKER,
# REPLACED_MARKER, GOAL_CHECK and OVERDUE_MARKER: the plan_marks pairs replace them
PLAN_ITEM = re.compile(r"^<!-- shipmill:plan-item #([1-9][0-9]*) W-[1-9][0-9]* -->$")
GOAL_ID = re.compile(r"(?<![\w-])G-[1-9][0-9]*(?![\w-])")
SERVES = re.compile(r"(?<![\w-])Serves:[ \t]*(G-[1-9][0-9]*(?:[ \t]*,[ \t]*G-[1-9][0-9]*)*)")
PLAN_FIELD_SERVES = re.compile(r"^\s*(?:[-*]\s+)?Serves:(.*)$")  # as pr_gate.py reads a plan's line
SPEC_STATUS = re.compile(r"^status:[ \t]*(\S+)[ \t]*$")
SPEC_SERVES = re.compile(r"^serves:(.*)$")
NOT_SPECS = ("TEMPLATE.md", "README.md")  # as specs.py skips them
SERVING_STATUSES = ("draft", "approved")
AUTOMATIC = ("no-work", "stalled")  # the triggers that wait for room under --wip
# PLAN_REPLACED (spec 106): an older open plan of a goal, to be closed for the newer one
PLAN_ACTION = {"PLAN_DUE", "PLAN_ANSWERED", "PLAN_ACCEPTED", "PLAN_DONE", "PLAN_HOLD_MET"}
PLAN_ACTION |= {"PLAN_REPLACED"}
# PLAN_OVERDUE (spec 106): an open plan past its answer date, no action
PLAN_ORDER = (
    "PLAN_DUE",
    "PLAN_ANSWERED",
    "PLAN_ACCEPTED",
    "PLAN_DONE",
    "PLAN_HOLD_MET",
    "PLAN_REPLACED",
    "PLAN_WAITS",
    "PLAN_OPEN",
    "PLAN_OVERDUE",
    "PLAN_HELD",
    "PLAN_FILED",
    "PLAN_DECLINED",
)
READ_CLOSED = ("NOT_PLANNED", "COMPLETED")  # the closed plans whose comments are paged back to their first
PLAN_OPENER = "<!-- shipmill:plan "  # a first line that means to be the plan marker, well-formed or not
SHIPMILL_MARKER = "<!-- shipmill:"  # a session's own marked comment, never an answer
REVISED = re.compile(r"^<!-- shipmill:plan-revised rev=([1-9][0-9]*) -->$")
# spec 106: a trusted reply whose first line sets the plan's answer date; it answers nothing
ANSWER_BY = re.compile(r"^answer by ([0-9]{4}-[0-9]{2}-[0-9]{2})\.?$", re.IGNORECASE)
ANSWER_DAYS = 7  # a plan's answer is due this many days after its newest revision (re-check, or edit after accept)
# spec 096: a first line starting with the word `accept` (not `accepted` or `acceptable`) is
# an accept, `accept`, `accept W-1, W-3`, or `accept except W-2`, or an unclear one
ACCEPT_WORD = re.compile(r"^accept(?!\w)", re.IGNORECASE)
EXCEPT_WORD = "except"
ID_SHAPE = re.compile(r"^w-[0-9]+$", re.IGNORECASE)
ID_SEPARATORS = re.compile(r"[\s,]+")
OUTCOME_MARKER = "<!-- shipmill:plan-outcome -->"  # spec 097: the first line of a finished plan's outcome
STILL_MISSING = "Still missing:"  # the outcome's list of what the plan's end state still lacks
NOTHING = "nothing"  # `- nothing`: a list with no part
# How a closed item closed, as a plan's PLAN_DONE note names it (spec 097)
CLOSED_AS = {"COMPLETED": "completed", "NOT_PLANNED": "not planned", "DUPLICATE": "duplicate"}
DECLINE = re.compile(r"^decline", re.IGNORECASE)
RELAYED_DECLINE = re.compile(r"^decline:[ \t]*(\S.*?)[ \t]*$", re.IGNORECASE)  # spec 108's relayed decline
# spec 098: a first line starting `hold until` is a hold, never an edit; its rest is one condition
HOLD = re.compile(r"^hold\s+until(?![\w-])", re.IGNORECASE)
HOLD_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
HOLD_RELEASE = "release"
RECHECK_MARKER = "<!-- shipmill:plan-recheck -->"  # spec 098: the first line of a held plan's re-check
UTC = dt.timezone.utc  # noqa: UP017 (dt.UTC needs 3.11)
# triage_state.py's STABLE and how it reads a tag's time (spec 061): a test checks they agree
STABLE = re.compile(r"^v?\d+\.\d+\.\d+$")
TAG_NODES = "nodes { name target { ... on Tag { tagger { date } } ... on Commit { committedDate } } }"
TAGS = (
    """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    tags: refs(refPrefix: "refs/tags/", last: 50, orderBy: {field: TAG_COMMIT_DATE, direction: ASC}) {
      """
    + TAG_NODES
    + """
    }
  }
}
"""
)
HELD_ITEM = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issueOrPullRequest(number: $number) { ... on Issue { state closedAt } ... on PullRequest { state closedAt } }
  }
}
"""
UNREADABLE = frozenset({"NOT_FOUND", "FORBIDDEN"})  # chains.py's: no such repo or item, or no access
# The agent marker shipmill gh appends (spec 050): question_family's
AGENT_MARKER = AGENT_LINE
# The --role flags, as triage_state.py takes them (spec 036): only the maintainer's logins are read here
MAINTAINER = "maintainer"
ROLE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,44}")
USER = model.PERSON  # a role is filled by people, never an App's bot
# An organization's login in @org/team keeps the sign-up grammar: the shapes GitHub serves past it
# (#2926) are users' logins, which model.LOGIN reads (#2934)
TEAM = re.compile(r"@" + r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}" + r"/[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
FILED_KINDS = ("feature", "fix")
ISSUE_URL = re.compile(r"^https://[^/]+/([\w.-]+/[\w.-]+)/(?:issues|pull)/[1-9][0-9]*$")
EXISTING_REF = re.compile(r"^(?:([\w.-]+)/([\w.-]+))?#([1-9][0-9]*)$")
PLAN_COMMENT = COMMENT_FIELDS
PLAN_ISSUES = (
    """
query($owner: String!, $name: String!, $label: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(labels: [$label], first: """
    + str(ISSUE_PAGE)
    + """, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title url state stateReason closedAt createdAt lastEditedAt body
        author { __typename login } authorAssociation
        labels(first: 100) { pageInfo { hasNextPage } nodes { name } }
        """
    + COMMENTS
    + """
      }
    }
  }
}
"""
)
OLDER_PLAN_COMMENTS = (
    """
query($owner: String!, $name: String!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      """
    + OLDER
    + PLAN_COMMENT
    + """ } }
    }
  }
}
"""
)
PULLS = (
    """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    specs: object(expression: "HEAD:docs/specs") { ... on Tree { entries { name object { ... on Blob { text } } } } }
    pullRequests(states: OPEN, first: """
    + str(PAGE)
    + """, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes { number body }
    }
  }
}
"""
)


# #1995: where a read's error is written: stderr, or the buffer of an accepted plan's filing read
# made ahead (filings_ahead), written to stderr only when the serial pass takes that read
ERRORS: contextvars.ContextVar[io.StringIO | None] = contextvars.ContextVar("intake_errors", default=None)


def errors() -> Any:
    """The stream a failed read writes to: stderr, save in a filing read made ahead"""
    held = ERRORS.get()
    return sys.stderr if held is None else held


def fail(message: str) -> NoReturn:
    errors().write(f"error: {message}\n")
    raise SystemExit(2)


def load_plans() -> ModuleType:
    """plans.py's logic, shipmill.scripts.plans (S-148-6): the plan marker, the body's sections,
    and D-29's trust; registered as shipmill_plans, the name the script loaded plans.py by"""
    sys.modules["shipmill_plans"] = PLANS
    return PLANS


load_plans()


def graphql_command(query: str, variables: Variables) -> list[str]:
    """One ``gh api graphql`` call's command"""
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        # -F sends an int as a number; -f keeps a string a string (a cursor, a numeric repo name)
        cmd += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    return cmd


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


def graphql_answer(proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    """A ``gh api graphql`` run's answer; a failed run writes gh's stderr and exits 2"""
    if proc.returncode != 0:
        errors().write(proc.stderr)
        raise SystemExit(2)
    response: dict[str, Any] = json.loads(proc.stdout)
    return response


def gh_graphql(query: str, variables: Variables) -> dict[str, Any]:
    """The default runner: one ``gh api graphql`` call"""
    return graphql_answer(run_gh(graphql_command(query, variables)))


class Ahead:
    """A runner whose reads started ahead run beside each other on a pool (#1979). ahead(query,
    variables) starts gh's run at once, in a worker that only runs it; the call that later asks
    for the same read, in the order the serial reads ask, takes its result and reads it as
    gh_graphql does, in the main thread, so a failed read stops the run where and as it did: its
    stderr written then, exit 2, and an exception the run raised raised there unchanged. Any
    other read runs then, as gh_graphql runs it. Only the main thread takes a read; an accepted
    plan's filing read, never started ahead here, may run from filings_ahead's worker. #2287: a
    paged read started with its connection's key starts its next page on the worker once its
    page says there is one, as paged asks for it, so the pages of two connections run beside
    each other"""

    def __init__(self, pool: concurrent.futures.ThreadPoolExecutor) -> None:
        self.pool = pool
        self.lock = threading.Lock()
        self.started: dict[tuple[str, str], concurrent.futures.Future[subprocess.CompletedProcess[str]]] = {}

    @staticmethod
    def key(query: str, variables: Variables) -> tuple[str, str]:
        return query, json.dumps(variables, sort_keys=True)

    def ahead(self, query: str, variables: Variables, pages: str | None = None) -> None:
        """Start a read unless it is started; with pages, the connection paged reads, each next page too"""
        key = self.key(query, variables)
        with self.lock:
            if key not in self.started:
                self.started[key] = self.pool.submit(self.read, query, variables, pages)

    def read(self, query: str, variables: Variables, pages: str | None) -> subprocess.CompletedProcess[str]:
        """gh's run of a read started ahead, on a worker, and its next page's start"""
        proc = run_gh(graphql_command(query, variables))
        cursor = None if pages is None else next_cursor(proc, pages)
        if cursor is not None and cursor != variables.get("cursor"):
            # a pool shut down as the run ended refuses the start: no page is asked for then
            with contextlib.suppress(RuntimeError):
                self.ahead(query, {**variables, "cursor": cursor}, pages)
        return proc

    def __call__(self, query: str, variables: Variables) -> dict[str, Any]:
        with self.lock:
            future = self.started.pop(self.key(query, variables), None)
        return gh_graphql(query, variables) if future is None else graphql_answer(future.result())


def next_cursor(proc: subprocess.CompletedProcess[str], key: str) -> str | None:
    """The cursor paged reads the next page of a connection by, read without failing: None for
    a failed run, an answer paged would stop on, or a last page"""
    if proc.returncode != 0:
        return None
    try:
        answer = json.loads(proc.stdout)
    except ValueError:
        return None
    if not isinstance(answer, dict) or answer.get("errors"):
        return None
    data = answer.get("data") if isinstance(answer, dict) else None
    repository = data.get("repository") if isinstance(data, dict) else None
    connection = repository.get(key) if isinstance(repository, dict) else None
    info = connection.get("pageInfo") if isinstance(connection, dict) else None
    if not isinstance(info, dict) or info.get("hasNextPage") is not True:
        return None
    cursor = info.get("endCursor")
    return cursor if isinstance(cursor, str) and cursor else None


def gh_graphql_unreadable(query: str, variables: Variables) -> dict[str, Any]:
    """gh_graphql for a held plan's item (spec 098): a failed call whose answer is data with only
    NOT_FOUND or FORBIDDEN errors, as GitHub gives for an item or repository the token can't
    read, is that answer; every other failure still exits 2"""
    proc = run_gh(graphql_command(query, variables))
    if proc.returncode != 0:
        try:
            answer = json.loads(proc.stdout)
        except ValueError:
            answer = None
        problems = answer.get("errors") if isinstance(answer, dict) else None
        if isinstance(answer, dict) and isinstance(problems, list) and problems and unreadable(problems):
            return answer
        errors().write(proc.stderr)
        raise SystemExit(2)
    response: dict[str, Any] = json.loads(proc.stdout)
    return response


def unreadable(errors: list[Any]) -> bool:
    return all(isinstance(e, dict) and e.get("type") in UNREADABLE for e in errors)


def split_repo(repo: str) -> tuple[str, str]:
    owner, _, name = repo.partition("/")
    if not owner or not name or "/" in name:
        fail(f"repo must be owner/name, got {repo!r}")
    return owner, name


def repository(run: Runner, query: str, variables: Variables) -> dict[str, Any]:
    response = run(query, variables)
    if response.get("errors"):
        fail(f"GitHub GraphQL errors: {json.dumps(response['errors'])}")
    data = (response.get("data") or {}).get("repository")
    if data is None:
        fail(f"no repository {variables['owner']}/{variables['name']} in the GraphQL response")
    result: dict[str, Any] = data
    return result


def paged(run: Runner, query: str, variables: Variables, key: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Every node of one connection, oldest first, and the first page's repository fields"""
    first: dict[str, Any] | None = None
    nodes: list[dict[str, Any]] = []
    cursor: str | None = None
    seen: set[str] = set()
    while True:
        data = repository(run, query, {**variables, **({"cursor": cursor} if cursor else {})})
        first = first if first is not None else data
        nodes += data[key]["nodes"]
        info = data[key]["pageInfo"]
        if not info["hasNextPage"]:
            return nodes, first
        cursor = info["endCursor"]
        if not cursor or cursor in seen:
            fail(f"GitHub reported more {key}, but the page cursor did not advance ({cursor!r})")
        seen.add(cursor)


def labels(issue: dict[str, Any]) -> set[str]:
    if issue["labels"]["pageInfo"]["hasNextPage"]:
        fail(f"bad input: issue #{issue['number']} has more than 100 labels, which intake_state.py does not page")
    return {n["name"] for n in issue["labels"]["nodes"]}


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


def trusted_triage(issue: dict[str, Any], marker: str, bot_login: str | None) -> dict[str, Any] | None:
    """The issue's newest triage comment by an OWNER, MEMBER, or COLLABORATOR or the
    --bot-login (D-16), None without one: anyone else's `Triage:` comment is read as absent,
    so a stranger can neither hide a request from intake nor hand one over (#1374)"""
    for comment in reversed(issue["comments"]["nodes"]):
        if verdict_marks.is_verdict(comment["body"]) and PLANS.trusted(comment, bot_login):
            found: dict[str, Any] = comment
            return found
    return None


def trusted_verdict(issue: dict[str, Any], marker: str, bot_login: str | None) -> str | None:
    comment = trusted_triage(issue, marker, bot_login)
    return None if comment is None else verdict_marks.word(comment["body"])


def handed_at(issue: dict[str, Any], marker: str, bot_login: str | None = None) -> str | None:
    """The createdAt of the issue's newest trusted triage comment when its verdict is triage's
    opportunity hand-off (spec 074), None otherwise"""
    comment = trusted_triage(issue, marker, bot_login)
    if comment is None or verdict_marks.word(comment["body"]) != OWN_VERDICT:
        return None
    return str(comment["createdAt"])


def opener(node: dict[str, Any]) -> str | None:
    """The opener's login as --bot-login spells it (a Bot's ending [bot]), None when GitHub returns none"""
    author = node.get("author")
    return PLANS.login(author) if author else None


def complete_comments(
    run: Runner, owner: str, name: str, issue: dict[str, Any], marker: str, bot_login: str | None = None
) -> None:
    """Page an issue's comments back, oldest first, only while none of them is a trusted
    triage comment: the newest triage comment, and the newest trusted one, is all intake reads
    from an issue's history"""
    comments = issue["comments"]
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"] and trusted_triage(issue, marker, bot_login) is None:
        cursor = comments["pageInfo"]["startCursor"]
        if not cursor or cursor in seen:
            fail(f"GitHub reported more comments on #{issue['number']}, but the page cursor did not advance")
        seen.add(cursor)
        variables: Variables = {"owner": owner, "name": name, "number": issue["number"], "cursor": cursor}
        page = (repository(run, OLDER_COMMENTS, variables).get("issue") or {}).get("comments")
        if page is None:
            fail(f"issue #{issue['number']} vanished while paging its comments")
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = page["pageInfo"]


def evidence(body: str, owner: str, name: str) -> set[int]:
    """The issue and discussion numbers of this repo the `item evidence=` pair that opens an
    opportunity's body names, as product intake writes it (spec 160); its `## Evidence` section
    is for people and counts for nothing"""
    repo = f"{owner}/{name}"
    found = item_marks.read(body or "", repo)
    return set() if found is None else {r.number for r in found.evidence if r.repo.lower() == repo.lower()}


def evidence_section(body: str, owner: str, name: str, section: str = "evidence") -> set[int]:
    """The issue and discussion numbers the body's "Evidence" section (or another, by its
    lowercased heading) links in this repo: the prose spec 160 retired, read by no reader"""
    found: set[int] = set()
    inside = False
    for line in (body or "").splitlines():
        heading = HEADING.match(line)
        if heading:
            inside = heading.group(1).lower() == section
            continue
        if not inside:
            continue
        for m in REF.finditer(line):
            ref_owner, ref_name = (m["o1"], m["n1"]) if m["k1"] else (m["o2"], m["n2"])
            same = ref_owner is None or (ref_owner.lower(), ref_name.lower()) == (owner.lower(), name.lower())
            if same:
                found.add(int(m["k1"] or m["k2"]))
    return found


def timestamp(text: str) -> dt.datetime:
    """A GitHub ISO 8601 time; "Z", which fromisoformat rejects before Python 3.11, made an offset"""
    try:
        moment = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        fail(f"gh returned a time that isn't ISO 8601: {text!r}")
    if moment.tzinfo is None:
        fail(f"gh returned a time without a timezone: {text!r}")
    return moment


def decline_reason(issue: dict[str, Any], marker: str, bot_login: str | None = None) -> str | None:
    """The first line of the oldest comment that isn't a trusted triage comment, from an hour
    before the close on: the maintainer's reason, not a later reply on the closed issue; None
    when there is none. Anyone else's `Triage:` comment is an ordinary comment here (#1384). A
    --bot-login relay (spec 108, D-115) gives the text after `decline:` on its line after the
    header, not the header: the close is the decision, and the relay only carries its reason"""
    closed = timestamp(issue["closedAt"]) - REASON_WINDOW
    for comment in issue["comments"]["nodes"]:
        triage = verdict_marks.is_verdict(comment["body"]) and PLANS.trusted(comment, bot_login)
        if not triage and timestamp(comment["createdAt"]) >= closed:
            relayed = relay_text(comment, bot_login, issue_repo(issue))
            lines = [line.strip() for line in (relayed or comment["body"]).splitlines() if line.strip()]
            if lines:
                found = RELAYED_DECLINE.match(lines[0]) if relayed is not None else None
                return lines[0] if found is None else found.group(1)
    return None


def issue_repo(issue: dict[str, Any]) -> str | None:
    """The repo an issue's url names, owner/name, against which its relays' `item=#N` reads; None
    for a node read without its url"""
    found = ISSUE_URL.match(str(issue.get("url") or ""))
    return None if found is None else found.group(1)


def relay_of(comment: dict[str, Any], bot_login: str | None, repo: str | None) -> question_family.Relay | None:
    """The relay marker a --bot-login comment opens with (spec 160 section 2), its `item` read as
    an item of repo, the item's; None for any other comment. A relay naming an item read with no
    repo fails, rather than read it in the wrong one"""
    if bot_login is None or PLANS.login(comment.get("author")).lower() != bot_login.lower():
        return None
    found = question_family.relay(comment.get("body") or "", repo or question_family.REPO)
    if found is not None and found.item is not None and repo is None:
        fail(f"a relay holds until {found.item.number}, and its item was read without its url, so its repo is unknown")
    return found


def relay_text(comment: dict[str, Any], bot_login: str | None, repo: str | None = None) -> str | None:
    """The answer line a --bot-login relay carries (relay_of): the line its marker's keys give,
    as `shipmill goal-plan answer` takes it (question_family.Relay.line); None for any other
    comment and for a relay with none. Whom it names is relayed_answer's to judge"""
    found = relay_of(comment, bot_login, repo)
    return None if found is None else found.line


def opportunity_state(
    issue: dict[str, Any], accepted: str, marker: str, bot_login: str | None = None
) -> tuple[str, str]:
    if issue["state"] == "CLOSED":
        if issue["stateReason"] == "NOT_PLANNED":
            reason = decline_reason(issue, marker, bot_login)
            return ("DECLINED", reason) if reason else ("NO_REASON", "closed as not planned with no comment")
        if issue["stateReason"] == "DUPLICATE":
            return "MERGED", "closed as a duplicate"
        return "DONE", ""
    if accepted not in labels(issue):
        return "OPPORTUNITY_OPEN", ""
    found = trusted_verdict(issue, marker, bot_login)
    if found is None or found == OWN_VERDICT:
        return "ACCEPTED", "hand it to triage's spec gate"
    return "HANDED_OFF", f"triage: {found}"


def skip_labels(extra: list[str]) -> set[str]:
    """SKIP_LABELS and the run's --skip-label additions"""
    return {*SKIP_LABELS, *extra}


def triage_owns(issue: dict[str, Any], marker: str, bot_login: str | None) -> bool:
    """Labelled postponed with a trusted triage comment (#1766: without one, triage reads it
    NEW), or a person's item (human or role:<name>) (#1628); each label in any case, by
    `model.Labels`, as triage reads them (spec 151)"""
    carried = model.Labels.of(labels(issue))
    if HUMAN_LABEL in carried or carried.prefixed(ROLE_PREFIX):
        return True
    return POSTPONED_LABEL in carried and trusted_triage(issue, marker, bot_login) is not None


def filed_item(issue: dict[str, Any]) -> plan_marks.Filed | None:
    """The plan-item pair an issue's body opens with (spec 160), its plan read in the issue's
    repo; None without one"""
    return plan_marks.item(issue.get("body") or "", issue_repo(issue) or plan_marks.REPO)


def plan_item(issue: dict[str, Any], bot_login: str | None) -> bool:
    """An accepted plan's filed item (#1774): its body opens with the plan-item pair, by the
    --bot-login or an OWNER, MEMBER, or COLLABORATOR (D-16); an outsider's copy is none"""
    return filed_item(issue) is not None and PLANS.trusted(issue, bot_login)


def is_feedback(issue: dict[str, Any], skip: set[str], marker: str, bot_login: str | None = None) -> bool:
    names = labels(issue)
    if names & skip or triage_owns(issue, marker, bot_login) or plan_item(issue, bot_login):
        return False
    if is_check(issue) and issue.get("parent"):  # #1802: a check issue is its parent's closing check
        return False
    found = trusted_verdict(issue, marker, bot_login)
    return found is None or found not in CLOSING_VERDICTS


@dataclass
class Item:
    """An issue or a discussion, as intake counts it"""

    number: int
    kind: str  # issue, discussion, or opportunity
    title: str
    thumbs: int
    feedback: bool = False
    state: str = ""
    note: str = ""
    members: list[int] = field(default_factory=list)
    # spec 074: the opener, their author association (None for a discussion), and when
    # triage handed the issue over (its opportunity verdict's createdAt), None otherwise
    author: str | None = None
    association: str | None = None
    handed: str | None = None
    # spec 101: the createdAt of the request's newest held comment newer than its newest
    # trusted triage comment, None without one; and whether a trusted `propose` reply is newer
    held: str | None = None
    asked: bool = False
    # spec 144: the newest decision note on the issue, as triage_state.py's decided_note reads it
    decided: dict[str, Any] | None = None


def held_comment(issue: dict[str, Any], marker: str, bot_login: str | None) -> dict[str, Any] | None:
    """The request's newest held comment (spec 101): first line the held marker, the agent
    marker in its body (D-62), by the --bot-login or an OWNER, MEMBER, or COLLABORATOR (D-16),
    and newer than the newest trusted triage comment; None without one"""
    triage = trusted_triage(issue, marker, bot_login)
    since = None if triage is None else timestamp(triage["createdAt"])
    for comment in reversed(issue["comments"]["nodes"]):
        body = comment.get("body")
        if not isinstance(body, str) or PLANS.first_line(body) != HELD_MARKER:
            continue
        if not AGENT_MARKER.search(body) or not PLANS.trusted(comment, bot_login):
            continue
        if since is not None and timestamp(comment["createdAt"]) <= since:
            return None
        found: dict[str, Any] = comment
        return found
    return None


def asked_by_name(issue: dict[str, Any], held: dict[str, Any], bot_login: str | None) -> bool:
    """A reply newer than the held comment whose first line is `propose` (any case, an optional
    final period), from an OWNER, MEMBER, or COLLABORATOR other than the --bot-login, with no
    agent marker (spec 101). A reply whose author or body can't be read is an agent's (D-62)"""
    since = timestamp(held["createdAt"])
    for comment in issue["comments"]["nodes"]:
        body, author = comment.get("body"), comment.get("author")
        if not isinstance(body, str) or not author or timestamp(comment["createdAt"]) <= since:
            continue
        if str(comment.get("authorAssociation") or "NONE") not in PLANS.TRUSTED or AGENT_MARKER.search(body):
            continue
        if bot_login is not None and PLANS.login(author).lower() == bot_login.lower():
            continue
        if PROPOSE.match(PLANS.first_line(body)):
            return True
    return False


def held_date(created: str) -> str:
    """A held comment's date, YYYY-MM-DD in UTC"""
    return timestamp(created).astimezone(UTC).date().isoformat()


@dataclass
class Intake:
    autonomy: str
    opportunities: list[Item]
    feedback: list[Item]
    thumbs: dict[int, int]  # every issue and discussion number with a known thumbs-up count
    # as GitHub returned them, comments paged back to the newest triage comment: the open
    # issues but opportunities, and every opportunity; --plans reads them again
    open_issues: list[dict[str, Any]] = field(default_factory=list)
    opportunity_issues: list[dict[str, Any]] = field(default_factory=list)


def fetch(
    repo: str,
    *,
    label: str,
    accepted: str,
    marker: str,
    skip: set[str],
    categories: set[str] | None,
    autonomy: str,
    bot_login: str | None = None,
    run: Runner = gh_graphql,
) -> Intake:
    owner, name = split_repo(repo)
    base: Variables = {"owner": owner, "name": name}
    opened, first = paged(run, OPEN_ISSUES, base, "issues")
    opened = [i for i in opened if label not in labels(i)]  # an open opportunity comes with the rest
    opps, _ = paged(run, OPPORTUNITIES, {**base, "label": label}, "issues")
    for issue in opened + opps:
        complete_comments(run, owner, name, issue, marker, bot_login)
    thumbs = {i["number"]: i["reactions"]["totalCount"] for i in opened + opps}
    feedback = []
    for i in opened:
        if not is_feedback(i, skip, marker, bot_login):
            continue
        held = held_comment(i, marker, bot_login)
        feedback.append(
            Item(
                i["number"],
                "issue",
                i["title"],
                i["reactions"]["totalCount"],
                feedback=True,
                author=opener(i),
                association=i.get("authorAssociation"),
                handed=handed_at(i, marker, bot_login),
                held=None if held is None else str(held["createdAt"]),
                asked=held is not None and asked_by_name(i, held, bot_login),
            )
        )
    if first["hasDiscussionsEnabled"]:
        discussions, _ = paged(run, DISCUSSIONS, base, "discussions")
        for d in discussions:
            thumbs[d["number"]] = d["reactions"]["totalCount"]
            category = (d.get("category") or {}).get("name", "")
            counted = category in categories if categories is not None else category not in SKIP_CATEGORIES
            if not d["closed"] and counted:
                thumbs_up = d["reactions"]["totalCount"]
                feedback.append(Item(d["number"], "discussion", d["title"], thumbs_up, True, author=opener(d)))
    opportunities = []
    for issue in opps:
        state, note = opportunity_state(issue, accepted, marker, bot_login)
        members = sorted(evidence(issue["body"], owner, name) - {issue["number"]})
        item = Item(issue["number"], "opportunity", issue["title"], issue["reactions"]["totalCount"])
        item.state, item.note, item.members = state, note, members
        item.author, item.association = opener(issue), issue.get("authorAssociation")
        opportunities.append(item)
    missing = sorted({m for o in opportunities for m in o.members} - set(thumbs))
    thumbs.update(member_thumbs(run, owner, name, missing))
    return Intake(autonomy, opportunities, feedback, thumbs, opened, opps)


def thumbs_query(numbers: list[int]) -> str:
    """One member_thumbs query, for at most 50 numbers"""
    parts = " ".join(f"m{n}: issueOrPullRequest(number: {n}) {{ {MEMBER_THUMBS} }}" for n in numbers)
    return f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"


def member_thumbs(run: Runner, owner: str, name: str, numbers: list[int]) -> dict[int, int]:
    """Thumbs-up counts of members fetch didn't see (closed issues), 50 to a query; a number
    that is a pull request or doesn't exist counts 0. #2287: through Ahead, the queries start
    beside each other and are read in their order"""
    found: dict[int, int] = {}
    chunks = [numbers[start : start + 50] for start in range(0, len(numbers), 50)]
    queries = [thumbs_query(chunk) for chunk in chunks]
    if isinstance(run, Ahead):
        for query in queries:
            run.ahead(query, {"owner": owner, "name": name})
    for chunk, query in zip(chunks, queries, strict=True):
        data = repository(run, query, {"owner": owner, "name": name})
        for n in chunk:
            node = data.get(f"m{n}") or {}
            found[n] = (node.get("reactions") or {}).get("totalCount", 0)
    return found


def feedback_state(item: Item, room: int | None) -> tuple[str, str]:
    """A request no opportunity lists (spec 101): with a limit, a held request reads HELD at
    room 0 and NEW_FEEDBACK above it, noted `held since <date>`, or NEW_FEEDBACK noted `asked
    by name` whatever the room; without a limit (room None) every one reads NEW_FEEDBACK as before"""
    if room is None or item.held is None:
        return "NEW_FEEDBACK", item.kind
    if item.asked:
        return "NEW_FEEDBACK", "asked by name"
    return ("HELD" if room == 0 else "NEW_FEEDBACK"), f"held since {held_date(item.held)}"


EARLIEST = dt.datetime.min.replace(tzinfo=UTC)


def row_order(row: Item, room: int | None) -> tuple[int, int, dt.datetime, int]:
    """The rows' order: by state, then, with a limit, held requests first, oldest held comment
    first (spec 101), then newest number first as before"""
    if room is None or row.held is None or row.state not in ("NEW_FEEDBACK", "HELD"):
        return ORDER.index(row.state), 1, EARLIEST, -row.number
    return ORDER.index(row.state), 0, timestamp(row.held), -row.number


def rows(intake: Intake, room: int | None = None) -> list[Item]:
    """The opportunities with their evidence, then NEW_FEEDBACK, HELD (with a limit's room,
    spec 101), and OVERLAP"""
    listed: dict[int, list[int]] = {}
    found = [
        replace(o, thumbs=o.thumbs + sum(intake.thumbs.get(m, 0) for m in o.members)) for o in intake.opportunities
    ]
    for o in intake.opportunities:
        if o.state != "MERGED":
            for m in o.members:
                listed.setdefault(m, []).append(o.number)
    for item in intake.feedback:
        if item.number not in listed:
            item.state, item.note = feedback_state(item, room)
            found.append(item)
    states = {o.number: o.state for o in intake.opportunities}
    titles = {i.number: (i.kind, i.title) for i in intake.feedback}
    for number, owners in sorted(listed.items()):
        live = [o for o in owners if states[o] in LIVE]
        if len(live) > 1:
            kind, title = titles.get(number, ("member", ""))
            shown = ", ".join(f"#{o}:{states[o].lower()}" for o in live)
            found.append(Item(number, kind, title, intake.thumbs.get(number, 0), state="OVERLAP", note=shown))
    found.sort(key=lambda r: row_order(r, room))
    return found


# -- goal plans (spec 028): which goals a plan is due for


GOAL_KINDS = ("goal", "measure")  # spec 105: a goal's kind in `product show --json`, or null
GOAL_ENDS = ("met", "dropped")  # spec 106: a goal's state in `product show --json`, or null


@dataclass(frozen=True)
class Goal:
    id: str  # G-<n>
    text: str
    kind: str | None = None  # spec 105: goal, measure, or None for neither form (or a shipmill before it)
    state: str | None = None  # spec 106: met, dropped, or None while open (or a shipmill before it)
    by: str | None = None  # spec 105: a goal's horizon as written, a date or a release; None otherwise
    past: bool | None = None  # spec 105: a date horizon has ended; None for a release or no horizon


@dataclass
class PlanRow:
    goal: str | None  # None for a plan whose marker names no goal
    state: str
    title: str  # the goal's text, or the plan issue's title
    note: str
    number: int | None = None  # the request issue for a requested plan, the plan issue for a plan's row
    kind: str = "goal"  # goal: a row per goal (PLAN_DUE, PLAN_WAITS); plan: a row per plan issue
    author: str | None = None  # a plan issue's opener, as --bot-login spells a login; None for a goal's row
    association: str | None = None  # the opener's author association (#1680); None for a goal's row
    # spec 096: an accepted plan's kept and dropped ids, in Work order, None on any other row;
    # on a PLAN_DUE row, dropped holds each item an earlier plan of the goal dropped instead
    kept: tuple[str, ...] | None = None
    dropped: tuple[Any, ...] | None = None
    # spec 097: on a goal's row after a finished plan with a trusted outcome, that plan's
    # number and the outcome's `Still missing:` items; None otherwise
    follows: int | None = None
    missing: tuple[str, ...] | None = None
    # spec 098: on a PLAN_HELD, PLAN_HOLD_MET, or a re-checked PLAN_OPEN row, the hold's
    # condition as written and when it was met (ISO 8601 UTC, None while not met); None otherwise
    hold: tuple[str, str | None] | None = None
    answer_by: str | None = None  # spec 106: a PLAN_OPEN or PLAN_OVERDUE row's answer date, YYYY-MM-DD


# Reads the direction's goals, in the direction's order
GoalsReader = Callable[[], list[Goal]]
# The room `triage_state.py --wip N` reports under the limit N
RoomReader = Callable[[int], int]


@dataclass(frozen=True)
class GoalReport:
    """What spec 027's report says of one goal: its measure's status this week and metrics.py's
    text for its value (None for no measure), the weeks in a row it was met, whether it is
    stalled, and the weeks in a row nothing served it"""

    status: str
    stalled: bool
    value_text: str | None = None
    met_weeks: int = 0
    weeks_unserved: int = 0

    @property
    def met(self) -> bool:
        return self.status == "met"


# Reads spec 027's report per goal, by goal id
ReportReader = Callable[[], dict[str, GoalReport]]


def once(read: ReportReader) -> ReportReader:
    """The reader that runs read the first time it is called and returns that report after, so
    the plan triggers and the goal-report lines read one report per run (S-110-1)"""
    cache: list[dict[str, GoalReport]] = []

    def cached() -> dict[str, GoalReport]:
        if not cache:
            cache.append(read())
        return cache[0]

    return cached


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
        if not isinstance(ident, str) or not GOAL_ID.fullmatch(ident) or not isinstance(text_, str):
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
                fail(f"shipmill product show failed with exit {proc.returncode}: {proc.stderr.strip()}")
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


def triage_room(repo: str, bot_login: str | None, command: Sequence[str] = TRIAGE_STATE) -> RoomReader:
    """The default room reader: `triage_state.py <repo> --wip N --json`'s last line"""

    def read(wip: int) -> int:
        cmd = [*command, repo, "--wip", str(wip), "--json"]
        cmd += ["--bot-login", bot_login] if bot_login else []
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=PLACE.cwd, env=PLACE.env)
        if proc.returncode not in (0, 1):  # 1 is "an issue needs action", not a failure
            fail(f"triage_state.py --wip failed with exit {proc.returncode}: {proc.stderr.strip()}")
        lines = proc.stdout.strip().splitlines()
        try:
            room = json.loads(lines[-1])["room"] if lines else None
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            fail(f"triage_state.py --wip --json printed no room line: {exc}")
        if not isinstance(room, int):
            fail(f"triage_state.py --wip --json printed no room line: {lines[-1:]!r}")
        return room

    return read


def parse_goal_report(text: str) -> dict[str, GoalReport]:
    """`retro.py gather --goals --json`'s report per goal (spec 027), strictly: each goal's id,
    its measure's status and value text, the weeks met in a row, whether it is stalled, and the
    weeks unserved. A report that can't be read exits 2 naming why, never read as "not stalled"
    (#1764) nor as "no data" (S-110-2)"""
    try:
        record = json.loads(text)
    except json.JSONDecodeError as exc:
        fail(f"retro.py gather --goals printed no JSON: {exc}")
    goals = record.get("goals") if isinstance(record, dict) else None
    if not isinstance(goals, dict):
        fail("retro.py gather --goals --json printed no `goals` report")
    if goals.get("direction") is not True:
        fail("retro.py gather --goals read no direction (docs/product.md) in the checkout --plans reads")
    listed = goals.get("goals")
    if not isinstance(listed, list):
        fail("retro.py gather --goals --json printed no `goals` list")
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
            or GOAL_ID.fullmatch(ident) is None
            or ident in found
            or not isinstance(stalled, bool)
            or not isinstance(met_weeks, int)
            or not isinstance(unserved, int)
            or not a_count(met_weeks)
            or not a_count(unserved)
        ):
            fail(f"retro.py gather --goals --json listed a goal it doesn't report as spec 027 says: {entry!r}")
        found[ident] = GoalReport(str(status), stalled, value_text, met_weeks, unserved)
    return found


def a_count(value: object) -> bool:
    """A non-negative int, a bool not among them"""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def retro_report(
    repo: str, bot_login: str | None, checkout: Path, script: Path | tuple[str, ...] = RETRO, stale: Path | None = None
) -> ReportReader:
    """The default report reader: `retro.py gather <repo> --goals --checkout <checkout> --json`,
    spec 027's report, with the --bot-login as --bot so the App's verdicts count (D-29); a gather
    that fails (a checkout without origin/HEAD, a gh failure) exits 2 naming it. With stale
    (--stale-report FILE, the gate's sweep, #2021), a good report is kept in that file and a
    failed gather reads the kept one, stale, naming its time on stderr; one that is missing,
    another repo's, unreadable, or older than STALE_REPORT_MAX exits 2 as before. script is the
    command, RETRO, or a script file run with this interpreter"""
    program = [sys.executable, str(script)] if isinstance(script, Path) else list(script)

    def read() -> dict[str, GoalReport]:
        cmd = [*program, "gather", repo, "--goals", "--checkout", str(checkout), "--json"]
        cmd += ["--bot", bot_login] if bot_login else []
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=PLACE.cwd, env=PLACE.env)
        if proc.returncode == 0:
            found = parse_goal_report(proc.stdout)
            if stale is not None:
                keep_report(stale, repo, dt.datetime.now(UTC), proc.stdout)
            return found
        error = f"retro.py gather --goals failed with exit {proc.returncode}: {proc.stderr.strip()}"
        kept = None if stale is None else kept_report(stale, repo, dt.datetime.now(UTC))
        if kept is None:
            fail(f"{error}; --plans reads spec 027's report from it")
        at, text = kept
        last = (proc.stderr.strip().splitlines() or [""])[-1][:300]
        sys.stderr.write(f"{STALE_PREFIX} retro.py gather --goals failed with exit {proc.returncode} ({last}); ")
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


def goal_ids(text: str) -> set[str]:
    return set(GOAL_ID.findall(text))


def serves(text: str) -> set[str]:
    """The goal ids every `Serves: G-n[, G-m]` in the text names"""
    return {g for m in SERVES.finditer(text) for g in goal_ids(m.group(1))}


def spec_serves(text: str) -> set[str]:
    """The goals a spec serves while its status is draft or approved: its serves: line, read
    from its header (the lines before the first `## ` heading)"""
    status: str | None = None
    named: set[str] = set()
    for line in text.splitlines():
        if line.startswith("## "):
            break
        found = SPEC_STATUS.match(line)
        if found and status is None:
            status = found.group(1)
            continue
        listed = SPEC_SERVES.match(line)
        if listed:
            named |= goal_ids(listed.group(1))
    return named if status in SERVING_STATUSES else set()


def plan_serves(body: str) -> set[str]:
    """The goals a pull request's `## Plan` names in its `Serves:` line"""
    named: set[str] = set()
    for _, level, heading, lines in PLANS.sections(body or ""):
        if level == 2 and heading == "Plan":
            for _, line in lines:
                field_ = PLAN_FIELD_SERVES.match(line)
                if field_:
                    named |= goal_ids(field_.group(1))
    return named


def plan_pair(issue: dict[str, Any]) -> plan_marks.Plan | None:
    """The plan pair a plan issue's body opens with (spec 160): its goal, revision and Work ids;
    None without a well-formed one"""
    return plan_marks.plan(issue.get("body") or "")


def plan_goal(issue: dict[str, Any]) -> str | None:
    """The goal a plan issue's plan pair names, None without the pair"""
    found = plan_pair(issue)
    return None if found is None else found.goal


def plan_rows(
    goals: list[Goal],
    *,
    open_issues: list[dict[str, Any]],
    opportunities: list[dict[str, Any]],
    plan_issues: list[dict[str, Any]],
    pulls: list[dict[str, Any]],
    specs: list[str],
    marker: str,
    bot_login: str | None,
    wip: int | None,
    room: RoomReader,
    maintainers: frozenset[str] = frozenset(),
    checked: set[str] | None = None,
    into: dict[str, tuple[int, dt.datetime]] | None = None,
    report: ReportReader | None = None,
) -> list[PlanRow]:
    """One PLAN_DUE or PLAN_WAITS row per goal a trigger holds for and no open plan has; a
    PLAN_DUE row's dropped lists the items the goal's earlier plans dropped (spec 096). After
    the goal's newest plan closed as completed with a trusted outcome, the row follows it (its
    note ends `; follows #P`, with the outcome's `Still missing:` items); without an outcome,
    that plan reads PLAN_DONE and no `no-work` row is read for its goal (spec 097). report is
    spec 027's report, read once and only when a goal reaches the `stalled` and `no-work`
    triggers: a goal it reads stalled reads `stalled`, and one whose measure it reads met reads
    no `no-work` (#1764); main always passes it, and without one neither is read"""
    listed = {g.id for g in goals}
    cut = dropped_items(plan_issues, frozenset(listed), marker, bot_login, maintainers)
    plans_of: dict[int, str] = {}  # each plan issue's goal
    newest = newest_plans(plan_issues)  # each goal's newest plan issue
    planned: set[str] = set()  # goals with an open plan issue
    opened: dict[str, dt.datetime] = {}  # spec 106: when each goal's newest open plan was opened
    for issue in plan_issues:
        ident = plan_goal(issue)
        if ident is None:
            continue
        plans_of[issue["number"]] = ident
        if issue["state"] == "OPEN":
            planned.add(ident)
            at = timestamp(issue["createdAt"])
            opened[ident] = max(opened.get(ident, at), at)
    # a replaced plan (spec 106) is neither declined nor answered: its goal's no-work trigger reads on
    declined = {
        g
        for g, i in newest.items()
        if i["state"] == "CLOSED" and i["stateReason"] == "NOT_PLANNED" and not replaced(i, bot_login)
    }
    finished: set[str] = set()  # goals whose newest plan reads PLAN_DONE `closed without an outcome`
    follows: dict[str, tuple[int, tuple[str, ...]]] = {}  # the plan a goal's next one follows, and what it left missing
    for ident, issue in newest.items():
        if issue["state"] != "CLOSED" or issue["stateReason"] != "COMPLETED":
            continue
        outcome = plan_outcome(issue, bot_login)
        if outcome is None:
            finished.add(ident)
        elif goal_check_holds(outcome.get("body") or ""):  # spec 106: the Met pull request waits
            finished.add(ident)
            if checked is not None:
                checked.add(ident)
        else:
            follows[ident] = (issue["number"], still_missing(outcome.get("body") or ""))

    def row(goal: Goal, state: str, note: str, number: int | None = None) -> PlanRow:
        dropped = cut.get(goal.id, ()) if state == "PLAN_DUE" else None  # spec 096: a PLAN_DUE row's alone
        if goal.id not in follows:
            return PlanRow(goal.id, state, goal.text, note, number, dropped=dropped)
        plan, missing = follows[goal.id]
        note = f"{note}; follows #{plan}"
        return PlanRow(goal.id, state, goal.text, note, number, dropped=dropped, follows=plan, missing=missing)

    served: set[str] = set()
    for text in specs:
        served |= spec_serves(text)
    for pull in pulls:
        served |= plan_serves(pull.get("body") or "")
    for opp in opportunities:
        if opp["state"] == "OPEN":
            served |= set(served_goals(opp.get("body") or ""))
    requests: dict[str, int] = {}
    for issue in open_issues:
        triage = trusted_triage(issue, marker, bot_login)  # D-16: a stranger's verdict serves nothing (#1384)
        read = None if triage is None else verdict_marks.read(triage["body"], verdict_marks.REPO)
        served |= set() if read is None else {goal.goal for goal in read.serves}
        item = filed_item(issue)
        here = (issue_repo(issue) or plan_marks.REPO).lower()  # the plan issues are this repo's
        ours = item is not None and item.plan.repo.lower() == here and item.plan.number in plans_of
        if item is not None and ours and PLANS.trusted(issue, bot_login):
            served.add(plans_of[item.plan.number])
        if PLAN_LABEL not in labels(issue) or is_plan(issue, bot_login):
            continue
        if str(issue.get("authorAssociation") or "NONE") not in PLANS.TRUSTED:
            continue  # D-16: only the maintainer's side requests a plan
        named = goal_ids(issue.get("title") or "")
        if len(named) == 1 and named <= listed:
            (ident,) = named
            asked_at = timestamp(issue["createdAt"]) if issue.get("createdAt") else None
            if ident in opened and (asked_at is None or asked_at <= opened[ident]):
                continue  # S-106-10: a plan opened since the request answers it
            requests[ident] = min(requests.get(ident, issue["number"]), issue["number"])

    found: list[PlanRow] = []
    left: int | None = None  # the room under --wip, read once and only when a goal waits on it
    reports: dict[str, GoalReport] | None = None  # spec 027's report, read once and only when needed
    for goal in goals:
        if goal.state is not None:  # S-106-3: a met or dropped goal reads no trigger, a request's either
            continue
        if goal.id in requests:  # S-106-10: with or without an open plan, which the new one replaces
            number = requests[goal.id]
            found.append(row(goal, "PLAN_DUE", f"requested in #{number}", number))
            continue
        accepted = (into or {}).get(goal.id)
        latest = newest.get(goal.id)  # its newest plan in any state: a declined one answered it too
        if accepted is not None and (latest is None or accepted[1] > timestamp(latest["createdAt"])):
            found.append(row(goal, "PLAN_DUE", f"opportunity #{accepted[0]} accepted", accepted[0]))  # S-106-22
            continue
        if goal.id in planned:
            continue
        if goal.kind == "measure":  # spec 105: a standing measure is planned only on request
            continue
        reading = GoalReport("no measure", stalled=False)
        if report is not None:  # spec 027's report (#1764): a goal it leaves out can't be read
            reports = report() if reports is None else reports
            if goal.id not in reports:
                fail(f"retro.py gather --goals reported no {goal.id}, a goal the direction lists")
            reading = reports[goal.id]
        if reading.stalled:  # spec 028: a stalled goal is planned again, after a decline too
            trigger = "stalled"
        elif goal.id in served or goal.id in declined or goal.id in finished or reading.met:
            continue  # the outcome comes first, and a goal spec 027 reports met needs no work (spec 028)
        else:
            trigger = "no-work"
        if wip is not None:
            left = room(wip) if left is None else left
            if left <= 0:
                found.append(row(goal, "PLAN_WAITS", f"{trigger}; waits for room"))
                continue
        found.append(row(goal, "PLAN_DUE", trigger))
    found.sort(key=lambda r: PLAN_ORDER.index(r.state))
    return found


def dropped_items(
    plan_issues: list[dict[str, Any]],
    goals: frozenset[str],
    marker: str,
    bot_login: str | None,
    maintainers: frozenset[str],
) -> dict[str, tuple[dict[str, Any], ...]]:
    """Each goal's items its plans dropped (spec 096): from every plan issue of the goal, open or
    closed as completed, whose newest answer is a partial accept, each as {plan, id, text}, the
    text from that plan's body, by plan number and then in Work order. A plan closed as not
    planned adds none: its decline already holds"""
    found: dict[str, list[dict[str, Any]]] = {}
    for issue in sorted(plan_issues, key=lambda i: int(i["number"])):
        if not is_plan(issue, bot_login) or (issue["state"] == "CLOSED" and issue["stateReason"] != "COMPLETED"):
            continue
        pair = plan_pair(issue)
        if pair is None or pair.goal not in goals:
            continue
        answer = plan_answer(issue, bot_login, marker, maintainers)
        if answer is None or answer.kind != "accept" or edited_after(issue, answer):
            continue
        reading = accept_of(answer, pair.work)
        if isinstance(reading, str) or not reading.dropped:
            continue
        # the dropped items' words, which the session reads to propose none of them again: the
        # Work section's text, as a writer reads it (spec 160 section 4)
        plan, _ = PLANS.parse(issue.get("body") or "", None)
        texts = {} if plan is None else {item.id: item.text for item in plan.items}
        for ident in reading.dropped:
            found.setdefault(pair.goal, []).append({"plan": issue["number"], "id": ident, "text": texts.get(ident, "")})
    return {goal: tuple(items) for goal, items in found.items()}


def newest_plans(plan_issues: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each goal's newest plan issue: the highest number whose first-line marker names it"""
    newest: dict[str, dict[str, Any]] = {}
    for issue in plan_issues:
        goal = plan_goal(issue)
        if goal is not None and (goal not in newest or issue["number"] > newest[goal]["number"]):
            newest[goal] = issue
    return newest


def plan_outcome(issue: dict[str, Any], bot_login: str | None) -> dict[str, Any] | None:
    """A closed plan's newest outcome comment (spec 097): the --bot-login opened it with the
    plan-outcome pair (spec 160), and posted it at or after the plan's last close; anyone
    else's counts for nothing. None without one"""
    if not issue.get("closedAt"):
        return None
    closed = timestamp(issue["closedAt"])
    found: dict[str, Any] | None = None
    for comment in issue["comments"]["nodes"]:
        if not by_login(comment, bot_login) or plan_marks.outcome(comment.get("body") or "") is None:
            continue
        at = timestamp(comment["createdAt"])
        if at >= closed and (found is None or at >= timestamp(found["createdAt"])):
            found = comment
    return found


GOAL_CHECK = re.compile(r"^Goal check:[ \t]*holds\b", re.IGNORECASE | re.MULTILINE)


REPLACED_MARKER = re.compile(r"^<!-- shipmill:plan-replaced #([1-9][0-9]*) -->$")


def by_login(node: dict[str, Any], bot_login: str | None) -> bool:
    """Whether the --bot-login wrote a comment or opened an issue"""
    return bot_login is not None and PLANS.login(node.get("author")).lower() == bot_login.lower()


def replaced(issue: dict[str, Any], bot_login: str | None) -> bool:
    """spec 106: a plan the App closed for a newer one: a comment the --bot-login opened with
    the plan-replaced pair (spec 160, `plan-replaced by=#<new>`); anyone else's counts for nothing"""
    return any(
        by_login(c, bot_login) and plan_marks.replaced(c.get("body") or "") is not None
        for c in (issue.get("comments") or {}).get("nodes") or []
    )


def goal_check_holds(body: str) -> bool:
    """spec 106: a finished plan's trusted outcome says its goal's check holds (its pair's
    `goal_check=holds`); the goal reads planned, and no plan is proposed for it, until the
    maintainer merges the goal met"""
    found = plan_marks.outcome(body)
    return found is not None and found.holds


def still_missing(body: str) -> tuple[str, ...]:
    """The list items under an outcome's `Still missing:` line, in order; none for `- nothing`"""
    lines = body.splitlines()
    for index, line in enumerate(lines):
        if line.strip() != STILL_MISSING:
            continue
        items: list[str] = []
        for rest in lines[index + 1 :]:
            text = rest.strip()
            if text.startswith("- "):
                items.append(text[2:].strip())
            elif text or items:
                break
        return () if [i.casefold() for i in items] == [NOTHING] else tuple(items)
    return ()


# -- goal plans (spec 028): where each plan issue stands


def is_plan(issue: dict[str, Any], bot_login: str | None) -> bool:
    """A goal-plan issue meant as a plan: its body opens with the plan pair (spec 160), or the
    --bot-login opened it. Any other goal-plan issue is a request"""
    if PLAN_LABEL not in labels(issue):
        return False
    return plan_pair(issue) is not None or by_login(issue, bot_login)


@dataclass(frozen=True)
class Answer:
    """A plan's answer: its kind, accept, decline, hold (spec 098) or edit, and its time. A keyed
    answer (spec 160) was read from a relay's keys or a person's reading: works and excepted
    (an accept's), the hold's one condition (until, item or release), and reason (a decline's or
    an edit's) say it, and body is its line, for its notes alone. A prose answer, a person's
    comment no reading covers yet, is read from body's first line: an accept starting with the
    word, clear or not (read_accept), a hold starting `hold until`, well-formed or not
    (read_hold)"""

    kind: str
    at: dt.datetime
    body: str
    keyed: bool = False
    works: tuple[str, ...] = ()
    excepted: tuple[str, ...] = ()
    until: dt.date | None = None
    item: model.ItemRef | None = None
    release: bool = False
    reason: str | None = None


PLAN_ANSWERS = ("accept", "decline", "hold", "edit")  # a relay's or a reading's answer= that answers a plan


def keyed_line(kind: str, works: tuple[str, ...], excepted: tuple[str, ...], hold: str, reason: str | None) -> str:
    """A keyed answer's line, as `shipmill goal-plan answer` spells it (question_family.Relay.line)"""
    match kind:
        case "accept":
            if works:
                return f"accept {', '.join(works)}"
            return f"accept except {', '.join(excepted)}" if excepted else "accept"
        case "decline":
            return f"decline: {reason}" if reason else "decline"
        case "hold":
            return f"hold until {hold}" if hold else "hold"
        case _:
            return reason or kind


def relay_answer(relay: question_family.Relay, at: dt.datetime) -> Answer | None:
    """A relayed plan answer from its relay's keys (spec 160 section 2), never from its line: a
    send-back is answer=edit whatever its reason says (#2982's F-2). None for a relay that
    answers no plan, or that also carries a question's option or a refusal (a needs-decision
    relay's keys, never a plan answer's)"""
    if relay.answer not in PLAN_ANSWERS or relay.option is not None or relay.refused is not None:
        return None
    hold = ""
    if relay.until is not None:
        hold = relay.until.isoformat()
    elif relay.item is not None:
        hold = relay.item.shown(relay.repo)
    elif relay.release:
        hold = HOLD_RELEASE
    line = keyed_line(relay.answer, relay.works, relay.excepted, hold, relay.reason)
    return Answer(
        relay.answer,
        at,
        line,
        True,
        relay.works,
        relay.excepted,
        relay.until,
        relay.item,
        relay.release,
        relay.reason,
    )


def _words(reading: model.Marker, key: str) -> tuple[str, ...]:
    value = reading.values.get(key, ())
    return tuple(str(one) for one in (value if isinstance(value, tuple) else (value,)))


def reading_answer(reading: model.Marker, at: dt.datetime, repo: str) -> Answer | None:
    """A person's plan answer from its reading's keys (spec 160 section 3), its `item` an item of
    repo; None for a reading with no plan answer (an answer date alone, or nothing a reader acts
    on), and for one bound to a question (`question=`): a plan carries none, so it answers
    another"""
    if "question" in reading.values:
        return None
    kind = reading.values.get("answer")
    word = None if kind is None else str(kind)
    if word not in PLAN_ANSWERS:
        return None
    until, item = reading.values.get("until"), reading.values.get("item")
    reason = reading.values.get("reason")
    hold = ""
    if isinstance(until, dt.date):
        hold = until.isoformat()
    elif isinstance(item, model.ItemRef):
        hold = item.shown(repo)
    elif reading.values.get("release") is True:
        hold = HOLD_RELEASE
    works, excepted = _words(reading, "works"), _words(reading, "except")
    said = None if reason is None else str(reason)
    return Answer(
        str(word),
        at,
        keyed_line(str(word), works, excepted, hold, said),
        True,
        works,
        excepted,
        until if isinstance(until, dt.date) else None,
        item if isinstance(item, model.ItemRef) else None,
        reading.values.get("release") is True,
        said,
    )


def readings_of(issue: dict[str, Any], bot_login: str | None) -> dict[int, model.Marker]:
    """Spec 160 section 3: each comment's reading, by its databaseId: the `read` marker of a
    readings comment by the --bot-login (or a trusted author, where shipmill writes as a person)
    bound to the comment's edited time (`model.bound`). Where the App is set (a --bot-login
    `<slug>[bot]`), the App's readings alone count (S-160-6). A comment read without its
    databaseId has none, and is read as prose"""
    nodes = [c for c in (issue.get("comments") or {}).get("nodes") or [] if isinstance(c.get("databaseId"), int)]
    if not nodes:
        return {}
    repo = issue_repo(issue) or plan_marks.REPO
    texts = [readings.text_of(node, node["databaseId"]) for node in nodes]
    app = bot_login if bot_login is not None and bot_login.endswith("[bot]") else None
    facts = readings.facts(texts, repo, app, bot_login)
    marks = model.read_marks(facts)
    if not marks:
        return {}
    found: dict[int, model.Marker] = {}
    for text in facts:
        bound = model.bound(text, marks)
        if bound is not None and text.of.id is not None:
            found[text.of.id] = bound
    return found


def answerer(comment: dict[str, Any], bot_login: str | None, marker: str) -> bool:
    """D-16: an OWNER, MEMBER, or COLLABORATOR other than the --bot-login; a triage comment
    or a shipmill-marked comment is a session's own, never an answer"""
    if str(comment.get("authorAssociation") or "NONE") not in PLANS.TRUSTED:
        return False
    if bot_login is not None and PLANS.login(comment.get("author")).lower() == bot_login.lower():
        return False
    body = comment.get("body") or ""
    return own_text(body, marker)


def own_text(body: str, marker: str) -> bool:
    """Not a session's own text: no triage comment, no needs-decision question, decided comment
    or withdrawn question, no text opening with a plan kind's pair (each opening with its visible
    line since spec 160), no readings comment or reading (a `readings` or `read` pair opening it,
    spec 160 section 3), and no first line opening a shipmill marker"""
    if verdict_marks.is_verdict(body):
        return False
    opening = marker_text.opening(body, plan_marks.REPO)
    if any(isinstance(m, model.Marker) and m.kind in (model.READINGS_KIND, model.READ_KIND) for m in opening):
        return False
    if question_family.is_question(body) or question_family.is_decided(body) or question_family.withdrawn(body):
        return False
    if plan_marks.opens(body):
        return False
    return not PLANS.first_line(body).startswith(SHIPMILL_MARKER)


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


def relayed_answer(
    comment: dict[str, Any], bot_login: str | None, marker: str, maintainers: frozenset[str], repo: str | None = None
) -> str | None:
    """D-68, spec 160 section 2: the answer a maintainer gave in a session, from a comment by the
    --bot-login that opens with a relay marker whose `by` is a maintainer: the answer line its
    `answer` and the keys beside it give (question_family.Relay.line), its `item` read in repo,
    the item's. None for any other comment, for a relay naming anyone else, and for one with no
    answer"""
    found = relay_of(comment, bot_login, repo)
    if found is None or found.by.lower() not in maintainers:
        return None
    answer = found.line
    return answer if answer and own_text(answer, marker) else None


def plan_answer(
    issue: dict[str, Any], bot_login: str | None, marker: str, maintainers: frozenset[str] = frozenset()
) -> Answer | None:
    """The newest trusted answer newer than the plan's newest revision: the opening body, or
    the newest comment the --bot-login opened with a plan-revised pair whose rev is higher than
    the revision before it. Anyone else's revises nothing, and, starting with a shipmill marker,
    is no answer either. A relay by the --bot-login naming one of maintainers is the answer its
    keys carry (D-68, relay_answer); a person's comment is its reading's answer when one is
    bound to it (reading_answer), else its first line, read as prose until part 3e. None while
    there is none"""
    since = timestamp(issue["createdAt"])
    rev = 0
    found: Answer | None = None
    repo = issue_repo(issue)
    bound = readings_of(issue, bot_login)
    for comment in sorted(issue["comments"]["nodes"], key=lambda c: timestamp(c["createdAt"])):
        body = comment.get("body") or ""
        at = timestamp(comment["createdAt"])
        revised = plan_marks.revised(body) if by_login(comment, bot_login) else None
        if revised is not None:
            if revised > rev and at >= since:
                rev, since, found = revised, at, None
            continue
        if at <= since:
            continue
        answer = person_answer(comment, at, bot_login, marker, maintainers, repo, bound)
        if answer is not None and (found is None or at >= found.at):
            found = answer
    return found


def person_answer(
    comment: dict[str, Any],
    at: dt.datetime,
    bot_login: str | None,
    marker: str,
    maintainers: frozenset[str],
    repo: str | None,
    bound: Mapping[int, model.Marker],
) -> Answer | None:
    """A comment's plan answer, None for none: a relay's keys (relay_of naming one of
    maintainers), a trusted person's reading, or, with no reading bound to it yet, its first
    line, an `answer by` line answering nothing (spec 106)"""
    relay = relay_of(comment, bot_login, repo)
    if relay is not None:
        return relay_answer(relay, at) if relay.by.lower() in maintainers else None
    if not answerer(comment, bot_login, marker):
        return None
    reading = bound.get(comment["databaseId"]) if isinstance(comment.get("databaseId"), int) else None
    if reading is not None:
        return reading_answer(reading, at, repo or plan_marks.REPO)
    body = comment.get("body") or ""
    first = PLANS.first_line(body)
    if ANSWER_BY.match(first):
        return None
    return Answer(answer_kind(first), at, body)


def answer_kind(first: str) -> str:
    """An answer's kind from its first line: accept, decline, hold (spec 098), or edit"""
    if ACCEPT_WORD.match(first):
        return "accept"
    if DECLINE.match(first):
        return "decline"
    return "hold" if HOLD.match(first) else "edit"


@dataclass(frozen=True)
class Hold:
    """A well-formed hold (spec 098): its condition as written, the comment's time, and the
    one condition it names: a date, an item (owner, name, number; owner and name empty for
    `#N`, this repository), or a release"""

    until: str
    at: dt.datetime
    date: dt.date | None = None
    item: tuple[str, str, int] | None = None


def read_hold(answer: Answer) -> Hold | None:
    """A hold answer's condition: a keyed answer's one key (until, item or release, spec 160),
    or a prose answer's `hold until <YYYY-MM-DD | #N | owner/repo#N | release>`, any case, an
    optional final period; None when there is not exactly one of them"""
    if answer.keyed:
        if sum((answer.until is not None, answer.item is not None, answer.release)) != 1:
            return None  # spec 160: a keyed hold names exactly one of until, item and release
        if answer.until is not None:
            return Hold(answer.until.isoformat(), answer.at, date=answer.until)
        if answer.item is not None:  # its line shows it as #N in the plan's repo, owner/name#N in another
            shown = answer.body.removeprefix("hold until ")
            owner, _, name = ("", "", "") if shown.startswith("#") else answer.item.repo.partition("/")
            return Hold(shown, answer.at, item=(owner, name, answer.item.number))
        return Hold(HOLD_RELEASE, answer.at) if answer.release else None
    first = PLANS.first_line(answer.body)
    rest = HOLD.sub("", first, count=1).strip()
    if rest.endswith("."):
        rest = rest[:-1].rstrip()
    if rest.lower() == HOLD_RELEASE:
        return Hold(rest, answer.at)
    if HOLD_DATE.match(rest):
        try:
            day = dt.date.fromisoformat(rest)
        except ValueError:
            return None
        return Hold(rest, answer.at, date=day)
    ref = EXISTING_REF.match(rest)
    if ref is not None:
        return Hold(rest, answer.at, item=(ref.group(1) or "", ref.group(2) or "", int(ref.group(3))))
    return None


@dataclass(frozen=True)
class HoldMet:
    """How a hold's condition reads: met at a time (None while not), what met it as a note
    names it, or unreadable (an item GitHub answers null for)"""

    at: dt.datetime | None
    what: str = ""
    unreadable: bool = False


# Reads whether a hold's condition is met
HoldReader = Callable[[Hold], HoldMet]


def utc(moment: dt.datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def gh_holds(repo: str, run: Runner, now: dt.datetime, stable: re.Pattern[str] = STABLE) -> HoldReader:
    """The default hold reader (spec 098): a date from now; an item with one GraphQL read, an
    item or repository GitHub answers null for unreadable; a release from the newest tags, read
    once a run, as triage_state.py reads a stable tag's time"""
    owner, name = split_repo(repo)
    tags: list[tuple[dt.datetime, str]] = []
    read_tags = False

    def read(hold: Hold) -> HoldMet:
        nonlocal read_tags
        if hold.date is not None:
            midnight = dt.datetime(hold.date.year, hold.date.month, hold.date.day, tzinfo=UTC)
            return HoldMet(midnight if now >= midnight else None, hold.until)
        if hold.item is not None:
            item_owner, item_name, number = hold.item
            item_owner, item_name = (item_owner, item_name) if item_owner else (owner, name)
            response = run(HELD_ITEM, {"owner": item_owner, "name": item_name, "number": number})
            errors = response.get("errors") or []
            if errors and not unreadable(errors):
                fail(f"GitHub GraphQL errors: {json.dumps(errors)}")
            node = ((response.get("data") or {}).get("repository") or {}).get("issueOrPullRequest")
            if node is None:
                return HoldMet(None, hold.until, unreadable=True)
            if node.get("state") == "OPEN":
                return HoldMet(None, f"{hold.until} closed")
            closed = node.get("closedAt")
            if not closed:
                fail(f"{item_owner}/{item_name}#{number} is {node.get('state')!r} with no closedAt")
            return HoldMet(timestamp(str(closed)), f"{hold.until} closed")
        if not read_tags:
            data = repository(run, TAGS, {"owner": owner, "name": name})
            for tag in data["tags"]["nodes"]:
                target = tag.get("target") or {}
                date = (target.get("tagger") or {}).get("date") or target.get("committedDate")
                if date and stable.match(tag["name"]):
                    tags.append((timestamp(date), tag["name"]))
            read_tags = True
        after = sorted(t for t in tags if t[0] > hold.at)
        return HoldMet(after[0][0], after[0][1]) if after else HoldMet(None, "")

    return read


def rechecked(issue: dict[str, Any], bot_login: str | None, hold: Hold, met: dt.datetime) -> bool:
    """A comment the --bot-login opened with the plan-recheck pair (spec 160), newer than the
    hold's met_at and than the hold itself (spec 098); anyone else's counts for nothing"""
    for comment in issue["comments"]["nodes"]:
        at = timestamp(comment["createdAt"])
        if by_login(comment, bot_login) and plan_marks.recheck(comment.get("body") or "") and at > met and at > hold.at:
            return True
    return False


def revision_at(issue: dict[str, Any], bot_login: str | None) -> dt.datetime:
    """When the plan's newest revision was written: its opening, or the newest comment the
    --bot-login opened with a plan-revised pair whose rev is higher than the revision before it,
    as plan_answer reads it"""
    since, rev = timestamp(issue["createdAt"]), 0
    for comment in sorted(issue["comments"]["nodes"], key=lambda c: timestamp(c["createdAt"])):
        revised = plan_marks.revised(comment.get("body") or "") if by_login(comment, bot_login) else None
        at = timestamp(comment["createdAt"])
        if revised is not None and revised > rev and at >= since:
            rev, since = revised, at
    return since


def recheck_at(issue: dict[str, Any], bot_login: str | None, met: dt.datetime) -> dt.datetime | None:
    """The time of the --bot-login's newest plan-recheck comment after the hold was met (spec
    098), from which a re-checked plan's answer date counts (spec 106); None without one"""
    times = [
        timestamp(c["createdAt"])
        for c in issue["comments"]["nodes"]
        if by_login(c, bot_login) and plan_marks.recheck(c.get("body") or "") and timestamp(c["createdAt"]) > met
    ]
    return max(times) if times else None


def answer_date(
    issue: dict[str, Any], since: dt.datetime, bot_login: str | None, marker: str, maintainers: frozenset[str]
) -> dt.date:
    """S-106-7: a plan's answer date, ANSWER_DAYS days after since (its newest revision, or its
    re-check), unless a trusted person's reply newer than since sets another (an OWNER, MEMBER,
    or COLLABORATOR other than the --bot-login): its reading's `answer_by` (spec 160 section 3),
    or, with no reading bound to it yet, its first line `answer by YYYY-MM-DD`; the newest such
    reply counts, and an invalid date in it is no date set. A relay carries no answer date
    (spec 160 section 2), so none sets one"""
    found: tuple[dt.datetime, dt.date] | None = None
    bound = readings_of(issue, bot_login)
    for comment in issue["comments"]["nodes"]:
        at = timestamp(comment["createdAt"])
        if at <= since or not answerer(comment, bot_login, marker):
            continue
        reading = bound.get(comment["databaseId"]) if isinstance(comment.get("databaseId"), int) else None
        day: dt.date | None = None
        if reading is not None:
            said = reading.values.get("answer_by")
            day = said if isinstance(said, dt.date) else None
        else:
            written = ANSWER_BY.match(PLANS.first_line(comment.get("body") or ""))
            if written is not None:
                try:
                    day = dt.date.fromisoformat(written.group(1))
                except ValueError:
                    day = None
        if day is not None and (found is None or at >= found[0]):
            found = (at, day)
    return found[1] if found is not None else (since + dt.timedelta(days=ANSWER_DAYS)).date()


def dated(
    row: PlanRow,
    issue: dict[str, Any],
    now: dt.datetime,
    bot_login: str | None,
    marker: str,
    maintainers: frozenset[str],
) -> PlanRow:
    """S-106-7, S-106-8: a PLAN_OPEN row with its answer date, its note ending `answer by
    <date>`, and PLAN_OVERDUE in its place once that date has ended in UTC. A re-checked plan's
    seven days count from its re-check, and one edited after its accept from that edit when it
    is newer than its revision (#2100), so a plan is never overdue the moment it re-opens; a
    held plan (PLAN_HELD, PLAN_HOLD_MET) has none"""
    if row.state != "PLAN_OPEN":
        return row
    since = revision_at(issue, bot_login)
    if row.hold is not None and row.hold[1] is not None:  # spec 098: re-checked after its hold was met
        since = recheck_at(issue, bot_login, timestamp(row.hold[1])) or since
    if row.note == EDITED_AFTER_ACCEPT:
        since = max(since, timestamp(issue["lastEditedAt"]))
    day = answer_date(issue, since, bot_login, marker, maintainers)
    note = "; ".join(part for part in (row.note, f"answer by {day.isoformat()}") if part)
    state = "PLAN_OVERDUE" if now.astimezone(UTC).date() > day else "PLAN_OPEN"
    return replace(row, state=state, note=note, answer_by=day.isoformat())


def held_row(
    issue: dict[str, Any], answer: Answer, bot_login: str | None, holds: HoldReader
) -> tuple[str, str, tuple[str, str | None] | None]:
    """A plan whose answer is a hold (spec 098): (state, note, the --json hold)"""
    hold = read_hold(answer)
    if hold is None:
        return "PLAN_OPEN", f"hold not read: {PLANS.first_line(answer.body)}", None
    met = holds(hold)
    if met.unreadable:
        return "PLAN_OPEN", f"hold not read: {hold.until} can't be read", None
    if met.at is None:
        return "PLAN_HELD", f"until {hold.until}", (hold.until, None)
    if rechecked(issue, bot_login, hold, met.at):
        return "PLAN_OPEN", f"hold met: {met.what}", (hold.until, utc(met.at))
    return "PLAN_HOLD_MET", f"hold met: {met.what}; re-check due", (hold.until, utc(met.at))


def decline_text(answer: Answer) -> str:
    """A decline's reason: a keyed answer's `reason`, else the rest of the comment after
    `decline`, its first line with text"""
    if answer.keyed:
        return answer.reason or ""
    rest = DECLINE.sub("", answer.body.strip(), count=1).lstrip(" \t:.,;-—–")
    lines = [line.strip() for line in rest.splitlines() if line.strip()]
    return lines[0] if lines else ""


@dataclass(frozen=True)
class Accept:
    """What an accept keeps and drops, each in Work order (spec 096)"""

    kept: tuple[str, ...]
    dropped: tuple[str, ...]


def read_accept(first: str, ids: tuple[str, ...]) -> Accept | str:
    """An accept's first line read against the Work ids of the body it was given on: `accept`,
    `accept W-1, W-3`, or `accept except W-2` (any case, ids separated by commas, spaces, or
    both, an optional final period); for an unclear accept, the rule it breaks"""
    rest = ACCEPT_WORD.sub("", first.strip(), count=1).strip()
    if rest.endswith("."):
        rest = rest[:-1].rstrip()
    if not rest:
        return Accept(ids, ())
    tokens = [t for t in ID_SEPARATORS.split(rest) if t]
    excepting = bool(tokens) and tokens[0].lower() == EXCEPT_WORD
    named: list[str] = []
    for token in tokens[1:] if excepting else tokens:
        if token.lower() == EXCEPT_WORD:
            return "words past the ids" if excepting else "both a kept and a dropped list"
        if not ID_SHAPE.match(token):
            return "words past the ids"
        ident = "W-" + token[2:]
        if ident not in ids:
            return f"{ident} is not in the plan"
        if ident in named:
            return f"{ident} is named twice"
        named.append(ident)
    if not named:
        return "no item named"
    kept = tuple(i for i in ids if (i in named) != excepting)
    if not kept:
        return "drops every item"
    return Accept(kept, tuple(i for i in ids if i not in kept))


def accept_of(answer: Answer, ids: tuple[str, ...]) -> Accept | str:
    """An accept read against the plan pair's Work ids: a keyed accept's works (kept) or except
    (dropped), neither keeping all (spec 160), each checked as read_accept checks a prose one;
    a prose accept's first line by read_accept. For an unclear accept, the rule it breaks"""
    if not answer.keyed:
        return read_accept(PLANS.first_line(answer.body), ids)
    if answer.works and answer.excepted:
        return "both a kept and a dropped list"
    named = answer.works or answer.excepted
    if not named:
        return Accept(ids, ())
    for ident in named:
        if ident not in ids:
            return f"{ident} is not in the plan"
    kept = tuple(i for i in ids if (i in named) != bool(answer.excepted))
    if not kept:
        return "drops every item"
    return Accept(kept, tuple(i for i in ids if i not in kept))


EDITED_AFTER_ACCEPT = "edited after accept"  # an accepted plan's note once its body was edited after


def edited_after(issue: dict[str, Any], answer: Answer) -> bool:
    """The body was edited after the answer: an accept read against it reads nothing (spec 028)"""
    edited = issue.get("lastEditedAt")
    return bool(edited) and timestamp(str(edited)) > answer.at


def unclear_asked(issue: dict[str, Any], bot_login: str | None, answer: Answer) -> bool:
    """A needs-decision question by the --bot-login, newer than the unclear accept: the session
    asked, and the plan waits again (spec 096)"""
    if bot_login is None:
        return False
    for comment in issue["comments"]["nodes"]:
        by_bot = PLANS.login(comment.get("author")).lower() == bot_login.lower()
        asked = question_family.is_question(comment.get("body") or "")
        if by_bot and asked and timestamp(comment["createdAt"]) > answer.at:
            return True
    return False


def complete_plan_comments(run: Runner, owner: str, name: str, issue: dict[str, Any]) -> None:
    """Page a plan issue's comments back to its first: an answer is read against every revision"""
    comments = issue["comments"]
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"]:
        cursor = comments["pageInfo"]["startCursor"]
        if not cursor or cursor in seen:
            fail(f"GitHub reported more comments on #{issue['number']}, but the page cursor did not advance")
        seen.add(cursor)
        variables: Variables = {"owner": owner, "name": name, "number": issue["number"], "cursor": cursor}
        page = (repository(run, OLDER_PLAN_COMMENTS, variables).get("issue") or {}).get("comments")
        if page is None:
            fail(f"issue #{issue['number']} vanished while paging its comments")
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = page["pageInfo"]


# Where an accepted plan's filing stands, given the plan issue and the Work ids its accept kept,
# in Work order: (PLAN_ACCEPTED, PLAN_FILED, or PLAN_DONE, the note)
FilingReader = Callable[[dict[str, Any], tuple[str, ...]], tuple[str, str]]


def plan_state(
    issue: dict[str, Any],
    *,
    marker: str,
    bot_login: str | None,
    filing: FilingReader,
    maintainers: frozenset[str] = frozenset(),
    newest: bool = False,
    holds: HoldReader | None = None,
) -> PlanRow | None:
    """A plan issue's row; None for a plan closed but not as not planned, save its goal's
    newest plan closed as completed with no trusted outcome after its last close, which reads
    PLAN_DONE (spec 097), and for an open plan with no well-formed plan pair (spec 160: its
    goal, revision and Work ids come from the pair alone, and a malformed one is the triage
    read's MARKER_MALFORMED). A hold answer reads by holds (spec 098). goals is unread: a plan's
    goal is checked against the direction when its body is (plans.py check)"""
    goal = plan_goal(issue)
    title = issue.get("title") or ""
    number = issue["number"]
    if issue["state"] == "CLOSED":
        if issue["stateReason"] == "COMPLETED" and newest and plan_outcome(issue, bot_login) is None:
            return PlanRow(goal, "PLAN_DONE", title, "closed without an outcome", number, "plan")
        if issue["stateReason"] != "NOT_PLANNED" or replaced(issue, bot_login):
            return None  # a replaced plan is no decline (spec 106)
        answer = plan_answer(issue, bot_login, marker, maintainers)
        reason = decline_text(answer) if answer is not None and answer.kind == "decline" else ""
        reason = reason or decline_reason(issue, marker, bot_login) or "closed as not planned with no reason"
        return PlanRow(goal, "PLAN_DECLINED", title, reason, number, "plan")
    plan = plan_pair(issue)
    if plan is None:
        return None
    answer = plan_answer(issue, bot_login, marker, maintainers)
    if answer is None:
        return PlanRow(goal, "PLAN_OPEN", title, "", number, "plan")
    if answer.kind == "hold":
        if holds is None:
            fail(f"plan #{number} is held, and no hold reader was given")
        state, note, hold = held_row(issue, answer, bot_login, holds)
        return PlanRow(goal, state, title, note, number, "plan", hold=hold)
    if answer.kind != "accept":
        return PlanRow(goal, "PLAN_ANSWERED", title, answer.kind, number, "plan")
    if edited_after(issue, answer):
        return PlanRow(goal, "PLAN_OPEN", title, EDITED_AFTER_ACCEPT, number, "plan")
    reading = accept_of(answer, plan.work)
    if isinstance(reading, str):
        if unclear_asked(issue, bot_login, answer):
            return PlanRow(goal, "PLAN_OPEN", title, "unclear accept asked", number, "plan")
        return PlanRow(goal, "PLAN_ANSWERED", title, f"unclear accept: {reading}", number, "plan")
    state, note = filing(issue, reading.kept)  # the filing reader looks at the kept items alone
    if reading.dropped:
        note = "; ".join(part for part in (note, f"dropped: {', '.join(reading.dropped)}") if part)
    return PlanRow(goal, state, title, note, number, "plan", kept=reading.kept, dropped=reading.dropped)


def plan_issue_rows(
    plan_issues: list[dict[str, Any]],
    *,
    marker: str,
    bot_login: str | None,
    filing: FilingReader,
    maintainers: frozenset[str] = frozenset(),
    holds: HoldReader | None = None,
    now: dt.datetime | None = None,
    plan_reads: int = 1,
) -> list[PlanRow]:
    """Each plan issue's row, in plan_issues' order. With plan_reads above 1 (#1995), the
    accepted plans' filing reads start at once, up to plan_reads beside each other, and the
    rows are still built one after another, each taking its plan's read (filings_ahead)"""
    newest = {issue["number"] for issue in newest_plans(plan_issues).values()}
    ahead = (
        filings_ahead(plan_issues, newest, marker=marker, bot_login=bot_login, maintainers=maintainers)
        if plan_reads > 1
        else []
    )

    def rows_read(reader: FilingReader) -> list[PlanRow]:
        return plan_rows_read(
            plan_issues,
            newest,
            marker=marker,
            bot_login=bot_login,
            filing=reader,
            maintainers=maintainers,
            holds=holds,
            now=now,
        )

    if len(ahead) < 2:
        return rows_read(filing)
    pool = thread_output.Pool(max_workers=min(plan_reads, len(ahead)))  # its workers write into the run's capture
    try:
        return rows_read(Prefiled(filing, ahead, pool))
    finally:  # a failed run's reads still running finish unseen; those not started never start
        pool.shutdown(wait=True, cancel_futures=True)


# #1995: the most accepted plans whose filing is read at once: a handful, as each makes up to
# three reads one after another, and GitHub's secondary rate limit counts concurrent requests
PLAN_READS = 4


class _AtFiling(Exception):
    """filings_ahead's stop at a plan's filing read, with the arguments plan_state reads it with"""

    def __init__(self, issue: dict[str, Any], plan: Any) -> None:
        super().__init__(issue["number"])
        self.issue = issue
        self.plan = plan


class _AtHold(Exception):
    """filings_ahead's stop at a held plan: its hold is read in the serial pass alone"""


def filings_ahead(
    plan_issues: list[dict[str, Any]],
    newest: set[Any],
    *,
    marker: str,
    bot_login: str | None,
    maintainers: frozenset[str],
) -> list[tuple[dict[str, Any], Any]]:
    """#1995: the accepted plans whose filing plan_state reads, each with its arguments, in the
    order plan_state reads them. plan_state reads nothing but the filing and the hold, so it is
    run up to the filing, a hold stopping it unread. A plan plan_state fails on ends the list,
    its error unwritten: the serial pass fails there with it, and reads no plan after it"""
    found: list[tuple[dict[str, Any], Any]] = []

    def at_filing(issue: dict[str, Any], plan: Any) -> tuple[str, str]:
        raise _AtFiling(issue, plan)

    def at_hold(hold: Any) -> Any:
        raise _AtHold()

    def state(issue: dict[str, Any]) -> None:
        ERRORS.set(io.StringIO())  # this context's alone: the serial pass writes the error
        plan_state(
            issue,
            marker=marker,
            bot_login=bot_login,
            filing=at_filing,
            maintainers=maintainers,
            newest=issue["number"] in newest,
            holds=at_hold,
        )

    for issue in plan_issues:
        if not is_plan(issue, bot_login):
            continue
        try:
            contextvars.Context().run(state, issue)
        except _AtFiling as stop:
            found.append((stop.issue, stop.plan))
        except _AtHold:
            continue
        except SystemExit:
            break
    return found


class Prefiled:
    """A filing reader whose reads filings_ahead found start at once on pool (#1995), each in a
    worker that runs the filing reader with its errors written to its own buffer. The serial
    pass's call for a plan takes its read: it writes the buffer to stderr, then returns the
    answer or raises what the read raised, as the read would have in the serial run, so the
    first failure in the plans' order stops the run with its own message and no other's. A call
    whose plan wasn't read ahead reads it then"""

    def __init__(
        self, filing: FilingReader, ahead: list[tuple[dict[str, Any], Any]], pool: concurrent.futures.Executor
    ) -> None:
        self.filing = filing
        self.started: dict[Any, tuple[Any, io.StringIO, concurrent.futures.Future[tuple[str, str]]]] = {}
        for issue, plan in ahead:
            said = io.StringIO()
            read = pool.submit(contextvars.Context().run, self.read, said, issue, plan)
            self.started[issue["number"]] = (plan, said, read)

    def read(self, said: io.StringIO, issue: dict[str, Any], plan: Any) -> tuple[str, str]:
        ERRORS.set(said)
        return self.filing(issue, plan)

    def __call__(self, issue: dict[str, Any], plan: Any) -> tuple[str, str]:
        found = self.started.pop(issue["number"], None)
        if found is None or found[0] != plan:
            return self.filing(issue, plan)
        _, said, read = found
        concurrent.futures.wait([read])
        errors().write(said.getvalue())
        return read.result()


def plan_rows_read(
    plan_issues: list[dict[str, Any]],
    newest: set[Any],
    *,
    marker: str,
    bot_login: str | None,
    filing: FilingReader,
    maintainers: frozenset[str],
    holds: HoldReader | None,
    now: dt.datetime | None,
) -> list[PlanRow]:
    found: list[PlanRow] = []
    now = now or dt.datetime.now(UTC)
    # S-106-10: of a goal's open plans, all but the newest read PLAN_REPLACED by it
    open_of: dict[str, list[dict[str, Any]]] = {}
    for issue in plan_issues:
        goal = plan_goal(issue)
        if goal is not None and issue["state"] == "OPEN" and is_plan(issue, bot_login):
            open_of.setdefault(goal, []).append(issue)
    newer: dict[int, int] = {}
    for issues in open_of.values():
        ordered = sorted(issues, key=lambda i: (timestamp(i["createdAt"]), int(i["number"])))
        newer |= {int(i["number"]): int(ordered[-1]["number"]) for i in ordered[:-1]}
    for issue in plan_issues:
        if is_plan(issue, bot_login):
            row = plan_state(
                issue,
                marker=marker,
                bot_login=bot_login,
                filing=filing,
                maintainers=maintainers,
                newest=issue["number"] in newest,
                holds=holds,
            )
            if row is None:
                continue
            if int(issue["number"]) in newer:  # S-106-10: the newer plan of its goal replaces it
                row = replace(row, state="PLAN_REPLACED", note=f"by #{newer[int(issue['number'])]}")
            else:
                row = dated(row, issue, now, bot_login, marker, maintainers)
            opener = PLANS.login(issue.get("author"))
            found.append(replace(row, author=opener, association=str(issue.get("authorAssociation") or "NONE")))
    return found


def existing_milestones(run: Runner, owner: str, name: str, numbers: list[int]) -> dict[int, str | None]:
    """The milestone title of each issue of this repo, 50 to a query"""
    found: dict[int, str | None] = {}
    for start in range(0, len(numbers), 50):
        chunk = numbers[start : start + 50]
        parts = " ".join(f"e{n}: issue(number: {n}) {{ milestone {{ title }} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = repository(run, query, {"owner": owner, "name": name})
        for n in chunk:
            node = data.get(f"e{n}")
            if node is None:
                fail(f"no issue #{n} in {owner}/{name}, which a plan names as an existing item")
            title = (node.get("milestone") or {}).get("title")
            found[n] = None if title is None else str(title)
    return found


PARENT_FIELDS = (
    "number state author { __typename login } authorAssociation "
    "labels(first: 100) { pageInfo { hasNextPage } nodes { name } } repository { nameWithOwner }"
)


def closed_proposal(parent: dict[str, Any], bot_login: str | None) -> bool:
    """#2300: a parent read by existing_parents that is a CLOSED issue labelled goal-proposal,
    opened by an OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-16): its goal landed, so
    an accepted plan's item still under it moves under the plan (refining D-114)"""
    if parent.get("state") != "CLOSED" or not PLANS.trusted(parent, bot_login):
        return False
    found = parent.get("labels") or {}
    if (found.get("pageInfo") or {}).get("hasNextPage"):
        fail(f"bad input: issue #{parent.get('number')} has more than 100 labels, which intake_state.py does not page")
    return GOAL_PROPOSAL_LABEL in {str(n.get("name")) for n in found.get("nodes") or []}


def existing_parents(
    run: Runner, owner: str, name: str, numbers: list[int], bot_login: str | None = None
) -> dict[int, tuple[str, int, bool] | None]:
    """The parent of each issue of this repo, as (owner/name in lower case, number, whether it
    is a closed goal proposal of this repo by a trusted author, #2300), or None with none, 50 to
    a query (D-114)"""
    found: dict[int, tuple[str, int, bool] | None] = {}
    here = f"{owner}/{name}".lower()
    for start in range(0, len(numbers), 50):
        chunk = numbers[start : start + 50]
        parts = " ".join(f"p{n}: issue(number: {n}) {{ parent {{ {PARENT_FIELDS} }} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = repository(run, query, {"owner": owner, "name": name})
        for n in chunk:
            node = data.get(f"p{n}")
            if node is None:
                fail(f"no issue #{n} in {owner}/{name}, which a plan names as an existing item")
            parent = node.get("parent")
            if parent is None:
                found[n] = None
                continue
            repo = str((parent.get("repository") or {}).get("nameWithOwner") or "")
            if not repo or not isinstance(parent.get("number"), int):
                fail(f"#{n} in {owner}/{name} has a parent with no repository or number")
            moved = repo.lower() == here and closed_proposal(parent, bot_login)
            found[n] = (repo.lower(), int(parent["number"]), moved)
    return found


def closed_states(run: Runner, owner: str, name: str, numbers: list[int]) -> dict[int, str | None]:
    """How each issue of this repo closed, 50 to a query (spec 097): `completed`, `not
    planned`, `duplicate`, or `closed` with no reason given; None while it is open"""
    found: dict[int, str | None] = {}
    for start in range(0, len(numbers), 50):
        chunk = numbers[start : start + 50]
        parts = " ".join(f"s{n}: issue(number: {n}) {{ state stateReason }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = repository(run, query, {"owner": owner, "name": name})
        for n in chunk:
            node = data.get(f"s{n}")
            if node is None:
                fail(f"no issue #{n} in {owner}/{name}, which a plan's item names")
            reason = str(node.get("stateReason") or "")
            found[n] = None if node.get("state") != "CLOSED" else CLOSED_AS.get(reason, "closed")
    return found


OPPORTUNITY_ITEM = re.compile(r"^#([1-9][0-9]*)\b")  # spec 106: a feature item naming an accepted opportunity


def gh_filing(
    repo: str, bot_login: str | None, run: Runner, opportunities: dict[int, set[str]] | None = None
) -> FilingReader:
    """The default filing reader: plans.py's items query, and the existing items' milestones and
    parents (D-114); once the plan reads filed, how its items' issues closed (spec 097). A
    feature item whose text starts `#N`, N an opportunity of this repo (opportunities, by its
    labels), files no issue (S-106-23): the opportunity is its carrier, linked as the plan's
    sub-issue and labelled `project`, the note naming one not yet labelled"""
    owner, name = split_repo(repo)
    opportunities = opportunities or {}

    def opportunity(item: Any) -> int | None:
        named = OPPORTUNITY_ITEM.match(item.text) if item.kind == "feature" else None
        return int(named.group(1)) if named is not None and int(named.group(1)) in opportunities else None

    def read(issue: dict[str, Any], kept: tuple[str, ...]) -> tuple[str, str]:
        # the Work items' kinds, texts and Milestone, which filing acts on, from the body as a
        # writer reads it (spec 160 section 4); a body plans.py check refuses stops the read
        try:
            plan, filed = PLANS.plan_carriers(f"{owner}/{name}#{issue['number']}", bot_login, run)
        except PLANS.PlanError as exc:
            fail(str(exc))
        filed = [(item, carrier) for item, carrier in filed if item.id in kept]  # spec 096: the kept alone
        unfiled = [
            item.id
            for item, carrier in filed
            if item.kind in FILED_KINDS and carrier is None and opportunity(item) is None
        ]
        carried = [carrier for item, carrier in filed if item.kind in FILED_KINDS and carrier is not None]
        # each item's issue of this repo, in Work order: a filed item's carrier, an existing item here
        work: list[tuple[str, int]] = []
        here: list[int] = []
        unlabelled: list[int] = []
        for item, carrier in filed:
            named = opportunity(item) if carrier is None else None
            if named is not None:  # S-106-23: the opportunity is the item's head
                here.append(named)
                work.append((item.id, named))
                if PROJECT_LABEL not in opportunities[named]:
                    unlabelled.append(named)
                continue
            if item.kind in FILED_KINDS and carrier is not None:
                work.append((item.id, carrier.number))
            ref = EXISTING_REF.match(item.text) if item.kind == "existing" else None
            if ref is None:
                continue
            ref_repo = (ref.group(1) or owner, ref.group(2) or name)
            if (ref_repo[0].lower(), ref_repo[1].lower()) == (owner.lower(), name.lower()):  # another repo's: unread
                here.append(int(ref.group(3)))
                work.append((item.id, int(ref.group(3))))
        outside: list[int] = []
        if plan.milestone is not None:
            outside += [c.number for c in carried if c.milestone != plan.milestone]
            titles = existing_milestones(run, owner, name, sorted(set(here)))
            outside += [n for n in sorted(set(here)) if titles[n] != plan.milestone]
        # D-114: each existing item of this repo becomes the plan's sub-issue, open or closed; one
        # with another parent is named and holds nothing, as GitHub gives an issue one parent;
        # one still under its closed goal proposal is owed, moved under the plan (#2300)
        parents = existing_parents(run, owner, name, sorted(set(here)), bot_login) if here else {}
        ours = (f"{owner}/{name}".lower(), int(issue["number"]))
        # a filed item opened and not yet linked (a pass cut off before its link, or a link that
        # exited 2) is filed: linked, never filed again
        unlinked = sorted({c.number for c in carried if not c.linked} | {n for n, p in parents.items() if p is None})
        others = {n: parent for n, parent in parents.items() if parent is not None and parent[:2] != ours}
        elsewhere = [n for n, parent in others.items() if not parent[2]]
        moves: dict[int, list[int]] = {}
        for n, parent in others.items():
            if parent[2]:
                moves.setdefault(parent[1], []).append(n)
        notes = []
        if unfiled:
            notes.append(f"not filed: {', '.join(unfiled)}")
        if outside:
            notes.append(f"not in milestone {plan.milestone}: {', '.join(f'#{n}' for n in sorted(set(outside)))}")
        if unlinked:
            notes.append(f"not linked: {', '.join(f'#{n}' for n in unlinked)}")
        for proposal, moved in sorted(moves.items()):
            notes.append(f"move from #{proposal}: {', '.join(f'#{n}' for n in moved)}")
        if unlabelled:
            notes.append(f"not labelled project: {', '.join(f'#{n}' for n in unlabelled)}")
        other = f"another parent: {', '.join(f'#{n}' for n in elsewhere)}" if elsewhere else ""
        if notes:
            return "PLAN_ACCEPTED", "; ".join([*notes, other] if other else notes)
        closed = closed_states(run, owner, name, sorted({n for _, n in work}))
        if all(closed[n] is not None for _, n in work):
            listed = ", ".join(f"{ident} #{n} {closed[n]}" for ident, n in work)
            return "PLAN_DONE", f"work closed: {listed}" if listed else "work closed: no item of this repository"
        filed_note = f"filed: {', '.join(f'#{c.number}' for c in carried)}" if carried else "nothing to file"
        return "PLAN_FILED", "; ".join([filed_note, other] if other else [filed_note])

    return read


def spec_texts(tree: dict[str, Any] | None) -> list[str]:
    """The text of each spec in docs/specs/ at the default branch's head"""
    entries = (tree or {}).get("entries") or []
    texts = []
    for entry in entries:
        name = str(entry.get("name") or "")
        if name.endswith(".md") and name not in NOT_SPECS:
            texts.append(str((entry.get("object") or {}).get("text") or ""))
    return texts


def fetch_plans(
    repo: str,
    intake: Intake,
    *,
    goals: GoalsReader,
    marker: str,
    bot_login: str | None,
    wip: int | None,
    room: RoomReader,
    run: Runner = gh_graphql,
    filing: FilingReader | None = None,
    maintainers: frozenset[str] = frozenset(),
    holds: HoldReader | None = None,
    now: dt.datetime | None = None,
    stable: re.Pattern[str] = STABLE,
    checked: set[str] | None = None,
    into: dict[str, tuple[int, dt.datetime]] | None = None,
    opportunities: dict[int, set[str]] | None = None,
    report: ReportReader | None = None,
    readings: list[tuple[Goal, GoalReport]] | None = None,
    triggers: bool = True,
    plan_reads: int = 1,
) -> list[PlanRow]:
    """The plan rows: two queries more than fetch, the open pull requests with the specs at the
    default branch's head, and the plan issues; then a plan's older comments when it has more
    than PAGE, for each accepted plan its items' issues, and for each held plan its item, or
    the tags once (spec 098); triage_state.py only when a goal waits on --wip, and spec 027's
    report only when a goal reaches the `stalled` and `no-work` triggers (#1764) or readings is
    given. Given readings (spec 110), it gains each goal of the direction, in its order, with
    what that same report, read once, says of it. Without triggers (--no-goal-triggers,
    #1866), no goal's row is read, so neither the report nor the room is, and every plan
    issue's row is as with them. plan_reads: how many accepted plans' filing reads run at once
    (plan_issue_rows, #1995)"""
    owner, name = split_repo(repo)
    if holds is None:
        holds = gh_holds(repo, run, now or dt.datetime.now(UTC), stable)
    base: Variables = {"owner": owner, "name": name}
    direction = goals()
    if not direction:
        return []
    if readings is not None and report is None:
        fail("the goal-report lines read spec 027's report, and none was given")
    if readings is not None and not triggers:
        fail("the goal-report lines read spec 027's report, which --no-goal-triggers never reads")
    report = once(report) if report is not None and triggers else None
    pulls, first = paged(run, PULLS, base, "pullRequests")
    plan_issues, _ = paged(run, PLAN_ISSUES, {**base, "label": PLAN_LABEL}, "issues")
    for issue in plan_issues:
        # a plan closed as completed too: the items its newest answer dropped stay dropped (spec
        # 096), and a goal's newest one's outcome comment is read (spec 097)
        if is_plan(issue, bot_login) and (issue["state"] == "OPEN" or issue["stateReason"] in READ_CLOSED):
            complete_plan_comments(run, owner, name, issue)
    by_issue = plan_issue_rows(
        plan_issues,
        marker=marker,
        bot_login=bot_login,
        filing=filing or gh_filing(repo, bot_login, run, opportunities or {}),
        maintainers=maintainers,
        holds=holds,
        now=now,
        plan_reads=plan_reads,
    )
    by_goal = (
        plan_rows(
            direction,
            maintainers=maintainers,
            open_issues=intake.open_issues,
            opportunities=intake.opportunity_issues,
            plan_issues=plan_issues,
            pulls=pulls,
            specs=spec_texts(first.get("specs")),
            marker=marker,
            bot_login=bot_login,
            wip=wip,
            room=room,
            checked=checked,
            into=into,
            report=report,
        )
        if triggers
        else []
    )
    if readings is not None and report is not None:  # S-110-1: the report the triggers read
        reports = report()
        left_out = [g.id for g in direction if g.id not in reports]
        if left_out:
            fail(f"retro.py gather --goals reported no {', '.join(left_out)}, a goal the direction lists")
        readings.extend((goal, reports[goal.id]) for goal in direction)
    found = by_goal + by_issue
    found.sort(key=lambda r: PLAN_ORDER.index(r.state))
    return found


def show_plan(row: PlanRow) -> str:
    if row.kind == "plan":
        note = "; ".join(part for part in (row.goal, row.note) if part)
        return f"#{row.number:<5} {row.state:<16} {row.title[:70]}  [{note}]"
    return f"{row.goal:<6} {row.state:<16} {row.title[:70]}  [{row.note}]"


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


def config_values_310(text: str, path: Path | str, table: str, keys: tuple[str, ...]) -> dict[str, object]:
    """The regex reader the script used on Python 3.10, which has no tomllib; the package runs on
    3.14 and never calls it, and it stays only as its existing tests read it (spec 148)"""
    unreadable = f"{path}: can't read [{table}] on Python 3.10: use 3.11+, or plain key = value lines in [{table}]"
    body: list[str] | None = None
    current = ""
    for line in text.splitlines():
        header = re.match(r"^\s*\[\[?\s*([^\[\]]+?)\s*\]\]?\s*(?:#.*)?$", line)
        if header:
            current = ".".join(p.strip().strip("\"'") for p in header.group(1).split("."))
            if current == table:
                body = []
            continue
        if current == "" and re.match(rf"^\s*[\"']?{re.escape(table)}[\"']?\s*[.=]", line):
            fail(unreadable)
        if current == table and body is not None:
            body.append(line)
    found: dict[str, object] = {}
    for line in body or []:
        for key in keys:
            if not re.match(rf"^\s*[\"']?{re.escape(key)}[\"']?\s*=", line):
                continue
            value = re.match(
                r"^[^=]*=\s*(?:\"([^\"\\]*)\"|'([^']*)'|(-?\d+)|(true|false)"
                r"|\[\s*((?:\"[^\"\\]*\"\s*,\s*)*(?:\"[^\"\\]*\"\s*,?\s*)?)\])\s*(?:#.*)?$",
                line,
            )
            if value is None or (value.group(5) is not None and key not in ARRAY_KEYS):
                fail(unreadable)
            text_value = value.group(1) if value.group(1) is not None else value.group(2)
            if value.group(5) is not None:  # a one-line array of plain strings, such as [product] repos
                found[key] = re.findall(r"\"([^\"\\]*)\"", value.group(5))
            elif text_value is not None:
                found[key] = text_value
            elif value.group(3) is not None:
                found[key] = int(value.group(3))
            else:
                found[key] = value.group(4) == "true"
    return found


def intake_autonomy(path: Path | None) -> str:
    if path is None:
        return "propose"
    level = config_values(path, "autonomy", ("intake",)).get("intake", "propose")
    if level == "act":
        fail(f"{path}: [autonomy] intake is observe or propose: only the maintainer accepts an opportunity")
    if not isinstance(level, str) or level not in INTAKE_LEVELS:
        fail(f"{path}: [autonomy] intake must be one of {list(INTAKE_LEVELS)}, got {level!r}")
    return level


# -- spec 101: [agents] outcomes, how many outcomes the product has in flight at once, and its
# open opportunities across the product's repos


@dataclass(frozen=True)
class Product:
    """Where the product's limit is set and the repos whose open opportunities count"""

    home: str  # owner/name: the repo whose config sets the limit, the checkout's own outside a component
    repos: tuple[str, ...]  # every repo of the product, the checkout's own first, none twice
    limit: int | None  # [agents] outcomes (or projects); None without the key, and then nothing is counted


@dataclass(frozen=True)
class Outcomes:
    """The --json first line's outcomes and the text output's second line"""

    home: str
    limit: int
    in_flight: int

    @property
    def room(self) -> int:
        return max(self.limit - self.in_flight, 0)

    def json(self) -> dict[str, int]:
        return {"limit": self.limit, "in_flight": self.in_flight, "room": self.room}

    def line(self) -> str:
        return f"outcomes in flight: {self.in_flight} of {self.limit} (product {self.home})"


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


class Unreadable(Exception):
    """A `shipmill gh --product` read that failed, its message naming the step and the repo"""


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


def count_query(repos: list[str]) -> str:
    """One query that counts each repo's open issues labelled $label"""
    parts = []
    for i, repo in enumerate(repos):
        owner, name = split_repo(repo)
        where = f"owner: {json.dumps(owner)}, name: {json.dumps(name)}"
        parts.append(f"r{i}: repository({where}) {{ issues(labels: [$label], states: OPEN) {{ totalCount }} }}")
    return "query($label: String!) { " + " ".join(parts) + " }"


def outcomes_in_flight(product: Product, local_open: int, label: str, gh: ProductGh) -> Outcomes | None:
    """The product's open opportunities (spec 101): the checkout's own, local_open, as fetch read
    them, and every other repo's, counted with one `shipmill gh --product` per owner, its repo the
    home when the owner's repos include it, else the owner's first. Open is all that counts:
    OPPORTUNITY_OPEN, ACCEPTED, and HANDED_OFF, an expedite or fixed-date one like any other.
    None without a limit, and then nothing is read"""
    if product.limit is None:
        return None
    owners: dict[str, list[str]] = {}
    for repo in product.repos[1:]:
        owners.setdefault(repo.partition("/")[0].lower(), []).append(repo)
    total = local_open
    for group in owners.values():
        via = next((r for r in group if r.lower() == product.home.lower()), group[0])
        step = f"counting the open opportunities of {', '.join(group)}"
        try:
            data = gh.graphql(via, count_query(group), {"label": label}, step)
        except Unreadable as failed:
            fail(str(failed))
        for i, repo in enumerate(group):
            count = ((data.get(f"r{i}") or {}).get("issues") or {}).get("totalCount")
            if not isinstance(count, int) or isinstance(count, bool):
                fail(f"{step}: GitHub returned no open issue count for {repo}")
            total += count
    return Outcomes(product.home, product.limit, total)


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


# -- spec 106: projects, a head issue labelled `project` with its `Check: ` issue and parts, and
# [agents] projects, how many of the product's run at once

PROJECT_LABEL = "project"
PROJECT_HELD_LABEL = "held"
PROJECT_FOCUS_LABEL = "focus"
STOP_RECORD = "<!-- shipmill:project-stopped -->"  # the --bot-login's record on a stopped head
PROJECT_DAYS = 30  # a head closed within this many days still prints its row
CHECK_TITLE = "Check: "
CHECK_SECTION = re.compile(r"^##[ \t]+Check[ \t]*$", re.MULTILINE)
CLEANUP_SECTION = re.compile(r"^##[ \t]+Cleanup[ \t]*$", re.MULTILINE)
UNCHECKED = re.compile(r"^[ \t]*[-*][ \t]+\[ \][ \t]+(.+?)[ \t]*$", re.MULTILINE)
# The page sizes keep each read to a few of the host's rate-limit points (#1459): GitHub charges
# a query by its worst case, one request per node of each nested connection, so a page of heads
# with their sub-issues and those sub-issues' own is small; tests/test_intake_projects.py pins them
PROJECT_PAGE = 10  # heads per page of the checkout's own read
PRODUCT_HEADS = 25  # open heads per repo in a product count, refused past it
# sub-issues of a head, and of each of its sub-issues (the check issue's parts); the checkout's
# own read pages a head or check issue with more (#1827, read_in_full), a product count refuses it
PROJECT_SUBS = 20
PROJECT_PARTS = 10
# the states a head reads, and who holds each (spec 106's table): its start, agents and the
# maintainer's steps, the maintainer's steps first, the person who runs the check, none
PROJECT_HOLDERS = {
    "PROJECT_HELD": "start",
    "PROJECT_ACTIVE": "agents",
    "PROJECT_FOCUS": "maintainer",
    "PROJECT_CLOSING": "checker",
    "PROJECT_CLOSED": None,
    "PROJECT_STOPPED": None,
    "PROJECT_IDLE": "agent",  # S-106-17: a session asks the maintainer continue, hold, or stop
    "PROJECT_START_DUE": "agent",  # S-106-14: a session files its check issue, or removes `held`
    "PROJECT_STOP_DUE": "agent",  # S-106-18: a session stops it
}
# S-106-31: a closing head's note once its check issue closed with the head still open
CHECKED_NOTE = re.compile(r"check #[1-9][0-9]* closed; the head is open")
PROJECT_COUNTED = ("PROJECT_ACTIVE", "PROJECT_FOCUS")  # S-106-28: held and closing heads count nothing
# each starts a session (exit 1); PROJECT_START_DUE (spec 106): a held head whose turn has come
PROJECT_ACTION = frozenset({"PROJECT_IDLE", "PROJECT_STOP_DUE", "PROJECT_START_DUE"})
WORK_ITEM = re.compile(r"^<!-- shipmill:plan-item #([1-9][0-9]*) W-([1-9][0-9]*) -->$")
IDLE_DAYS = 14  # S-106-17: a tree with no update this long reads PROJECT_IDLE
# S-106-18: a stop, `stop: <reason>` as a reply's first line, or `stop` answering the idle
# question with the reason on its next line
STOP_LINE = re.compile(r"^stop:[ \t]*(\S.*?)[ \t]*$", re.IGNORECASE)
STOP_ANSWER = re.compile(r"^stop\.?$", re.IGNORECASE)
# the pull requests that close the head or one of its sub-issues, read for an open head of the
# checkout's own only (the idle read); a part's pull request moves the part's own updatedAt
LINKED = "closedByPullRequestsReferences(first: 5, includeClosedPrs: true) { nodes { updatedAt } }"
# S-106-29: the pull requests linked to an open head of the checkout's own, as triage_state.py's
# linked_prs reads them (a closing keyword, a `Part of #<head>`, or a link by hand), its work
# done once they merged; a head with more refuses the read
HEAD_PRS = 50
WORK = (
    f"prs: timelineItems(itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT], first: {HEAD_PRS}) {{"
    " pageInfo { hasNextPage } nodes {"
    " ... on CrossReferencedEvent { willCloseTarget isCrossRepository"
    " source { ... on PullRequest { number state title body mergedAt updatedAt } } }"
    " ... on ConnectedEvent { subject { ... on PullRequest { number state mergedAt updatedAt } } } } }"
)


PART_FIELDS = "number state updatedAt"  # a check issue's part's fields
# #1827: a connection with more than its first read is read again in full by a follow-up query
# on its one issue, in pages of PROJECT_SUBS sub-issues of a head, PARTS_PAGE parts of a check
PARTS_PAGE = 100
ISSUE_SUBS = (
    "query($owner: String!, $name: String!, $number: Int!, $first: Int!, $cursor: String) {"
    " repository(owner: $owner, name: $name) { issue(number: $number) {"
    " subIssues(first: $first, after: $cursor) { totalCount pageInfo { hasNextPage endCursor }"
    " nodes { FIELDS } } } } }"
)


def sub_fields(linked: str, summary: bool) -> str:
    """A head's sub-issue's fields, as GraphQL text (head_fields' linked and summary)"""
    parts = (
        "subIssuesSummary { total completed }"
        if summary
        else f"subIssues(first: {PROJECT_PARTS}) {{ totalCount nodes {{ {PART_FIELDS} }} }}"
    )
    return f"number title body state updatedAt {linked}\n    {parts}"


def head_fields(linked: str, summary: bool = False, work: bool = True) -> str:
    """A head's fields, as GraphQL text; linked adds the head's and its sub-issues' pull requests;
    work the head's linked ones (WORK); summary reads each sub-issue's own sub-issues as counts
    (subIssuesSummary), no connection"""
    work_fields = WORK if work else ""
    return f"""
number title body state stateReason createdAt closedAt author {{ __typename login }} authorAssociation {linked}
{work_fields}
parent {{ number }}
labels(first: 100) {{ pageInfo {{ hasNextPage }} nodes {{ name }} }}
timelineItems(itemTypes: [LABELED_EVENT], first: 20) {{
  nodes {{ ... on LabeledEvent {{ createdAt label {{ name }} actor {{ __typename login }} }} }}
}}
comments(last: 30) {{ nodes {{ author {{ __typename login }} authorAssociation body createdAt }} }}
subIssues(first: {PROJECT_SUBS}) {{
  totalCount
  nodes {{
    {sub_fields(linked, summary)}
  }}
}}
"""


# a closed head's and a product count's: the states alone, a check issue's parts as counts, so
# an owner's repos cost a point or two (a part closed as not planned that GitHub doesn't count
# completed leaves the head active: counted, never a slot given away)
COUNT_FIELDS = head_fields("", summary=True)  # an open head's of another repo of the product
LOCAL_FIELDS = head_fields(LINKED)  # an open head's of the checkout's own
CLOSED_FIELDS = head_fields("", summary=True, work=False)  # a closed head's: its work is no longer read


def projects_query(states: str, fields: str) -> str:
    """One page of the checkout's heads in states, oldest first; the closed ones since $since"""
    return (
        "query($owner: String!, $name: String!, $since: DateTime, $cursor: String) {"
        " repository(owner: $owner, name: $name) {"
        f' issues(labels: ["{PROJECT_LABEL}"], states: {states}, first: {PROJECT_PAGE}, after: $cursor,'
        " filterBy: {since: $since}, orderBy: {field: CREATED_AT, direction: ASC}) {"
        " pageInfo { hasNextPage endCursor } nodes { " + fields + " } } } }"
    )


OPEN_HEADS = projects_query("OPEN", LOCAL_FIELDS)
CLOSED_HEADS = projects_query("CLOSED", CLOSED_FIELDS)


@dataclass(frozen=True)
class ProjectRow:
    """One head's row (S-106-12): its state, note, holder, check issue, and parts"""

    number: int
    state: str
    title: str
    note: str
    check: int | None
    parts_open: int
    parts_closed: int
    base: str | None = None  # an action's state underneath it, PROJECT_IDLE's and PROJECT_STOP_DUE's
    parent: int | None = None  # the head's sub-issue parent, its plan for a filed item (spec 106's goal rows)
    work: int | None = None  # a filed plan item's W-n, from its plan-item marker: its place in the plan's Work
    labelled: str | None = None  # when it was labelled project, ISO 8601 (the order of heads with no plan)

    @property
    def holder(self) -> str | None:
        """S-106-31: a closing head whose check issue closed is an agent's: the check ran, and
        triage reads the head UNBLOCKED, so a gate session closes it"""
        if self.state == "PROJECT_CLOSING" and CHECKED_NOTE.fullmatch(self.note):
            return "agent"
        return PROJECT_HOLDERS[self.state]

    @property
    def counted(self) -> bool:
        """S-106-28: active or in focus, under an action too"""
        return (self.base or self.state) in PROJECT_COUNTED


@dataclass(frozen=True)
class Projects:
    """--json's first line's projects and the text output's projects line (S-106-28)"""

    home: str
    limit: int
    active: int

    @property
    def room(self) -> int:
        return max(self.limit - self.active, 0)

    def json(self) -> dict[str, int]:
        return {"limit": self.limit, "active": self.active, "room": self.room}

    def line(self) -> str:
        return f"projects active: {self.active} of {self.limit} (product {self.home})"


def is_head(head: dict[str, Any], bot_login: str | None) -> bool:
    """A head is labelled `project` and was opened by an OWNER, MEMBER, or COLLABORATOR or the
    --bot-login, or labelled `project` by a person other than its opener, or by the --bot-login:
    GitHub lets only a person with triage access label another's issue, while a label an issue
    form adds on opening is the opener's own. Another bot's label counts for nothing, as an
    outsider's text can make a workflow add one (D-16)"""
    if PROJECT_LABEL not in labels(head):
        return False
    # logins as --bot-login spells them: GraphQL gives a Bot's without "[bot]" (plans.py's login)
    author = PLANS.login(head.get("author"))
    if bot_login is not None and author.lower() == bot_login.lower():
        return True
    if str(head.get("authorAssociation") or "NONE") in PLANS.TRUSTED:
        return True
    for event in (head.get("timelineItems") or {}).get("nodes") or []:
        if (event.get("label") or {}).get("name") != PROJECT_LABEL:
            continue
        actor = event.get("actor")
        if not actor or not actor.get("login"):
            continue
        login = PLANS.login(actor)
        if bot_login is not None and login.lower() == bot_login.lower():
            return True
        if actor.get("__typename") == "User" and login != author:
            return True
    return False


def complete(connection: dict[str, Any], what: str) -> list[dict[str, Any]]:
    """A sub-issue connection's nodes, refused when GitHub has more than the page read"""
    nodes: list[dict[str, Any]] = connection.get("nodes") or []
    if int(connection.get("totalCount") or 0) > len(nodes):
        fail(f"{what} has {connection['totalCount']} sub-issues, more than intake_state.py reads ({len(nodes)})")
    return nodes


def is_short(connection: dict[str, Any]) -> bool:
    """A sub-issue connection GitHub has more of than its nodes read"""
    return int(connection.get("totalCount") or 0) > len(connection.get("nodes") or [])


def issue_subs(
    run: Runner, owner: str, name: str, number: int, fields: str, first: int, counted: int
) -> dict[str, Any]:
    """#1827: every sub-issue of issue #number, with fields, in pages of first, as one
    connection (its totalCount, its nodes); complete() refuses it still short. A first page
    counting other than the head query's read (counted) is refused: the sub-issue's number may
    name another issue in owner/name, a check issue of another repo's (chains.py's own_check)"""
    query = ISSUE_SUBS.replace("FIELDS", fields)
    nodes: list[dict[str, Any]] = []
    cursor: str | None = None
    seen: set[str] = set()
    while True:
        variables: Variables = {"owner": owner, "name": name, "number": number, "first": first}
        issue = repository(run, query, {**variables, **({"cursor": cursor} if cursor else {})}).get("issue")
        if issue is None:
            fail(f"no issue #{number} in {owner}/{name} in the GraphQL response")
        connection = issue["subIssues"]
        if not nodes and int(connection["totalCount"]) != counted:
            fail(
                f"#{number} has {connection['totalCount']} sub-issues in {owner}/{name}, where the first read"
                f" counted {counted}: another repo's issue, or one changed between the reads"
            )
        nodes += connection["nodes"]
        info = connection["pageInfo"]
        if not info["hasNextPage"]:
            return {"totalCount": connection["totalCount"], "nodes": nodes}
        cursor = info["endCursor"]
        if not cursor or cursor in seen:
            fail(f"GitHub reported more sub-issues of #{number}, but the page cursor did not advance ({cursor!r})")
        seen.add(cursor)


def read_in_full(run: Runner, owner: str, name: str, head: dict[str, Any], linked: str, summary: bool) -> None:
    """#1827: a head's sub-issues and its check issues' parts read in full, in place, each with
    more than the head query read paged by a follow-up query on its issue; the sub-issues with
    the fields the head query read them with (sub_fields' linked and summary)"""
    subs = head.get("subIssues") or {}
    if is_short(subs):
        fields = sub_fields(linked, summary)
        counted = int(subs["totalCount"])
        head["subIssues"] = issue_subs(run, owner, name, int(head["number"]), fields, PROJECT_SUBS, counted)
    for sub in (head.get("subIssues") or {}).get("nodes") or []:
        parts = sub.get("subIssues")
        if parts is not None and is_check(sub) and is_short(parts):
            counted = int(parts["totalCount"])
            sub["subIssues"] = issue_subs(run, owner, name, int(sub["number"]), PART_FIELDS, PARTS_PAGE, counted)


def is_check(sub: dict[str, Any]) -> bool:
    """spec 042's check issue: a title starting `Check: ` and the `item check=yes` pair that opens
    shipmill's body (spec 160); its `## Check` section is for people"""
    if not str(sub.get("title") or "").startswith(CHECK_TITLE):
        return False
    found = item_marks.read(sub.get("body") or "", item_marks.HOME)
    return found is not None and found.check


def cleanup_note(body: str) -> str:
    """The unchecked `- [ ]` lines of the check issue's `## Cleanup` section, or `no cleanup listed`"""
    found = CLEANUP_SECTION.search(body)
    if found is None:
        return "no cleanup listed"
    section = body[found.end() :]
    following = re.search(r"^##[ \t]", section, re.MULTILINE)
    lines = UNCHECKED.findall(section if following is None else section[: following.start()])
    return "cleanup: " + "; ".join(lines) if lines else "no cleanup listed"


def stopped(head: dict[str, Any], bot_login: str | None) -> str | None:
    """The --bot-login's stop record on the head, a comment whose first line is the marker: its
    reason, the first line after the marker that isn't the agent marker (S-106-21), or `stopped`
    when it gives none; None without a record"""
    if bot_login is None:
        return None
    for comment in reversed((head.get("comments") or {}).get("nodes") or []):
        body = unsigned(comment.get("body") or "").strip()  # F-1: the agent marker's visible line is no reason
        first, _, rest = body.partition("\n")
        if PLANS.login(comment.get("author")).lower() != bot_login.lower() or first.strip() != STOP_RECORD:
            continue
        reason = next(
            (ln.strip() for ln in rest.splitlines() if ln.strip() and not AGENT_MARKER.fullmatch(ln.strip())), ""
        )
        return f"stopped: {reason}" if reason else "stopped"
    return None


def triage_module() -> ModuleType:
    """triage_state.py's logic, a project's work as triage reads it: the package's
    shipmill.state.triage (S-148-9), loading no file"""
    return importlib.import_module("shipmill.state.triage")


def head_work(head: dict[str, Any], parts: list[dict[str, Any]], bot_login: str | None) -> Any:
    """S-106-29: a started project's work as triage_state.py's started_projects reads it
    (project_work), from the head's linked pull requests (WORK) and comments; None for a head
    read without them (a closed head's). A revert is read closed unmerged
    only when the head links it so; otherwise its merged pull request counts for nothing"""
    prs = head.get("prs")
    if prs is None:
        return None
    if (prs.get("pageInfo") or {}).get("hasNextPage"):
        fail(f"project #{head['number']} has more than {HEAD_PRS} cross-references, more than intake_state.py reads")
    nodes = prs.get("nodes") or []
    closed = {
        int(pr["number"])
        for node in nodes
        for pr in [node.get("subject", node.get("source")) or {}]
        if pr.get("state") == "CLOSED" and pr.get("number") is not None
    }
    view = {"number": head["number"], "timelineItems": {"nodes": nodes}, "comments": head.get("comments") or {}}
    view["comments"] = {"nodes": view["comments"].get("nodes") or []}
    return triage_module().project_work(view, parts, bot_login, lambda revert: revert in closed)


def project_row(head: dict[str, Any], bot_login: str | None) -> ProjectRow | None:
    """S-106-12: the state a head reads, None for an issue that is no head (not labelled
    `project`, or not by a trusted author) and for a head closed otherwise than completed or
    stopped. Its check issue is the head's sub-issue titled `Check: ` with a `## Check` section,
    an open one first; its parts are the head's other sub-issues and the check issue's"""
    if not is_head(head, bot_login):
        return None
    number, title = int(head["number"]), str(head.get("title") or "")
    subs = complete(head.get("subIssues") or {}, f"project #{number}")
    checks = [sub for sub in subs if is_check(sub)]
    check = next((c for c in checks if c["state"] == "OPEN"), checks[0] if checks else None)
    parts = [sub for sub in subs if not is_check(sub)]  # a second check issue is no part
    counted = (check or {}).get("subIssuesSummary")  # a product count's: the check's parts as counts
    if check is not None and counted is None:
        parts += complete(check.get("subIssues") or {}, f"check issue #{check['number']}")
    open_parts = sum(1 for part in parts if part["state"] == "OPEN")
    all_parts = len(parts)
    if counted is not None:
        open_parts += int(counted["total"]) - int(counted["completed"])
        all_parts += int(counted["total"])
    check_number = None if check is None else int(check["number"])

    parent = (head.get("parent") or {}).get("number")
    item = filed_item(head)
    work = (
        int(item.work.removeprefix("W-"))
        if item is not None and parent is not None and item.plan.number == parent
        else None
    )
    events = (head.get("timelineItems") or {}).get("nodes") or []
    labelled = next(
        (
            str(e["createdAt"])
            for e in events
            if (e.get("label") or {}).get("name") == PROJECT_LABEL and e.get("createdAt")
        ),
        None,
    )

    def row(state: str, note: str) -> ProjectRow:
        closed = all_parts - open_parts
        return ProjectRow(
            number, state, title, note, check_number, open_parts, closed, parent=parent, work=work, labelled=labelled
        )

    if head["state"] != "OPEN":
        if head.get("stateReason") == "COMPLETED":
            return row("PROJECT_CLOSED", "closed as completed")
        record = stopped(head, bot_login) if head.get("stateReason") == "NOT_PLANNED" else None
        return None if record is None else row("PROJECT_STOPPED", record)
    names = labels(head)
    if PROJECT_HELD_LABEL in names:
        return row("PROJECT_HELD", f"labelled {PROJECT_HELD_LABEL}")
    if check is None:
        return row("PROJECT_HELD", "no check issue")
    if check["state"] != "OPEN":  # checked, but the head is still open: whoever closes it next
        return row("PROJECT_CLOSING", f"check #{check_number} closed; the head is open")
    done_parts = parts
    if counted is not None:  # the check issue's parts as counts: as many closed and open parts
        shut = int(counted["completed"])
        done_parts = parts + [{"state": "CLOSED"}] * shut + [{"state": "OPEN"}] * (int(counted["total"]) - shut)
    work = head_work(head, done_parts, bot_login)
    if (all_parts and open_parts == 0) if work is None else work.done:  # S-106-29: its work done
        return row("PROJECT_CLOSING", cleanup_note(check.get("body") or ""))
    focus = PROJECT_FOCUS_LABEL in names
    note = f"{open_parts} of {all_parts} parts open" if all_parts else "no part filed"
    if work is not None and work.opened and open_parts == 0:  # S-106-29: a pull request on the head is open
        note += ", a PR open"
    return row("PROJECT_FOCUS" if focus else "PROJECT_ACTIVE", note)


def is_question(comment: dict[str, Any], bot_login: str | None) -> bool:
    """A needs-decision question by the --bot-login (it carries the needs-decision marker)"""
    by_bot = bot_login is not None and PLANS.login(comment.get("author")).lower() == bot_login.lower()
    return by_bot and question_family.is_question(comment.get("body") or "")


def stop_reason(head: dict[str, Any], bot_login: str | None, marker: str, maintainers: frozenset[str]) -> str | None:
    """S-106-18: the reason of a stop, when the newest trusted reply on the head is one: a
    first line `stop: <reason>`, or `stop` answering the --bot-login's question before it, the
    reason on its next non-blank line. A reply is an OWNER's, MEMBER's, or COLLABORATOR's other
    than the --bot-login, or the --bot-login's relay of a maintainer's answer (D-16, D-68); a
    newer reply that is no stop lifts it, and an untrusted one changes nothing"""
    comments = sorted((head.get("comments") or {}).get("nodes") or [], key=lambda c: timestamp(c["createdAt"]))
    asked = False
    newest: tuple[str, bool] | None = None  # the newest reply, and whether a question came before it
    for comment in comments:
        if is_question(comment, bot_login):
            asked = True
            continue
        answer = relayed_answer(comment, bot_login, marker, maintainers, issue_repo(head))
        if answer is None and answerer(comment, bot_login, marker):
            answer = comment.get("body") or ""
        if answer is not None:
            newest = (answer, asked)
            asked = False  # a bare `stop` answers only the question right before it
    if newest is None:
        return None
    lines = [ln.strip() for ln in newest[0].strip().splitlines() if ln.strip()]
    line = STOP_LINE.match(lines[0]) if lines else None
    if line is not None:
        return line.group(1)
    if newest[1] and lines and STOP_ANSWER.match(lines[0]) and len(lines) > 1:
        return lines[1]
    return None


def tree_updated(head: dict[str, Any], bot_login: str | None) -> dt.datetime:
    """S-106-17: the tree's last update: its parts' and check issue's, the pull requests that
    close any of them or the head, and the head's comments, the --bot-login's questions left
    out (a question is no change), or its opening. The head's own updatedAt isn't read: the
    question itself would move it"""
    times = [timestamp(head["createdAt"])]
    times += [timestamp(c["createdAt"]) for c in head["comments"]["nodes"] if not is_question(c, bot_login)]

    def linked(node: dict[str, Any]) -> list[dt.datetime]:
        refs = (node.get("closedByPullRequestsReferences") or {}).get("nodes") or []
        return [timestamp(p["updatedAt"]) for p in refs]

    times += linked(head)
    nodes = (head.get("prs") or {}).get("nodes") or []
    # the pull requests linked to the head as triage_state.py's linked_prs reads them; one that
    # only mentions it, or one of another repo, is no work of the head's
    view = {"number": head["number"], "timelineItems": {"nodes": nodes}}
    own = {n for n, _, _ in triage_module().linked_prs(view)} if nodes else set()
    for node in nodes:
        pr = node.get("subject", node.get("source")) or {}
        if pr.get("number") in own and pr.get("updatedAt"):
            times.append(timestamp(pr["updatedAt"]))
    for sub in (head.get("subIssues") or {}).get("nodes") or []:
        times += [timestamp(sub["updatedAt"]), *linked(sub)]
        for part in (sub.get("subIssues") or {}).get("nodes") or []:
            times += [timestamp(part["updatedAt"]), *linked(part)]
    return max(times)


def project_action(
    head: dict[str, Any],
    read: ProjectRow,
    bot_login: str | None,
    now: dt.datetime,
    marker: str,
    maintainers: frozenset[str],
) -> ProjectRow:
    """An open head's action over its state: PROJECT_STOP_DUE on a stop (S-106-18), else
    PROJECT_IDLE for an active, in-focus, or closing head whose tree has had no update for
    IDLE_DAYS days and no question by the --bot-login since (S-106-17); its state otherwise"""
    if head["state"] != "OPEN":
        return read
    reason = stop_reason(head, bot_login, marker, maintainers)
    if reason is not None:
        return replace(read, state="PROJECT_STOP_DUE", note=f"stop: {reason}", base=read.state)
    if read.state not in ("PROJECT_ACTIVE", "PROJECT_FOCUS", "PROJECT_CLOSING"):
        return read
    last = tree_updated(head, bot_login)
    if now - last < dt.timedelta(days=IDLE_DAYS):
        return read
    comments = (head.get("comments") or {}).get("nodes") or []
    if any(is_question(c, bot_login) and timestamp(c["createdAt"]) > last for c in comments):
        return read  # the idle question waits for its answer
    note = f"no change since {last.strftime('%Y-%m-%d')}"
    return replace(read, state="PROJECT_IDLE", note=note, base=read.state)


def head_reads(owner: str, name: str, now: dt.datetime) -> tuple[tuple[str, str, Variables], ...]:
    """fetch_projects' two reads, each heads' states, query, and variables: the open heads, and
    the heads closed within PROJECT_DAYS days of now"""
    since = (now - dt.timedelta(days=PROJECT_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return ("OPEN", OPEN_HEADS, {"owner": owner, "name": name}), (
        "CLOSED",
        CLOSED_HEADS,
        {"owner": owner, "name": name, "since": since},
    )


def fetch_projects(
    repo: str,
    bot_login: str | None,
    now: dt.datetime,
    run: Runner,
    marker: str = "Triage:",
    maintainers: frozenset[str] = frozenset(),
) -> list[ProjectRow]:
    """S-106-12: a row per open head and per head closed within PROJECT_DAYS days, oldest first,
    an open head's action over its state (project_action); a head's sub-issues and its check
    issue's parts read in full (#1827, read_in_full)"""
    owner, name = split_repo(repo)
    found: list[ProjectRow] = []
    for states, query, variables in head_reads(owner, name, now):
        heads, _ = paged(run, query, variables, "issues")
        for head in heads:
            if states == "CLOSED" and timestamp(str(head.get("closedAt"))) < now - dt.timedelta(days=PROJECT_DAYS):
                continue
            if is_head(head, bot_login):  # an issue that is no head costs no follow-up query
                linked, summary = (LINKED, False) if states == "OPEN" else ("", True)
                read_in_full(run, owner, name, head, linked, summary)
            read = project_row(head, bot_login)
            if read is not None:
                found.append(project_action(head, read, bot_login, now, marker, maintainers))
    return found


def heads_query(repos: list[str]) -> str:
    """One query that reads each repo's open heads, as fetch_projects reads them"""
    parts = []
    for i, repo in enumerate(repos):
        owner, name = split_repo(repo)
        where = f"owner: {json.dumps(owner)}, name: {json.dumps(name)}"
        connection = f'issues(labels: ["{PROJECT_LABEL}"], states: OPEN, first: {PRODUCT_HEADS})'
        parts.append(f"r{i}: repository({where}) {{ {connection} {{ totalCount nodes {{ {COUNT_FIELDS} }} }} }}")
    return "query { " + " ".join(parts) + " }"


def projects_active(
    product: Product,
    local: list[ProjectRow],
    gh: ProductGh,
    bot_login: str | None,
    seen: dict[str, list[ProjectRow]] | None = None,
) -> Projects | None:
    """S-106-28: the product's heads reading active or in focus: the checkout's own, local, and
    every other repo's, read with one `shipmill gh --product` per owner (its repo the home when
    the owner's repos include it, else the owner's first) and read as fetch_projects reads them.
    A read that fails exits 2 naming the repos, never counted as empty. None without a limit,
    and then nothing is read. seen, when given, gets each other repo's heads (spec 106's start
    order reads them)"""
    if product.limit is None:
        return None
    owners: dict[str, list[str]] = {}
    for repo in product.repos[1:]:
        owners.setdefault(repo.partition("/")[0].lower(), []).append(repo)
    total = sum(1 for r in local if r.counted)
    for group in owners.values():
        via = next((r for r in group if r.lower() == product.home.lower()), group[0])
        step = f"counting the active projects of {', '.join(group)}"
        try:
            data = gh.graphql(via, heads_query(group), {}, step)
        except Unreadable as failed:
            fail(str(failed))
        for i, repo in enumerate(group):
            issues = (data.get(f"r{i}") or {}).get("issues")
            if not isinstance(issues, dict) or not isinstance(issues.get("totalCount"), int):
                fail(f"{step}: GitHub returned no open heads for {repo}")
            if issues["totalCount"] > len(issues.get("nodes") or []):
                fail(f"{step}: {repo} has {issues['totalCount']} open heads, more than intake_state.py reads")
            for head in issues.get("nodes") or []:
                read = project_row(head, bot_login)
                if read is not None and seen is not None:
                    seen.setdefault(repo, []).append(read)
                if read is not None and read.counted:
                    total += 1
    return Projects(product.home, product.limit, total)


# -- spec 106: an overdue plan stops the product's new starts, and held heads start in turn

OPEN_PLAN_ISSUES = PLAN_ISSUES.replace(
    "issues(labels: [$label], first:", "issues(labels: [$label], states: OPEN, first:"
)
if OPEN_PLAN_ISSUES == PLAN_ISSUES:
    raise RuntimeError("OPEN_PLAN_ISSUES no longer narrows PLAN_ISSUES to open plans")


def unmet(hold: Hold) -> HoldMet:
    """Another repo's held plan reads held: its hold isn't read here, and a held plan is never
    overdue (spec 106's product read stays one query a repo)"""
    return HoldMet(None, hold.until)


@dataclass(frozen=True)
class ProductPlans:
    """What the product's open plans say (spec 106): the overdue ones, as owner/repo#P, and when
    each accepted plan was accepted, by (owner/repo lowercased, P)"""

    overdue: tuple[str, ...]
    accepted: dict[tuple[str, int], dt.datetime]


def read_product_plans(
    issues: dict[str, list[dict[str, Any]]],
    now: dt.datetime,
    bot_login: str | None,
    marker: str,
    maintainers: frozenset[str],
    own: tuple[str, HoldReader, frozenset[str]] | None = None,
) -> ProductPlans:
    """S-106-9, S-106-14: each repo's open plan issues read as --plans reads them: overdue past
    its answer date, or accepted at its answer's time. own is the checkout's repo, its hold
    reader, and its direction's goals, so its plans read exactly as --plans prints them; another
    repo's held plan reads held, and its goals are each plan's own"""
    overdue: list[str] = []
    accepted: dict[tuple[str, int], dt.datetime] = {}
    for repo, plans in issues.items():
        for issue in plans:
            if issue.get("state") != "OPEN" or not is_plan(issue, bot_login):
                continue
            mine = own is not None and repo.lower() == own[0].lower()
            row = plan_state(
                issue,
                marker=marker,
                bot_login=bot_login,
                filing=lambda issue, plan: ("PLAN_FILED", ""),
                maintainers=maintainers,
                holds=own[1] if own is not None and mine else unmet,
            )
            if row is None:
                continue
            row = dated(row, issue, now, bot_login, marker, maintainers)
            if row.state == "PLAN_OVERDUE":
                overdue.append(f"{repo}#{issue['number']}")
            answer = plan_answer(issue, bot_login, marker, maintainers)
            if row.state in ("PLAN_ACCEPTED", "PLAN_FILED") and answer is not None and answer.kind == "accept":
                accepted[(repo.lower(), int(issue["number"]))] = answer.at
    return ProductPlans(tuple(sorted(overdue)), accepted)


def product_plan_issues(product: Product, here: list[dict[str, Any]], gh: ProductGh) -> dict[str, list[dict[str, Any]]]:
    """The open plan issues of every repo of the product: the checkout's own, here, and every
    other repo's through `shipmill gh --product`, a query a page; a read that fails exits 2
    naming the repo"""
    found = {product.repos[0]: here}
    for repo in product.repos[1:]:
        owner, name = split_repo(repo)
        nodes: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            variables = {"owner": owner, "name": name, "label": PLAN_LABEL, **({"cursor": cursor} if cursor else {})}
            step = f"reading the open plans of {repo}"
            try:
                data = gh.graphql(repo, OPEN_PLAN_ISSUES, variables, step)
            except Unreadable as failed:
                fail(str(failed))
            issues = (data.get("repository") or {}).get("issues")
            if not isinstance(issues, dict):
                fail(f"{step}: GitHub returned no issues for {repo}")
            nodes += issues["nodes"]
            if not issues["pageInfo"]["hasNextPage"]:
                break
            cursor = issues["pageInfo"]["endCursor"]
        found[repo] = nodes
    return found


def overdue_waits(rows: list[PlanRow], overdue: tuple[str, ...]) -> list[PlanRow]:
    """S-106-9: while a plan of the product reads PLAN_OVERDUE, a goal's no-work PLAN_DUE reads
    PLAN_WAITS `plan <owner/repo>#P overdue`; a request's PLAN_DUE stays"""
    if not overdue:
        return rows
    note = f"plan {overdue[0]} overdue"
    found = []
    for row in rows:
        automatic = row.kind == "goal" and row.state in ("PLAN_DUE", "PLAN_WAITS") and row.note.startswith("no-work")
        found.append(replace(row, state="PLAN_WAITS", note=note, dropped=None) if automatic else row)
    return found


def start_due(
    heads: dict[str, list[ProjectRow]],
    here: str,
    projects: Projects | None,
    plans: ProductPlans,
) -> list[ProjectRow]:
    """S-106-14: the checkout's heads, its held ones read PROJECT_START_DUE in their turn. With
    room under [agents] projects (no limit: every held head), and no plan of the product
    overdue, the product's held heads start as many as the room, a filed plan item's first, by
    its plan's accept time across the product and then its Work order, then heads with no
    accepted plan by when they were labelled; each repo's pass starts its own alone"""
    held = [(repo, h) for repo, rows in heads.items() for h in rows if h.state == "PROJECT_HELD"]
    if plans.overdue:
        room = 0
    elif projects is None:
        room = len(held)
    else:
        room = projects.room

    def turn(entry: tuple[str, ProjectRow]) -> tuple[Any, ...]:
        repo, head = entry
        accepted = plans.accepted.get((repo.lower(), head.parent)) if head.parent is not None else None
        if accepted is not None:  # an item with no marker comes after its plan's numbered ones
            return (0, accepted.isoformat(), head.work if head.work is not None else 10**9, repo.lower(), head.number)
        return (1, head.labelled or "9999", 0, repo.lower(), head.number)  # never labelled: last

    chosen = {(repo.lower(), head.number) for repo, head in sorted(held, key=turn)[:room]}
    found = []
    for head in heads.get(here, []):
        if (here.lower(), head.number) in chosen:
            head = replace(head, state="PROJECT_START_DUE", note="its turn to start", base=head.state)
        found.append(head)
    return found


def show_project(row: ProjectRow) -> str:
    return f"{row.state:<17} #{row.number:<6} {row.note}  {row.title}"


def project_json(row: ProjectRow) -> dict[str, Any]:
    """A project row's --json line (S-106-12): state, holder, check (null without one), and parts"""
    return {
        "kind": "project",
        "number": row.number,
        "state": row.state,
        "title": row.title,
        "note": row.note,
        "holder": row.holder,
        "check": row.check,
        "parts": {"open": row.parts_open, "closed": row.parts_closed},
    }


# -- spec 106: a goal's state, read from the direction, its plans, and its projects

GOAL_PROPOSAL_LABEL = "goal-proposal"
GOAL_REVIEW_LABEL = "goal-review"
# the --bot-login's goal-review issue for a goal past its horizon, its first line (S-106-5)
OVERDUE_MARKER = re.compile(r"^<!-- shipmill:goal-overdue (G-[1-9][0-9]*) by=(\S+) -->$")
GOAL_REVIEWS = """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(labels: ["goal-review"], first: 100, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor } nodes { number body author { __typename login } }
    }
  }
}
"""
# the goal rows' holders (spec 106's table)
GOAL_ACTION = frozenset({"GOAL_OVERDUE"})


@dataclass(frozen=True)
class GoalRow:
    """One goal's row (S-106-4): its state, holder, and horizon; a proposal's row has no goal id
    and the proposal issue's number"""

    goal: str | None
    state: str
    title: str
    note: str
    holder: str | None
    by: str | None
    number: int | None = None


def release_tagged(repo: str, releases: list[str], run: Runner) -> set[str]:
    """S-106-5: the release horizons with a tag of that version on the forge, `X.Y.Z` or
    `vX.Y.Z` (a stable version, no pre-release), read with one query for them all"""
    if not releases:
        return set()
    owner, name = split_repo(repo)
    parts = []
    for i, release in enumerate(releases):
        bare = release.removeprefix("v")
        refs = (f"refs/tags/{bare}", f"refs/tags/v{bare}")
        parts += [f"t{i}a: ref(qualifiedName: {json.dumps(refs[0])}) {{ name }}"]
        parts += [f"t{i}b: ref(qualifiedName: {json.dumps(refs[1])}) {{ name }}"]
    query = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { " + " ".join(parts)
    data = repository(run, query + " } }", {"owner": owner, "name": name})
    return {r for i, r in enumerate(releases) if data.get(f"t{i}a") or data.get(f"t{i}b")}


def reviewed(repo: str, bot_login: str | None, run: Runner) -> set[tuple[str, str]]:
    """S-106-5: each (goal, horizon) a goal-review issue the --bot-login opened with the
    goal-overdue pair names (spec 160): the date, or `release` for the next release (the pair
    names no version, so one review answers whichever release horizon the goal has); anyone
    else's counts for nothing"""
    owner, name = split_repo(repo)
    issues, _ = paged(run, GOAL_REVIEWS, {"owner": owner, "name": name}, "issues")
    found: set[tuple[str, str]] = set()
    for issue in issues:
        marker = plan_marks.overdue(issue.get("body") or "") if by_login(issue, bot_login) else None
        if marker is not None:
            found.add((marker.goal, marker.horizon))
    return found


def horizon_of(goal: Goal) -> str | None:
    """A goal's horizon as a goal-overdue pair names it: its date, or `release` for a release
    horizon (a release's `past` is None); None for a goal with none"""
    if goal.by is None:
        return None
    return goal.by if goal.past is not None else plan_marks.RELEASE


def goal_state_rows(
    repo: str,
    direction: list[Goal],
    planned: list[PlanRow],
    heads: list[ProjectRow],
    open_issues: list[dict[str, Any]],
    bot_login: str | None,
    checked: set[str],
    run: Runner,
    triggers: bool = True,
) -> list[GoalRow]:
    """--goals' rows: goal_rows on the release tags and the goal reviews, read for them. A goal's
    own state reads its triggers' rows, so without triggers (--no-goal-triggers, #1866) the
    goal proposals' rows alone, with no read"""
    if not triggers:
        return goal_rows([], planned, heads, open_issues, bot_login, set(), set())
    releases = sorted({g.by for g in direction if g.kind == "goal" and g.by is not None and g.past is None})
    tagged = release_tagged(repo, releases, run)
    reviews = reviewed(repo, bot_login, run)
    return goal_rows(direction, planned, heads, open_issues, bot_login, tagged, reviews, frozenset(checked))


def goal_rows(
    goals: list[Goal],
    plans: list[PlanRow],
    heads: list[ProjectRow],
    open_issues: list[dict[str, Any]],
    bot_login: str | None,
    tagged: set[str],
    reviews: set[tuple[str, str]],
    checked: frozenset[str] = frozenset(),
) -> list[GoalRow]:
    """S-106-4, S-106-5: a row per open goal-proposal issue by a trusted author or the
    --bot-login, then one per goal of kind goal: met or dropped from the direction; planned
    while an accepted plan of it is open (PLAN_ACCEPTED or PLAN_FILED) or a project head whose
    parent is one of its plans is open; written otherwise, held by the agent only while plans
    reads a PLAN_DUE or PLAN_WAITS row for it and by nobody when no plan is due (#1905). A
    written or planned goal whose date horizon has ended, or whose release is tagged, reads
    GOAL_OVERDUE until the --bot-login's goal-review issue names that goal and horizon (a date,
    or `release` for any release, horizon_of). A measure and a goal of no kind read none"""
    found: list[GoalRow] = []
    for issue in open_issues:
        if GOAL_PROPOSAL_LABEL not in labels(issue) or not PLANS.trusted(issue, bot_login):
            continue
        number = int(issue["number"])
        title = str(issue.get("title") or "")
        found.append(GoalRow(None, "GOAL_PROPOSED", title, "waits on your answer", "maintainer", None, number))
    plans_of: dict[str, list[PlanRow]] = {}
    triggers: dict[str, PlanRow] = {}  # #1905: each goal's own PLAN_DUE or PLAN_WAITS row from plan_due
    for plan in plans:
        if plan.kind == "plan" and plan.goal is not None:
            plans_of.setdefault(plan.goal, []).append(plan)
        elif plan.kind == "goal" and plan.goal is not None and plan.state in ("PLAN_DUE", "PLAN_WAITS"):
            triggers[plan.goal] = plan
    ended = ("PROJECT_CLOSED", "PROJECT_STOPPED")
    open_heads = {h.parent: h.number for h in heads if h.parent is not None and h.state not in ended}
    for goal in goals:
        if goal.kind != "goal":
            continue
        if goal.state is not None:
            found.append(GoalRow(goal.id, f"GOAL_{goal.state.upper()}", goal.text, goal.state, None, goal.by))
            continue
        mine = plans_of.get(goal.id, [])
        accepted = [p for p in mine if p.state in ("PLAN_ACCEPTED", "PLAN_FILED")]
        project = next((open_heads[p.number] for p in mine if p.number in open_heads), None)
        own = [p for p in mine if p.state not in ("PLAN_DECLINED", "PLAN_DONE")]
        holder: str | None
        if accepted:
            state, note, holder = "GOAL_PLANNED", f"plan #{accepted[0].number} accepted", "projects"
        elif project is not None:
            state, note, holder = "GOAL_PLANNED", f"project #{project} open", "projects"
        elif goal.id in checked:
            state, note, holder = "GOAL_PLANNED", "its check holds; the goal met waits on your merge", "maintainer"
        elif own and own[0].state == "PLAN_OPEN":
            state, note, holder = "GOAL_WRITTEN", f"plan #{own[0].number} waits on your answer", "maintainer"
        elif own:
            state, note, holder = "GOAL_WRITTEN", f"plan #{own[0].number} reads {own[0].state}", "agent"
        elif goal.id in triggers and triggers[goal.id].state == "PLAN_DUE":
            state, note, holder = "GOAL_WRITTEN", "a plan is due", "agent"
        elif goal.id in triggers:
            state, note, holder = "GOAL_WRITTEN", f"a plan waits: {triggers[goal.id].note}", "agent"
        else:  # #1905: plan_due read no trigger (served by open work, declined, done, or met)
            state, note, holder = "GOAL_WRITTEN", "no plan is due", None
        due = goal.past is True or (goal.by is not None and goal.past is None and goal.by in tagged)
        due = due and goal.id not in checked  # its check holds: the goal met waits, not a new horizon
        if due and goal.by is not None and (goal.id, horizon_of(goal)) not in reviews:
            when = f"past {goal.by}" if goal.past else f"release {goal.by} tagged"
            found.append(GoalRow(goal.id, "GOAL_OVERDUE", goal.text, f"{when}; {note}", "agent", goal.by))
            continue
        found.append(GoalRow(goal.id, state, goal.text, note, holder, goal.by))
    return found


def show_goal(row: GoalRow) -> str:
    where = row.goal if row.goal is not None else f"#{row.number}"
    return f"{row.state:<16} {where:<7} {row.note}  {row.title}"


def goal_json(row: GoalRow) -> dict[str, Any]:
    """A goal row's --json line (S-106-4): state, holder, and by (the horizon, or null)"""
    return {
        "kind": "goal-state",
        "goal": row.goal,
        "number": row.number,
        "state": row.state,
        "title": row.title,
        "note": row.note,
        "holder": row.holder,
        "by": row.by,
    }


def goal_report_json(goal: Goal, reading: GoalReport) -> dict[str, Any]:
    """S-110-1: a goal's --json line from spec 027's report: its kind (spec 105) and state
    (spec 106) from the direction, beside its measure's reading"""
    return {
        "kind": "goal-report",
        "goal": goal.id,
        "goal_kind": goal.kind,
        "status": reading.status,
        "value_text": reading.value_text,
        "met_weeks": reading.met_weeks,
        "stalled": reading.stalled,
        "weeks_unserved": reading.weeks_unserved,
        "ended": goal.state,
    }


# -- spec 106: an accepted opportunity names the goal it serves

# Opportunities accepted (labelled) from this time on name their goal; one accepted before
# spec 106's build keeps its path to the spec gate (S-106-24)
GOAL_ACCEPTS_FROM = dt.datetime(2026, 11, 27, tzinfo=UTC)
ACCEPT_GOAL = re.compile(r"^accept[ \t]+(G-[1-9][0-9]*)[ \t]*\.?$", re.IGNORECASE)
ACCEPT_NEW_GOAL = re.compile(r"^accept[ \t]+new[ \t]+goal[ \t]*\.?$", re.IGNORECASE)
NEW_GOAL = "new goal"
# #2620: an answer naming a question's option as listed (D-85), read as github-ship-watch's
# retro.py reads it (option_names, takes_recommended): copied, since skill scripts can't import
# from each other's folders
OPTION = re.compile(r"^\s*([1-9][0-9]*)\.\s+(.+)$")  # a question's option line, `1. <text>`
RECOMMENDED = " (recommended)"
NUMBER_ALONE = re.compile(r"(?:option\s*)?#?([1-9][0-9]*)[.):]?")  # "1", "1.", "Option 1", read after plain()
# "1. <text>", "1) <text>", "1: <text>", "Option 1: <text>": the option as listed, read after plain()
NUMBER_AND_TEXT = re.compile(r"(?:option\s*)?#?([1-9][0-9]*)[.):]\s+(.+)")
# #2554: state labels (spec 117) add several label events per state change, so an issue's label
# events are read GitHub's most at a time, at no extra request (#1459), and paged back only for
# an issue whose window holds no accept-label event
LABEL_EVENTS = "pageInfo { hasPreviousPage startCursor } nodes { ... on LabeledEvent { createdAt label { name } } }"
ACCEPTED_OPPORTUNITIES = (
    """
query($owner: String!, $name: String!, $label: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(labels: [$label], states: OPEN, first: 50, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number parent { number }
        timelineItems(itemTypes: [LABELED_EVENT], last: """
    + str(PAGE)
    + ") { "
    + LABEL_EVENTS
    + """ }
      }
    }
  }
}
"""
)
OLDER_LABEL_EVENTS = (
    """
query($owner: String!, $name: String!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      timelineItems(itemTypes: [LABELED_EVENT], last: """
    + str(PAGE)
    + ", before: $cursor) { "
    + LABEL_EVENTS
    + """ }
    }
  }
}
"""
)


@dataclass(frozen=True)
class Accepted:
    """When an open opportunity was labelled accepted, and its sub-issue parent (spec 106)"""

    at: dt.datetime | None
    parent: int | None


def accepted_reads(repo: str, label: str, run: Runner) -> dict[int, Accepted]:
    """Each open issue labelled the accept label: when the label was last added, and its parent"""
    owner, name = split_repo(repo)
    nodes, _ = paged(run, ACCEPTED_OPPORTUNITIES, {"owner": owner, "name": name, "label": label}, "issues")
    found: dict[int, Accepted] = {}
    for node in nodes:
        at = accepted_at(run, owner, name, int(node["number"]), node.get("timelineItems") or {}, label)
        found[int(node["number"])] = Accepted(at, (node.get("parent") or {}).get("number"))
    return found


def accepted_at(
    run: Runner, owner: str, name: str, number: int, window: dict[str, Any], label: str
) -> dt.datetime | None:
    """#2554: when the label was last added: the newest of its events in the window, else in the
    older pages, read back only while none holds one; None when the issue has no such event"""
    seen: set[str] = set()
    while True:
        events = window.get("nodes") or []
        times = [timestamp(e["createdAt"]) for e in events if (e.get("label") or {}).get("name") == label]
        if times:
            return max(times)
        info = window.get("pageInfo") or {}
        if not info.get("hasPreviousPage"):
            return None
        cursor = info.get("startCursor")
        if not cursor or cursor in seen:
            fail(f"GitHub reported more label events on #{number}, but the page cursor did not advance")
        seen.add(cursor)
        variables: Variables = {"owner": owner, "name": name, "number": number, "cursor": cursor}
        page = (repository(run, OLDER_LABEL_EVENTS, variables).get("issue") or {}).get("timelineItems")
        if page is None:
            fail(f"issue #{number} vanished while paging its label events")
        window = page


def accept_goal(issue: dict[str, Any], marker: str, bot_login: str | None, maintainers: frozenset[str]) -> str | None:
    """S-106-22: the goal an accepted opportunity serves: the newest trusted reply whose first
    line is `accept G-<n>` or `accept new goal` (the App's relay naming a maintainer too, D-68),
    else the one goal its body's `Serves:` line names; None with neither"""
    named = accept_named(issue, marker, bot_login, maintainers)
    if named is not None:
        return named
    goals = served_goals(issue.get("body") or "")
    return goals[0] if len(goals) == 1 else None


def accept_named(issue: dict[str, Any], marker: str, bot_login: str | None, maintainers: frozenset[str]) -> str | None:
    """The goal the newest trusted `accept G-<n>` or `accept new goal` reply names (NEW_GOAL for
    the latter), None without one; a goal its `Serves:` line names alone is none (#2324). An
    answer naming an option of the newest needs-decision question before it, by its number, its
    text, or both as listed, reads as that option's text (option_taken, #2620)"""
    named: str | None = None
    question = ""
    for comment in (issue.get("comments") or {}).get("nodes") or []:
        if is_question(comment, bot_login):
            question = comment.get("body") or ""
            continue
        answer = relayed_answer(comment, bot_login, marker, maintainers, issue_repo(issue))
        if answer is None and answerer(comment, bot_login, marker):
            answer = comment.get("body") or ""
        first = option_taken(PLANS.first_line(answer or ""), question)
        goal = ACCEPT_GOAL.match(first)
        if goal is not None:
            named = goal.group(1).upper()
        elif ACCEPT_NEW_GOAL.match(first):
            named = NEW_GOAL
    return named


def plain(text: str) -> str:
    """Text as an answer is compared (retro.py's): no emphasis or code marks, one space, any
    case, no end stop"""
    return " ".join(text.replace("`", "").replace("*", "").split()).casefold().rstrip(".!").strip()


def unmarked(text: str) -> str:
    """Plain text without a trailing ` (recommended)`"""
    said = plain(text)
    return said[: -len(RECOMMENDED)].rstrip() if said.endswith(RECOMMENDED) else said


def option_texts(question: str) -> dict[str, str]:
    """Each option of a question by its number: its text before ` (recommended)`, or before its
    first `: ` when it has no mark, as plain() reads it (retro.py's option_names)"""
    found: dict[str, str] = {}
    for line in question.splitlines():
        option = OPTION.match(line)
        if option is None:
            continue
        text = option.group(2)
        name = text.split(RECOMMENDED, 1)[0] if RECOMMENDED in text else text.split(": ", 1)[0]
        found.setdefault(option.group(1), plain(name))
    return found


def option_taken(first: str, question: str) -> str:
    """#2620, D-85: an answer's first line as the option it takes, plain() and without a trailing
    ` (recommended)`: a number alone ("1", "Option 1") is the text of the option question lists
    under it; a number and a text ("1. <text>", "1) <text>", "1: <text>", "Option 1: <text>") are
    the text when question lists it under that number or lists no options, else ""; any other
    line is itself"""
    said = unmarked(first)
    options = option_texts(question)
    number = NUMBER_ALONE.fullmatch(said)
    if number is not None:
        return options.get(number.group(1), said)
    listed = NUMBER_AND_TEXT.fullmatch(said)
    if listed is None:
        return said
    text = unmarked(listed.group(2))
    return text if not options or options.get(listed.group(1)) == text else ""


STARTED_NOTE = "project started: hand it to triage's spec gate"


def started_heads(heads: list[ProjectRow]) -> frozenset[int]:
    """S-106-32: the heads started, read active or in focus (under an action too), as the
    product's count reads them (ProjectRow.counted): a held head or one with no check issue isn't"""
    return frozenset(h.number for h in heads if h.counted)


def opportunity_goals(
    found: list[Item],
    intake: Intake,
    goals: list[Goal],
    reads: dict[int, Accepted],
    marker: str,
    bot_login: str | None,
    maintainers: frozenset[str],
    heads: Callable[[], frozenset[int]] | None = None,
) -> list[Item]:
    """S-106-22, S-106-24: an ACCEPTED opportunity accepted from GOAL_ACCEPTS_FROM on reads by
    the goal it names: ACCEPTED_INTO `G-<n>` for a goal of kind goal still open (written or
    planned), or for a standing measure a trusted `accept G-<n>` names, which counts as that
    measure's plan request (#2324, D-152); for `accept new goal`, GOAL_PROPOSAL_DUE until the
    App's open `goal-proposal` issue is its sub-issue parent, then GOAL_PROPOSED; NEEDS_GOAL for
    no goal, a measure only its `Serves:` line names, or a goal of no kind, met, dropped, or not
    listed. Any other opportunity reads as before.
    S-106-32: one that would read ACCEPTED_INTO but is a started head (heads, the started heads'
    numbers, called at most once and only for such an opportunity) reads ACCEPTED, noted
    STARTED_NOTE, until triage's newer verdict reads it HANDED_OFF"""
    issues = {int(i["number"]): i for i in intake.opportunity_issues}
    proposals = {
        int(i["number"])
        for i in intake.open_issues
        if GOAL_PROPOSAL_LABEL in labels(i)
        and bot_login is not None
        and PLANS.login(i.get("author")).lower() == bot_login.lower()
    }
    open_goals = {g.id for g in goals if g.kind == "goal" and g.state is None}
    measures = {g.id for g in goals if g.kind == "measure" and g.state is None}
    started: frozenset[int] | None = None  # read once, and only when an opportunity is into a goal
    rows = []
    for item in found:
        read = reads.get(item.number)
        issue = issues.get(item.number)
        if item.state != "ACCEPTED" or read is None or issue is None or read.at is None or read.at < GOAL_ACCEPTS_FROM:
            rows.append(item)
            continue
        named = accept_named(issue, marker, bot_login, maintainers)
        goal = named if named is not None else accept_goal(issue, marker, bot_login, maintainers)
        if goal == NEW_GOAL:
            if read.parent in proposals:
                item = replace(item, state="GOAL_PROPOSED", note=f"goal proposal #{read.parent} waits on your answer")
            else:
                item = replace(item, state="GOAL_PROPOSAL_DUE", note="open its goal proposal")
        elif goal in open_goals or (goal in measures and goal == named):  # #2324: the accept requests its plan
            if started is None:
                started = frozenset() if heads is None else heads()
            if item.number in started:  # S-106-32: its check issue filed, triage takes it up
                item = replace(item, note=STARTED_NOTE)
            else:
                item = replace(item, state="ACCEPTED_INTO", note=goal)
        else:
            if goal is None:
                why = "names no goal"
            elif goal in measures:
                why = f"{goal} is a measure no accept names"
            else:
                why = f"{goal} is no goal still open"
            item = replace(item, state="NEEDS_GOAL", note=f"{why}: answer `accept G-<n>` or `accept new goal`")
        rows.append(item)
    return rows


def accepted_into(found: list[Item], accepted: dict[int, Accepted]) -> dict[str, tuple[int, dt.datetime]]:
    """S-106-22: each goal's lowest-numbered opportunity reading ACCEPTED_INTO, and when it was
    accepted, its goal's `opportunity #<n> accepted` trigger; a started head reads ACCEPTED
    (S-106-32), so the plan that filed it is never asked again"""
    into: dict[str, tuple[int, dt.datetime]] = {}
    for item in sorted(found, key=lambda i: i.number):
        accepted_at = accepted[item.number].at if item.number in accepted else None
        if item.state == "ACCEPTED_INTO" and accepted_at is not None and item.note not in into:
            into[item.note] = (item.number, accepted_at)
    return into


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


class DirectionIds:
    """The direction's goals, each with its state, and its non-goal ids (spec 111), parsed from
    ``read`` (uvx_direction's) the first time an opportunity names an id, and never again"""

    def __init__(self, read: Callable[[], str]) -> None:
        self.read = read
        self.found: tuple[dict[str, str | None], frozenset[str]] | None = None

    def ids(self) -> tuple[dict[str, str | None], frozenset[str]]:
        if self.found is None:
            text = self.read()
            self.found = {g.id: g.state for g in parse_goals(text)}, parse_non_goals(text)
        return self.found

    def goal_gone(self, goal: str) -> str | None:
        """Why an opportunity serving ``goal`` reads GOAL_GONE; None while it is listed, met included"""
        goals = self.ids()[0]
        if goal not in goals:
            return f"serves {goal}, which the direction no longer lists"
        if goals[goal] == "dropped":
            return f"serves {goal}, which the direction records as dropped"
        return None

    def non_goal_gone(self, non_goal: str) -> bool:
        return non_goal not in self.ids()[1]


def served_goals(body: str) -> list[str]:
    """The goal ids an opportunity's body serves, in order, each once: the `item serves=` pair
    that opens it, as product intake writes it (spec 160); a `Serves:` line under it is for
    people and counts for nothing"""
    found = item_marks.read(body, item_marks.HOME)
    return [] if found is None else list(dict.fromkeys(goal.goal for goal in found.serves))


def reason_non_goals(reason: str) -> list[str]:
    """The non-goal ids a decline reason names, in order, each once; a product home's
    `<owner/home> N-n` is none"""
    found: list[str] = []
    for m in REASON_NON_GOAL.finditer(reason):
        if m.group(1) is None and m.group(2) not in found:
            found.append(m.group(2))
    return found


def direction_asked(issue: dict[str, Any], bot_login: str | None, after: dt.datetime | None = None) -> set[str]:
    """The ids the --bot-login's questions (newer than ``after``, when given) recheck, each its
    needs-decision marker's recheck key (spec 111, spec 160); anyone else's marker is none
    (S-111-10)"""
    if bot_login is None:
        return set()
    found: set[str] = set()
    for comment in (issue.get("comments") or {}).get("nodes") or []:
        if PLANS.login(comment.get("author")).lower() != bot_login.lower():
            continue
        if after is not None and timestamp(comment["createdAt"]) <= after:
            continue
        rechecked = question_family.recheck(comment.get("body") or "")
        if rechecked is not None:
            found.add(rechecked)
    return found


def direction_recheck(found: list[Item], intake: Intake, direction: DirectionIds, bot_login: str | None) -> list[Item]:
    """Spec 111 over the opportunity rows: GOAL_GONE for an OPPORTUNITY_OPEN, ACCEPTED, or
    ACCEPTED_INTO opportunity whose body's `Serves:` names a goal the direction no longer lists or
    records as dropped, until the --bot-login asked about it (its own state then, noted `asked
    about G-n`); DECLINE_RECHECK for a DECLINED one whose reason names a non-goal the direction no
    longer lists, until a --bot-login comment after the close asked about it (DECLINED then, as
    before). Every other row as given; the direction is read only when a row names an id"""
    issues = {int(i["number"]): i for i in intake.opportunity_issues}
    rows: list[Item] = []
    for item in found:
        issue = issues.get(item.number) if item.kind == "opportunity" else None
        if issue is not None and item.state in GOAL_GONE_FROM:
            gone = [(g, n) for g in served_goals(issue.get("body") or "") for n in [direction.goal_gone(g)] if n]
            asked = direction_asked(issue, bot_login) if gone else set()
            due_gone = [(g, n) for g, n in gone if g not in asked]
            if due_gone:
                item = replace(item, state=GOAL_GONE, note=due_gone[0][1])
            elif gone:
                item = replace(item, note=f"asked about {gone[0][0]}")
        elif issue is not None and item.state == "DECLINED":
            ids = [n for n in reason_non_goals(item.note) if direction.non_goal_gone(n)]
            asked = direction_asked(issue, bot_login, timestamp(issue["closedAt"])) if ids else set()
            due = [n for n in ids if n not in asked]
            if due:
                note = f"declined on {due[0]}, which the direction no longer lists"
                item = replace(item, state=DECLINE_RECHECK, note=note)
        rows.append(item)
    return rows


def show(row: Item) -> str:
    detail = []
    if row.kind == "opportunity":
        detail.append(f"{len(row.members)} requests, +1 {row.thumbs}")
    else:
        detail.append(f"+1 {row.thumbs}")
    if row.note:
        detail.append(row.note)
    if row.decided is not None:  # S-144-4
        detail.append(triage_module().decided_text(row.decided))
    return f"#{row.number:<5} {row.state:<16} {row.title[:70]}  [{'; '.join(detail)}]"


# the lines the watch places (spec 074), and the accepted opportunities that name their goal,
# whose opener the watch's trust reads before a session starts for one (spec 106, D-16)
PLACED = {"NEW_FEEDBACK", "ACCEPTED", "ACCEPTED_INTO", "GOAL_PROPOSAL_DUE", "GOAL_PROPOSED", "NEEDS_GOAL"}
PLACED |= {GOAL_GONE, DECLINE_RECHECK}  # spec 111: the watch's trust reads their opener too (D-16)


def json_row(row: Item) -> dict[str, Any]:
    """A row's --json line; a NEW_FEEDBACK or ACCEPTED line also has author, association, and handed"""
    line: dict[str, Any] = {
        "number": row.number,
        "kind": row.kind,
        "state": row.state,
        "title": row.title,
        "thumbs": row.thumbs,
        "members": row.members,
        "note": row.note,
    }
    if row.state in PLACED:
        line.update(author=row.author, association=row.association, handed=row.handed)
    if row.decided is not None:  # S-144-4: the maintainer's choice with no question, not proposed again
        line["decided"] = row.decided
    return line


def with_decided(found: list[Item], issues: list[dict[str, Any]], bot_login: str | None) -> list[Item]:
    """S-144-4: each issue row with the newest decision note its issue carries, read by
    triage_state.py's decided_note, the one reader of a note; a discussion's row as it is"""
    nodes = {int(issue["number"]): issue for issue in issues}
    out: list[Item] = []
    for row in found:
        issue = nodes.get(row.number) if row.kind != "discussion" else None
        decided = None if issue is None else triage_module().decided_note(issue, bot_login)
        out.append(row if decided is None else replace(row, decided=decided))
    return out


def plan_json(row: PlanRow) -> dict[str, Any]:
    """A plan row's --json line: its opener and their author association, which the watch's
    trust reads (D-16, #1680), null on a goal's row; an accepted plan's row also has kept and
    dropped, and a PLAN_DUE row dropped, the items the goal's earlier plans dropped (spec 096)"""
    found: dict[str, Any] = {"goal": row.goal, "kind": row.kind, "number": row.number, "state": row.state}
    found.update(title=row.title, note=row.note, author=row.author, association=row.association)
    if row.kept is not None:
        found["kept"] = list(row.kept)
    if row.dropped is not None:
        found["dropped"] = list(row.dropped)
    if row.follows is not None:  # spec 097: the finished plan a goal's row follows, and what it left missing
        found.update(follows=row.follows, missing=list(row.missing or ()))
    if row.hold is not None:  # spec 098: a held plan's condition and when it was met
        found["hold"] = {"until": row.hold[0], "met_at": row.hold[1]}
    if row.answer_by is not None:  # spec 106: a PLAN_OPEN or PLAN_OVERDUE plan's answer date
        found["answer_by"] = row.answer_by
    return found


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
    reads = Ahead(pool)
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
        help="with --plans: no PLAN_DUE or PLAN_WAITS row per goal, so spec 027's report (retro.py gather --goals) "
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
            room=triage_room(args.repo, args.bot_login),
            report=retro_report(args.repo, args.bot_login, read_folder().resolve(), stale=args.stale_report)
            if triggers
            else None,
            readings=readings if args.plans and args.goals and triggers else None,  # spec 110: the goal-report lines
            maintainers=maintainers,
            holds=gh_holds(args.repo, gh_graphql_unreadable, dt.datetime.now(UTC), stable),
            triggers=triggers,
            run=reads,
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
