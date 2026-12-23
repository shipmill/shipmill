"""Write and show the links of a chain of work across issues and repos (spec 017).

Usage:
  chains.py link <owner/repo#N> --blocked-by <owner/repo#M> [--no-text] [--by-wait] [--json] [--bot-login LOGIN]
  chains.py link <owner/repo#P> --child <owner/repo#C> [--no-text] [--json] [--bot-login LOGIN]
  chains.py link --product <owner/repo#P> --child <owner/repo#C> [--no-text]
  chains.py link --product <owner/repo#N> --blocked-by <owner/repo#M> [--no-text]
  chains.py unlink <owner/repo#N> --blocked-by <owner/repo#M> [--json] [--bot-login LOGIN]
  chains.py unlink <owner/repo#P> --child <owner/repo#C> [--json] [--bot-login LOGIN]
  chains.py show <owner/repo#N>... [--json] [--trusted-only] [--bot-login LOGIN]
  chains.py impact [<owner/repo#N>...] [--repo OWNER/NAME]... [--json] [--trusted-only] [--bot-login LOGIN]
  chains.py stalled [<owner/repo#N>...] [--repo OWNER/NAME]... [--days N] [--json] [--trusted-only]
                    [--bot-login LOGIN]
  chains.py path --repo OWNER/NAME --milestone TITLE [--json] [--trusted-only] [--bot-login LOGIN]

link  writes a link as the native relation triage_state.py reads (S-160-23):
      --blocked-by  GitHub's native relation (GraphQL addBlockedBy: N is blocked by M)
      --child       C as a sub-issue of P (GraphQL addSubIssue)
      The relation is written only when the forge doesn't record it yet; when it does, link
      prints "already linked" and changes nothing. A "Depends on" line is never written, and
      one already in a body holds nothing.

      `shipmill link` runs this command with the same arguments (spec 041, #1645), `#N` made
      whole against the checkout's origin: a hold is recorded only as a link.

      N may be a pull request with --blocked-by (spec 041): GitHub has no relation for one
      (S-160-23). On shipmill's own pull request (its body carries the agent marker) its link
      is the App's waits-on comment, posted by `shipmill wait` as an issue's is (below),
      "already linked" when it already depends on M; a person's pull request exits 2
      (BAD_ARGUMENTS) with nothing written, its body left as they wrote it, since what it
      depends on is its body's reading's depends=
      (`shipmill readings record`). --no-text on a pull request exits 2. M may be a pull
      request when N is one (spec 137): the same comment, no relation and no label. A pull
      request as M of an issue N, or on either side of --child, still exits 2, naming it. A
      pull request N's link to a pull request M is refused as a cycle when M already depends
      on N through what open pull requests depend on.

      When the forge refuses the sub-issue relation (no sub-issues there, a token not allowed
      to write it, a child that has another parent), --child exits 2 with no record, naming
      --blocked-by for a wait (#3037). When it refuses the blocked-by relation, link records
      the wait where only shipmill writes and prints "text only: <the error's first line>":
      on shipmill's own issue (its body is shipmill's own, D-62), M added to the
      `item depends=` pair that opens its body, through REST's `gh api -X PATCH
      repos/<owner>/<repo>/issues/<n>` (never GraphQL's updateIssue, which `shipmill gh`
      refuses, spec 050), its other lines byte for byte, a new pair put above them when no
      pair opens it; on a person's issue, whose pasted pairs count for nothing (D-62), or
      shipmill's own whose body another kind's pair opens, the App's waits-on comment,
      posted by `shipmill wait <N> -R <repo> --on <M> --why <the refusal> --linked`, the operation
      whose own route alone `shipmill gh` lets post a waits-on pair (S-147-10), or through
      plain gh without an [agents] section. Nothing is written when N already depends on M
      (its pair or a waits-on comment). --by-wait is `shipmill wait`'s own call, which posts
      that comment itself: link then writes no record. Whose body and comments are shipmill's
      own is D-62's rule, as triage_state.py reads it with the same --bot-login: the App's alone
      with --bot-login <slug>[bot]; without it, a Bot's alone where the checkout's [agents] sets
      app_id, and the agent marker where it sets none; a waits-on comment counts by a trusted
      author alone (D-16). A refusal is a schema without the field or mutation, or
      an UNPROCESSABLE or FORBIDDEN error; any other error fails the run. A blocked-by
      relation needs a token that writes N's repo and reads M, whatever their owners: a
      NOT_FOUND on its write, both issues having resolved, is the writing token not reading
      one of them (a private issue outside its repos), a refusal that prints "text only: the
      writing token can't read <M>" (S-126-20, #2477): <N> instead when M resolved through the
      writing token itself, and "<M> or <N>" when neither did, so it can't tell (#2595). A
      NOT_FOUND on --child's write still fails.

      The text-wait label (spec 126) marks an issue whose record of a wait (its own body's
      `item depends=` pair, or the App's waits-on comment) names an item no blocked-by
      relation of it records. A --blocked-by link of an issue that prints "text only:" adds
      it ("added label text-wait to <N>") unless the issue carries it; one that adds the
      relation, with or without --no-text, removes it ("removed label text-wait from <N>")
      when the issue carries it and no record is left naming an item no relation records.
      The label is written in the same call, after the record, through the writes' gh command, REST's
      POST or DELETE on repos/<owner>/<repo>/issues/<n>/labels, which takes a label the
      repo lacks too. --child, and a pull request as N, never touch it.

      --no-text writes the relation alone and never records the wait, for an issue whose
      body must stay as it is (an accepted plan, spec 028): it prints "linked: ..." or
      "already linked", and a refusal exits 2 with the error, there being no record to fall
      back on.

      A goal's plan (spec 028) as N, or as P of --child (with --product too), is linked as
      --no-text links, without the flag (#2100): an issue labelled goal-plan, or whose body
      opens with the plan pair (spec 160's `plan goal= rev= work=`, read as plan_marks reads
      it), read from the same query that resolves it. Its body stays as accepted, since an
      edit after the accept reads the accept as unread; it prints "<N> is a goal plan: its
      body kept as accepted (spec 028), no record of the wait" after the relation's line, and
      a refusal exits 2 naming the plan. A pull request as N is never a plan: its link stays
      its waits-on comment.

      A link that would close a cycle is refused before any write (spec 041): link walks
      what the other issue waits on, its open holds recursively as show reads them (the
      fewest steps first), and when that reaches the issue it exits 2 with "error: linking
      <N> to <M> closes a cycle: <N> -> <M> -> ... -> <N>". So does a link whose two halves
      are already in place on a cycle: link never exits 0 on one. A closed item holds
      nothing, so no cycle runs through one. With --product, the walk reads a listed repo's
      items through `shipmill gh --product <that repo>`, any other's through plain gh.

      With --json, link and unlink print one object (spec 147): {"ok": true, "link":
      "linked" | "already linked" | "text only" | "not linked"}, with "error" beside text only,
      or {"ok": false, "code": <CODE>, "message": <text>} with exit 2, the code CYCLE,
      CROSS_REPO, ISSUE_ON_PULL_REQUEST (an issue held on a pull request), BAD_ARGUMENTS, or
      FAILED. Without it a refusal's stderr line is "error: <CODE>: <message>".

      Exit 0 when the link is in place (or text only), 2 on a malformed reference, an
      issue that doesn't exist or is a pull request, an issue linked to itself (each
      named, before any write), a link that closes a cycle, or any other gh failure,
      including a rate limit, a timeout, or an internal error.

      Its writes (the relation, the body edit, and the label) run through `shipmill gh` with the same
      arguments, as `uvx shipmill==<version> gh`, the version in the plugin's
      .claude-plugin/plugin.json, when the checkout it runs from (the current folder's) has
      an [agents] section in .github/shipmill.toml (spec 012, D-14, #526, spec 031, spec
      050): as the App with app_id, as the host's login with the agent marker with
      identity = "host", and exit 2 from `shipmill gh` with neither (D-54).
      A `shipmill gh` that fails (exit 2: no App identity) stops the link with its message
      and exit 2, never retried with plain gh. Without a config or an [agents] section,
      plain gh writes as the host's login. Reads use plain gh, save --product's of a listed
      repo.

      In a product (spec 038, D-47), the checkout's [product] table decides more, before any
      read or write. In a component ([product] home), a reference to another repo than the
      checkout's origin exits 2: an item there waits only on items in the same repo, and its
      message says a link across the product's repos is the coordinator's, with --product.
      --product is the coordinator's, in the home repo ([product] repos, with [agents]
      app_id), with --child or --blocked-by; for --blocked-by, N is P and M is C below
      (S-126-19), and N in a listed repo with M in the home exits 2 before any read, since no
      component issue waits on a home-repo item (D-60). Its writes run through `shipmill gh --product
      <P's repo>`, the token over the product's repos, when P is in a listed repo. When P is
      in the home repo (the checkout's origin), they run through `shipmill gh --product
      <C's repo>` when C is in a listed repo of the home's owner, whose token covers the home
      too and so sees both issues (#1032), else through the session's own `shipmill gh`,
      with no --product (C in the home, or of another owner). Each read of a listed repo
      (resolving P or C, and whether C is already P's child, or N already blocked by M) runs
      through `shipmill gh
      --product <that repo>`, never plain gh, and a read of the home repo through plain gh
      (S-038-29), save whether a home N is already blocked by M, which reads through the
      token the relation is written with when that is M's, so a private M is seen; so do a home
      N's blocked-by relations that decide whether text-wait comes off, through each listed
      blocker of the home's owner a record names (#2595). A waits-on comment through
      `shipmill gh --product` exits 2, naming the `shipmill wait` to run in that repo. It exits 2 when the
      checkout has no [product] repos or a reference is in neither a listed repo nor the
      home repo. Without a [product] table, link is as above.

unlink removes what link writes (spec 041, #1645): the native relation when the forge
      records it (GraphQL removeBlockedBy, or removeSubIssue for --child; a refusal prints
      "text only: <error>" and the record still goes), and each record of the wait on M
      (S-160-23): M off the `item depends=` pair that opens N's own body, the pair dropped
      when it names nothing else, the rest byte for byte, and each waits-on comment of
      shipmill's own naming M by the App or a trusted author, deleted oldest first (REST's
      `gh api -X DELETE repos/<owner>/<repo>/issues/comments/<id>`). On a pull request, where
      the newest waits-on pair of shipmill's own holds it on M, it deletes every one of
      shipmill's own comments a waits-on pair opens there, so no older pair comes back.
      With none of them there it prints "not linked" and writes nothing. Its writes go
      through link's gh command, and it exits 2 where link does, save the cycle check. With
      --blocked-by on an issue that carries text-wait, a record it takes off that leaves no
      record naming an item no relation records removes the label in the same call (spec 126).

show prints the chain an issue belongs to, one row per item, each once (by owner/repo#N,
      whatever case it is spelled in), so a cycle ends where it closes:
      - every issue it waits on, recursively: what it depends on beyond its relations as
        triage_state.py reads it (S-160-23: its own body's `item depends=` pair, a person's
        body's reading's depends=, the App's waits-on comments), an issue GitHub records it
        blocked by (blockedBy), and its sub-issues
      - every issue that waits on it, recursively: one GitHub records it blocking, and its
        parent
      Each row: the reference, the title, the executor ("agent", or "person: @login,..."
      from the assignees of a person's item, an issue labelled human or role:<name> in any
      case; with no assignee, its role:<name> labels, sorted and joined by commas, or
      "person: none" for one labelled human alone; "pull request" for a
      pull request an item depends on; what an open one depends on is its holds (its body's
      reading's depends= and its trusted waits-on pairs, S-160-23), read from a trusted
      author's pull request alone with --trusted-only, and the walk follows them, spec 041),
      and the state: CLOSED (an issue closed in
      any way, a pull request merged or closed), CYCLE (<loop>) for an open issue on a
      cycle, BLOCKED with the holds still open, READY (an open issue nothing open holds),
      or OPEN (a pull request still open). A hold that can't be read counts as open.
      A cycle (spec 041) is a loop of open issues each holding the next through an open
      hold of any kind, among the items read; a closed, UNTRUSTED, or UNREADABLE item is on
      none. An item's loop is the shortest through it, rotated to start at its least
      reference (owner, repo, number, case ignored), ties broken by the least sequence,
      printed "a -> b -> a"; an item that waits on a cycle without being on it stays
      BLOCKED. A READY issue whose repo has no [agents] table in
      .github/shipmill.toml on its default branch, or no such file (404), ends in NO_GATE:
      nothing will take it up. The config is read once per repo, only for a repo with a
      READY issue. An item that can't be read (no access, no such issue) is one row,
      owner/repo#N UNREADABLE, and the chain goes on past what could be read. Several
      references print the union of their chains, each item once, the GitHub reads shared.
      With --trusted-only, an issue whose author is neither the --bot-login nor trusted by
      an origin, the repo of one of the references the walk starts from, is one row,
      owner/repo#N UNTRUSTED: its state still holds what waits on it, but nothing it says
      is read or followed (D-16). An origin trusts the author of one of its own issues who
      is an OWNER, MEMBER, or COLLABORATOR there; an issue in any other repo, where an
      outsider may own their own, is trusted only when its author is an origin's owner or
      its collaborator (one "gh api repos/<origin>/collaborators/<login>" per origin and
      login, 204 trusted, 404 not; a deleted author or another App's bot never). When
      the forge refuses the relation fields (a GitHub Enterprise Server without issue
      dependencies or sub-issues), the walk reads the records of waits alone and prints one
      "note: native relations unavailable: <first error line>" line to stderr.
      --json prints the rows as one JSON object, {"rows": [...]}, each row with ref, title,
      executor, state, holds (the open ones), waits_on and waited_on_by (every item it is
      linked to, open or closed), gate ("NO_GATE" or null), cycle (a CYCLE row's loop, the
      first reference repeated at the end, else null), kind ("issue", "pull", or
      null for an UNREADABLE item), and trusted (false for an item, issue or pull request, whose
      author --trusted-only doesn't trust, null for an UNREADABLE item, else true; spec 153: an
      UNTRUSTED row's kind is "issue", its state still UNTRUSTED). Each row also says what
      it holds and waits for (spec 086), computed from the items read:
      - held: how many distinct open issues wait on it, directly or through others, along
        open holds (a record of a wait, blockedBy, a sub-issue); never itself, so its own
        cycle adds nothing, and only an issue whose holds were read counts: an UNTRUSTED,
        UNREADABLE, or closed issue adds nothing
      - held_direct: how many of those name it among their own open holds
      - milestones: the milestones of the issues counted in held, "owner/repo title",
        sorted, each once
      - waiting_for: for an open issue the first that applies of "decision" (labelled
        needs-decision), "cycle", "items" (an open hold), "upstream", "postponed" (each
        labelled so), "maintainer" (a person's item labelled human or role:maintainer),
        "person" (any other person's item), "pull request" (an open pull request closes it),
        "no gate" (NO_GATE), else "agent"; "pull request" for an open pull request,
        "untrusted" and "unreadable" for those items, null for a closed item
      - idle_days: whole days since the newest of the issue's updatedAt and each open
        closing pull request's updatedAt; null for an item that isn't an open issue
      The table lines and the exit codes don't show them.

      Exit 1 when any row is NO_GATE or CYCLE, else 0; 2 on a
      malformed reference, a starting reference that can't be read or is a pull request,
      an issue it follows with more than 100 labels, assignees, or relations of one kind
      (not paged; an UNTRUSTED one's are never read), a config that can't be parsed, or any gh failure other than an
      unreadable item, a missing config, or a 404 from the collaborator check.

impact, stalled, and path are three views of show's one walk and its rows (spec 086): they
      take show's --trusted-only and --bot-login, write nothing on GitHub, and exit 2 on what
      show exits 2 on. --repo OWNER/NAME (repeatable) adds every open issue of the repo as a
      start, read in pages of 100, beside any references; its repo is an origin as a
      reference's is. A view's line shows "-" for an idle_days or waiting_for that is null,
      and no title for an UNTRUSTED or UNREADABLE item.
      - impact prints the items with held of 1 or more, most held first, then held_direct,
        then the reference: "<ref> holds <held> (<held_direct> directly), waits for
        <waiting_for>, idle <d>d", then " milestones: <list>" when it has any, then two spaces
        and the title. --json prints {"rows": [...]} with show's row fields. Exit 0
      - stalled prints the heads (an open issue with held of 1 or more whose waiting_for is
        neither items nor cycle) idle --days N or more (default 7; below 1 exits 2), most
        held first, then the longest idle, then the reference, in impact's shapes. Exit 1
        when it prints a row, else 0
      - path prints a milestone's path to release: every open issue in the open milestone of
        that exact title in --repo (exactly one, and no references), and every open item they
        wait on, recursively, each once. decision items first, then maintainer ones, then the
        rest; within each, by held_in_path (how many items of the path wait on it) most
        first, then the reference: "<ref> waits for <waiting_for>, holds <n> in the path,
        idle <d>d", two spaces and the title. --json prints {"milestone": TITLE, "rows":
        [...]}, show's row fields and held_in_path. No open milestone of that title exits 2,
        'error: no open milestone "<TITLE>" in OWNER/NAME'; one with nothing open prints
        "milestone <TITLE>: nothing open". Exit 0

Needs the gh CLI, authenticated, and for link with an [agents] section uvx.

The logic of github-issue-triage's chains.py, moved as it is (spec 148, S-148-9): the script keeps
the guard and the shim, and `shipmill script chains` and `shipmill link` call main here.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import datetime as dt
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn
from urllib.parse import quote

from shipmill import cli_command, command_marks, item_marks, item_rules, plan_marks, readings
from shipmill.agent_marker import marked
from shipmill.domain import author as author_rules
from shipmill.errors import ReleaseError
from shipmill.forge import permission
from shipmill.model import ItemRef, Kind, Labels
from shipmill.scripts import gh_call
from shipmill.state import triage as _triage

# What an item depends on beyond its relations (S-160-23), and the holds GitHub records, as
# triage_state.py reads them: its logic is shipmill.state.triage since spec 148 (S-148-5), its
# rules shipmill.item_rules since #3114
DECISION_LABEL = item_rules.DECISION_LABEL
MAINTAINER = _triage.MAINTAINER
PROJECT_HELD_LABEL = item_rules.PROJECT_HELD_LABEL
PROJECT_LABEL = item_rules.PROJECT_LABEL
TRUSTED = _triage.TRUSTED
UPSTREAM_LABEL = item_rules.UPSTREAM_LABEL
is_check = item_rules.is_check
item_roles = item_rules.item_roles
login = _triage.login
native_holds = item_rules.native_holds
ref_state = item_rules.ref_state
same_login = _triage.same_login
shortest_loop = item_rules.shortest_loop
timestamp = _triage.timestamp
pull_depends = _triage.pull_depends
own_waits = _triage.own_waits
comment_id = _triage.comment_id
item_depends = _triage.item_depends
app_texts = _triage.app_texts
ANY_APP = _triage.ANY_APP
PULL_DEPENDS = _triage.PULL_DEPENDS
COMMENT = _triage.COMMENT

Variables = dict[str, str | int]
# Runs one GraphQL query with its variables and returns the parsed response, errors and
# all; a failure with no GraphQL response (auth, network) exits 2
Runner = Callable[[str, Variables], dict[str, Any]]
# Reads a repo's .github/shipmill.toml on its default branch: its text, or None when there
# is no such file; any other failure exits 2
Contents = Callable[[str], str | None]
# Whether a login is a collaborator of a repo (owner/name): True or False, exit 2 on any
# failure other than GitHub's answer
Standing = Callable[[str, str], bool]
Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]
# Sets an issue's body to the text given; any failure exits 2
Edit = Callable[[ItemRef, str], None]
# Posts a comment on an issue or pull request; any failure exits 2
Comment = Callable[[ItemRef, str], None]
# S-160-23: records that an issue or a pull request waits on an item as `shipmill wait` does, its
# waits-on comment by the App, with the reason it gives; any failure exits 2
Wait = Callable[[ItemRef, ItemRef, str], None]
# Deletes a comment of an item's repo by its databaseId; any failure exits 2
Delete = Callable[[ItemRef, int], None]
# Adds (True) or removes (False) a label on an issue; any failure exits 2
Label = Callable[[ItemRef, str, bool], None]

# a user's login, as a URL path segment; an Enterprise Managed User's is handle_shortcode
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,38}")
# GraphQL errors that are no refusal of the relation: the run fails instead
TRANSIENT = frozenset({"RATE_LIMITED"})
# The forge refusing the relation: a schema without the field or mutation (GitHub
# Enterprise Server without issue dependencies or sub-issues), or the forge declining
# this link (a child with another parent, a token not allowed to). Any other error (a
# timeout, an internal error, a node not found) fails the run instead, save NOT_FOUND on a
# blocked-by write after both issues resolved (native's unread, #2477)
REFUSAL_TYPES = frozenset({"UNPROCESSABLE", "FORBIDDEN"})
UNDEFINED = re.compile(r"doesn't exist on type|isn't a defined input type")
PAGE = 100
ORIGIN = re.compile(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$")  # an origin URL's owner/name, as shipmill reads it

# S-160-23: an issue or a pull request with what item_depends reads, so link finds a record of the
# wait already there (an issue's `item depends=` pair, or the App's waits-on comment) and unlink the
# comment to delete
RESOLVE = (
    """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issueOrPullRequest(number: $number) {
      __typename ... on Issue { id labels(first: 100) { nodes { name } } """
    + PULL_DEPENDS
    + """ }
      ... on PullRequest { id """
    + PULL_DEPENDS
    + """ }
    }
  }
}
"""
)
# #2100: a goal's plan (spec 028), whose accepted body a link never edits: labelled goal-plan
# (product-intake's intake_state.py PLAN_LABEL), or its body opening with the plan pair
# (plan_marks.plan, spec 160)
PLAN_LABEL = "goal-plan"
BLOCKED_BY = """
query($id: ID!, $size: Int!, $cursor: String) {
  node(id: $id) {
    ... on Issue { blockedBy(first: $size, after: $cursor) { pageInfo { hasNextPage endCursor } nodes { id } } }
  }
}
"""
# Spec 126, S-160-23: the label on an open issue whose record of a wait (its `item depends=` pair,
# or the App's waits-on comment) names an item no blocked-by relation of it records, and the read of
# every blocker of an issue that tells whether one is left
TEXT_WAIT = "text-wait"
BLOCKERS = """
query($id: ID!, $size: Int!, $cursor: String) {
  node(id: $id) {
    ... on Issue {
      blockedBy(first: $size, after: $cursor) {
        pageInfo { hasNextPage endCursor } nodes { number repository { nameWithOwner } }
      }
    }
  }
}
"""
PARENT = """
query($id: ID!) {
  node(id: $id) { ... on Issue { parent { id } } }
}
"""
ADD_BLOCKED_BY = """
mutation($issue: ID!, $blocking: ID!) {
  addBlockedBy(input: {issueId: $issue, blockingIssueId: $blocking}) { issue { id } }
}
"""
ADD_SUB_ISSUE = """
mutation($issue: ID!, $sub: ID!) {
  addSubIssue(input: {issueId: $issue, subIssueId: $sub}) { issue { id } }
}
"""
REMOVE_BLOCKED_BY = """
mutation($issue: ID!, $blocking: ID!) {
  removeBlockedBy(input: {issueId: $issue, blockingIssueId: $blocking}) { issue { id } }
}
"""
REMOVE_SUB_ISSUE = """
mutation($issue: ID!, $sub: ID!) {
  removeSubIssue(input: {issueId: $issue, subIssueId: $sub}) { issue { id } }
}
"""

# -- show: the items of a chain, read CHUNK at a time in one query, each under an alias
CHUNK = 20
LINKS = 100  # a connection's one page; an issue with more fails rather than read short
HUMAN_LABEL = "human"  # a person's item: its assignees do it (spec 017)
ROLE_PREFIX = "role:"  # a role's item, a person's item as a human one (spec 036)
CONFIG = ".github/shipmill.toml"
UNREADABLE_TYPES = frozenset({"NOT_FOUND", "FORBIDDEN"})  # no such repo or issue, or no access
HELD = "pageInfo { hasNextPage } nodes { number state stateReason repository { nameWithOwner } }"
LINKED = "pageInfo { hasNextPage } nodes { number repository { nameWithOwner } }"
# The forge's relations, asked for until it refuses them (a GitHub Enterprise Server
# without issue dependencies or sub-issues): then the walk reads text holds alone
NATIVE_SHOW = ("blockedBy", "subIssues", "blocking", "parent")
# a sub-issue's title and body tell a project's check issue (S-106-29), and a parent's state
# and labels a started project's head, which no walk reads as held on its check issue
SUB = "pageInfo { hasNextPage } nodes { number state stateReason title body repository { nameWithOwner } }"
PARENT_FIELDS = (
    "number state repository { nameWithOwner } "
    f"labels(first: {LINKS}) {{ pageInfo {{ hasNextPage }} nodes {{ name }} }}"
)
NATIVE_ITEM = f"""
        blockedBy(first: {LINKS}) {{ {HELD} }}
        subIssues(first: {LINKS}) {{ {SUB} }}
        blocking(first: {LINKS}) {{ {LINKED} }}
        parent {{ {PARENT_FIELDS} }}"""
NATIVE_NAMED = re.compile(r"\b(?:" + "|".join(NATIVE_SHOW) + r")\b")
CLOSERS = "closedByPullRequestsReferences"  # the pull requests that close an issue (spec 086)
CLOSING = "pageInfo { hasNextPage } nodes { state updatedAt }"


def item_fields(native: bool) -> str:
    """An item's fields; without native, a forge's that has no issue relations"""
    return f"""
      __typename
      ... on Issue {{
        number title state stateReason body updatedAt createdAt lastEditedAt
        author {{ __typename login }} authorAssociation
        repository {{ nameWithOwner }}
        comments(last: 50) {{ {_triage.WINDOW_INFO} nodes {{ {COMMENT} }} }}
        milestone {{ title }}
        labels(first: {LINKS}) {{ pageInfo {{ hasNextPage }} nodes {{ name }} }}
        assignees(first: {LINKS}) {{ pageInfo {{ hasNextPage }} nodes {{ login }} }}
        {CLOSERS}(first: {LINKS}) {{ {CLOSING} }}{NATIVE_ITEM if native else ""}
      }}
      ... on PullRequest {{
        title state repository {{ nameWithOwner }} {PULL_DEPENDS}
      }}
