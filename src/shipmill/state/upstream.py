"""Read every open upstream report of a product for its coordinator (spec 038, D-47).

The coordinator, the home repo's gate, routes each report to the repos that own it and closes
it once they are done; this script says which reports need that now.

Usage: upstream_state.py <owner/home> [--bot-login LOGIN] [--json]

Run in the home repo's checkout: its .github/shipmill.toml's [product] repos lists the
product's component repos (read with github-ship-watch's watch_state.py config reader). It
reads the open issues labelled upstream of the home repo, through plain gh (the session's),
and of every listed repo, through `shipmill gh --product <repo>` run as `uvx
shipmill==<version>`, the version in the plugin's .claude-plugin/plugin.json (spec 031), with
the coordinator's product token. One line per report, `owner/repo#N STATE note`:

  ROUTE_DUE   no children and no needs-decision label: find the owning repos and route it.
              A "Stands in for owner/repo#N" line of its body puts "link owner/repo#N" in
              the note, the issue to make its child; without one the note is "no children"
  ASKED       labelled needs-decision and its question has no reply: it waits on the
              maintainer (triage_state.py's NEEDS_DECISION rule, with the --bot-login).
              Also a report with a ## Check whose children all closed, none as not
              planned, with a check-waiting comment after the newest child close and no
              check-failed or verified comment after it, read as triage_state.py reads a
              parent's (check_waiting, #740): a person runs its check by hand. Its note is
              "check waiting on @login since <date>", then the children as VERIFY_DUE's
  ANSWERED    labelled needs-decision and its question has a reply: route it by the answer
  ROUTED      a child is still open; the note starts "children K/N closed", then each child
              as owner/repo#N:state
  CLOSE_DUE   every child closed; the note starts "completed", or "not_planned" when any
              child closed as not planned (or is a pull request closed unmerged), then each
              child as owner/repo#N:state. A report with a ## Check reads CLOSE_DUE only
              "not_planned": its work didn't land, so there is nothing to check
  VERIFY_DUE  a report with a check (spec 042: its body's reading `check=yes`, spec 160, never
              its ## Check section alone) whose children all closed, none as
              not planned, and no check-failed comment came after the newest child close:
              run its ## Check. The note is "children K/N closed", each child, then
              ": run its ## Check"
  CHECK_FAILED  such a report with a check-failed comment (opening with the pair
              `shipmill marker render check state=failed` prints, carrying the agent marker,
              by an OWNER, MEMBER, or COLLABORATOR or the --bot-login, D-16) after the newest
              child close: file the fix as a new child.
              The note is "check failed <date>", then the children as VERIFY_DUE's
  UNTRUSTED   its author is neither an OWNER, MEMBER, or COLLABORATOR of its repo nor the
              --bot-login (D-16): its text, labels, children, and comments are never read,
              and it is never ROUTE_DUE, ANSWERED, CLOSE_DUE, VERIFY_DUE, or CHECK_FAILED

needs-decision is read first, then the children, then the check. The check and the
check-failed comment are read as triage_state.py reads a parent's (has_check, parent_check), the
newest child close the latest closedAt among its children. A report's children are its
sub-issues and the issues and pull requests it depends on as triage_state.py reads them
(S-160-23): shipmill's own body's `item depends=` pair, a person's body's reading's `depends=`,
and the App's waits-on comments; a "Depends on" line of its body counts for nothing. Each
once however its owner and repo are cased. A child the sub-issues don't give a state for is read through the
reader of its repo: plain gh for the home repo and any repo the product doesn't list, the
product token for a listed one.

--json prints one JSON object per line: ref, state, and note.

Exit 0 when nothing needs the coordinator, 1 when any report reads ROUTE_DUE, ANSWERED,
CLOSE_DUE, VERIFY_DUE, or CHECK_FAILED, 2 on a gh failure (any GraphQL error, a `shipmill gh`
that exits 2, a child that can't be read, a closed child of a report with a check that has
no close time), a report with more than 100 labels or sub-issues, or a config it refuses: no
.github/shipmill.toml, no [product] repos, a [product] repos listing the home repo, or one
the reader refuses. Never a partial report. Needs the gh CLI, authenticated, and uvx for
`shipmill gh`.

The logic of github-issue-triage's upstream_state.py, moved as it is (spec 148, S-148-9): the
script keeps the guard and the shim, and `shipmill state upstream` calls main here.
"""

