#!/usr/bin/env python3
"""Check a repo's review findings and the weekly retro's proposals against its open issues.

Usage: retro.py findings <owner/repo> [--days 28] [--bot LOGIN ...] [--json]
       retro.py proposal <body-file> --repo <owner/repo> [--bot LOGIN ...] [--max-open 3]
       retro.py dedupe <owner/repo> --title TITLE [--title TITLE ...] [--json]

What the retro starts from is `shipmill script retro gather` (spec 169, slice 13), in
`shipmill.commands.script_retro_gather`; the names other scripts read an item's thread with are
`shipmill.domain.measures.thread_answers`'s, imported here for them.

findings what reviews raised on the pull requests closed, merged or not, in the last --days
         (spec 077), newest pull request first, each item with an F-n id: `record`, a --bot
         login's review whose first line is `<!-- shipmill:review merge|refuse -->`; `review`,
         a review that requested changes, and `comment`, an inline review comment (with its
         path:line), by an OWNER, MEMBER, or COLLABORATOR who is no --bot login, without the
         agent marker; `refusal`, the newest comment at or before the close of a pull request
         closed unmerged, by a --bot login or an OWNER, MEMBER, or COLLABORATOR. Each names its
         author, the head it was raised on, the I-n, N-n, Q-n, and D-n ids it cites, and its
         text cut at 600 characters. Anyone else's is left out whole (D-16), and a pull request
         with no item is not listed. Then Proposed: every `rule-proposal` issue, of any age,
         whose body opens with the `rule-proposal pulls=N,M place=P` pair (spec 160) and whose
         author is trusted as above, as open, accepted (closed as completed), or declined
         (closed as not planned). --json prints {window, findings, proposed}. Read-only
proposal checks a rule proposal's body before it is filed (spec 077). Exit 2, naming the
         first fault: the body doesn't open with a well-formed `rule-proposal` pair, the pair
         `shipmill marker render rule-proposal` prints (a place outside lint, type, import,
         test, prose is malformed), or it names fewer than two distinct pull requests; Rule,
         Raised in, or Place is missing or empty; Rule is more than one line or over 200 characters; Raised
         in has no `- #N` line for a pull request of the pair. For a place other than prose:
         Enforced by has no fenced block; Shown failing lacks `Command:`, `Head:` with a
         40-character SHA, a non-zero `Exit:`, or fenced output of 1 to 30 lines; On the
         default branch is missing. A prose proposal needs a non-empty Why prose. Exit 1 with
         `DUPLICATE #N (<state>): <title>` when `Rule: <the rule>` matches a Proposed issue's
         title in any state (as dedupe compares), or `FULL: K proposals wait on an answer`
         when --max-open (3) or more open Proposed issues carry needs-decision. Exit 0
         printing the title. Read-only
dedupe   each proposed issue title against the repo's open issues: DUPLICATE with the open
         issue whose title matches (ignoring case, punctuation, and spacing); else, searching
         the closed issues by the title's words, DECLINED with the newest one closed as not
         planned whose title matches (a declined proposal is never proposed again, D-10; one
         closed as completed doesn't count); else NEW. --json adds `declined`, that issue's
         number or null. Read-only: the retro opens only the NEW ones

Exit 0 on success (dedupe: every title is new), 1 when dedupe finds a duplicate or a declined
title, or proposal
refuses a well-formed body, 2 on bad
input or a gh failure. A gh read GitHub refuses with its secondary rate limit is waited out by the
budget (spec 155). Needs the gh CLI, authenticated.

Moved here from skills/github-ship-watch/scripts/retro.py, as it was (spec 148, S-148-9). That
file keeps the guard and a shim: a script that loads it by its path gets this module's names as
the same objects, and run as a program, or as `shipmill script retro`, it calls main.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

from shipmill import cli_command, marker_text, model, pool_marks, review_marks
from shipmill.agent_marker import carries, unsigned
from shipmill.domain.author import TRUSTED as TRUSTED
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import REVERTS as REVERTS
from shipmill.domain.measures.measured import timestamp, trusted_by
from shipmill.domain.measures.thread_answers import answered_before as answered_before
from shipmill.domain.measures.thread_answers import comment_id as comment_id
from shipmill.domain.measures.thread_answers import from_bot, trusted
from shipmill.domain.measures.thread_answers import live as live
from shipmill.domain.measures.thread_answers import login_names as login_names
from shipmill.domain.measures.thread_answers import newest_answer_at as newest_answer_at
from shipmill.domain.measures.thread_answers import readings_of as readings_of
from shipmill.domain.measures.thread_answers import relay_refused as relay_refused
from shipmill.domain.measures.thread_answers import takes as takes
from shipmill.forge.graphql_pages import (
    REPORT_PRIORITY,
    Runner,
    Variables,
    advance,
    dig,
    pages,
    resource_limited,
    sized,
)
from shipmill.policy import role_flags
from shipmill.question_family import first_line as first_line
from shipmill.scripts import gh_call as _gh_call

PR_LIMIT = 500  # closed pull requests in one window; more is refused, not truncated
ISSUE_LIMIT = 1000

OPTION = re.compile(r"^\s*([1-9][0-9]*)\.\s+(.+)$")
RECOMMENDED = " (recommended)"
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


@dataclass(frozen=True)
class Verdict:
    title: str
    duplicate: int | None  # the open issue it matches
    existing: str
    declined: int | None = None  # with no open match, the issue closed as not planned it matches


def fail(message: str) -> SystemExit:
    sys.stderr.write(f"error: {message}\n")
    return SystemExit(2)


# shipmill.scripts.gh_call: the one way shipmill's scripts run gh, a read that failed on a
# transient error run once more (S-011-11, #2117)


def gh_call_module() -> ModuleType:
    """shipmill.scripts.gh_call, the one each skill script registers as shipmill_gh_call"""
    loaded = sys.modules.get("shipmill_gh_call")
    if loaded is not None:
        return loaded
    sys.modules["shipmill_gh_call"] = _gh_call
    return _gh_call


gh_call = gh_call_module()


def run_command(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    found: subprocess.CompletedProcess[str] = gh_call.run(cmd, env={**os.environ, **REPORT_PRIORITY})
    return found


def gh_output(
    cmd: list[str],
    fix: str = "",
    run: Callable[[list[str]], Any] = run_command,
) -> str:
    """gh's stdout for a command (the budget waits out GitHub's secondary limit, spec 155); any
    failure exits 2"""
    proc = run(["gh", *cmd])
    if proc.returncode != 0:
        raise fail(f"gh {' '.join(cmd[:2])}: {proc.stderr.strip()}{fix}")
    return str(proc.stdout)


GH_FIX = "; check `gh auth status` and the repo's name, then run findings again"


def gh_read(cmd: list[str], run: Callable[[list[str]], Any] = run_command) -> Any:
    """gh's JSON for a command, naming the fix when it fails; a `gh api --paginate ... --jq .[]`
    read gives one JSON value per line, returned as a list"""
    out = gh_output(cmd, GH_FIX, run)
    if "--paginate" in cmd:
        return [json.loads(line) for line in out.splitlines() if line.strip()]
    return json.loads(out)


def maintainer_logins(values: Sequence[str]) -> frozenset[str]:
    """`policy.role_flags`', a fault ending the caller's run as this script's own do"""
    try:
        return role_flags.maintainer_logins(values)
    except ShipmillError as exc:
        raise fail(str(exc)) from None