"""


def items_query(count: int, native: bool = True) -> str:
    """One query reading count items, the i-th under alias i<i> with variables $o<i>,
    $n<i>, $k<i>"""
    fields = item_fields(native)
    params = ", ".join(f"$o{i}: String!, $n{i}: String!, $k{i}: Int!" for i in range(count))
    aliases = "\n".join(
        f"  i{i}: repository(owner: $o{i}, name: $n{i}) {{ issueOrPullRequest(number: $k{i}) {{{fields}  }} }}"
        for i in range(count)
    )
    return f"query({params}) {{\n{aliases}\n}}\n"


# S-153-5: an item's reference is model.ItemRef: its equality and hash (the repo compared case-blind,
# the number) find one item however it is spelled, its str keeps the spelling read, and its owner and
# name are its repo's two parts


def owner_name(ref: ItemRef) -> tuple[str, str]:
    """ref's owner and name, as spelled"""
    owner, _, name = ref.repo.partition("/")
    return owner, name


def in_repo(ref: ItemRef, repo: str) -> bool:
    """Whether ref is an item of repo (owner/name), case ignored as GitHub ignores it"""
    return ref.repo.casefold() == repo.casefold()


def order(ref: ItemRef) -> tuple[str, str, int]:
    """The order rows, ties and loops keep: the owner, then the name, each case ignored, then the
    number. Not ItemRef's own order, which compares the whole repo, where a "-" or "." after an
    owner sorts before its "/" (ab-c/x before ab/x)"""
    owner, name = owner_name(ref)
    return owner.lower(), name.lower(), ref.number


@dataclass(frozen=True)
class Issue:
    """An issue, or of kind PULL a pull request, as link and unlink resolve it"""

    ref: ItemRef
    id: str
    body: str
    kind: Kind = Kind.ISSUE  # S-153-2
    plan: bool = False  # a goal's plan (#2100): its body stays as accepted
    labels: frozenset[str] = frozenset()  # an issue's label names, as resolve read them
    own: bool = False  # its body is shipmill's own (D-62, readings.own_body)
    depends: tuple[ItemRef, ...] = ()  # what it depends on beyond its relations (S-160-23)
    pair: tuple[ItemRef, ...] = ()  # an issue's: the `depends=` of the item pair that opens its own body
    held: tuple[tuple[ItemRef, int], ...] = ()  # an issue's: each own waits-on comment holding it, item and id
    wait: ItemRef | None = None  # a pull request's: the item its newest own waits-on pair holds it on
    waits: tuple[int, ...] = ()  # a pull request's: the databaseIds of its own waits-on comments (own_waits)

    @property
    def records(self) -> tuple[ItemRef, ...]:
        """S-160-23: the items an issue's records of a wait name, each once: its own body's `item
        depends=` pair and its own waits-on comments, which text-wait marks (spec 126)"""
        return tuple(dict.fromkeys((*self.pair, *(ref for ref, _ in self.held))))


class Refused(Exception):
    """The forge refused to read or write the native relation; its first error line"""


# spec 147: link's and unlink's refusal codes, the one object --json prints and shipmill reads
CYCLE = "CYCLE"
CROSS_REPO = "CROSS_REPO"
ISSUE_ON_PULL_REQUEST = "ISSUE_ON_PULL_REQUEST"
BAD_ARGUMENTS = "BAD_ARGUMENTS"
FAILED = "FAILED"