import argparse
import json
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, NoReturn

# Holds and trust as triage_state.py reads them: one rule for a report and for its waiting issue.
# Its logic is shipmill.state.triage since spec 148 (S-148-5), its rules shipmill.item_rules (#3114)
from shipmill import item_rules
from shipmill.domain import author as author_rules

# The coordinator's runner and config reader, as chains.py link writes through them
from shipmill.scripts.chains import Execute, Runner, Variables, capture, checkout_top, gh_runner, watch_module
from shipmill.state import triage as _triage  # the triage read's own names, and its fail (failing)

DECISION_LABEL = item_rules.DECISION_LABEL
UPSTREAM_LABEL = item_rules.UPSTREAM_LABEL
comment_tuples = item_rules.comment_tuples
item_depends = _triage.item_depends
fold = _triage.fold
home_repo = item_rules.home_repo
issue_labels = _triage.issue_labels
login = _triage.login
native_holds = item_rules.native_holds
parent_check = item_rules.parent_check
question = item_rules.question
ref_state = item_rules.ref_state
replies = _triage.replies
trusted = _triage.trusted
waits_on_decision = _triage.waits_on_decision

Ref = tuple[str, str, int]
# A child's state as ref_state reads it, and when it closed (None while open)
Child = tuple[str, "str | None"]
# The runner that reads a repo, owner/name, as the config spells it
Readers = Callable[[str], Runner]

ACTION = ("ROUTE_DUE", "ANSWERED", "CLOSE_DUE", "VERIFY_DUE", "CHECK_FAILED")
STATES = (*ACTION, "ASKED", "ROUTED", "UNTRUSTED")
# A child that holds nothing: closed in any way, a pull request merged or closed unmerged
CLOSED = frozenset({"CLOSED", "NOT_PLANNED", "MERGED", "CLOSED_UNMERGED"})
# A child whose work never landed: the report closes as not planned, so the agent decides again
NOT_LANDED = frozenset({"NOT_PLANNED", "CLOSED_UNMERGED"})
# A stand-in's "Stands in for owner/repo#N" line: the other repo's issue it waits on
STANDS_IN = re.compile(r"^[ \t]*(?:[-*][ \t]+)?stands in for\b:?(?P<refs>.*)$", re.IGNORECASE | re.MULTILINE)
# The references a Stands in for line names: owner/repo#N or the issue's or pull request's URL
STANDS_IN_REF = re.compile(
    r"(?:https://github\.com/)?(?P<owner>[\w.-]+)/(?P<name>[\w.-]+)(?:#|/issues/|/pull/)(?P<num>\d+)"
)
PAGE = 100  # a page of reports, comments, labels, and sub-issues (GitHub caps sub-issues at 100)
CHUNK = 20  # the children read in one query, each under its own alias
CONFIG = Path(".github/shipmill.toml")