# -- findings (spec 077) ----------------------------------------------------------------------

PROPOSAL_LABEL = "rule-proposal"
CITED = re.compile(r"(?<![\w-])([DINQ]-[1-9][0-9]*)(?![\w-])")
TEXT_LIMIT = 600
FINDINGS_DAYS = 28
DECLINED = frozenset({"not_planned", "duplicate"})  # GitHub files "duplicate" under not planned


@dataclass(frozen=True)
class Finding:
    """One thing a review raised: its kind (record, review, comment, refusal), author, the head it
    was raised on (None when GitHub no longer holds that commit), a comment's path and line, the
    rule ids it cites, its text, and when"""

    kind: str
    author: str
    head: str | None
    path: str | None
    line: int | None
    cites: list[str]
    text: str
    at: str


def rest_author(record: dict[str, Any]) -> dict[str, Any]:
    """A REST record's author and association as trusted() reads a GraphQL comment's: an App's
    login without its "[bot]" suffix, typed Bot; no author when the login can't be read"""
    user = record.get("user") or {}
    login = str(user.get("login") or "")
    bot = user.get("type") == "Bot"
    author = {"__typename": "Bot" if bot else "User", "login": login.removesuffix("[bot]") if bot else login}
    return {"author": author if login else None, "authorAssociation": record.get("author_association")}


def persons(node: dict[str, Any], bots: frozenset[str]) -> bool:
    """A GraphQL review or comment written by an OWNER, MEMBER, or COLLABORATOR who is no --bot
    login, without the agent marker (D-62); anyone else's is left out whole (D-16)"""
    return (
        bool((node.get("author") or {}).get("login"))
        and not from_bot(node, bots)
        and not carries(str(node.get("body") or ""))
        and trusted_by(node.get("authorAssociation"), node.get("author"))
    )


def rest_login(author: dict[str, Any]) -> str:
    """A GraphQL author's login as REST spells it, an App's with its "[bot]" suffix"""
    login = str(author["login"])
    return login + "[bot]" if author.get("__typename") == "Bot" else login