class Failure(SystemExit):
    """A refusal that exits 2: its code and its message (S-147-9). link and unlink print it as
    `error: <CODE>: <message>`, or as --json's object; every other command as `error: <message>`"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(2)
        self.code_name = code
        self.message = message


CODED: list[bool] = [False]  # while link or unlink runs, main prints a refusal with its code


def fail(message: str, code: str = FAILED) -> NoReturn:
    if not CODED[0]:
        sys.stderr.write(f"error: {message}\n")
    raise Failure(code, message)


# gh_call (shipmill.scripts.gh_call, github-ship-watch's gh_call.py until spec 148): the one way
# shipmill's scripts run gh, a read that failed on a transient error run once more (S-011-11, #2117)


def capture(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return gh_call.run(cmd)


def gh_graphql(
    query: str, variables: Variables, gh: Sequence[str] = ("gh",), execute: Execute = capture
) -> dict[str, Any]:
    """The default runner: one ``gh api graphql`` call, through the gh command gh names
    (plain gh, or `shipmill gh` for a write as the App). gh exits 1 on GraphQL errors with
    the response on stdout: that response comes back for the caller to classify. Any other
    failure, a `shipmill gh` exit 2 among them, prints its message and exits 2"""
    cmd = [*gh, "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        cmd += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    proc = execute(cmd)
    try:
        response = json.loads(proc.stdout)
    except ValueError:
        response = None
    if isinstance(response, dict) and (proc.returncode == 0 or response.get("errors")):
        return response
    sys.stderr.write(proc.stderr or f"error: {' '.join(gh)} api graphql exited {proc.returncode}\n")
    raise SystemExit(2)


def gh_runner(gh: Sequence[str], execute: Execute = capture) -> Runner:
    """A runner whose every call goes through the gh command gh names"""
    return lambda query, variables: gh_graphql(query, variables, gh, execute)


def gh_editor(gh: Sequence[str], execute: Execute = capture) -> Edit:
    """The body edit through the gh command gh names: one REST `gh api -X PATCH
    repos/<owner>/<repo>/issues/<n> -F body=@<file>`, the body written to a file byte for byte,
    so no size meets the argument limit. Not GraphQL's updateIssue, which `shipmill gh` refuses
    since it can't keep the record's origin (spec 050). A failure, a `shipmill gh` exit 2 among
    them, prints gh's message and exits 2"""

    def edit(ref: ItemRef, body: str) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "body.md"
            path.write_text(body, encoding="utf-8", newline="")
            endpoint = f"repos/{ref.repo}/issues/{ref.number}"
            proc = execute([*gh, "api", "-X", "PATCH", endpoint, "-F", f"body=@{path}"])
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr or f"error: {' '.join(gh)} api -X PATCH {endpoint} exited {proc.returncode}\n")
            fail(f"editing the body of {ref} failed")

    return edit


def gh_commenter(gh: Sequence[str], execute: Execute = capture) -> Comment:
    """unlink's comment through the gh command gh names: one REST `gh api -X POST
    repos/<owner>/<repo>/issues/<n>/comments -F body=@<file>`, which comments on a pull request
    too. A failure, a `shipmill gh` exit 2 among them, prints gh's message and exits 2"""

    def post(ref: ItemRef, body: str) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "comment.md"
            path.write_text(body, encoding="utf-8", newline="")
            endpoint = f"repos/{ref.repo}/issues/{ref.number}/comments"
            proc = execute([*gh, "api", "-X", "POST", endpoint, "-F", f"body=@{path}"])
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr or f"error: {' '.join(gh)} api -X POST {endpoint} exited {proc.returncode}\n")
            fail(f"commenting on {ref} failed")

    return post


def wait_text(on: ItemRef, why: str, repo: str) -> str:
    """The comment `shipmill wait` posts for a hold (wait.body): the waits-on pair naming on, the
    reason under it, and the agent marker"""
    return marked(f"{command_marks.wait_pair(command_marks.WaitMark(on), repo)}\nWaits for: {why}.")


def gh_waiter(gh: Sequence[str], execute: Execute = capture) -> Wait:
    """S-160-23: a waits-on comment through the operation that writes it, `shipmill wait`, whose
    own route alone `shipmill gh` lets post the pair (WAIT_BY_OPERATION, S-147-10): `shipmill
    wait <n> -R <repo> --on <M> --why <why> --linked`, the writes' `shipmill gh` command with
    `wait` in place of `gh`, --linked since link wrote (or was refused) the relation and its
    label already, so wait writes neither again (#3037). Through plain gh (no [agents]
    section), which guards no pair, the comment `shipmill wait` composes, posted as
    gh_commenter posts one. `shipmill gh --product`'s token has no wait: a link through it
    exits 2, naming the command to run in that repo's checkout. A failure prints its message
    and exits 2"""

    def wait(ref: ItemRef, on: ItemRef, why: str) -> None:
        if list(gh) == ["gh"]:
            gh_commenter(gh, execute)(ref, wait_text(on, why, ref.repo))
            return
        if "--product" in gh:
            fail(
                f"{ref} waits on {on} with no relation to hold it, and the wait command writes its waits-on comment "
                f"through the session's own token, never --product's: run `{cli_command()} wait {ref.number} --on "
                f'{on} --why "<what it waits for>"` in {ref.repo}\'s checkout'
            )
        command = [
            *gh[: len(gh) - 1],
            "wait",
            str(ref.number),
            "-R",
            ref.repo,
            "--on",
            str(on),
            "--why",
            why,
            "--linked",
        ]
        proc = execute(command)
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr or f"error: {' '.join(command)} exited {proc.returncode}\n")
            fail(f"recording that {ref} waits on {on} failed")

    return wait


def gh_deleter(gh: Sequence[str], execute: Execute = capture) -> Delete:
    """unlink's delete of a pull request's waits-on comment through the gh command gh names: one
    REST `gh api --silent -X DELETE repos/<owner>/<repo>/issues/comments/<id>` (S-160-23). A
    failure, a `shipmill gh` exit 2 among them, prints gh's message and exits 2"""

    def delete(ref: ItemRef, comment_id: int) -> None:
        cmd = [*gh, "api", "--silent", "-X", "DELETE", f"repos/{ref.repo}/issues/comments/{comment_id}"]
        proc = execute(cmd)
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr or f"error: {' '.join(cmd)} exited {proc.returncode}\n")
            fail(f"deleting the comment {comment_id} on {ref} failed")

    return delete


def gh_labeler(gh: Sequence[str], execute: Execute = capture) -> Label:
    """The text-wait label's write through the gh command gh names (spec 126, D-54): REST's
    `gh api -X POST repos/<owner>/<repo>/issues/<n>/labels -f labels[]=<name>`, which takes a
    label the repo lacks too, or `gh api -X DELETE .../labels/<name>`. A failure, a `shipmill
    gh` exit 2 among them, prints gh's message and exits 2"""

    def label(ref: ItemRef, name: str, add: bool) -> None:
        endpoint = f"repos/{ref.repo}/issues/{ref.number}/labels"
        if add:
            cmd = [*gh, "api", "--silent", "-X", "POST", endpoint, "-f", f"labels[]={name}"]
        else:
            cmd = [*gh, "api", "--silent", "-X", "DELETE", f"{endpoint}/{quote(name, safe='')}"]
        proc = execute(cmd)
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr or f"error: {' '.join(cmd)} exited {proc.returncode}\n")
            fail(f"{'adding' if add else 'removing'} the label {name} on {ref} failed")

    return label


def writer(checkout: Path) -> list[str]:
    """The gh command link's writes go through (#526, D-14, spec 050): with an [agents]
    section in the checkout's .github/shipmill.toml, `shipmill gh` as `uvx shipmill==<the
    plugin's version>` (spec 031), so the relation and the body edit are the App's, or the
    host's with the agent marker under identity = "host"; without one, plain gh, the host's
    login. It is watch_state.py's gh_writer, the one reading every skill script's
    writes share; a config it refuses, or a broken plugin.json, exits 2 before any write"""
    ws = watch_module()
    try:
        command: list[str] = ws.gh_writer(checkout)
    except ws.Refused as refused:
        sys.stderr.write(f"{refused}\n")
        raise SystemExit(2) from None
    return command


def app_writes(checkout: Path) -> bool:
    """S-160-23: whether link's writes post as the App: the checkout's config sets [agents]
    app_id (watch_state.py's gh_writer, D-14); a config it refuses exits 2 as writer does"""
    ws = watch_module()
    here = checkout.resolve()
    top = next((folder for folder in (here, *here.parents) if (folder / ".git").exists()), here)
    path = top / ws.POLICY
    if not path.is_file():
        return False
    try:
        table = ws.agents_table(path.read_text(encoding="utf-8"), path)
    except ws.Refused as refused:
        sys.stderr.write(f"{refused}\n")
        raise SystemExit(2) from None
    return table is not None and "app_id" in table


@dataclass(frozen=True)
class Product:
    """The checkout's [product] table (spec 038): home in a component, repos in the home repo;
    origin, the checkout's own repo as its origin remote names it (None when it can't be told)"""

    top: Path
    home: str | None
    repos: tuple[str, ...]
    origin: str | None

    def is_origin(self, ref: ItemRef) -> bool:
        return self.origin is not None and in_repo(ref, self.origin)

    def is_listed(self, ref: ItemRef) -> bool:
        return any(in_repo(ref, repo) for repo in self.repos)

    def same_owner(self, ref: ItemRef) -> bool:
        """Whether ref's owner is the home's (the checkout's origin), so the product token for
        ref's repo covers the home repo too (S-038-8)"""
        return self.origin is not None and owner_name(ref)[0].lower() == self.origin.partition("/")[0].lower()


def checkout_top(checkout: Path) -> Path:
    """The checkout's top folder, found from a subfolder as watch_state.py's gh_writer and
    `shipmill gh` find it: the nearest folder holding a .git"""
    here = checkout.resolve()
    return next((folder for folder in (here, *here.parents) if (folder / ".git").exists()), here)


def origin_of(top: Path, execute: Execute = capture) -> str | None:
    """The checkout's GitHub origin as owner/name, read as shipmill reads it (cli._origin_repo);
    None without an origin remote or one on GitHub"""
    proc = execute(["git", "-C", str(top), "remote", "get-url", "origin"])
    if proc.returncode != 0:
        return None
    found = ORIGIN.search(proc.stdout.strip())
    return found.group(1) if found else None


def product_of(checkout: Path, execute: Execute = capture) -> Product | None:
    """The checkout's [product] table, read with watch_state.py's reader as shipmill's
    ProductConfig checks it; None without a config or a [product] table, so link is as before.
    A table it refuses, repos without [agents] app_id, or a table naming the checkout's own
    repo (S-038-3) exits 2"""
    top = checkout_top(checkout)
    path = top / CONFIG
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if not text:
        return None
    ws = watch_module()
    try:
        home, repos = ws.product_home(text, path), ws.product_repos(text, path)
        agents = ws.agents_table(text, path) if repos is not None else None
    except ws.Refused as refused:
        sys.stderr.write(f"{refused}\n")
        raise SystemExit(2) from None
    if home is None and repos is None:
        return None
    if repos is not None and "app_id" not in (agents or {}):
        fail(f"{path}: [product] repos needs [agents] app_id; the coordinator's token comes from that App (D-47)")
    origin = origin_of(top, execute)
    if origin is not None and home is not None and home.lower() == origin.lower():
        fail(f"{path}: [product] home names {home}, this checkout's own repo; a repo never names itself")
    if origin is not None and any(repo.lower() == origin.lower() for repo in repos or ()):
        fail(f"{path}: [product] repos lists {origin}, this checkout's own repo; a repo never names itself")
    return Product(top, home, tuple(repos or ()), origin)


def refuse_outside(product: Product | None, refs: Sequence[ItemRef], coordinated: bool) -> None:
    """Spec 038, before any read or write. In a component ([product] home), a reference to
    another repo than the checkout's origin exits 2 naming D-47 (S-038-11). With --product
    (coordinated), a checkout without [product] repos, or a reference in neither a listed repo
    nor the home repo (the checkout's origin), exits 2 (S-038-29). Without [product], nothing"""
    if coordinated:
        if product is None or not product.repos:
            fail(
                f"--product is the coordinator's: it needs [product] repos in {CONFIG}, which only the "
                "product's home repo has (D-47)",
                BAD_ARGUMENTS,
            )
        home = product.origin or "the checkout's origin, which can't be told"
        for ref in refs:
            if not product.is_listed(ref) and not product.is_origin(ref):
                fail(
                    f"--product links only the product's repos: {ref} is in neither a repo [product] repos "
                    f"lists ({', '.join(product.repos)}) nor the home repo ({home})",
                    CROSS_REPO,
                )
        return
    if product is None or product.home is None:
        return
    own = product.origin or "the checkout's origin, which can't be told"
    for ref in refs:
        if not product.is_origin(ref):
            fail(
                f"{ref} is in another repo than this one ({own}), a component of {product.home} "
                "([product] home): an item here waits only on items in the same repo (D-47); report work "
                "for another repo in this repo, labelled upstream. A link across the product's repos is "
                f"the coordinator's, from {product.home} with --product",
                CROSS_REPO,
            )


def refuse_home_blocker(product: Product, target: ItemRef, other: ItemRef) -> None:
    """D-60, kept by D-163: --product links a listed issue as blocked by another listed one, and
    a home issue as blocked by any, but never a listed issue as blocked by a home-repo item;
    exits 2 before any read"""
    if not product.is_origin(target) and product.is_origin(other):
        fail(
            f"{target} is in a listed repo of the product and {other} in its home repo: no component "
            "issue waits on a home-repo item (D-60); file the component's part once the home item is "
            "done, or link the home issue as blocked by the component's",
            CROSS_REPO,
        )


def session_gh(product: Product) -> list[str]:
    """The coordinator's own `shipmill gh`, the session's token over the home repo"""
    command = writer(product.top)
    if command == ["gh"]:  # product_of refused repos without app_id: no App, no product token
        fail(f"--product needs [agents] app_id in {CONFIG}")
    return command


def product_reader(product: Product, ref: ItemRef, run: Runner, execute: Execute = capture) -> Runner:
    """The runner --product reads ref's repo through (S-038-29): a listed repo's through
    `shipmill gh --product <that repo>`, the product token, never plain gh; the home repo's
    through run, plain gh, as every other read"""
    command = product_read_command(product, ref)
    return run if command is None else gh_runner(command, execute)


def product_read_command(product: Product, ref: ItemRef) -> list[str] | None:
    """The gh command product_reader reads ref's repo through, None for the home repo's plain gh"""
    return None if product.is_origin(ref) else [*session_gh(product), "--product", ref.repo]


def listed_blocker_reader(product: Product, walk: Callable[[ItemRef], Runner]) -> Callable[[ItemRef], Runner | None]:
    """The runner drop_text_wait reads a home issue's blocker through: a listed blocker of the
    home's owner through its repo's token (walk), which sees a private one plain gh can't
    (D-163, #2595); any other through plain gh, as None says"""

    def own_token(ref: ItemRef) -> Runner | None:
        return walk(ref) if product.is_listed(ref) and product.same_owner(ref) else None

    return own_token


