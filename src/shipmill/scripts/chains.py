"""Write the links of a chain of work across issues and repos (spec 017).

Usage:
  chains.py link <owner/repo#N> --blocked-by <owner/repo#M> [--no-text] [--by-wait] [--json] [--bot-login LOGIN]
  chains.py link <owner/repo#P> --child <owner/repo#C> [--no-text] [--json] [--bot-login LOGIN]
  chains.py link --product <owner/repo#P> --child <owner/repo#C> [--no-text]
  chains.py link --product <owner/repo#N> --blocked-by <owner/repo#M> [--no-text]
  chains.py unlink <owner/repo#N> --blocked-by <owner/repo#M> [--json] [--bot-login LOGIN]
  chains.py unlink <owner/repo#P> --child <owner/repo#C> [--json] [--bot-login LOGIN]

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
      what the other issue waits on, its open holds recursively as `script chains show` reads them (the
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

Needs the gh CLI, authenticated, and for link with an [agents] section uvx.

The logic of github-issue-triage's chains.py, moved as it is (spec 148, S-148-9): `shipmill link`
calls main here. The reads, `script chains show`, `impact`, `stalled` and `path`, are commands of their own.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn
from urllib.parse import quote

from shipmill import cli_command, command_marks, item_marks, plan_marks
from shipmill.agent_marker import marked
from shipmill.domain.items import readings
from shipmill.domain.items.chain import ChainItem, linked
from shipmill.errors import ReleaseError
from shipmill.forge.chain_reads import ChainReader, named
from shipmill.model import ItemRef, Kind
from shipmill.scripts import gh_call
from shipmill.state import triage as _triage

# What an item depends on beyond its relations (S-160-23), as the triage read reads it
login = _triage.login
pull_depends = _triage.pull_depends
own_waits = _triage.own_waits
comment_id = _triage.comment_id
item_depends = _triage.item_depends
app_texts = _triage.app_texts
ANY_APP = _triage.ANY_APP
PULL_DEPENDS = _triage.PULL_DEPENDS

Variables = dict[str, str | int]
# Runs one GraphQL query with its variables and returns the parsed response, errors and
# all; a failure with no GraphQL response (auth, network) exits 2
Runner = Callable[[str, Variables], dict[str, Any]]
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
CONFIG = ".github/shipmill.toml"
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


def owner_name(ref: ItemRef) -> tuple[str, str]:
    """ref's owner and name, as spelled"""
    owner, _, name = ref.repo.partition("/")
    return owner, name


def in_repo(ref: ItemRef, repo: str) -> bool:
    """Whether ref is an item of repo (owner/name), case ignored as GitHub ignores it"""
    return ref.repo.casefold() == repo.casefold()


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
        found.update(named(n) for n in page["nodes"])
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


def closed_loop(
    read_for: Callable[[ItemRef], Runner], target: ItemRef, other: ItemRef, pulls: bool = False
) -> list[ItemRef] | None:
    """The cycle linking target to other would close (spec 041): when other already waits on
    target through open holds (a record of a wait, blockedBy, or a sub-issue, each an open
    issue, as `script chains show` reads them), target, other, the fewest items between them along
    those holds, and target again; None when it doesn't. With pulls (S-137-3: a pull request
    linked to a pull request), the holds are what open pull requests depend on (S-160-23),
    each an open pull request, instead. Each item is read through read_for(its ref), the items of
    one runner in one query, each item once, so a cycle already there ends the walk"""
    readers: list[ChainReader] = []
    items: dict[ItemRef, ChainItem] = {}

    def walked(item: ChainItem) -> bool:
        return item.open_pull if pulls else item.open_issue

    def read(refs: list[ItemRef]) -> None:
        groups: dict[int, list[ItemRef]] = {}
        for ref in dict.fromkeys(r for r in refs if r not in items):
            run = read_for(ref)
            at = next((i for i, reader in enumerate(readers) if reader.graphql is run), len(readers))
            if at == len(readers):
                readers.append(ChainReader(run))
            groups.setdefault(at, []).append(ref)
        for at, group in groups.items():
            told = len(readers[at].notes)
            try:
                found = readers[at].read(group)
            except ReleaseError as exc:
                fail(str(exc))
            for note in readers[at].notes[told:]:
                sys.stderr.write(f"note: {note}\n")
            for ref, item in found.items():
                items.setdefault(ref, item)

    read([other])
    came: dict[ItemRef, ItemRef] = {}
    frontier = [items[other]]
    seen = {items[other].ref}
    while frontier:
        read([hold for item in frontier if walked(item) for hold, _ in item.holds])
        later: list[ChainItem] = []
        for item in frontier:
            for hold in linked(item, items, walked):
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


def watch_module() -> ModuleType:
    """github-ship-watch's watch_state.py's logic, for its reading of [agents], one reading for
    the watch and the chain: the package's shipmill.state.watch (S-148-7), loading no file"""
    return importlib.import_module("shipmill.state.watch")


def main(
    argv: Sequence[str] | None = None,
    run: Runner = gh_graphql,
    write: Runner | None = None,
    checkout: Path | None = None,
    execute: Execute = capture,
    edit: Edit | None = None,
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
    (its origin) and the writes' gh. app is whether link's and unlink's writes post as the App, so without --bot-login a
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
    args = parser.parse_args(argv)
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