def cleaned(body: str | None) -> str:
    """A body without shipmill's marker lines, stripped"""
    return "\n".join(line for line in (body or "").splitlines() if not marker_text.marker_line(line)).strip()


def cut(text: str) -> str:
    return text if len(text) <= TEXT_LIMIT else text[:TEXT_LIMIT] + "…"


def cited(text: str) -> list[str]:
    """The I-n, N-n, Q-n, and D-n ids a text cites, in the order they first appear"""
    return list(dict.fromkeys(CITED.findall(text)))


def oid(commit: dict[str, Any] | None) -> str | None:
    """A review's or review comment's commit; GraphQL gives None for one force-pushed away and
    no longer held, as REST gives a null commit_id"""
    return None if commit is None else str(commit["oid"])


def raised(
    kind: str, node: dict[str, Any], head: str | None, at: str, path: str | None = None, line: Any = None
) -> Finding:
    text = cleaned(node.get("body"))
    login = rest_login(node["author"])
    return Finding(kind, login, head, path, None if line is None else int(line), cited(text), cut(text), at)


def api_list(repo: str, path: str, query: str = "") -> list[str]:
    """A `gh api` read of every page of a REST list, one record per line"""
    return ["api", "--paginate", f"repos/{repo}/{path}?{query}per_page=100", "--jq", ".[]"]


def findings_graphql(
    query: str,
    variables: Variables,
    run: Callable[[list[str]], Any] = run_command,
) -> dict[str, Any]:
    """One `gh api graphql` call (the budget waits out GitHub's secondary limit, spec 155); a response GitHub
    rejected for its resource limits is handed back for a smaller page, any other failure exits
    2 naming the fix"""
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        # -F sends an int as a number; -f keeps a string a string (a cursor, a numeric repo name)
        cmd += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    proc = run(cmd)
    if proc.returncode != 0:
        try:
            rejected = json.loads(proc.stdout)
        except ValueError:
            rejected = None
        if isinstance(rejected, dict) and resource_limited(rejected):
            return rejected
        raise fail(f"gh api graphql: {proc.stderr.strip()}{GH_FIX}")
    response: dict[str, Any] = json.loads(proc.stdout)
    return response


# A pull request's reviews, review threads with their comments, and conversation, read for
# FINDINGS_BATCH pull requests per query; a connection longer than its page is paged on alone.
# At 50 pull requests and 50 per page the query asks for about 132,500 nodes, inside GitHub's
# 500,000, and `sized` halves the page while GitHub rejects it for its resource limits
FINDINGS_BATCH = 50
FINDINGS_PAGE = 50
FINDINGS_MORE = 100  # the page of a connection paged on alone
PAGE = "pageInfo { hasNextPage endCursor }"
AUTHOR = "authorAssociation author { __typename login }"
REVIEW = f"state body submittedAt commit {{ oid }} {AUTHOR}"
REVIEW_COMMENT = f"fullDatabaseId state body createdAt path line originalLine originalCommit {{ oid }} {AUTHOR}"
TALK = f"body createdAt {AUTHOR}"
THREAD_COMMENTS = f"comments(first: $size) {{ {PAGE} nodes {{ {REVIEW_COMMENT} }} }}"
THREADS = f"{PAGE} edges {{ cursor node {{ id {THREAD_COMMENTS} }} }}"
PULL_ITEMS = f"""
fragment items on PullRequest {{
  reviews(first: $size) {{ {PAGE} nodes {{ {REVIEW} }} }}
  reviewThreads(first: $size) {{ {THREADS} }}
  comments(first: $size) {{ {PAGE} nodes {{ {TALK} }} }}
}}
"""
ONE_PULL = """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      %s
    }
  }
}
"""
MORE_REVIEWS = ONE_PULL % f"reviews(first: $size, after: $cursor) {{ {PAGE} nodes {{ {REVIEW} }} }}"
MORE_TALK = ONE_PULL % f"comments(first: $size, after: $cursor) {{ {PAGE} nodes {{ {TALK} }} }}"
MORE_THREADS = ONE_PULL % f"reviewThreads(first: $size, after: $cursor) {{ {THREADS} }}"
# One thread, addressed by the cursor of the thread before it ($thread left out for the first)
MORE_THREAD_COMMENTS = (
    ONE_PULL.replace("$cursor: String)", "$cursor: String, $thread: String)")
    % f"reviewThreads(first: 1, after: $thread) {{ nodes {{ id comments(first: $size, after: $cursor)"
    f" {{ {PAGE} nodes {{ {REVIEW_COMMENT} }} }} }} }}"
)