def product_walker(product: Product, run: Runner, execute: Execute = capture) -> Callable[[ItemRef], Runner]:
    """The runner --product's cycle walk reads each item through: a listed repo's through
    `shipmill gh --product <that repo>`, one runner per repo, as product_reader; any other's
    (the home repo's, or one a hold names outside the product) through run, plain gh, as
    show reads it"""
    runners: dict[str, Runner] = {}

    def read_for(ref: ItemRef) -> Runner:
        if not product.is_listed(ref):
            return run
        if ref.repo.lower() not in runners:
            runners[ref.repo.lower()] = gh_runner([*session_gh(product), "--product", ref.repo], execute)
        return runners[ref.repo.lower()]

    return read_for


def product_writer(product: Product, parent: ItemRef, child: ItemRef) -> list[str]:
    """The gh command --product's writes go through (S-038-29, S-126-19): `shipmill gh
    --product <the parent's repo>`, the token over the product's repos, when the parent (or the
    issue that waits, for --blocked-by) is in a listed repo. For a parent in the home repo,
    which [product] repos never lists: `shipmill gh --product <the child's repo>` (or the
    blocker's) when it is in a listed repo of the home's owner, since that token covers the home
    too (S-038-8, #1032) and so sees both issues, as addSubIssue and addBlockedBy need; else the
    session's own `shipmill gh`, with no --product (one in the home, or of another owner, whose
    token can't cover the home)"""
    command = session_gh(product)
    if not product.is_origin(parent):
        return [*command, "--product", parent.repo]
    if product.is_listed(child) and product.same_owner(child):
        return [*command, "--product", child.repo]
    return command


def parse_ref(text: str) -> ItemRef:
    """An owner/repo#N argument; any other text exits 2 as it did (ItemRef.parse's grammar is the
    one this command read: an owner and a name of [\\w.-], a number from 1)"""
    try:
        return ItemRef.parse(text.strip())
    except ReleaseError:
        fail(f"malformed reference {text!r}: want owner/repo#N", BAD_ARGUMENTS)


def first_line(errors: list[Any]) -> str:
    error = errors[0] if errors and isinstance(errors[0], dict) else {}
    message = str(error.get("message") or json.dumps(errors))
    return (message.strip().splitlines() or [message])[0]


def errors_of(response: dict[str, Any]) -> list[Any]:
    errors = response.get("errors") or []
    if errors and any(isinstance(e, dict) and e.get("type") in TRANSIENT for e in errors):
        fail(f"gh: {first_line(errors)}")
    return list(errors)


def resolve(
    run: Runner, ref: ItemRef, pull: bool = False, pull_code: str = BAD_ARGUMENTS, bot_login: str | None = None
) -> Issue:
    """The issue ref names, or with pull a pull request too (spec 041: the item that waits on a
    --blocked-by link); exits 2 naming it when it doesn't exist or is a pull request pull
    doesn't allow, the latter with pull_code (S-147-9). Its records of a wait are read as the
    triage read with bot_login reads them (S-160-23, D-62, D-16): its own body by app_texts and
    own_body, its waits-on comments by triage's issue_waits (ANY_APP a Bot's texts alone), so
    link takes as recorded exactly what triage counts, and a person's or an outsider's paste
    neither stands in for a record nor gets one written over it"""
    owner, name = owner_name(ref)
    response = run(RESOLVE, {"owner": owner, "name": name, "number": ref.number})
    errors = errors_of(response)
    if errors and all(isinstance(e, dict) and e.get("type") == "NOT_FOUND" for e in errors):
        fail(f"no issue {ref}: {first_line(errors)}")
    if errors:
        fail(f"reading {ref}: {first_line(errors)}")
    node = ((response.get("data") or {}).get("repository") or {}).get("issueOrPullRequest")
    if node is None:
        fail(f"no issue {ref}")
    # #2960: its older comments, so unlink finds every waits-on comment and link every record;
    # a page that can't be read fails as any read does, --json's FAILED object included (#3110)
    try:
        _triage.complete_thread(node, (owner, name), lambda query, names: run(query, dict(names)))
    except ReleaseError as exc:
        fail(str(exc))
    kind = node.get("__typename")
    if kind != "Issue" and not (pull and kind == "PullRequest"):
        fail(f"{ref} is a pull request, not an issue", pull_code)
    body = str(node["body"] or "")
    labels = frozenset(str(n.get("name")) for n in ((node.get("labels") or {}).get("nodes") or []))
    texts, login = app_texts(node, bot_login)
    own = readings.own_body(texts, login)
    plan = kind == "Issue" and goal_plan(node, body, own)
    if kind == "PullRequest":
        depends = tuple(ItemRef(f"{o}/{n}", k) for o, n, k in pull_depends(texts, (owner, name), login))
        pulled = own_waits(texts, (owner, name), login)
        ids = tuple(wait_id(ref, c) for c, _ in pulled)
        newest = pulled[-1][1] if pulled else None
        wait = newest.item if newest is not None and newest.holds else None
        return Issue(ref, str(node["id"]), body, Kind.PULL, own=own, depends=depends, wait=wait, waits=ids)
    pair = item_marks.depends(body, ref.repo) if own else ()
    waits = _triage.issue_waits(node, (owner, name), bot_login)
    held = tuple((w.item, wait_id(ref, c)) for c, w in waits if w.holds)
    # S-160-23: what it depends on is what records it, as triage's item_depends reads them; a
    # reading's depends= is no record link writes, so it is left to triage
    depends = tuple(dict.fromkeys((*pair, *_triage.holding_waits(waits))))
    return Issue(ref, str(node["id"]), body, Kind.ISSUE, plan, labels, own, depends, pair, held)


def wait_id(ref: ItemRef, node: Mapping[str, Any]) -> int:
    """S-160-23: the databaseId of a waits-on comment on the pull request ref, which unlink deletes"""
    found = comment_id(node)
    if found is None:
        fail(f"reading {ref}: GitHub gave a waits-on comment without its databaseId")
    return found


def goal_plan(node: dict[str, Any], body: str, own: bool) -> bool:
    """#2100: whether an issue is a goal's plan (spec 028): labelled goal-plan, or its body of
    shipmill's own (#3067, D-62: own) opens with the plan pair (spec 160); a pair a person typed is
    prose. A node without its labels reads by its pair alone"""
    labels = {str(n.get("name")) for n in ((node.get("labels") or {}).get("nodes") or [])}
    return PLAN_LABEL in labels or (own and plan_marks.plan(body) is not None)


def refusal(error: object) -> bool:
    """Whether a GraphQL error is the forge refusing the relation (see REFUSAL_TYPES)"""
    if not isinstance(error, dict):
        return False
    extensions = error.get("extensions")
    if isinstance(extensions, dict) and extensions.get("code") == "undefinedField":
        return True
    return error.get("type") in REFUSAL_TYPES or UNDEFINED.search(str(error.get("message", ""))) is not None


def native(run: Runner, query: str, variables: Variables, unread: Sequence[ItemRef] = ()) -> dict[str, Any]:
    """The node a relation query or mutation returns; Refused when the forge refuses it,
    exit 2 on any other error. With unread, the issues of a blocked-by write the writing token
    may not read after both resolved through the reads, NOT_FOUND is the writing token not
    reading one of them (#2477, #2595): Refused too, naming them"""
    response = run(query, variables)
    errors = errors_of(response)
    if errors and all(refusal(e) for e in errors):
        raise Refused(first_line(errors))
    if unread and errors and all(isinstance(e, dict) and e.get("type") == "NOT_FOUND" for e in errors):
        raise Refused(f"the writing token can't read {' or '.join(str(ref) for ref in unread)}")
    if errors:
        fail(f"gh: {first_line(errors)}")
    data: dict[str, Any] = response.get("data") or {}
    return data


def blocked_by(run: Runner, issue: Issue, blocking: Issue) -> bool:
    """Whether the forge records issue as blocked by blocking"""
    seen: set[str] = set()
    variables: Variables = {"id": issue.id, "size": PAGE}
    while True:
        node = native(run, BLOCKED_BY, variables).get("node") or {}
        if "blockedBy" not in node:
            raise Refused(f"{issue.ref} has no blockedBy")
        page = node["blockedBy"]
        if any(n.get("id") == blocking.id for n in page["nodes"]):
            return True
        cursor = page["pageInfo"]["endCursor"] if page["pageInfo"]["hasNextPage"] else None
        if cursor is None:
            return False
        if cursor in seen:
            fail(f"GitHub reported more blockedBy issues of {issue.ref}, but the page cursor did not advance")
        seen.add(cursor)
        variables = {**variables, "cursor": cursor}


def is_child(run: Runner, parent: Issue, child: Issue) -> bool:
    """Whether the forge records child as a sub-issue of parent"""
    node = native(run, PARENT, {"id": child.id}).get("node") or {}
    if "parent" not in node:
        raise Refused(f"{child.ref} has no parent field")
    return (node["parent"] or {}).get("id") == parent.id


def blockers(run: Runner, issue: Issue) -> set[ItemRef]:
    """Every issue the forge records issue as blocked by; Refused when the forge has no
    blockedBy"""
    seen: set[str] = set()
    found: set[ItemRef] = set()
    variables: Variables = {"id": issue.id, "size": PAGE}
    while True:
        node = native(run, BLOCKERS, variables).get("node") or {}
        if "blockedBy" not in node:
            raise Refused(f"{issue.ref} has no blockedBy")
        page = node["blockedBy"]
        found.update(ref_of(n) for n in page["nodes"])
        cursor = page["pageInfo"]["endCursor"] if page["pageInfo"]["hasNextPage"] else None
        if cursor is None:
            return found
        if cursor in seen:
            fail(f"GitHub reported more blockedBy issues of {issue.ref}, but the page cursor did not advance")
        seen.add(cursor)
        variables = {**variables, "cursor": cursor}


def unrecorded(records: Sequence[ItemRef], recorded: set[ItemRef]) -> list[ItemRef]:
    """Spec 126, S-160-23: each item an issue's records of a wait name (Issue.records: the
    `item depends=` pair of its own body, the App's waits-on comments) that no blocked-by relation
    of it records (recorded, each blocker)"""
    return [ref for ref in records if ref not in recorded]


def no_label(ref: ItemRef, name: str, add: bool) -> None:
    """The label writer of a caller that gave write and edit but no label: refused when the call
    would change one, so no write is silently left out"""
    raise ValueError(f"main takes label with write and edit: {'adding' if add else 'removing'} {name} on {ref}")


def drop_text_wait(
    run: Runner,
    issue: Issue,
    records: Sequence[ItemRef],
    label: Label,
    lines: list[str],
    added: ItemRef | None = None,
    removed: ItemRef | None = None,
    blocker_reader: Callable[[ItemRef], Runner | None] | None = None,
) -> None:
    """S-126-8: take text-wait off issue when it carries it and records, its records of a wait
    after the call, name no item left that no blocked-by relation records, the relation the call
    added (added) counted and the one it removed (removed) not. The relations are read only when
    the label is there, through run; while a record is left unrecorded, again through
    blocker_reader(each item a record names) when it gives a runner, the blocker's own token,
    which sees a private blocker run can't (D-163, #2595). A forge without them records none"""
    if TEXT_WAIT not in issue.labels:
        return

    def read(through: Runner) -> set[ItemRef]:
        try:
            return blockers(through, issue)
        except Refused:
            return set()

    def left(recorded: set[ItemRef]) -> list[ItemRef]:
        counted = recorded | ({added} if added is not None else set())
        return unrecorded(records, counted - ({removed} if removed is not None else set()))

    recorded = read(run)
    if left(recorded) and blocker_reader is not None:
        readers: dict[int, Runner] = {}
        for ref in records:
            reader = blocker_reader(ref)
            if reader is not None and reader is not run:
                readers.setdefault(id(reader), reader)
        for reader in readers.values():
            recorded |= read(reader)
    if left(recorded):
        return
    label(issue.ref, TEXT_WAIT, False)
    lines.append(f"removed label {TEXT_WAIT} from {issue.ref}")


def reason(refused: str) -> str:
    """The one line a waits-on comment's `Waits for:` gives for a wait the forge refused to hold:
    the refusal's text on one line, with no `@`, so it mentions no one (D-61)"""
    said = re.sub(r"\s+", " ", refused).replace("@", "").strip().rstrip(".")
    return f"the forge refused the blocked-by relation ({said})"


def record(
    issue: Issue, other: ItemRef, why: str, edit: Edit, wait: Wait | None, by_wait: bool, lines: list[str]
) -> None:
    """S-160-23: the record of a wait the forge can't hold as a relation, where only shipmill writes
    and no person's edit unbinds it, unless the issue already depends on other: on shipmill's own
    issue, other added to the `item depends=` pair that opens its body (item_marks.with_depends),
    its other lines byte for byte; on a person's issue, whose body's pairs count for nothing (D-62),
    or on shipmill's own whose body another kind's pair opens, the App's waits-on comment, through
    wait (`shipmill wait`). With by_wait, the call is `shipmill wait`'s own, whose comment is the
    one record (S-147-4): nothing more is written"""
    if other in issue.depends:
        return
    if by_wait:  # S-147-4: `shipmill wait`'s own comment is the one record, so no pair beside it
        return
    if issue.own:
        body = item_marks.with_depends(issue.body, issue.ref.repo, (*issue.pair, other))
        if body is not None:
            edit(issue.ref, body)
            lines.append(f"added to {issue.ref}: depends={other} in its item pair")
            return
    if wait is None:
        raise ValueError("link takes a wait writer for a wait no relation holds")
    wait(issue.ref, other, why)
    lines.append(f"added to {issue.ref}: a waits-on comment on {other} (`{cli_command()} wait`)")