REPORTS = (
    """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(states: OPEN, labels: ["""
    + json.dumps(UPSTREAM_LABEL)
    + """], first: 100, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes { number author { __typename login } authorAssociation }
    }
  }
}
"""
)
# A trusted report's own fields: only these are ever read of it, and only once it is trusted
REPORT = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      number body createdAt lastEditedAt author { __typename login } authorAssociation
      labels(first: 100) { pageInfo { hasNextPage } nodes { name } }
      comments(last: 100) {
        pageInfo { hasPreviousPage startCursor }
        nodes { databaseId body createdAt lastEditedAt author { __typename login } authorAssociation }
      }
      subIssues(first: 100) {
        pageInfo { hasNextPage } nodes { number state stateReason closedAt repository { nameWithOwner } }
      }
    }
  }
}
"""
COMMENTS = """
query($owner: String!, $name: String!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      comments(last: 100, before: $cursor) {
        pageInfo { hasPreviousPage startCursor }
        nodes { databaseId body createdAt lastEditedAt author { __typename login } authorAssociation }
      }
    }
  }
}
"""


def children_query(count: int) -> str:
    """One query reading count items, the i-th under alias c<i> with $o<i>, $n<i>, $k<i>"""
    params = ", ".join(f"$o{i}: String!, $n{i}: String!, $k{i}: Int!" for i in range(count))
    aliases = "\n".join(
        f"  c{i}: repository(owner: $o{i}, name: $n{i}) {{ issueOrPullRequest(number: $k{i}) "
        "{ __typename ... on Issue { state stateReason closedAt } ... on PullRequest { state closedAt } } }"
        for i in range(count)
    )
    return f"query({params}) {{\n{aliases}\n}}\n"


def fail(message: str) -> NoReturn:
    sys.stderr.write(f"error: {message}\n")
    raise SystemExit(2)


def first_error(errors: list[Any]) -> str:
    error = errors[0] if errors and isinstance(errors[0], dict) else {}
    message = str(error.get("message") or json.dumps(errors))
    return (message.strip().splitlines() or [message])[0]


def answered(run: Runner, query: str, variables: Variables, what: str) -> dict[str, Any]:
    """The data of one query; any GraphQL error fails the run, so a report is never partial"""
    response = run(query, variables)
    errors = response.get("errors")
    if errors:
        fail(f"reading {what}: {first_error(list(errors))}")
    data = response.get("data")
    if not isinstance(data, dict):
        fail(f"reading {what}: no data in the GraphQL response")
    return data


def repository(run: Runner, query: str, variables: Variables, what: str) -> dict[str, Any]:
    found = answered(run, query, variables, what).get("repository")
    if not isinstance(found, dict):
        fail(f"reading {what}: no repository {variables['owner']}/{variables['name']} in the GraphQL response")
    return found


def split(repo: str) -> tuple[str, str]:
    owner, _, name = repo.partition("/")
    return owner, name


def reports(run: Runner, repo: str) -> list[dict[str, Any]]:
    """The repo's open upstream reports, oldest first: their numbers and authors only"""
    owner, name = split(repo)
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    variables: Variables = {"owner": owner, "name": name}
    while True:
        page = repository(run, REPORTS, variables, f"the upstream reports of {repo}")["issues"]
        found += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return found
        cursor = page["pageInfo"]["endCursor"]
        if not cursor or cursor in seen:
            fail(f"GitHub reported more upstream reports of {repo}, but the page cursor did not advance")
        seen.add(cursor)
        variables = {**variables, "cursor": cursor}


def report(run: Runner, repo: str, number: int) -> dict[str, Any]:
    """A trusted report's body, labels, every comment (oldest first), and sub-issues"""
    owner, name = split(repo)
    base: Variables = {"owner": owner, "name": name, "number": number}
    issue = repository(run, REPORT, base, f"{repo}#{number}").get("issue")
    if not isinstance(issue, dict):
        fail(f"reading {repo}#{number}: no such issue")
    for field in ("labels", "subIssues"):
        if issue[field]["pageInfo"]["hasNextPage"]:
            fail(f"bad input: {repo}#{number} has more than {PAGE} {field}, which upstream_state.py does not page")
    comments = issue["comments"]
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"]:
        cursor = comments["pageInfo"]["startCursor"]
        if not cursor or cursor in seen:
            fail(f"GitHub reported more comments on {repo}#{number}, but the page cursor did not advance")
        seen.add(cursor)
        older = repository(run, COMMENTS, {**base, "cursor": cursor}, f"the comments of {repo}#{number}")
        page = (older.get("issue") or {}).get("comments")
        if not isinstance(page, dict):
            fail(f"{repo}#{number} vanished while paging its comments")
        comments = {"pageInfo": page["pageInfo"], "nodes": page["nodes"] + comments["nodes"]}
    issue["comments"] = comments
    return issue