def batch_query(count: int) -> str:
    """The query for count pull requests, numbers $p0 to $p<count-1>, each under its alias"""
    numbers = "".join(f", $p{i}: Int!" for i in range(count))
    pulls = "".join(f"    p{i}: pullRequest(number: $p{i}) {{ ...items }}\n" for i in range(count))
    head = f"query($owner: String!, $name: String!, $size: Int!{numbers}) {{\n"
    return f"{head}  repository(owner: $owner, name: $name) {{\n{pulls}  }}\n}}\n{PULL_ITEMS}"


@dataclass(frozen=True)
class PullItems:
    """What a pull request's findings are read from, as GraphQL nodes: its reviews, its review
    comments in the order REST lists them, and its conversation"""

    reviews: list[dict[str, Any]]
    comments: list[dict[str, Any]]
    talk: list[dict[str, Any]]


def paged_on(
    run: Runner, base: Variables, sizes: dict[str, int], connection: dict[str, Any], query: str, key: str, what: str
) -> list[dict[str, Any]]:
    """A connection's nodes, with the pages after the first read by query, which reads key"""
    nodes = list(connection["nodes"])
    if connection["pageInfo"]["hasNextPage"]:
        cursor = advance(connection["pageInfo"]["endCursor"], set(), what)
        nodes += pages(run, query, {**base, "cursor": cursor}, sizes, ["pullRequest", key], what)
    return nodes


def thread_comments(
    run: Runner, base: Variables, sizes: dict[str, int], thread: dict[str, Any], before: str | None, what: str
) -> list[dict[str, Any]]:
    """A review thread's comments, every page; before is the cursor of the thread before it"""
    connection = thread["comments"]
    nodes = list(connection["nodes"])
    seen: set[str] = set()
    while connection["pageInfo"]["hasNextPage"]:
        variables: Variables = {**base, "cursor": advance(connection["pageInfo"]["endCursor"], seen, what)}
        if before is not None:
            variables["thread"] = before
        found = dig(sized(run, MORE_THREAD_COMMENTS, variables, sizes, what), ["pullRequest", "reviewThreads"], what)
        if [t["id"] for t in found["nodes"]] != [thread["id"]]:
            raise fail(f"{what} changed while they were read; run findings again")
        connection = found["nodes"][0]["comments"]
        nodes += connection["nodes"]
    return nodes


def review_comments(
    run: Runner, base: Variables, sizes: dict[str, int], threads: dict[str, Any], what: str
) -> list[dict[str, Any]]:
    """Every comment of every review thread, every page of both"""
    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    before: str | None = None  # the cursor the page was read after
    while True:
        for edge in threads["edges"]:
            nodes += thread_comments(run, base, sizes, edge["node"], before, what)
            before = edge["cursor"]
        if not threads["pageInfo"]["hasNextPage"]:
            return nodes
        before = advance(threads["pageInfo"]["endCursor"], seen, what)
        variables: Variables = {**base, "cursor": before}
        threads = dig(sized(run, MORE_THREADS, variables, sizes, what), ["pullRequest", "reviewThreads"], what)


def read_items(run: Runner, repo: str, pulls: list[dict[str, Any]]) -> dict[int, PullItems]:
    """Each pull request's items, FINDINGS_BATCH pull requests per query; an unmerged one's
    conversation alone, as only its refusal is read from it"""
    owner, _, name = repo.partition("/")
    sizes = {MORE_REVIEWS: FINDINGS_MORE, MORE_TALK: FINDINGS_MORE, MORE_THREADS: FINDINGS_MORE}
    sizes[MORE_THREAD_COMMENTS] = FINDINGS_MORE
    found: dict[int, PullItems] = {}
    for start in range(0, len(pulls), FINDINGS_BATCH):
        batch = pulls[start : start + FINDINGS_BATCH]
        query = batch_query(len(batch))
        sizes.setdefault(query, FINDINGS_PAGE)
        variables: Variables = {"owner": owner, "name": name}
        variables.update({f"p{i}": int(p["number"]) for i, p in enumerate(batch)})
        what = f"the reviews and comments of {len(batch)} pull requests"
        data = sized(run, query, variables, sizes, what)
        for i, pull in enumerate(batch):
            number = int(pull["number"])
            base: Variables = {"owner": owner, "name": name, "number": number}
            items = dig(data, [f"p{i}"], f"#{number}")
            comments = review_comments(run, base, sizes, items["reviewThreads"], f"the review threads of #{number}")
            talk = []
            if pull["mergedAt"] is None:
                talk = paged_on(
                    run, base, sizes, items["comments"], MORE_TALK, "comments", f"the comments of #{number}"
                )
            found[number] = PullItems(
                paged_on(run, base, sizes, items["reviews"], MORE_REVIEWS, "reviews", f"the reviews of #{number}"),
                sorted(comments, key=lambda c: int(c["fullDatabaseId"])),  # REST's order, by id
                talk,
            )
    return found