def link(
    run: Runner,
    target: ItemRef,
    other: ItemRef,
    child: bool,
    write: Runner,
    edit: Edit,
    text: bool = True,
    run_other: Runner | None = None,
    read_for: Callable[[ItemRef], Runner] | None = None,
    label: Label | None = None,
    run_relation: Runner | None = None,
    write_reads: frozenset[ItemRef] = frozenset(),
    blocker_reader: Callable[[ItemRef], Runner | None] | None = None,
    wait: Wait | None = None,
    by_wait: bool = False,
    bot_login: str | None = None,
) -> int:
    """Reads of target's repo go through run, those of other's (resolving it, and whether the
    child has its parent) through run_other, run when None; whether target is already blocked
    by other through run_relation, run when None; the walk of what other waits on
    reads each item through read_for(its ref), run for each when None; the relation's mutation
    through write, the record of a wait the forge refused through edit (an issue's own body) or
    wait (a waits-on comment, `shipmill wait`), and the text-wait label through label.
    write_reads holds each of target and other that resolved through write's own
    token: a NOT_FOUND on the blocked-by write names the other one, or both when neither did
    (#2595). blocker_reader gives drop_text_wait the runner of a blocker's own token. Without
    text (--no-text), only the relation: no record, and a refusal exits 2. A link that would
    close a cycle exits 2 before any write. A pull request that waits (--blocked-by, spec 041)
    has no native relation: its link is a waits-on comment on shipmill's own, through wait, and
    none on a person's (pull_link, S-160-23). It alone may wait on a pull request (spec 137),
    whose cycle walk runs along what open pull requests depend on.

    S-160-23: the relation is the link; only where the forge refuses it is the wait recorded
    (record). S-126-8: an issue linked --blocked-by gets text-wait when the call prints "text
    only:", and loses it when the relation the call adds leaves no record naming an item none
    records"""
    labeller: Label = label if label is not None else no_label
    if target == other:
        fail(f"{target} can't be linked to itself", BAD_ARGUMENTS)
    read_other = run if run_other is None else run_other
    issue = resolve(run, target, pull=not child, bot_login=bot_login)
    on_pull = BAD_ARGUMENTS if child else ISSUE_ON_PULL_REQUEST  # S-017-9: an issue never waits on a pull request
    on_a_pull = issue.kind is Kind.PULL
    upstream = resolve(read_other, other, pull=on_a_pull, pull_code=on_pull)  # S-137-2: a pull request may
    loop = closed_loop(read_for or (lambda ref: run), target, other, pulls=upstream.kind is Kind.PULL)
    if loop is not None:
        fail(f"linking {target} to {other} closes a cycle: {' -> '.join(str(ref) for ref in loop)}", CYCLE)
    if issue.kind is Kind.PULL:
        pull_link(issue, other, text, wait)
        return 0
    # #2100: a goal plan's body stays as accepted (spec 028): its link is the relation alone,
    # as --no-text writes it, since an edit after the accept reads the accept as unread
    kept = text and issue.plan
    text = text and not issue.plan
    lines: list[str] = []
    refused: str | None = None
    try:
        if child:
            have_native = is_child(read_other, issue, upstream)
            relation = f"{other} is a sub-issue of {target}"
            mutation, variables = ADD_SUB_ISSUE, {"issue": issue.id, "sub": upstream.id}
        else:
            have_native = blocked_by(run if run_relation is None else run_relation, issue, upstream)
            relation = f"{target} is blocked by {other}"
            mutation, variables = ADD_BLOCKED_BY, {"issue": issue.id, "blocking": upstream.id}
        if not have_native:
            # a sub-issue's NOT_FOUND stays a gh failure; a blocked-by one is a refusal (S-126-20)
            # naming the issue the writing token didn't resolve, the blocker first (#2595)
            unread = [ref for ref in (other, target) if ref not in write_reads] or [other, target]
            native(write, mutation, dict(variables), unread=() if child else unread)
            lines.append(f"linked: {relation}")
    except Refused as exc:
        if kept:
            fail(
                f"the forge refused the relation, and {target} is a goal plan whose body stays as accepted"
                f" (spec 028), so no record of the wait is written: {exc}"
            )
        if not text:
            fail(f"the forge refused the relation and --no-text writes no record of the wait: {exc}")
        if child:  # S-160-23: a parent is its sub-issue relation alone; a wait is --blocked-by's
            fail(
                f"the forge refused the sub-issue relation, which nothing else records: {exc}; if {target} waits on"
                f" {other}, link it --blocked-by {other}"
            )
        refused = str(exc)
    if refused is None:
        if not child and lines:  # the blocked-by relation this call wrote
            drop_text_wait(run, issue, issue.records, labeller, lines, added=other, blocker_reader=blocker_reader)
        print("\n".join(lines) if lines else "already linked")
        if kept:
            print(f"{target} is a goal plan: its body kept as accepted (spec 028), no record of the wait")
        return 0
    record(issue, other, reason(refused), edit, wait, by_wait, lines)
    lines.append(f"text only: {refused}")
    if TEXT_WAIT not in issue.labels:
        labeller(target, TEXT_WAIT, True)
        lines.append(f"added label {TEXT_WAIT} to {target}")
    print("\n".join(lines))
    return 0


def pull_link(pull: Issue, other: ItemRef, text: bool, wait: Wait | None) -> None:
    """S-160-23: a pull request's link, which no GitHub relation holds. On shipmill's own pull
    request (its body carries the agent marker, D-62) it is the App's waits-on comment, posted
    through `shipmill wait` (wait), "already linked" when it depends on other already; a person's
    pull request is refused, its body left as they wrote it: what it depends on is the `depends=`
    of its body's reading (`shipmill readings record`). --no-text is refused on either, a pull
    request having no relation for it to write alone"""
    if not text:
        fail(f"{pull.ref} is a pull request: it has no relation, which --no-text writes alone", BAD_ARGUMENTS)
    if not pull.own:
        fail(
            f"{pull.ref} is a person's pull request: link writes nothing to their body; record what it depends on as"
            f" its body's reading, depends={other} (`{cli_command()} readings record`)",
            BAD_ARGUMENTS,
        )
    if other in pull.depends:
        print("already linked")
        return
    if wait is None:
        raise ValueError("link takes a wait writer for a pull request")
    wait(pull.ref, other, "a pull request has no blocked-by relation to hold it")
    print(f"added to {pull.ref}: a waits-on pair on {other}")


def pull_unlink(pull: Issue, other: ItemRef, comment: Comment, delete: Delete | None) -> int:
    """S-160-23: a pull request's unlink. Where its newest waits-on pair of shipmill's own holds it
    on other, every own comment a waits-on pair opens is deleted, the older ones superseded, so
    none of them comes back as the newest word, and UNLINKED_NOTE is posted; otherwise "not
    linked", and nothing is written. A Depends on line holds nothing, so none is touched.

    It fails closed: the deletes go oldest first, the newest, holding pair last, then the note, so
    a delete that fails partway leaves the newest pair holding and a rerun finishes the job; no
    stale older pair can become the newest. It deletes rather than lets UNLINKED_NOTE end the hold:
    the note carries no marker beyond the agent line, so reading it so would parse shipmill's prose
    (spec 160 reads markers only), and letting any newer own comment end the hold would let a
    review or progress comment drop a wait"""
    if pull.wait != other:
        print("not linked")
        return 0
    if delete is None:
        raise ValueError("unlink takes a delete writer for a pull request")
    for comment_id in pull.waits:
        delete(pull.ref, comment_id)
    comment(pull.ref, UNLINKED_NOTE.format(other=other))
    print(f"removed from {pull.ref}: the waits-on pair on {other}")
    return 0


# unlink's comment: no hold phrase (triage_state.py's HOLD), so it names no hold, and the agent
# pair (S-160-5, through marker_text.render), so it is the agent's newest word on the item whatever
# gh posts it
UNLINKED_NOTE = marked("Unlinked from {other}: it no longer holds this item (`shipmill unlink`).") + "\n"


def unlink(
    run: Runner,
    target: ItemRef,
    other: ItemRef,
    child: bool,
    write: Runner,
    edit: Edit,
    comment: Comment,
    run_other: Runner | None = None,
    label: Label | None = None,
    blocker_reader: Callable[[ItemRef], Runner | None] | None = None,
    delete: Delete | None = None,
    bot_login: str | None = None,
) -> int:
    """Removes the link link writes (spec 041): the native relation (GraphQL removeBlockedBy, or
    removeSubIssue for --child) when the forge records it, and each record of the wait on other
    (S-160-23): other off the `item depends=` pair that opens target's own body, and each waits-on
    comment of shipmill's own naming it, deleted oldest first through delete. A pull request's
    link is its waits-on pair alone (pull_unlink, through delete). Then it posts the agent's
    comment that takes the hold up (UNLINKED_NOTE), so an older hold comment is no longer its
    newest word and triage reads no HOLD_UNLINKED for it (#1645). Idempotent: with none of them
    there it prints "not linked" and writes nothing.

    S-126-8: an issue unlinked --blocked-by loses text-wait, through label, when a record taken
    off leaves no record naming an item no blocked-by relation records, read as link reads them:
    blocker_reader gives a home issue's listed blocker its own token (#2603)"""
    if target == other:
        fail(f"{target} can't be linked to itself", BAD_ARGUMENTS)
    read_other = run if run_other is None else run_other
    issue = resolve(run, target, pull=not child, bot_login=bot_login)
    upstream = resolve(read_other, other, pull=issue.kind is Kind.PULL)  # S-137-4: a pull request's wait on one
    if issue.kind is Kind.PULL:
        return pull_unlink(issue, other, comment, delete)
    lines: list[str] = []
    refused: str | None = None
    unlinked = False
    if issue.kind is Kind.ISSUE:
        try:
            if child:
                have_native = is_child(read_other, issue, upstream)
                relation = f"{other} is no longer a sub-issue of {target}"
                mutation, variables = REMOVE_SUB_ISSUE, {"issue": issue.id, "sub": upstream.id}
            else:
                have_native = blocked_by(run, issue, upstream)
                relation = f"{target} is no longer blocked by {other}"
                mutation, variables = REMOVE_BLOCKED_BY, {"issue": issue.id, "blocking": upstream.id}
            if have_native:
                native(write, mutation, dict(variables))
                lines.append(f"unlinked: {relation}")
                unlinked = True
        except Refused as exc:
            refused = str(exc)
    changed = False
    if other in issue.pair:
        body = item_marks.with_depends(issue.body, target.repo, tuple(r for r in issue.pair if r != other))
        if body is None:
            raise ValueError(f"{target}'s item pair names {other}, so it opens the body")
        edit(target, body)
        lines.append(f"removed from {target}: depends={other} in its item pair")
        changed = True
    held = [number for ref, number in issue.held if ref == other]
    if held and delete is None:
        raise ValueError("unlink takes a delete writer for a waits-on comment")
    for number in held:
        if delete is not None:
            delete(target, number)
        lines.append(f"removed from {target}: the waits-on comment {number} on {other}")
        changed = True
    removed = bool(lines)  # the relation or a record went: only then is there a hold to take up
    if removed:
        # before the text-wait reads: one that fails exits 2, and a rerun finds nothing left to
        # unlink, so the comment would never come (#2605)
        comment(target, UNLINKED_NOTE.format(other=other))
    if changed and issue.kind is Kind.ISSUE and not child:
        drop_text_wait(
            run,
            issue,
            [r for r in issue.records if r != other],
            label if label is not None else no_label,
            lines,
            removed=other if unlinked else None,  # the blocked-by relation this call removed
            blocker_reader=blocker_reader,
        )
    if refused is not None:
        lines.append(f"text only: {refused}")
    if not removed:
        lines.append("not linked")
    print("\n".join(lines))
    return 0


# -- show ----------------------------------------------------------------------------------

UNREADABLE = "UNREADABLE"
UNTRUSTED = "UNTRUSTED"
OPEN_HOLDS = frozenset({"OPEN", UNREADABLE})  # a hold that can't be read may still be open


@dataclass
class Reader:
    """How the walk reads items: the runner; with trusted_only, an item whose author the
    origins (the repos of the references the walk starts from, owner/name) don't trust is
    read for its state alone and never followed (D-16, see trusts); standing looks up an
    author's standing in an origin, each (origin, login) once; native turns False, for the
    rest of the run, once the forge refuses the relation fields"""

    run: Runner
    standing: Standing
    trusted_only: bool = False
    bot_login: str | None = None
    origins: tuple[str, ...] = ()
    native: bool = True
    standings: dict[tuple[str, str], bool] = field(default_factory=dict)
    # D-223: an origin's permission read, for an author its association reads as an outsider; each
    # origin's made once (forge.permission), None for none (an association alone, as before)
    permission_of: Callable[[str], author_rules.Permission] | None = None
    permissions: dict[str, author_rules.Permission] = field(default_factory=dict)

    def origin_permission(self, origin: str) -> author_rules.Permission:
        """The origin's permission read, made once this run; `unread` without permission_of"""
        if self.permission_of is None:
            return author_rules.unread
        if origin.lower() not in self.permissions:
            self.permissions[origin.lower()] = self.permission_of(origin)
        return self.permissions[origin.lower()]

    def trusts(self, ref: ItemRef, author: str, association: str) -> bool:
        """D-16 against the origins, not the item's own repo, where an outsider owns their
        own: the bot_login, or an author trusted by any origin. In an origin, the item's
        authorAssociation answers; elsewhere the author's login is the origin's owner or
        the origin's collaborator (one standing lookup, cached). A deleted author, or an
        App's bot other than bot_login, is trusted by no other repo"""
        if self.bot_login is not None and same_login(author, self.bot_login):
            return True
        home = [o for o in self.origins if in_repo(ref, o)]
        if home and association in TRUSTED:
            return True
        # D-223: in its own origin, an author the association reads as an outsider is asked of
        # that origin's permission read (write, maintain or admin trusts)
        if any(author_rules.trusted(association, author, permission=self.origin_permission(o)) for o in home):
            return True
        if author == "ghost" or author.endswith("[bot]"):
            return False
        for origin in self.origins:
            if origin in home:
                continue
            if same_login(author, origin.split("/")[0]):
                return True
            if LOGIN.fullmatch(author) is None:
                fail(f"{ref}: GitHub gave its author as no login it can check")  # the text not echoed
            known = (origin.lower(), author.lower())
            if known not in self.standings:
                self.standings[known] = self.standing(origin, author)
            if self.standings[known]:
                return True
        return False


@dataclass(frozen=True)
class Item:
    """An item of a chain as GitHub reads it (S-153-5). kind is the item's kind, issue or pull, or
    None for one that couldn't be read (ref then as asked, the rest empty); trusted is the read's
    trust (D-16, S-153-6): False for an item, issue or pull request, whose author the origins don't
    trust under --trusted-only, True for every other item read, None for an unreadable one. An
    untrusted issue is read for its state alone; an untrusted pull request as any, what it
    depends on unread. state is ref_state's; holds are the items it waits on, each with the state GitHub
    gave along (a native relation) or None (a record of a wait, S-160-23); waited_on_by, the issues it
    blocks and its parent"""

    ref: ItemRef
    kind: Kind | None
    title: str = ""
    state: str = ""
    executor: str = ""
    holds: tuple[tuple[ItemRef, str | None], ...] = ()
    waited_on_by: tuple[ItemRef, ...] = ()
    # An issue's, for spec 086: its label names, its person's-item roles (item_roles), its
    # milestone's title, its updatedAt, and the updatedAt of each open pull request closing it
    labels: frozenset[str] = frozenset()
    roles: tuple[str, ...] = ()
    milestone: str | None = None
    updated: dt.datetime | None = None
    closers: tuple[dt.datetime, ...] = ()
    trusted: bool | None = True

    @property
    def withheld(self) -> str | None:
        """UNREADABLE for an item that couldn't be read, UNTRUSTED for an issue the read didn't
        trust: its row's state, nothing else of it shown; None for any other item"""
        if self.kind is None:
            return UNREADABLE
        if self.kind is Kind.ISSUE and self.trusted is False:
            return UNTRUSTED
        return None

    @property
    def open_issue(self) -> bool:
        """An open issue whose holds are read: the only items a cycle runs through (spec 041)"""
        return self.kind is Kind.ISSUE and self.trusted is True and self.state == "OPEN"


def ref_of(node: dict[str, Any]) -> ItemRef:
    """The item a node names, its repo as GitHub spells it"""
    return ItemRef(str(node["repository"]["nameWithOwner"]), int(node["number"]))