def stand_ins(body: str) -> list[str]:
    """The issues a stand-in's "Stands in for owner/repo#N" lines name, each once, as written"""
    found = (
        f"{m['owner']}/{m['name']}#{m['num']}"
        for line in STANDS_IN.finditer(body)
        for m in STANDS_IN_REF.finditer(line["refs"])
    )
    return list(dict.fromkeys(found))


def named(ref: Ref) -> str:
    return f"{ref[0]}/{ref[1]}#{ref[2]}"


class Product:
    """The home repo and its listed repos, each read through its own runner: a ref's repo
    picks it, case ignored; a repo the product doesn't list is read like the home repo"""

    def __init__(self, home: str, repos: Sequence[str], readers: Readers) -> None:
        self.home = home
        self.repos = list(repos)
        self.readers = readers
        self.spelled = {r.lower(): r for r in [home, *repos]}
        self.runners: dict[str, Runner] = {}

    def reader(self, repo: str) -> tuple[str, Runner]:
        """The repo as the config spells it (home's for one it doesn't list), and its runner"""
        key = self.spelled.get(repo.lower(), self.home)
        if key not in self.runners:
            self.runners[key] = self.readers(key)
        return key, self.runners[key]


def child_states(product: Product, refs: list[Ref]) -> dict[Ref, Child]:
    """Each child's state as ref_state reads it (an issue or a pull request) and when it
    closed, grouped by the runner of its repo, CHUNK per query; a child that can't be read
    fails the run"""
    groups: dict[str, list[Ref]] = {}
    for ref in refs:
        key, _ = product.reader(f"{ref[0]}/{ref[1]}")
        groups.setdefault(key, []).append(ref)
    states: dict[Ref, Child] = {}
    for key, group in groups.items():
        _, run = product.reader(key)
        for start in range(0, len(group), CHUNK):
            chunk = group[start : start + CHUNK]
            variables: Variables = {}
            for i, (owner, name, number) in enumerate(chunk):
                variables.update({f"o{i}": owner, f"n{i}": name, f"k{i}": number})
            what = "the children " + " ".join(named(r) for r in chunk)
            data = answered(run, children_query(len(chunk)), variables, what)
            for i, ref in enumerate(chunk):
                node = (data.get(f"c{i}") or {}).get("issueOrPullRequest")
                if not isinstance(node, dict):
                    fail(f"reading the child {named(ref)}: no such issue or pull request")
                closed = node.get("closedAt")
                states[ref] = (ref_state(node), None if closed is None else str(closed))
    return states


def children(issue: dict[str, Any], repo: str, bot_login: str | None) -> tuple[dict[Ref, Child], list[Ref]]:
    """A report's children: its sub-issues with their states and close times, and the refs it
    depends on (item_depends, S-160-23) that no sub-issue already names (case ignored), whose
    states are still to read; never itself"""
    owner, name = split(repo)
    own = fold((owner, name, int(issue["number"])))
    known: dict[Ref, Child] = {}
    keys: set[Ref] = {own}
    for ref, (_, state, closed) in native_holds(issue).items():
        if fold(ref) not in keys:
            keys.add(fold(ref))
            known[ref] = (state, closed)
    pending = []
    for ref in item_depends(issue, (owner, name), bot_login):
        if fold(ref) not in keys:
            keys.add(fold(ref))
            pending.append(ref)
    return known, pending