def pull_findings(pull: dict[str, Any], items: PullItems, bots: frozenset[str]) -> list[Finding]:
    """A closed pull request's items, oldest first"""
    found: list[Finding] = []
    for review in items.reviews:
        if review.get("state") == "PENDING":  # the reader's own unsubmitted review
            continue
        head, at = oid(review.get("commit")), str(review["submittedAt"])
        if from_bot(review, bots) and review_marks.verdict(str(review.get("body") or "")) is not None:
            # its report, past the record's pairs, whose visible lines say the verdict already
            report = {**review, "body": unsigned(marker_text.past_opening(str(review.get("body") or "")))}
            found.append(raised("record", report, head, at))
        elif review["state"] == "CHANGES_REQUESTED" and persons(review, bots):
            found.append(raised("review", review, head, at))
    for comment in items.comments:
        if comment.get("state") != "PENDING" and persons(comment, bots):
            line = comment.get("originalLine")
            line = comment.get("line") if line is None else line
            head = oid(comment.get("originalCommit"))
            found.append(raised("comment", comment, head, str(comment["createdAt"]), str(comment["path"]), line))
    if pull["mergedAt"] is None:
        closed = timestamp(pull["closedAt"])
        before = [
            c
            for c in items.talk
            if timestamp(c["createdAt"]) <= closed and (c.get("author") or {}).get("login") and trusted(c, bots)
        ]
        if before:
            last = max(before, key=lambda c: timestamp(c["createdAt"]))
            found.append(raised("refusal", last, str(pull["headRefOid"]), str(last["createdAt"])))
    return sorted(found, key=lambda f: timestamp(f.at))


def proposal_state(issue: dict[str, Any]) -> str:
    if issue["state"] == "open":
        return "open"
    return "declined" if issue.get("state_reason") in DECLINED else "accepted"


def labelled_proposals(
    read: Callable[[list[str]], Any], repo: str, bots: frozenset[str]
) -> list[tuple[dict[str, Any], frozenset[str]]]:
    """Every rule-proposal issue, in any state and of any age, whose body opens with the
    `rule-proposal` pair (`pool_marks.rule_proposal`) and whose author is a --bot login or an
    OWNER, MEMBER, or COLLABORATOR, newest first, each with its labels' names"""
    found = []
    for issue in read(api_list(repo, "issues", f"labels={PROPOSAL_LABEL}&state=all&")):
        if "pull_request" in issue or not issue.get("user") or not trusted(rest_author(issue), bots):
            continue
        mark = pool_marks.rule_proposal(str(issue.get("body") or ""))
        if mark is None:  # a proposal in a legacy spelling is unread, so one may be filed again (D3)
            continue
        entry = {
            "number": int(issue["number"]),
            "title": str(issue["title"]),
            "url": str(issue.get("html_url") or ""),
            "pulls": list(mark.pulls),
            "place": mark.place,
            "state": proposal_state(issue),
        }
        found.append((entry, frozenset(str(label["name"]) for label in issue.get("labels", []))))
    return sorted(found, key=lambda p: -p[0]["number"])


def rule_proposals(read: Callable[[list[str]], Any], repo: str, bots: frozenset[str]) -> list[dict[str, Any]]:
    """The Proposed list: every rule-proposal issue labelled_proposals reads, newest first"""
    return [entry for entry, _ in labelled_proposals(read, repo, bots)]


def findings(
    args: argparse.Namespace, read: Callable[[list[str]], Any], now: dt.datetime, graphql: Runner = findings_graphql
) -> int:
    """The review findings on the pull requests closed in the --days to now, and the proposals
    made so far; everything is read before anything is printed"""
    bots = frozenset(args.bot)
    start = now - dt.timedelta(days=args.days)
    fields = "number,title,url,mergedAt,closedAt,headRefOid"
    search = f"closed:>={start:%Y-%m-%d}"
    cmd = ["pr", "list", "-R", args.repo, "--state", "closed", "--search", search, "-L", str(PR_LIMIT)]
    pulls = read([*cmd, "--json", fields])
    if len(pulls) >= PR_LIMIT:
        raise fail(f"{args.repo} closed {PR_LIMIT}+ pull requests since {start:%Y-%m-%d}; use a shorter --days")
    closed = [p for p in pulls if p["closedAt"] is not None and start <= timestamp(p["closedAt"]) <= now]
    closed.sort(key=lambda p: (timestamp(p["closedAt"]), p["number"]), reverse=True)
    read_from = read_items(graphql, args.repo, closed)
    listed = []
    counter = 0
    for pull in closed:
        items = []
        for item in pull_findings(pull, read_from[int(pull["number"])], bots):
            counter += 1
            items.append({"id": f"F-{counter}", **asdict(item)})
        if items:
            listed.append(
                {
                    "number": pull["number"],
                    "title": pull["title"],
                    "url": pull["url"],
                    "merged": pull["mergedAt"] is not None,
                    "closed_at": pull["closedAt"],
                    "head": pull["headRefOid"],
                    "items": items,
                }
            )
    proposals = rule_proposals(read, args.repo, bots)
    window = {"start": iso_z(start), "end": iso_z(now), "days": args.days}
    if args.json:
        print(json.dumps({"window": window, "findings": listed, "proposed": proposals}, indent=2, sort_keys=True))
        return 0
    print("\n".join(findings_text(args.repo, args.days, now, listed, proposals)))
    return 0