def connection(node: dict[str, Any], field: str, ref: ItemRef) -> list[dict[str, Any]]:
    """A connection's nodes; one with more than a page fails rather than read short"""
    found = node[field]
    if found["pageInfo"]["hasNextPage"]:
        fail(f"{ref} has more than {LINKS} {field}, which chains.py does not page")
    nodes: list[dict[str, Any]] = found["nodes"]
    return nodes


def started_head(node: dict[str, Any], labels: set[str]) -> bool:
    """S-106-29, as triage_state.py's started_projects reads one: an open head labelled
    `project` and not `held`, whose open check issue of its repo (own_check) it is never held on"""
    return node.get("state") == "OPEN" and PROJECT_LABEL in labels and PROJECT_HELD_LABEL not in labels


def own_check(node: dict[str, Any], head: ItemRef) -> bool:
    """An open check issue (spec 042: titled `Check: `, a `## Check` section) in head's repo;
    a head and its check issue in different repos read as any parent and sub-issue (S-106-29)"""
    return node.get("state") == "OPEN" and is_check(node) and in_repo(ref_of(node), head.repo)


def parent_labels(parent: dict[str, Any], ref: ItemRef) -> set[str]:
    """A sub-issue's parent's label names; none when the parent was read without them"""
    return {str(n["name"]) for n in connection(parent, "labels", ref)} if "labels" in parent else set()


def parse_item(node: dict[str, Any], reader: Reader) -> Item:
    ref = ref_of(node)
    title = str(node["title"])
    association = str(node.get("authorAssociation") or "NONE")
    trusted = not reader.trusted_only or reader.trusts(ref, login(node.get("author")), association)
    if node["__typename"] == "PullRequest":
        # S-160-23: what a pull request depends on (its reading's depends= and its newest waits-on
        # pair) is its holds, and only a trusted author's with --trusted-only (D-16)
        held = [
            ItemRef(f"{o}/{n}", k)
            for o, n, k in pull_depends(node, owner_name(ref), reader.bot_login, reader.trusted_only)
        ]
        holds_of = {r: (r, None) for r in (held if trusted else []) if r != ref}
        return Item(ref, Kind.PULL, title, ref_state(node), "pull request", tuple(holds_of.values()), trusted=trusted)
    if not trusted:
        return Item(ref, Kind.ISSUE, state=ref_state(node), trusted=False)  # nothing it says is read or followed
    labels = {n["name"] for n in connection(node, "labels", ref)}
    logins = [str(n["login"]) for n in connection(node, "assignees", ref)]
    executor = "agent"
    # A person's item: labelled human (spec 017) or role:<name> (spec 036), names in any case.
    # Another repo's roles can't be read here, so one with no assignee shows its role labels,
    # compared and shown by `model.LabelName.key` (spec 151)
    named = Labels.of(str(n) for n in labels)
    roles = sorted({label.key for label in named.prefixed(ROLE_PREFIX)})
    if HUMAN_LABEL in named or roles:
        people = ",".join(f"@{login}" for login in logins)
        executor = f"person: {people}" if people else ",".join(roles) or "person: none"
    holds: dict[ItemRef, tuple[ItemRef, str | None]] = {}
    # S-160-23: what it depends on beyond its relations (its own body's item pair, a person's
    # reading's depends=, the App's waits-on comments), a trusted author's comment alone (D-16);
    # a Depends on line holds nothing
    for owner, name, number in item_depends(node, owner_name(ref), reader.bot_login):
        hold = ItemRef(f"{owner}/{name}", number)
        holds.setdefault(hold, (hold, None))
    for relation in ("blockedBy", "subIssues"):
        if relation in node:  # absent when the forge refused the relations
            connection(node, relation, ref)  # fails past a page; native_holds reads them
    for (owner, name, number), (_, state, _) in native_holds(node).items():
        hold = ItemRef(f"{owner}/{name}", number)
        holds[hold] = (holds.get(hold, (hold, None))[0], state)  # the text's spelling, GitHub's state
    holds.pop(ref, None)
    if "subIssues" in node and started_head(node, labels):  # S-106-29: never held on its check issue
        for sub in node["subIssues"]["nodes"]:
            if own_check(sub, ref):
                holds.pop(ref_of(sub), None)
    waiting = [ref_of(n) for n in connection(node, "blocking", ref)] if "blocking" in node else []
    parent = node.get("parent")
    if parent and not (own_check(node, ref_of(parent)) and started_head(parent, parent_labels(parent, ref))):
        waiting.append(ref_of(parent))
    downstream = {r: r for r in waiting if r != ref}
    milestone = node["milestone"]
    if milestone is not None and not (isinstance(milestone, dict) and isinstance(milestone.get("title"), str)):
        fail(f"gh: {ref}'s milestone has no title")
    closers = tuple(timestamp(str(n["updatedAt"])) for n in connection(node, CLOSERS, ref) if n["state"] == "OPEN")
    return Item(
        ref,
        Kind.ISSUE,
        title,
        ref_state(node),
        executor,
        tuple(holds.values()),
        tuple(downstream.values()),
        frozenset(str(n) for n in labels),
        tuple(item_roles(node)),
        None if milestone is None else str(milestone["title"]),
        timestamp(str(node["updatedAt"])),
        closers,
        trusted=True,
    )


def unreadable_alias(error: object, count: int) -> int | None:
    """The alias index an error says can't be read (no such repo or issue, or no access to
    it); None for any other error, which fails the run. An error deeper in an item (one of
    its relations) is no unreadable item"""
    if not isinstance(error, dict) or error.get("type") not in UNREADABLE_TYPES:
        return None
    path = error.get("path")
    if not isinstance(path, list) or not 1 <= len(path) <= 2 or not isinstance(path[0], str):
        return None
    alias = re.fullmatch(r"i(\d+)", path[0])
    index = int(alias.group(1)) if alias else count
    return index if index < count else None


def native_refusal(error: object) -> bool:
    """Whether a GraphQL error is the schema refusing one of the relation fields: an
    undefinedField naming one, or a message saying one "doesn't exist on type", as
    triage_state.py's names_native reads it for blockedBy and subIssues"""
    if not isinstance(error, dict):
        return False
    extensions = error.get("extensions")
    message = str(error.get("message", ""))
    if isinstance(extensions, dict) and extensions.get("code") == "undefinedField":
        return extensions.get("fieldName") in NATIVE_SHOW or NATIVE_NAMED.search(message) is not None
    return UNDEFINED.search(message) is not None and NATIVE_NAMED.search(message) is not None


def answer(reader: Reader, count: int, variables: Variables) -> dict[str, Any]:
    """One query's response; when the forge refuses the relation fields, one stderr note,
    then this query and every later one without them (spec 017's text holds alone)"""
    response = reader.run(items_query(count, reader.native), variables)
    errors = response.get("errors") or []
    if reader.native and errors and all(native_refusal(e) for e in errors):
        sys.stderr.write(f"note: native relations unavailable: {first_line(errors)}\n")
        reader.native = False
        response = reader.run(items_query(count, reader.native), variables)
    return response


def read_items(reader: Reader, refs: list[ItemRef]) -> dict[ItemRef, Item]:
    """The items refs name, CHUNK per query, each under the reference it was asked by"""
    found: dict[ItemRef, Item] = {}
    for start in range(0, len(refs), CHUNK):
        chunk = refs[start : start + CHUNK]
        variables: Variables = {}
        for i, ref in enumerate(chunk):
            owner, name = owner_name(ref)
            variables.update({f"o{i}": owner, f"n{i}": name, f"k{i}": ref.number})
        response = answer(reader, len(chunk), variables)
        unreadable: set[int] = set()
        for error in errors_of(response):
            index = unreadable_alias(error, len(chunk))
            if index is None:
                fail(f"gh: {first_line([error])}")
            unreadable.add(index)
        data = response.get("data") or {}
        for i, ref in enumerate(chunk):
            node = (data.get(f"i{i}") or {}).get("issueOrPullRequest")
            if i in unreadable:
                found[ref] = Item(ref, None, trusted=None)
            elif node is None:
                fail(f"gh: no item {ref} in the response and no error naming it")
            else:
                # #2960: its older comments, its readings comment and waits-on pairs among them; a
                # page that can't be read fails as resolve's does, link's cycle walk included (#3110)
                try:
                    _triage.complete_thread(node, owner_name(ref), lambda query, names: reader.run(query, dict(names)))
                except ReleaseError as exc:
                    fail(str(exc))
                found[ref] = parse_item(node, reader)
    return found


def walk(reader: Reader, starts: list[ItemRef]) -> tuple[list[Item], dict[ItemRef, Item]]:
    """The chain of starts, each item once in the order found, and every item read (by the
    reference it was asked by and by its own): the chain's, and the holds of the issues that
    wait on a start, read for their states only"""
    items: dict[ItemRef, Item] = {}

    def read(refs: list[ItemRef]) -> None:
        missing = {r: r for r in refs if r not in items}
        for asked, item in read_items(reader, list(missing.values())).items():
            items[asked] = item
            items.setdefault(item.ref, item)  # a renamed repo answers under its new name

    read(starts)
    for ref in starts:
        if items[ref].kind is None:
            fail(f"can't read {ref}: no such issue, or no access to it")
        if items[ref].kind is Kind.PULL:
            fail(f"{ref} is a pull request, not an issue")
    chain: dict[ItemRef, Item] = {}
    up, down = list(starts), list(starts)
    seen_up: set[ItemRef] = set()
    seen_down: set[ItemRef] = set()
    while up or down:
        read(up + down)
        later_up: list[ItemRef] = []
        later_down: list[ItemRef] = []
        for refs, seen, later, upstream in ((up, seen_up, later_up, True), (down, seen_down, later_down, False)):
            for ref in refs:
                item = items[ref]
                if item.ref in seen:
                    continue
                seen.add(item.ref)
                chain.setdefault(item.ref, item)
                later += [hold for hold, _ in item.holds] if upstream else list(item.waited_on_by)
        up, down = later_up, later_down
    read([hold for item in chain.values() for hold, state in item.holds if state is None])
    return list(chain.values()), items


def no_standing(repo: str, user: str) -> bool:
    """link's walk reads every author's item, as show does without --trusted-only"""
    fail(f"link's walk asked whether {user} is a collaborator of {repo}")


def closed_loop(
    read_for: Callable[[ItemRef], Runner], target: ItemRef, other: ItemRef, pulls: bool = False
) -> list[ItemRef] | None:
    """The cycle linking target to other would close (spec 041): when other already waits on
    target through open holds (a record of a wait, blockedBy, or a sub-issue, each an open
    issue, as show reads them), target, other, the fewest items between them along those
    holds, and target again; None when it doesn't. With pulls (S-137-3: a pull request
    linked to a pull request), the holds are what open pull requests depend on (S-160-23),
    each an open pull request, instead. Each item is read through read_for(its ref), the items of
    one runner in one query, each item once, so a cycle already there ends the walk"""
    holds_of = open_pull_holds if pulls else open_holds
    walked: Callable[[Item], bool] = open_pull if pulls else (lambda item: item.open_issue)
    readers: list[Reader] = []
    items: dict[ItemRef, Item] = {}

    def read(refs: list[ItemRef]) -> None:
        groups: list[tuple[Reader, list[ItemRef]]] = []
        for ref in {r: r for r in refs if r not in items}.values():
            run = read_for(ref)
            reader = next((r for r in readers if r.run is run), None)
            if reader is None:
                reader = Reader(run, no_standing)
                readers.append(reader)
            group = next((g for g in groups if g[0] is reader), None)
            if group is None:
                group = (reader, [])
                groups.append(group)
            group[1].append(ref)
        for reader, chunk in groups:
            for asked, item in read_items(reader, chunk).items():
                items[asked] = item
                items.setdefault(item.ref, item)

    read([other])
    came: dict[ItemRef, ItemRef] = {}
    frontier = [items[other]]
    seen = {items[other].ref}
    while frontier:
        read([hold for item in frontier if walked(item) for hold, _ in item.holds])
        later: list[Item] = []
        for item in frontier:
            for hold in holds_of(item, items):
                if hold.ref in seen:
                    continue
                seen.add(hold.ref)
                came[hold.ref] = item.ref
                if hold.ref == target:
                    between: list[ItemRef] = []
                    step = came[hold.ref]
                    while step in came:
                        between.insert(0, items[step].ref)
                        step = came[step]
                    return [target, other, *between, target]
                later.append(hold)
        frontier = later
    return None


def gh_contents(repo: str, execute: Execute = capture) -> str | None:
    """The repo's shipmill config on its default branch, through the contents API; None when
    GitHub answers 404 (no such file), exit 2 on any other failure"""
    proc = execute(["gh", "api", f"repos/{repo}/contents/{CONFIG}"])
    if proc.returncode != 0:
        if re.search(r"\bHTTP 404\b", proc.stderr):
            return None
        fail(f"reading {CONFIG} of {repo}: {proc.stderr.strip() or f'gh api exited {proc.returncode}'}")
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        fail(f"reading {CONFIG} of {repo}: gh api printed no JSON")
    if not isinstance(data, dict) or data.get("encoding") != "base64" or not isinstance(data.get("content"), str):
        fail(f"reading {CONFIG} of {repo}: not a base64 file in the contents API's answer")
    try:
        return base64.b64decode(data["content"]).decode("utf-8")
    except ValueError as exc:
        fail(f"reading {CONFIG} of {repo}: {exc}")


def gh_collaborator(repo: str, user: str, execute: Execute = capture) -> bool:
    """Whether user is a collaborator of repo, through the REST check (an owner, an outside
    collaborator, or an org member with access to it): True on GitHub's 204, False on its
    404, exit 2 on any other failure (no access to the check, a rate limit, the network)"""
    proc = execute(["gh", "api", f"repos/{repo}/collaborators/{user}"])
    if proc.returncode == 0:
        return True
    if re.search(r"\bHTTP 404\b", proc.stderr):
        return False
    why = proc.stderr.strip() or f"gh api exited {proc.returncode}"
    fail(f"reading whether {user} is a collaborator of {repo}: {why}")


def watch_module() -> ModuleType:
    """github-ship-watch's watch_state.py's logic, for its reading of [agents], one reading for
    the watch and the chain: the package's shipmill.state.watch (S-148-7), loading no file"""
    return importlib.import_module("shipmill.state.watch")


def has_gate(text: str, repo: str) -> bool:
    """Whether a config has an [agents] table: a gate takes up the repo's ready items. A
    config the reader refuses exits 2 rather than reading as no gate"""
    ws = watch_module()
    try:
        return bool(ws.agents_table(text, Path(f"{repo}:{CONFIG}")) is not None)
    except ws.Refused as refused:
        sys.stderr.write(f"{refused}\n")
        raise SystemExit(2) from None