def decision(issue: dict[str, Any], bot_login: str | None) -> tuple[str, str] | None:
    """ASKED or ANSWERED for a report labelled needs-decision, by triage_state.py's rule"""
    if DECISION_LABEL not in issue_labels(issue):  # spec 151: case-blind, as GitHub compares names
        return None
    comments = comment_tuples(issue, bot_login)
    if waits_on_decision(comments, bot_login):
        return "ASKED", "waits on a reply" if question(comments, bot_login) is not None else "labelled, no question"
    reply = next(c for c in reversed(comments) if replies(c, bot_login))
    return "ANSWERED", f"answered by @{reply.login}"


def classify(
    issue: dict[str, Any], kids: dict[Ref, Child], bot_login: str | None, ref: str = "the report"
) -> tuple[str, str]:
    """A trusted report's state from its labels, comments, and children with their states
    and close times. A report with a ## Check whose work landed reads VERIFY_DUE or
    CHECK_FAILED as triage_state.py reads a parent with one (spec 042)"""
    asked = decision(issue, bot_login)
    if asked is not None:
        return asked
    body = str(issue.get("body") or "")
    if not kids:
        links = " ".join(f"link {link}" for link in stand_ins(body))
        return "ROUTE_DUE", links or "no children"
    states = {child: state for child, (state, _) in kids.items()}
    shown = " ".join(
        f"{named(child)}:{state.lower()}" for child, state in sorted(states.items(), key=lambda k: fold(k[0]))
    )
    closed = sum(1 for state in states.values() if state in CLOSED)
    progress = f"children {closed}/{len(kids)} closed {shown}"
    if closed < len(kids):
        return "ROUTED", progress
    if any(state in NOT_LANDED for state in states.values()):
        return "CLOSE_DUE", f"not_planned, {progress}"
    if not item_rules.has_check(issue, bot_login):  # spec 160: its item pair, or a person's `read check=yes`
        return "CLOSE_DUE", f"completed, {progress}"
    untimed = sorted(named(child) for child, (_, at) in kids.items() if at is None)
    if untimed:
        fail(f"reading {ref}: GitHub gave no close time for its closed children {' '.join(untimed)}")
    ends = [str(at) for _, at in kids.values()]
    state, note = parent_check(issue["comments"]["nodes"], bot_login, ends, progress)
    # a check a person runs by hand waits on them as a question does (#740)
    return ("ASKED" if state == "WITH_PERSON" else state), note


def upstream_rows(product: Product, bot_login: str | None) -> list[dict[str, str]]:
    """One row per open upstream report of the home repo, then of each listed repo, oldest
    first. An untrusted report is read for its author alone (D-16)"""
    found: list[tuple[str, dict[str, Any]]] = []  # (repo, a trusted report's fields)
    rows: dict[tuple[str, int], dict[str, str]] = {}
    order: list[tuple[str, int]] = []
    for repo in [product.home, *product.repos]:
        _, run = product.reader(repo)
        for item in reports(run, repo):
            number = int(item["number"])
            order.append((repo, number))
            author, association = login(item.get("author")), str(item.get("authorAssociation") or "NONE")
            with author_rules.judging(repo):  # D-223: by repo's own permission, never the home repo's
                trusts = trusted(author, association, bot_login)
            if not trusts:
                rows[(repo, number)] = {
                    "ref": f"{repo}#{number}",
                    "state": "UNTRUSTED",
                    "note": f"opened by @{author} ({association.lower()})",
                }
                continue
            found.append((repo, report(run, repo, number)))
    pending: dict[Ref, None] = {}
    known: dict[tuple[str, int], tuple[dict[Ref, Child], list[Ref]]] = {}
    for repo, issue in found:
        with author_rules.judging(repo):  # the report's comments, as its author, by repo's permission
            kids, rest = children(issue, repo, bot_login)
        known[(repo, int(issue["number"]))] = (kids, rest)
        pending.update(dict.fromkeys(rest))
    states = child_states(product, list(pending))
    for repo, issue in found:
        number = int(issue["number"])
        kids, rest = known[(repo, number)]
        with author_rules.judging(repo):
            state, note = classify(issue, {**kids, **{ref: states[ref] for ref in rest}}, bot_login, f"{repo}#{number}")
        rows[(repo, number)] = {"ref": f"{repo}#{number}", "state": state, "note": note}
    return [rows[key] for key in order]