def iso_z(moment: dt.datetime) -> str:
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def findings_text(
    repo: str, days: int, now: dt.datetime, listed: list[dict[str, Any]], proposals: list[dict[str, Any]]
) -> list[str]:
    lines = [f"{repo}: review findings on the pull requests closed in the {days} days to {now:%Y-%m-%d %H:%M} UTC"]
    if not listed:
        lines.append("  none")
    for pull in listed:
        how = "merged" if pull["merged"] else "closed without a merge"
        lines.append(f"#{pull['number']} {pull['title']} ({how} {pull['closed_at']}) {pull['url']}")
        for item in pull["items"]:
            where = f" {item['path']}" if item["path"] else ""
            where += f":{item['line']}" if item["path"] and item["line"] is not None else ""
            ids = f"; cites {', '.join(item['cites'])}" if item["cites"] else ""
            head = item["head"] or "a commit GitHub no longer holds"
            lines.append(f"  {item['id']} {item['kind']} by {item['author']} at {head}{where}{ids}")
            lines += [f"      {line}" if line else "" for line in item["text"].splitlines()]
    lines.append(f"Proposed: {len(proposals) or 'none'}")
    for p in proposals:
        pulls = ", ".join(f"#{n}" for n in p["pulls"])
        lines.append(f"  #{p['number']} {p['state']}: {p['title']} (place {p['place']}; pulls {pulls}) {p['url']}")
    return lines


# -- dedupe ---------------------------------------------------------------------------------


def normal(title: str) -> str:
    """A title without case, punctuation, or extra spacing"""
    return " ".join(re.sub(r"[\W_]+", " ", title.casefold()).split())


def dedupe(
    titles: list[str], issues: list[dict[str, Any]], closed: list[dict[str, Any]] | None = None
) -> list[Verdict]:
    """Each proposed title: the open issue whose title matches it; else the newest closed issue
    closed as not planned whose title matches it, declined (D-10); else none"""
    open_titles = {normal(i["title"]): i for i in sorted(issues, key=lambda i: int(i["number"]))}
    not_planned = [i for i in closed or [] if i["stateReason"] == "NOT_PLANNED"]
    declined_titles = {normal(i["title"]): i for i in sorted(not_planned, key=lambda i: int(i["number"]))}
    verdicts = []
    proposed: dict[str, str] = {}
    for title in titles:
        key = normal(title)
        if not key:
            raise fail(f"an empty proposal title: {title!r}")
        if key in proposed:  # both would read NEW and open twice
            raise fail(f"two proposals share a title: {proposed[key]!r} and {title!r}")
        proposed[key] = title
        match = open_titles.get(key)
        declined = declined_titles.get(key)
        if match:
            verdicts.append(Verdict(title, int(match["number"]), match["title"]))
        elif declined:
            verdicts.append(Verdict(title, None, "", int(declined["number"])))
        else:
            verdicts.append(Verdict(title, None, ""))
    return verdicts


def closed_matching(repo: str, title: str, run: Callable[[list[str]], Any]) -> list[dict[str, Any]]:
    """The closed issues whose titles hold every word of the title; dedupe keeps the exact ones"""
    query = f"in:title {normal(title)}"
    cmd = ["issue", "list", "-R", repo, "--state", "closed", "--search", query, "-L", str(ISSUE_LIMIT)]
    found: list[dict[str, Any]] = json.loads(gh_output([*cmd, "--json", "number,title,stateReason"], run=run))
    if len(found) >= ISSUE_LIMIT:
        raise fail(f"{repo} has {ISSUE_LIMIT}+ closed issues for the search {query!r}")
    return found