def open_holds(item: Item, items: dict[ItemRef, Item]) -> list[Item]:
    """The open issues an open issue holds on, as read: the links a cycle runs along (spec
    041). A closed item, a pull request, an UNTRUSTED item, and an UNREADABLE one hold
    nothing and are held on by nothing here, so no cycle runs through one"""
    if not item.open_issue:
        return []
    found = {items[hold].ref: items[hold] for hold, _ in item.holds if hold in items}
    return [found[ref] for ref in sorted(found, key=order) if found[ref].open_issue]


def open_pull(item: Item) -> bool:
    """An open pull request, which what it depends on holds (S-160-23)"""
    return item.kind is Kind.PULL and item.state == "OPEN"


def open_pull_holds(item: Item, items: dict[ItemRef, Item]) -> list[Item]:
    """The open pull requests an open pull request depends on, as read (S-160-23): the links
    link's cycle refusal of a pull request on a pull request runs along (S-137-3)"""
    if not open_pull(item):
        return []
    found = {items[hold].ref: items[hold] for hold, _ in item.holds if hold in items}
    return [found[ref] for ref in sorted(found, key=order) if open_pull(found[ref])]


def loops(chain: list[Item], items: dict[ItemRef, Item]) -> dict[ItemRef, list[ItemRef]]:
    """Each item of the chain on a cycle of open issues, with its loop (triage_state.py's
    shortest_loop over every item read, each item by its order, so the loop starts at its least
    reference, owner then name then number), the first item repeated at the end"""
    named = {order(item.ref): item for item in items.values() if item.open_issue}
    graph = {at: [order(hold.ref) for hold in open_holds(item, items)] for at, item in named.items()}
    found: dict[ItemRef, list[ItemRef]] = {}
    for item in chain:
        at = order(item.ref)
        loop = shortest_loop(graph, at) if at in named else None
        if loop is not None:
            found[item.ref] = [named[step].ref for step in [*loop, loop[0]]]
    return found


def hold_state(items: dict[ItemRef, Item], ref: ItemRef, given: str | None) -> str:
    """A hold's state: the one GitHub gave along (a native relation), else the item's as read,
    UNREADABLE for one that can't be read"""
    if given is not None:
        return given
    item = items[ref]
    return UNREADABLE if item.kind is None else item.state


# -- what an item holds (spec 086): the fields of show --json's rows that impact, stalled,
# path, the watch, and the fleet's queue read; each is defined here and nowhere else

POSTPONED_LABEL = "postponed"  # triage_state.py's --postponed-label default
DAY = dt.timedelta(days=1)


@dataclass(frozen=True)
class Weight:
    """What waits on an item: held, every open issue with a path of open holds to it (itself
    never); direct, those holding on it themselves; milestones, theirs as "owner/repo title",
    sorted, each once"""

    held: int
    direct: int
    milestones: tuple[str, ...]


def weights(chain: list[Item], items: dict[ItemRef, Item]) -> dict[ItemRef, Weight]:
    """Each chain item's Weight over every item read. A link runs from an open issue whose
    holds were read (never a closed, UNTRUSTED, or UNREADABLE item, D-16) to each hold still
    open (OPEN_HOLDS) that was read; each waiter counts once, however many paths reach it, and
    an item on a cycle never counts for itself"""
    read = {item.ref: item for item in items.values()}
    waiters: dict[ItemRef, set[ItemRef]] = {}
    for item in read.values():
        if not item.open_issue:
            continue
        for hold, given in item.holds:
            target = items.get(hold)
            if target is not None and hold_state(items, hold, given) in OPEN_HOLDS:
                waiters.setdefault(target.ref, set()).add(item.ref)
    found: dict[ItemRef, Weight] = {}
    for item in chain:
        start = item.ref
        seen: set[ItemRef] = set()
        frontier = [start]
        while frontier:
            later = [k for ref in frontier for k in waiters.get(ref, ()) if k not in seen]
            seen.update(later)
            frontier = later
        seen.discard(start)
        direct = waiters.get(start, set()) - {start}
        milestones = {f"{read[k].ref.repo} {read[k].milestone}" for k in seen if read[k].milestone is not None}
        found[start] = Weight(len(seen), len(direct), tuple(sorted(milestones)))
    return found


def waiting_for(item: Item, row: dict[str, Any]) -> str | None:
    """What an item waits for, from its show row (state, cycle, holds, gate): for an open
    issue the first that applies of decision, cycle, items, upstream, postponed, maintainer,
    person, pull request, no gate, agent; "pull request" for an open pull request,
    "untrusted" and "unreadable" for those items, and None for a closed one"""
    if item.withheld == UNTRUSTED:
        return "untrusted"
    if item.withheld == UNREADABLE:
        return "unreadable"
    if item.state != "OPEN":
        return None
    if item.kind is Kind.PULL:
        return "items" if row["holds"] else "pull request"
    if DECISION_LABEL in item.labels:
        return "decision"
    if row["cycle"] is not None:
        return "cycle"
    if row["holds"]:
        return "items"
    if UPSTREAM_LABEL in item.labels:
        return "upstream"
    if POSTPONED_LABEL in item.labels:
        return "postponed"
    if MAINTAINER in item.roles:
        return "maintainer"
    if item.roles:
        return "person"
    if item.closers:
        return "pull request"
    if row["gate"] == "NO_GATE":
        return "no gate"
    return "agent"