def checkout_repos(home: str, here: Path) -> list[str]:
    """[product] repos of the checkout's config, read as watch_state.py reads it; a config
    without them, or one listing the home repo, exits 2"""
    top = checkout_top(here)
    path = top / CONFIG
    if not path.is_file():
        fail(
            f"no {CONFIG} in {top}: run upstream_state.py in the home repo's checkout, whose [product] repos lists them"
        )
    ws = watch_module()
    try:
        repos: tuple[str, ...] | None = ws.product_repos(path.read_text(encoding="utf-8"), path)
    except ws.Refused as refused:
        sys.stderr.write(f"{refused}\n")
        raise SystemExit(2) from None
    if repos is None:
        fail(f"{path} has no [product] repos: only the product's home repo, the coordinator, reads its reports")
    if home.lower() in {r.lower() for r in repos}:
        fail(f"{path}: [product] repos lists the home repo {home} itself")
    return list(repos)


def default_readers(home: str, top: Path, execute: Execute = capture) -> Readers:
    """Plain gh for the home repo (the session's), `shipmill gh --product <repo>` for a listed
    one (the coordinator's product token), as the plugin's pinned release runs it; execute
    runs each command, and a pinned shipmill uv finds no version of runs once more with its
    index refreshed (watch_state.py's pinned, #597)"""
    ws = watch_module()

    def readers(repo: str) -> Runner:
        if repo.lower() == home.lower():
            return gh_runner(("gh",), execute)
        try:
            shipmill: list[str] = ws.shipmill_cli()
        except ws.Refused as refused:
            sys.stderr.write(f"{refused}\n")
            raise SystemExit(2) from None
        refreshed: Execute = lambda cmd: ws.pinned(cmd, execute)  # noqa: E731
        return gh_runner((*shipmill, "--repo", str(top), "gh", "--product", repo), refreshed)

    return readers


def main(argv: Sequence[str] | None = None, readers: Readers | None = None, here: Path | None = None) -> int:
    """readers gives each repo's runner; None reads through gh and `shipmill gh --product`.
    here is the checkout's folder, the current one by default"""
    parser = argparse.ArgumentParser(
        prog="upstream_state.py",  # the script's name, as its usage read when the script held this code
        description=(__doc__ or "").splitlines()[0],
        epilog="States: " + " ".join(STATES) + ". The module docstring defines each.",
    )
    parser.add_argument("home", help="owner/name of the product's home repo, this checkout's")
    parser.add_argument("--bot-login", help="the login shipmill's sessions write as, such as <slug>[bot]")
    parser.add_argument("--json", action="store_true", help="JSON lines instead of text")
    args = parser.parse_args(argv)
    if not home_repo(args.home):
        parser.error(f"home must be owner/name of letters, digits, '.', '-', or '_', got {args.home!r}")
    if args.bot_login is not None and not args.bot_login.strip():
        parser.error("--bot-login must not be empty")
    folder = (here or Path.cwd()).resolve()
    repos = checkout_repos(args.home, folder)
    if readers is None:
        readers = default_readers(args.home, checkout_top(folder))
    with _triage.failing():  # #3114: input the item rules refuse exits 2, as the triage read's fail
        rows = upstream_rows(Product(args.home, repos, readers), args.bot_login)
    for row in rows:
        print(json.dumps(row, sort_keys=True) if args.json else f"{row['ref']} {row['state']} {row['note']}".rstrip())
    return 1 if any(row["state"] in ACTION for row in rows) else 0