def dedupe_command(args: argparse.Namespace, run: Callable[[list[str]], Any] = run_command) -> int:
    cmd = ["issue", "list", "-R", args.repo, "--state", "open", "-L", str(ISSUE_LIMIT), "--json", "number,title"]
    issues = json.loads(gh_output(cmd, run=run))
    if len(issues) >= ISSUE_LIMIT:
        raise fail(f"{args.repo} has {ISSUE_LIMIT}+ open issues")
    closed = [
        found
        for v in dedupe(args.title, issues)  # refuses an empty or repeated title before any search
        if v.duplicate is None
        for found in closed_matching(args.repo, v.title, run)
    ]
    verdicts = dedupe(args.title, issues, closed)
    for v in verdicts:
        if args.json:
            print(json.dumps(asdict(v), sort_keys=True))
        elif v.duplicate is not None:
            print(f"DUPLICATE  {v.title} (open as #{v.duplicate}: {v.existing})")
        elif v.declined is not None:
            print(f"DECLINED   {v.title} (closed as not planned as #{v.declined})")
        else:
            print(f"NEW        {v.title}")
    return 1 if any(v.duplicate is not None or v.declined is not None for v in verdicts) else 0


# -- proposal (spec 077) ----------------------------------------------------------------------

PLACES = pool_marks.PLACES
RULE_LIMIT = 200
OUTPUT_LINES = 30
MAX_OPEN = 3
NEEDS_DECISION_LABEL = "needs-decision"
SECTION_HEADING = re.compile(r"^##[ \t]+(.*?)[ \t]*$")
ENDS_SECTION = re.compile(r"^#{1,2}(?:[ \t]|$)")  # a level 1 or 2 heading ends a section
RAISED_LINE = re.compile(r"^- #([1-9][0-9]*)\b")
COMMAND_LINE = re.compile(r"^Command:[ \t]*(\S.*)$")
HEAD_LINE = re.compile(r"^Head:[ \t]*([0-9a-f]{40})[ \t]*$")
EXIT_LINE = re.compile(r"^Exit:[ \t]*(-?[0-9]+)[ \t]*$")


def closes(line: str, fence: str) -> bool:
    """The line closes a block its opening fence opened: the fence's character, at least as many"""
    found = _FENCE.match(line)
    return (
        found is not None
        and line.strip() == found.group(1)
        and found.group(1)[0] == fence[0]
        and len(found.group(1)) >= len(fence)
    )


def body_sections(lines: list[str]) -> dict[str, list[str]]:
    """A body's `## <name>` sections, each its lines up to the next level 1 or 2 heading; a
    heading inside a fenced block is the block's text. A section named twice exits 2"""
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    fence: str | None = None
    for line in lines:
        opened = _FENCE.match(line)
        if fence is None and opened:
            fence = opened.group(1)
        elif fence is not None and closes(line, fence):
            fence = None
        elif fence is None and ENDS_SECTION.match(line):
            heading = SECTION_HEADING.match(line)
            current = None
            if heading:
                name = heading.group(1)
                if name in sections:
                    raise fail(f"proposal: the {name} section appears twice; keep one")
                current = sections[name] = []
            continue
        if current is not None:
            current.append(line)
    return sections


def fenced_blocks(lines: list[str]) -> list[list[str]]:
    """The fenced blocks of a section, each its lines between the fences; an unclosed fence
    is no block"""
    blocks: list[list[str]] = []
    inside: list[str] | None = None
    fence = ""
    for line in lines:
        if inside is None:
            opened = _FENCE.match(line)
            if opened:
                inside, fence = [], opened.group(1)
        elif closes(line, fence):
            blocks.append(inside)
            inside = None
        else:
            inside.append(line)
    return blocks


def text_of(lines: list[str]) -> str:
    return "\n".join(lines).strip()


def proposal_fault(body: str) -> str | None:
    """The first fault of a rule proposal's body as spec 077 writes it, or None"""
    render = f"`{cli_command()} marker render rule-proposal pulls=N,M place=P`"
    mark = pool_marks.proposal_file(body)  # read as it will be once filed, marked (D-62)
    if isinstance(mark, model.Malformed):
        return f"its rule-proposal pair is malformed ({mark.why}); write the pair {render} prints"
    if mark is None:
        return f"the body doesn't open with the rule-proposal pair {render} prints"
    pulls = list(mark.pulls)
    if len(set(pulls)) < 2:
        return "the pair names one distinct pull request; a recurring finding spans at least two"
    place = mark.place
    sections = body_sections(marker_text.past_opening(body).splitlines())
    for name in ("Rule", "Raised in", "Place"):
        if not text_of(sections.get(name, [])):
            return f"the {name} section is missing or empty"
    rule = text_of(sections["Rule"])
    if "\n" in rule:
        return "the Rule is more than one line; write it as one sentence on one line"
    if len(rule) > RULE_LIMIT:
        return f"the Rule is {len(rule)} characters; it is at most {RULE_LIMIT}"
    listed = {int(m.group(1)) for line in sections["Raised in"] if (m := RAISED_LINE.match(line))}
    missing = [n for n in dict.fromkeys(pulls) if n not in listed]
    if missing:
        return f"Raised in has no `- #{missing[0]}` line for a pull request the pair names"
    if place == "prose":
        if not text_of(sections.get("Why prose", [])):
            return "a prose proposal needs a non-empty Why prose section"
        return None
    if not fenced_blocks(sections.get("Enforced by", [])):
        return "Enforced by has no fenced block holding the check"
    shown = sections.get("Shown failing", [])
    if not any(COMMAND_LINE.match(line) for line in shown):
        return "Shown failing has no `Command:` line"
    if not any(HEAD_LINE.match(line) for line in shown):
        return "Shown failing has no `Head:` line holding a full 40-character SHA"
    exits = [int(m.group(1)) for line in shown if (m := EXIT_LINE.match(line))]
    if not exits or exits[0] == 0:
        return "Shown failing has no `Exit:` line holding a non-zero exit code"
    blocks = fenced_blocks(shown)
    output = text_of(blocks[0]).splitlines() if blocks else []
    if not output:
        return "Shown failing has no fenced output of the failing check"
    if len(output) > OUTPUT_LINES:
        return f"Shown failing's output is {len(output)} lines; keep at most {OUTPUT_LINES}"
    if not text_of(sections.get("On the default branch", [])):
        return "the On the default branch section is missing or empty"
    return None