def idle_days(item: Item, now: dt.datetime) -> int | None:
    """Whole days since the newest of an open issue's updatedAt and its open closing pull
    requests' (0 for a time after now); None for any item that isn't an open issue"""
    if not item.open_issue or item.updated is None:
        return None
    return max(0, (now - max((item.updated, *item.closers))) // DAY)


def show_rows(
    chain: list[Item], items: dict[ItemRef, Item], contents: Contents, now: dt.datetime
) -> list[dict[str, Any]]:
    """One row per item of the chain; a READY issue's repo config is read once per repo. Each
    row says the item's kind (issue, pull, or null for an unreadable one) and the read's trust
    (S-153-6): an UNTRUSTED or UNREADABLE row's state stays that word"""

    def named(ref: ItemRef) -> ItemRef:
        item = items.get(ref)
        return item.ref if item is not None and item.kind is not None else ref

    def state_of(ref: ItemRef, given: str | None) -> str:
        return hold_state(items, ref, given)

    # what waits on an item: what GitHub records it blocking or as its parent, and every
    # item of the chain that names it as a hold (a record of a wait has no reverse)
    waiting: dict[ItemRef, dict[ItemRef, ItemRef]] = {}
    for item in chain:
        waiting.setdefault(item.ref, {}).update((named(r), named(r)) for r in item.waited_on_by)
        for hold, _ in item.holds:
            waiting.setdefault(named(hold), {})[item.ref] = item.ref
    cycles = loops(chain, items)
    weighed = weights(chain, items)
    gates: dict[str, bool] = {}
    rows: list[dict[str, Any]] = []
    for item in chain:
        withheld = item.withheld  # neither an UNREADABLE nor an UNTRUSTED item's text is shown
        loop = cycles.get(item.ref)
        row: dict[str, Any] = {
            "ref": str(item.ref),
            "kind": None if item.kind is None else item.kind.value,
            "trusted": item.trusted,
            "title": item.title if withheld is None else None,
            "executor": item.executor if withheld is None else None,
            "holds": [],
            "waits_on": [str(named(hold)) for hold, _ in item.holds],
            "waited_on_by": [str(ref) for ref in waiting.get(item.ref, {}).values()],
            "gate": None,
            "cycle": None if loop is None else [str(ref) for ref in loop],
        }
        if withheld is not None:
            row["state"] = withheld
        elif item.kind is Kind.PULL:
            row["state"] = "OPEN" if item.state == "OPEN" else "CLOSED"
            if item.state == "OPEN":  # S-160-23: the open items it depends on
                row["holds"] = [str(named(hold)) for hold, state in item.holds if state_of(hold, state) in OPEN_HOLDS]
        elif item.state != "OPEN":
            row["state"] = "CLOSED"
        else:
            row["holds"] = [str(named(hold)) for hold, state in item.holds if state_of(hold, state) in OPEN_HOLDS]
            row["state"] = "CYCLE" if loop is not None else "BLOCKED" if row["holds"] else "READY"
        if row["state"] == "READY":
            repo = item.ref.repo.lower()
            if repo not in gates:
                text = contents(item.ref.repo)
                gates[repo] = text is not None and has_gate(text, item.ref.repo)
            row["gate"] = None if gates[repo] else "NO_GATE"
        weight = weighed[item.ref]
        row["held"], row["held_direct"], row["milestones"] = weight.held, weight.direct, list(weight.milestones)
        row["waiting_for"], row["idle_days"] = waiting_for(item, row), idle_days(item, now)
        rows.append(row)
    return rows


def show_line(row: dict[str, Any]) -> str:
    if row["state"] in (UNREADABLE, UNTRUSTED):
        return f"{row['ref']} {row['state']}"
    if row["cycle"] is not None:
        state = f"{row['state']} ({' -> '.join(row['cycle'])})"
    else:
        state = row["state"] + (f" ({' '.join(row['holds'])})" if row["holds"] else "")
    last = [row["gate"]] if row["gate"] else []
    return "  ".join([row["ref"], row["title"], row["executor"], state, *last])


def show(reader: Reader, contents: Contents, starts: list[ItemRef], as_json: bool, now: dt.datetime) -> int:
    chain, items = walk(reader, starts)
    rows = show_rows(chain, items, contents, now)
    if as_json:
        print(json.dumps({"rows": rows}, sort_keys=True))
    else:
        print("\n".join(show_line(row) for row in rows))
    acting = (row["gate"] == "NO_GATE" or row["state"] == "CYCLE" for row in rows)
    return 1 if any(acting) else 0


# -- impact, stalled, path (spec 086): three views of show's one walk, reads only -----------

REPO = re.compile(r"^(?P<owner>[\w.-]+)/(?P<name>[\w.-]+)$")
STALLED_DAYS = 7
PATH_FIRST = ("decision", "maintainer")  # what waits on the maintainer leads a milestone's path
OPEN_ISSUES = """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(states: OPEN, first: 100, after: $cursor) { pageInfo { hasNextPage endCursor } nodes { number } }
  }
}
"""
OPEN_MILESTONES = """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    milestones(states: OPEN, first: 100, after: $cursor) { pageInfo { hasNextPage endCursor } nodes { number title } }
  }
}
"""
MILESTONE_ISSUES = """
query($owner: String!, $name: String!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    milestone(number: $number) {
      issues(states: OPEN, first: 100, after: $cursor) { pageInfo { hasNextPage endCursor } nodes { number } }
    }
  }
}
"""


def parse_repo(text: str) -> tuple[str, str]:
    m = REPO.match(text.strip())
    if m is None:
        fail(f"malformed repo {text!r}: want OWNER/NAME")
    return m["owner"], m["name"]


def pages(run: Runner, query: str, variables: Variables, where: str, steps: Sequence[str]) -> list[dict[str, Any]]:
    """Every node of a connection, a page of 100 at a time: steps lead from the response's
    data to the connection. Any error, or a step GitHub answers null, exits 2 naming where"""
    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    asked = dict(variables)
    while True:
        response = run(query, asked)
        errors = errors_of(response)
        if errors:
            fail(f"reading {where}: {first_line(errors)}")
        found: Any = response.get("data")
        for step in steps:
            found = (found or {}).get(step)
        if not isinstance(found, dict):
            fail(f"reading {where}: GitHub answered no {steps[-1]}")
        nodes += found["nodes"]
        cursor = found["pageInfo"]["endCursor"] if found["pageInfo"]["hasNextPage"] else None
        if cursor is None:
            return nodes
        if cursor in seen:
            fail(f"reading {where}: GitHub reported more, but the page cursor did not advance")
        seen.add(cursor)
        asked["cursor"] = cursor


def open_issues(run: Runner, owner: str, name: str) -> list[ItemRef]:
    """Every open issue of a repo, as --repo spells it"""
    nodes = pages(
        run, OPEN_ISSUES, {"owner": owner, "name": name}, f"the open issues of {owner}/{name}", ("repository", "issues")
    )
    return [ItemRef(f"{owner}/{name}", int(n["number"])) for n in nodes]


def milestone_issues(run: Runner, owner: str, name: str, title: str) -> list[ItemRef]:
    """Every open issue in the open milestone of exactly that title; exit 2 naming it when
    the repo has none"""
    variables: Variables = {"owner": owner, "name": name}
    milestones = pages(
        run, OPEN_MILESTONES, variables, f"the milestones of {owner}/{name}", ("repository", "milestones")
    )
    number = next((int(m["number"]) for m in milestones if m["title"] == title), None)
    if number is None:
        fail(f'no open milestone "{title}" in {owner}/{name}')
    where = f'the open issues of milestone "{title}" in {owner}/{name}'
    nodes = pages(run, MILESTONE_ISSUES, {**variables, "number": number}, where, ("repository", "milestone", "issues"))
    return [ItemRef(f"{owner}/{name}", int(n["number"])) for n in nodes]


def walked(
    reader: Reader, contents: Contents, starts: list[ItemRef], now: dt.datetime
) -> tuple[list[tuple[Item, dict[str, Any]]], dict[ItemRef, Item]]:
    """show's walk and rows, each row beside its item, and every item read"""
    chain, items = walk(reader, starts)
    return list(zip(chain, show_rows(chain, items, contents, now), strict=True)), items


def idle_text(days: int | None) -> str:
    return "-" if days is None else f"{days}d"


def impact_line(row: dict[str, Any]) -> str:
    line = (
        f"{row['ref']} holds {row['held']} ({row['held_direct']} directly), "
        f"waits for {row['waiting_for'] or '-'}, idle {idle_text(row['idle_days'])}"
    )
    if row["milestones"]:
        line += f" milestones: {', '.join(row['milestones'])}"
    return line + (f"  {row['title']}" if row["title"] is not None else "")  # an UNTRUSTED item's text never shows


def print_rows(rows: list[dict[str, Any]], as_json: bool, line: Callable[[dict[str, Any]], str], **extra: str) -> None:
    if as_json:
        print(json.dumps({**extra, "rows": rows}, sort_keys=True))
    elif rows:
        print("\n".join(line(row) for row in rows))


def impact(reader: Reader, contents: Contents, starts: list[ItemRef], as_json: bool, now: dt.datetime) -> int:
    """The items of the walk with held of 1 or more, most held first, then held_direct, then
    the reference. Exit 0"""
    pairs, _ = walked(reader, contents, starts, now)
    chosen = sorted(
        ((item, row) for item, row in pairs if row["held"] >= 1),
        key=lambda pair: (-pair[1]["held"], -pair[1]["held_direct"], order(pair[0].ref)),
    )
    print_rows([row for _, row in chosen], as_json, impact_line)
    return 0


def is_head(item: Item, row: dict[str, Any]) -> bool:
    """The item a chain waits on first: an open issue others wait on that waits on no item
    itself (spec 086)"""
    return item.open_issue and row["held"] >= 1 and row["waiting_for"] not in ("items", "cycle")


def stalled(
    reader: Reader, contents: Contents, starts: list[ItemRef], as_json: bool, now: dt.datetime, days: int
) -> int:
    """The heads idle days or more, most held first, then the longest idle, then the
    reference, in impact's shapes. Exit 1 with a row, else 0"""
    pairs, _ = walked(reader, contents, starts, now)
    chosen = sorted(
        ((item, row) for item, row in pairs if is_head(item, row) and row["idle_days"] >= days),
        key=lambda pair: (-pair[1]["held"], -pair[1]["idle_days"], order(pair[0].ref)),
    )
    print_rows([row for _, row in chosen], as_json, impact_line)
    return 1 if chosen else 0


def path_line(row: dict[str, Any]) -> str:
    line = (
        f"{row['ref']} waits for {row['waiting_for'] or '-'}, holds {row['held_in_path']} in the path, "
        f"idle {idle_text(row['idle_days'])}"
    )
    return line + (f"  {row['title']}" if row["title"] is not None else "")


def path(reader: Reader, contents: Contents, owner: str, name: str, title: str, as_json: bool, now: dt.datetime) -> int:
    """A milestone's path to release: its open issues and every open item they wait on,
    recursively, each once; decision then maintainer items first, then by how many items of
    the path wait on each (held_in_path), most first, then the reference. Exit 0"""
    starts = milestone_issues(reader.run, owner, name, title)
    if not starts:
        print(f"milestone {title}: nothing open")
        return 0
    pairs, items = walked(reader, contents, starts, now)
    rows = {item.ref: (item, row) for item, row in pairs}
    on_path: set[ItemRef] = set()
    frontier = [items[ref] for ref in starts]
    while frontier:
        later: list[Item] = []
        for item in frontier:
            if item.ref in on_path:
                continue
            on_path.add(item.ref)
            if item.open_issue:
                later += [
                    items[hold]
                    for hold, given in item.holds
                    if hold in items and hold_state(items, hold, given) in OPEN_HOLDS
                ]
        frontier = later
    members = [rows[ref][0] for ref in sorted(on_path, key=order)]
    within = weights(members, {ref: item for ref, item in items.items() if item.ref in on_path})

    def place(item: Item) -> tuple[int, int, tuple[str, str, int]]:
        waits = rows[item.ref][1]["waiting_for"]
        first = PATH_FIRST.index(waits) if waits in PATH_FIRST else len(PATH_FIRST)
        return (first, -within[item.ref].held, order(item.ref))

    chosen = []
    for item in sorted(members, key=place):
        row = rows[item.ref][1]
        row["held_in_path"] = within[item.ref].held
        chosen.append(row)
    print_rows(chosen, as_json, path_line, milestone=title)
    return 0


def main(
    argv: Sequence[str] | None = None,
    run: Runner = gh_graphql,
    contents: Contents = gh_contents,
    standing: Standing = gh_collaborator,
    write: Runner | None = None,
    checkout: Path | None = None,
    execute: Execute = capture,
    edit: Edit | None = None,
    now: dt.datetime | None = None,
    comment: Comment | None = None,
    label: Label | None = None,
    wait: Wait | None = None,
    delete: Delete | None = None,
    app: bool | None = None,
) -> int:
    """write is link's runner for the relation's mutation and edit its body edit, given
    together, with unlink's comment, the text-wait label's write (label), the waits-on comment's
    write (wait, `shipmill wait`) and unlink's delete of one too; None for both
    reads the checkout for the gh command they go through (see writer and product_writer).
    checkout is the folder whose config link reads, the current one when None; execute runs git
    (its origin) and the writes' gh. now is the moment show's idle_days count to, the clock's
    when None. app is whether link's and unlink's writes post as the App, so without --bot-login a
    Bot's texts alone are shipmill's own (ANY_APP, D-62); None reads it from the checkout's config
    (app_writes) when write isn't given or checkout is, else False"""
    # prog: the script's name, as its usage read when the script held this code
    parser = argparse.ArgumentParser(prog="chains.py", description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    link_parser = commands.add_parser(
        "link", help="write a link as a native relation, recording the wait where the forge refuses it"
    )
    unlink_parser = commands.add_parser("unlink", help="remove a link that link writes, and its record (spec 041)")
    for linking in (link_parser, unlink_parser):
        linking.add_argument(
            "issue", help="owner/repo#N: the issue or pull request that waits (or the parent, an issue)"
        )
        how = linking.add_mutually_exclusive_group(required=True)
        how.add_argument(
            "--blocked-by",
            metavar="OWNER/REPO#M",
            help="the issue it waits on (a pull request too, for a pull request)",
        )
        how.add_argument("--child", metavar="OWNER/REPO#C", help="the issue to put under it as a sub-issue")
        linking.add_argument(
            "--json", action="store_true", help="print one object: the link's state, or the refusal's code (spec 147)"
        )
        linking.add_argument(
            "--bot-login",
            help=(
                "the login shipmill's sessions write as, such as <slug>[bot], whose texts alone are shipmill's own "
                "(D-62); without it, a Bot's alone where the checkout's [agents] sets app_id"
            ),
        )
    link_parser.add_argument(
        "--product",
        action="store_true",
        help=(
            "the coordinator's: read a listed repo and write a listed parent through `shipmill gh --product "
            "<that repo>`, a home-repo parent of a listed child of the home's owner through `shipmill gh "
            "--product <the child's repo>`, any other home-repo parent through the session's `shipmill gh` "
            "(spec 038); --blocked-by routes as --child, the issue that waits as the parent (spec 126)"
        ),
    )
    link_parser.add_argument(
        "--no-text",
        action="store_true",
        help="write only GitHub's relation, no record of the wait; exit 2 when the forge refuses it (spec 028)",
    )
    link_parser.add_argument(
        "--by-wait",
        action="store_true",
        help=(
            "the call is the wait command's, which posts the waits-on comment itself: on an issue the forge refuses "
            "the relation for, write no comment of its own (S-160-23)"
        ),
    )
    show_parser = commands.add_parser("show", help="print the chain an issue belongs to")
    show_parser.add_argument("issues", nargs="+", metavar="OWNER/REPO#N", help="the issue (or issues) to start from")
    show_parser.add_argument("--json", action="store_true", help="the rows as one JSON object")
    show_parser.add_argument(
        "--trusted-only",
        action="store_true",
        help="read an issue the starting repos don't trust the author of for its state alone (D-16)",
    )
    show_parser.add_argument("--bot-login", help="the login shipmill's sessions write as, such as <slug>[bot]")
    walked_by = argparse.ArgumentParser(add_help=False)  # what impact, stalled, and path share with show
    walked_by.add_argument("--json", action="store_true", help="the rows as one JSON object")
    walked_by.add_argument(
        "--trusted-only",
        action="store_true",
        help="read an issue the starting repos don't trust the author of for its state alone (D-16)",
    )
    walked_by.add_argument("--bot-login", help="the login shipmill's sessions write as, such as <slug>[bot]")
    walked_by.add_argument(
        "--repo", action="append", default=[], metavar="OWNER/NAME", help="start from every open issue of the repo"
    )
    for view, what in (
        ("impact", "print the items others wait on, most held first (spec 086)"),
        ("stalled", "print the heads of chains idle for days, most held first (spec 086)"),
    ):
        view_parser = commands.add_parser(view, parents=[walked_by], help=what)
        view_parser.add_argument("issues", nargs="*", metavar="OWNER/REPO#N", help="an issue to start from")
        if view == "stalled":
            view_parser.add_argument("--days", type=int, default=STALLED_DAYS, help="idle for at least N days (7)")
    path_parser = commands.add_parser(
        "path", parents=[walked_by], help="print a milestone's open issues and what they wait on (spec 086)"
    )
    path_parser.add_argument("issues", nargs="*", help=argparse.SUPPRESS)  # none: refused below
    path_parser.add_argument("--milestone", required=True, metavar="TITLE", help="the open milestone's exact title")
    args = parser.parse_args(argv)
    if args.command not in ("link", "unlink"):
        if args.bot_login is not None and not args.bot_login.strip():
            parser.error("--bot-login must not be empty")
        starts = [parse_ref(issue) for issue in args.issues]
        repos = [parse_repo(repo) for repo in getattr(args, "repo", [])]
        if args.command == "path" and (len(repos) != 1 or starts):
            fail("path takes exactly one --repo OWNER/NAME and no references")
        if args.command in ("impact", "stalled") and not starts and not repos:
            fail(f"{args.command} needs a reference or --repo OWNER/NAME to start from")
        if args.command == "stalled" and args.days < 1:
            fail(f"--days must be 1 or more, not {args.days}")
        origins: dict[str, str] = {}
        for owner, name in [owner_name(ref) for ref in starts] + repos:
            origins.setdefault(f"{owner}/{name}".lower(), f"{owner}/{name}")  # each repo once, as first spelled
        reader = Reader(
            run,
            standing,
            args.trusted_only,
            args.bot_login,
            tuple(origins.values()),
            permission_of=lambda origin: permission.RepoPermission(origin, execute),
        )
        moment = now if now is not None else dt.datetime.now(dt.timezone.utc)  # noqa: UP017 (dt.UTC needs 3.11)
        if args.command == "show":
            return show(reader, contents, starts, args.json, moment)
        if args.command == "path":
            owner, name = repos[0]
            return path(reader, contents, owner, name, args.milestone, args.json, moment)
        known = set(starts)
        for owner, name in repos:
            for ref in open_issues(run, owner, name):
                if ref not in known:
                    known.add(ref)
                    starts.append(ref)
        if args.command == "impact":
            return impact(reader, contents, starts, args.json, moment)
        return stalled(reader, contents, starts, args.json, moment, args.days)
    CODED[0] = True
    said = io.StringIO()
    try:
        if args.json:
            with contextlib.redirect_stdout(said):
                code = linking_command(args, run, write, checkout, execute, edit, comment, label, wait, delete, app)
        else:
            code = linking_command(args, run, write, checkout, execute, edit, comment, label, wait, delete, app)
    except Failure as exc:
        if args.json:
            print(json.dumps({"ok": False, "code": exc.code_name, "message": exc.message}))
        else:
            sys.stderr.write(f"error: {exc.code_name}: {exc.message}\n")
        raise SystemExit(2) from None
    except SystemExit as exc:  # a gh failure: its error is on stderr already
        if not args.json or exc.code in (0, None):
            raise
        why = exc.code if isinstance(exc.code, str) else "gh failed; its error is on stderr"
        print(json.dumps({"ok": False, "code": FAILED, "message": why}))
        raise SystemExit(2) from None
    finally:
        CODED[0] = False
    if args.json:
        print(json.dumps(linked_state(args.command, said.getvalue())))
    return code


def linked_state(command: str, printed: str) -> dict[str, Any]:
    """S-147-9: --json's object for what link or unlink printed: the link's state after it,
    "linked", "already linked", "text only" (with the forge's error), or "not linked" """
    lines = [line.strip() for line in printed.splitlines() if line.strip()]
    refused = next((line.removeprefix("text only: ") for line in lines if line.startswith("text only: ")), None)
    if refused is not None:
        return {"ok": True, "link": "text only", "error": refused}
    if command == "unlink":
        return {"ok": True, "link": "not linked"}
    wrote = any(line.startswith(("linked: ", "added to ")) for line in lines)
    return {"ok": True, "link": "already linked" if "already linked" in lines and not wrote else "linked"}


def linking_command(
    args: argparse.Namespace,
    run: Runner,
    write: Runner | None,
    checkout: Path | None,
    execute: Execute,
    edit: Edit | None,
    comment: Comment | None,
    label: Label | None,
    wait: Wait | None = None,
    delete: Delete | None = None,
    app: bool | None = None,
) -> int:
    """link or unlink as main parsed it"""
    target = parse_ref(args.issue)
    other = parse_ref(args.child if args.child is not None else args.blocked_by)
    product_flag = getattr(args, "product", False)  # unlink takes no --product
    here = checkout if checkout is not None else Path.cwd()
    product = product_of(here, execute)
    refuse_outside(product, (target, other), product_flag)
    if product_flag and product is not None and args.blocked_by is not None:
        refuse_home_blocker(product, target, other)
    run_other: Runner | None = None
    run_relation: Runner | None = None
    read_for: Callable[[ItemRef], Runner] | None = None
    blocker_reader: Callable[[ItemRef], Runner | None] | None = None
    write_reads: frozenset[ItemRef] = frozenset()
    if (write is None) != (edit is None):
        raise ValueError("main takes write and edit together, or neither")
    if product_flag and product is not None:  # refuse_outside exited 2 for --product without [product] repos
        read_for = product_walker(product, run, execute)
        run_other = product_reader(product, other, run, execute)
        run = product_reader(product, target, run, execute)
        home_on_listed = product.is_origin(target) and product.is_listed(other) and product.same_owner(other)
        if args.blocked_by is not None and home_on_listed:
            # a home issue on a listed blocker of the home's owner: its relations read through
            # the blocker's token, which writes them and sees a private blocker plain gh can't,
            # as --child reads through the child's (S-126-19, #2477)
            run_relation = run_other
        if args.blocked_by is not None and product.is_origin(target):
            blocker_reader = listed_blocker_reader(product, read_for)
    elif args.command == "unlink" and args.blocked_by is not None and product is not None and product.is_origin(target):
        # unlink takes no --product, but what decides text-wait reads as link reads it (#2603)
        blocker_reader = listed_blocker_reader(product, product_walker(product, run, execute))
    injected = write is not None
    if write is None or edit is None:  # neither, as the check above has it
        command = product_writer(product, target, other) if product_flag and product is not None else writer(here)
        write, edit = gh_runner(command, execute), gh_editor(command, execute)
        if product_flag and product is not None:  # which of the two resolved through the writing token
            write_reads = frozenset(r for r in (target, other) if product_read_command(product, r) == command)
        comment, label = gh_commenter(command, execute), gh_labeler(command, execute)
        wait, delete = gh_waiter(command, execute), gh_deleter(command, execute)
    # D-62: whose texts are shipmill's own, as the triage read with --bot-login counts them; where
    # the App is set and its login not given, a Bot's alone (ANY_APP), so a person's pasted pair
    # or waits-on comment is never read as a record. app None reads the checkout's config when
    # the writes are its own or a checkout is given
    if args.bot_login is not None and not args.bot_login.strip():
        fail("--bot-login must not be empty", BAD_ARGUMENTS)
    if app is None:
        app = (injected is False or checkout is not None) and app_writes(here)
    bot_login: str | None = args.bot_login if args.bot_login is not None else ANY_APP if app else None
    if args.command == "unlink":
        if comment is None:
            raise ValueError("main takes unlink's comment with write and edit")
        return unlink(
            run,
            target,
            other,
            args.child is not None,
            write,
            edit,
            comment,
            label=label,
            blocker_reader=blocker_reader,
            delete=delete,
            bot_login=bot_login,
        )
    return link(
        run,
        target,
        other,
        args.child is not None,
        write,
        edit,
        text=not args.no_text,
        run_other=run_other,
        read_for=read_for,
        label=label,
        run_relation=run_relation,
        write_reads=write_reads,
        blocker_reader=blocker_reader,
        wait=wait,
        by_wait=args.by_wait,
        bot_login=bot_login,
    )