def proposal_title(body: str) -> str:
    """The title a well-formed proposal is filed under: `Rule: <the rule>`"""
    return f"Rule: {text_of(body_sections(marker_text.past_opening(body).splitlines())['Rule'])}"


def proposal_command(args: argparse.Namespace, read: Callable[[list[str]], Any]) -> int:
    """Check a rule proposal's body before it is filed: 2 on a malformed body, naming the first
    fault, 1 on a duplicate or when proposals wait on an answer, 0 printing the title"""
    try:
        body = Path(args.body_file).read_text(encoding="utf-8")
    except OSError as e:
        raise fail(f"proposal: can't read {args.body_file}: {e.strerror}") from e
    except UnicodeDecodeError as e:
        raise fail(f"proposal: {args.body_file} isn't UTF-8 text; write the body as UTF-8") from e
    fault = proposal_fault(body)
    if fault is not None:
        raise fail(f"proposal: {fault}; fix the body and check it again")
    title = proposal_title(body)
    proposed = labelled_proposals(read, args.repo, frozenset(args.bot))
    for entry, _ in proposed:
        if normal(entry["title"]) == normal(title):
            print(f"DUPLICATE #{entry['number']} ({entry['state']}): {entry['title']}")
            return 1
    waiting = [e for e, labels in proposed if e["state"] == "open" and NEEDS_DECISION_LABEL in labels]
    if len(waiting) >= args.max_open:
        print(f"FULL: {len(waiting)} proposals wait on an answer")
        return 1
    print(title)
    return 0


def parse(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """The command line, checked: a value out of range exits 2"""
    parser = argparse.ArgumentParser(prog="retro.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("findings", help="what reviews raised on the closed PRs, and the rule proposals (spec 077)")
    f.add_argument("repo", help="owner/name")
    f.add_argument("--days", type=int, default=FINDINGS_DAYS, help="the window of closed pull requests, in days")
    f.add_argument("--bot", action="append", default=[], help="the App's login: its review records count")
    f.add_argument("--json", action="store_true")
    p = sub.add_parser("proposal", help="check a rule proposal's body before it is filed (spec 077)")
    p.add_argument("body_file", metavar="body-file", help="the proposal's body, as it would be filed")
    p.add_argument("--repo", required=True, help="owner/name")
    p.add_argument("--bot", action="append", default=[], help="the App's login: its proposals count")
    p.add_argument(
        "--max-open", type=int, default=MAX_OPEN, help="open proposals with needs-decision that hold back another"
    )
    d = sub.add_parser("dedupe", help="each proposed title against the open issues and the declined ones")
    d.add_argument("repo", help="owner/name")
    d.add_argument("--title", action="append", required=True, help="a proposed issue's title")
    d.add_argument("--json", action="store_true", help="JSON lines")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo):
        parser.error("repo must be owner/name")
    if args.command == "findings" and args.days < 1:
        parser.error("--days must be at least 1; give a whole number of days, 28 by default")
    if args.command == "proposal" and args.max_open < 1:
        parser.error("--max-open must be at least 1, 3 by default")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse(argv)
    try:
        return command(args)
    except ShipmillError as exc:  # what a read of shipmill.forge refuses, as this script's own fail() ends
        raise fail(str(exc)) from None


def command(args: argparse.Namespace) -> int:
    if args.command == "findings":
        return findings(args, gh_read, dt.datetime.now(dt.timezone.utc))  # noqa: UP017 (runs under 3.10 too)
    if args.command == "proposal":
        return proposal_command(args, gh_read)
    return dedupe_command(args)


if __name__ == "__main__":
    sys.exit(main())
