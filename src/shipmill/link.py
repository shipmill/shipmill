"""Spec 041 (#1645): `shipmill link` and `shipmill unlink`, the one command that records a hold
between issues and pull requests, and removes it. It runs github-issue-triage's chains.py link or
unlink, the one implementation of a link's two forms (GitHub's native relation and a strict
Depends on line), its cycle refusal, and the product's routing (spec 038), from the checkout, so a
link written here and one a skill script writes are the same link. A reference is `#N`, the
checkout's own repo, or `owner/repo#N`. chains.py's logic is the package's
shipmill.scripts.chains since spec 148, and run_chains calls it in process.

Spec 126 (#2377): `shipmill link --migrate [--dry-run]` gives every strict Depends on line of the
repo's open issues the blocked-by relation it lacks, through the same chains.py link, and sets the
`text-wait` label from what is left (D-149)."""

import contextlib
import io
import json
import re
import subprocess
import sys
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol

from shipmill import cli_command, label_registry, model, script_commands
from shipmill.bundle import skills_dir
from shipmill.errors import ReleaseError
from shipmill.model import ItemRef
from shipmill.operations import Code, refuse
from shipmill.state import triage

OWN = re.compile(r"#(?P<number>[1-9]\d*)")
FULL = re.compile(r"(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#(?P<number>[1-9]\d*)")
CODED_LINE = re.compile(r"^[A-Z][A-Z_]*: ")  # chains.py's refusal line: `error: <CODE>: <message>`

# Runs chains.py from the checkout, whose config decides whom its writes post as (D-14)
ChainsRunner = Callable[[list[str], Path], subprocess.CompletedProcess[str]]


def parse(text: str, origin: str | None) -> ItemRef:
    """`#N` of the checkout's origin, or `owner/repo#N`; anything else is refused, naming it.
    S-153-1, S-153-8: OWN and FULL stay this command's boundary, with its own refusals, and the
    reference is a `model.ItemRef`"""
    given = text.strip()
    if OWN.fullmatch(given) is not None:
        if origin is None:
            raise ReleaseError(f"{text!r} names no repo and the checkout has no GitHub origin: write owner/repo#N")
        return ItemRef.parse(given, home=origin)
    if FULL.fullmatch(given) is not None:
        return ItemRef.parse(given)
    raise ReleaseError(f"{text!r} is no reference: write #N or owner/repo#N")


@dataclass(frozen=True, slots=True)
class LinkRequest:
    """One link or unlink: the item that waits (or the parent), the item it waits on (or the
    child), and how"""

    remove: bool
    item: ItemRef
    other: ItemRef
    child: bool
    product: bool = False
    no_text: bool = False

    def command(self, python: str, script: Path) -> list[str]:
        how = "--child" if self.child else "--blocked-by"
        found = [python, str(script), "unlink" if self.remove else "link", str(self.item), how, str(self.other)]
        if self.product:
            found.append("--product")
        if self.no_text:
            found.append("--no-text")
        return found


def run_chains(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """The command `python chains.py <words>` as LinkRequest.command spells it, run in process
    (spec 148, S-148-9): shipmill.scripts.chains' main with the words after the script and cwd as
    the checkout whose config its writes follow, what it printed and its exit code returned as the
    process's were. No file is loaded, no process started for it, and the current folder stays"""
    from shipmill.scripts import chains  # loads triage_state.py: only when a link runs

    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = chains.main(cmd[2:], checkout=cwd)
        except SystemExit as exc:
            code = script_commands.exit_code(exc.code)
        except OSError:  # gh or uvx missing: as the child ended, its traceback on stderr and exit 1
            traceback.print_exc()
            code = 1
    return subprocess.CompletedProcess(cmd, code, out.getvalue(), err.getvalue())


def chains_script() -> Path:
    """The script a link's command names, as `python chains.py` would run it: run_chains runs its
    logic in process, and a runner given in its place gets the command as it was. Its path is the
    command table's (#2879)"""
    return skills_dir() / script_commands.COMMANDS[script_commands.SCRIPT]["chains"]


def run_link(request: LinkRequest, root: Path, runner: ChainsRunner = run_chains) -> int:
    """Runs chains.py's link or unlink from the checkout and passes its output and exit code
    on: 0 when the link is in place (or gone), 2 naming what was refused"""
    if request.remove and (request.product or request.no_text):
        raise ReleaseError("unlink takes neither --product nor --no-text")
    proc = runner(request.command(sys.executable, chains_script()), root)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    return proc.returncode


# spec 147: chains.py's --json codes, as spec 143's
_CODES = {
    "CYCLE": Code.CYCLE,
    "CROSS_REPO": Code.CROSS_REPO,
    "ISSUE_ON_PULL_REQUEST": Code.ISSUE_ON_PULL_REQUEST,
    "BAD_ARGUMENTS": Code.BAD_ARGUMENTS,
    "FAILED": Code.FAILED,
}
LINK_STATES = frozenset({"linked", "already linked", "text only", "not linked"})


def run_json(request: LinkRequest, root: Path, runner: ChainsRunner = run_chains) -> tuple[str, str | None]:
    """S-147-9: chains.py's link or unlink with --json, read from its one object, never its
    prose: the link's state and, beside `text only`, the forge's refusal; a refusal raises
    `Refused` with chains.py's code. gh's own stderr passes on"""
    if request.remove and (request.product or request.no_text):
        raise refuse(Code.BAD_ARGUMENTS, "unlink takes neither --product nor --no-text", rule="S-147-9")
    proc = runner([*request.command(sys.executable, chains_script()), "--json"], root)
    sys.stderr.write(proc.stderr)
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    try:
        found = json.loads(lines[-1]) if lines else None
    except json.JSONDecodeError:
        found = None
    if not isinstance(found, dict) or not isinstance(found.get("ok"), bool):
        raise ReleaseError(
            f"chains.py {'unlink' if request.remove else 'link'} --json printed no object (exit {proc.returncode})"
        )
    if found["ok"]:
        state, error = found.get("link"), found.get("error")
        if state not in LINK_STATES or not (error is None or isinstance(error, str)) or proc.returncode != 0:
            raise ReleaseError(f"chains.py --json printed an object shipmill can't read: {lines[-1][:120]!r}")
        return str(state), error
    code, message = _CODES.get(str(found.get("code"))), found.get("message")
    if code is None or not isinstance(message, str):
        raise ReleaseError(f"chains.py --json printed a refusal shipmill can't read: {lines[-1][:120]!r}")
    if code is Code.FAILED:
        raise refuse(code, message)
    raise refuse(code, message, f"{cli_command()} link --help" if code is Code.BAD_ARGUMENTS else None)


# -- spec 126: `shipmill link --migrate` --------------------------------------------------------

TEXT_WAIT = label_registry.TEXT_WAIT  # chains.py's TEXT_WAIT
ISSUES_PAGE = 50  # open issues per page, each with up to LINKS of each connection below
LINKS = 100
KINDS_CHUNK = 100  # items named by lines and hold sentences, read in one query each
UNREADABLE_TYPES = frozenset({"NOT_FOUND", "FORBIDDEN"})  # no such item, or no access to it

type Key = tuple[str, int]  # ItemRef.key
type Variables = Mapping[str, str | int]
# One GraphQL query through `shipmill gh api graphql`: its response, errors and all; a failure
# with no GraphQL response raises ReleaseError
type Graphql = Callable[[str, Variables], dict[str, Any]]
# Adds (True) or removes (False) text-wait on an issue through `shipmill gh`; ReleaseError on failure
type Labeller = Callable[[ItemRef, bool], None]

RELATED = "pageInfo { hasNextPage } nodes { number repository { nameWithOwner } }"
OPEN_ISSUES = f"""
query($owner: String!, $name: String!, $cursor: String) {{
  repository(owner: $owner, name: $name) {{
    issues(first: {ISSUES_PAGE}, after: $cursor, states: OPEN, orderBy: {{field: CREATED_AT, direction: ASC}}) {{
      pageInfo {{ hasNextPage endCursor }}
      nodes {{
        number body
        labels(first: {LINKS}) {{ pageInfo {{ hasNextPage }} nodes {{ name }} }}
        blockedBy(first: {LINKS}) {{ {RELATED} }}
        subIssues(first: {LINKS}) {{ {RELATED} }}
        comments(first: {LINKS}) {{ pageInfo {{ hasNextPage endCursor }} nodes {{ body }} }}
      }}
    }}
  }}
}}
"""
COMMENTS = f"""
query($owner: String!, $name: String!, $number: Int!, $cursor: String) {{
  repository(owner: $owner, name: $name) {{
    issue(number: $number) {{
      comments(first: {LINKS}, after: $cursor) {{ pageInfo {{ hasNextPage endCursor }} nodes {{ body }} }}
    }}
  }}
}}
"""


def kinds_query(count: int) -> str:
    """One query reading count items, the i-th under alias r<i> with variables $o<i>, $n<i>, $k<i>"""
    params = ", ".join(f"$o{i}: String!, $n{i}: String!, $k{i}: Int!" for i in range(count))
    aliases = "\n".join(
        f"  r{i}: repository(owner: $o{i}, name: $n{i}) {{ issueOrPullRequest(number: $k{i}) "
        "{ __typename ... on Issue { state } ... on PullRequest { state } } }"
        for i in range(count)
    )
    return f"query({params}) {{\n{aliases}\n}}\n"


class Found(StrEnum):
    """What a reference names, as the migration reads it"""

    OPEN_ISSUE = "open issue"
    CLOSED_ISSUE = "closed issue"
    PULL_REQUEST = "pull request"
    UNREADABLE = "unreadable"


@dataclass(frozen=True, slots=True)
class OpenIssue:
    """An open issue of the checkout's repo: its body, labels, the items its blocked-by relations
    and sub-issues record (each as ItemRef.key), and its comments' bodies, oldest first"""

    ref: ItemRef
    body: str
    labels: model.Labels
    blockers: frozenset[Key]
    children: frozenset[Key]
    comments: tuple[str, ...]


class MigrateHub(Protocol):
    """What `link --migrate` reads and writes"""

    def open_issues(self) -> list[OpenIssue]: ...

    def kinds(self, refs: Sequence[ItemRef]) -> dict[Key, Found]: ...

    def link(self, issue: ItemRef, target: ItemRef) -> subprocess.CompletedProcess[str]: ...

    def label(self, issue: ItemRef, add: bool) -> None: ...


def _errors(response: dict[str, Any], what: str) -> None:
    errors = response.get("errors") or []
    if errors:
        first = errors[0] if isinstance(errors[0], dict) else {}
        raise ReleaseError(f"reading {what}: {first.get('message') or errors[0]}")


def _connection(node: dict[str, Any], field: str, ref: ItemRef) -> list[dict[str, Any]]:
    """A connection's nodes; one with more than a page fails rather than read short"""
    found = node.get(field)
    if not isinstance(found, dict):
        raise ReleaseError(f"GitHub answered no {field} for {ref}")
    if found["pageInfo"]["hasNextPage"]:
        raise ReleaseError(f"{ref} has more than {LINKS} {field}, which link --migrate does not page")
    nodes: list[dict[str, Any]] = found["nodes"]
    return nodes


def _keys(nodes: list[dict[str, Any]]) -> frozenset[Key]:
    return frozenset(ItemRef(str(n["repository"]["nameWithOwner"]), int(n["number"])).key for n in nodes)


@dataclass(frozen=True, slots=True)
class GhMigrateHub:
    """The migration's GitHub: reads through graphql, each pair's link through chains.py from the
    checkout (its writes as `shipmill link`'s, D-54), and the label through labeller"""

    repo: str
    root: Path
    graphql: Graphql
    chains: ChainsRunner
    labeller: Labeller

    def _owner_name(self) -> tuple[str, str]:
        owner, _, name = self.repo.partition("/")
        return owner, name

    def open_issues(self) -> list[OpenIssue]:
        owner, name = self._owner_name()
        found: list[OpenIssue] = []
        seen: set[str] = set()
        variables: dict[str, str | int] = {"owner": owner, "name": name}
        while True:
            response = self.graphql(OPEN_ISSUES, variables)
            _errors(response, f"the open issues of {self.repo}")
            page = ((response.get("data") or {}).get("repository") or {}).get("issues")
            if not isinstance(page, dict):
                raise ReleaseError(f"reading the open issues of {self.repo}: GitHub answered no issues")
            found += [self._issue(node) for node in page["nodes"]]
            cursor = page["pageInfo"]["endCursor"] if page["pageInfo"]["hasNextPage"] else None
            if cursor is None:
                return found
            if cursor in seen:
                raise ReleaseError(f"reading the open issues of {self.repo}: the page cursor did not advance")
            seen.add(cursor)
            variables = {**variables, "cursor": cursor}

    def _issue(self, node: dict[str, Any]) -> OpenIssue:
        ref = ItemRef(self.repo, int(node["number"]))
        labels = model.Labels.of(str(n["name"]) for n in _connection(node, "labels", ref))
        comments = node["comments"]
        bodies = [str(c["body"] or "") for c in comments["nodes"]]
        if comments["pageInfo"]["hasNextPage"]:
            bodies += self._more_comments(ref, str(comments["pageInfo"]["endCursor"]))
        return OpenIssue(
            ref,
            str(node["body"] or ""),
            labels,
            _keys(_connection(node, "blockedBy", ref)),
            _keys(_connection(node, "subIssues", ref)),
            tuple(bodies),
        )

    def _more_comments(self, ref: ItemRef, cursor: str) -> list[str]:
        owner, name = self._owner_name()
        bodies: list[str] = []
        seen = {cursor}
        while True:
            variables: dict[str, str | int] = {"owner": owner, "name": name, "number": ref.number, "cursor": cursor}
            response = self.graphql(COMMENTS, variables)
            _errors(response, f"the comments of {ref}")
            page = (((response.get("data") or {}).get("repository") or {}).get("issue") or {}).get("comments")
            if not isinstance(page, dict):
                raise ReleaseError(f"reading the comments of {ref}: GitHub answered no comments")
            bodies += [str(c["body"] or "") for c in page["nodes"]]
            if not page["pageInfo"]["hasNextPage"]:
                return bodies
            cursor = str(page["pageInfo"]["endCursor"])
            if cursor in seen:
                raise ReleaseError(f"reading the comments of {ref}: the page cursor did not advance")
            seen.add(cursor)

    def kinds(self, refs: Sequence[ItemRef]) -> dict[Key, Found]:
        found: dict[Key, Found] = {}
        first: dict[Key, ItemRef] = {}
        for ref in refs:
            first.setdefault(ref.key, ref)  # each item once, as first spelled
        ordered = list(first.values())
        for start in range(0, len(ordered), KINDS_CHUNK):
            chunk = ordered[start : start + KINDS_CHUNK]
            variables: dict[str, str | int] = {}
            for i, ref in enumerate(chunk):
                owner, _, name = ref.repo.partition("/")
                variables |= {f"o{i}": owner, f"n{i}": name, f"k{i}": ref.number}
            response = self.graphql(kinds_query(len(chunk)), variables)
            unreadable: set[int] = set()
            for error in response.get("errors") or []:
                path = error.get("path") if isinstance(error, dict) else None
                alias = re.fullmatch(r"r(\d+)", str(path[0])) if isinstance(path, list) and path else None
                if not isinstance(error, dict) or error.get("type") not in UNREADABLE_TYPES or alias is None:
                    raise ReleaseError(f"reading the items the Depends on lines name: {error}")
                unreadable.add(int(alias.group(1)))
            data = response.get("data") or {}
            for i, ref in enumerate(chunk):
                node = (data.get(f"r{i}") or {}).get("issueOrPullRequest")
                found[ref.key] = Found.UNREADABLE if i in unreadable or node is None else _kind(node)
        return found

    def link(self, issue: ItemRef, target: ItemRef) -> subprocess.CompletedProcess[str]:
        request = LinkRequest(False, issue, target, False)
        return self.chains(request.command(sys.executable, chains_script()), self.root)

    def label(self, issue: ItemRef, add: bool) -> None:
        self.labeller(issue, add)


def _kind(node: dict[str, Any]) -> Found:
    if node.get("__typename") == "PullRequest":
        return Found.PULL_REQUEST
    return Found.OPEN_ISSUE if node.get("state") == "OPEN" else Found.CLOSED_ISSUE


@dataclass(frozen=True, slots=True)
class _Skip:
    line: int
    why: str


@dataclass(frozen=True, slots=True)
class _Pair:
    line: int
    target: ItemRef


@dataclass(slots=True)
class _Tally:
    linked: int = 0
    text_only: int = 0
    skipped: int = 0
    prose_only: int = 0
    labelled: int = 0

    def line(self, dry_run: bool) -> str:
        head = "would migrate" if dry_run else "migrated"
        return (
            f"{head}: {self.linked} linked, {self.text_only} text only, {self.skipped} skipped, "
            f"{self.prose_only} prose only, {self.labelled} {TEXT_WAIT}"
        )


def _repo(match: re.Match[str], home: ItemRef) -> str:
    """The repo of a reference triage_state.py's DEPENDENCY matched, home's for a plain #M"""
    return f"{match['owner']}/{match['name']}" if match["owner"] is not None else home.repo


def _target(match: re.Match[str], home: ItemRef) -> ItemRef:
    """A reference triage_state.py's DEPENDENCY matched, a plain #M of home's repo"""
    return ItemRef(_repo(match, home), int(match["num"]))


def _lines(ts: ModuleType, issue: OpenIssue) -> list[_Skip | _Pair]:
    """S-126-1, S-126-3: each strict Depends on line's references, and the lines the migration
    can't carry: a malformed one, one with a {Bk} placeholder, and a pull request's URL. S-153-8:
    a #0, which DEPENDENCY reads and no ItemRef holds, is skipped as no issue it can read, once
    per issue, as before"""
    found: list[_Skip | _Pair] = []
    zeros: set[str] = set()
    for n, _, refs, malformed in ts.depends_lines(issue.body):
        if malformed:
            found.append(_Skip(n, "a malformed line (MALFORMED_DEPENDS)"))
            continue
        if ts.PLACEHOLDER.search(refs) is not None:
            found.append(_Skip(n, "a {Bk} placeholder (UNFILLED)"))
            continue
        for match in ts.DEPENDENCY.finditer(refs):
            pull = "/pull/" in match.group(0)
            if int(match["num"]) < 1:
                repo = _repo(match, issue.ref)
                if pull:
                    found.append(_Skip(n, f"{repo}#0 is a pull request, which takes no relation (S-017-9)"))
                elif repo.casefold() not in zeros:
                    zeros.add(repo.casefold())
                    found.append(_Skip(n, f"{repo}#0 is no issue it can read"))
                continue
            target = _target(match, issue.ref)
            if pull:
                found.append(_Skip(n, f"{target} is a pull request, which takes no relation (S-017-9)"))
            else:
                found.append(_Pair(n, target))
    return found


def _line_keys(ts: ModuleType, issue: OpenIssue) -> set[Key]:
    """Every item a Depends on line of the issue names, as triage_state.py's dependency_refs reads
    them; a #0 names none (S-153-8)"""
    owner, _, name = issue.ref.repo.partition("/")
    named = ts.dependency_refs({"body": issue.body}, (owner, name))
    return {ItemRef(f"{o}/{n}", k).key for o, n, k in named if k >= 1}


def _prose(ts: ModuleType, issue: OpenIssue) -> list[ItemRef]:
    """S-126-4: the items a waits-on pair of the issue's comments holds it on (W3, triage_state.py's
    hold_refs, S-160-23) that neither a Depends on line nor a relation of it records; its read
    gives the comments' bodies alone, so a reading's holds, which bind by a comment's id, are not
    among them"""
    owner, _, name = issue.ref.repo.partition("/")
    comments = {"nodes": [{"body": body} for body in issue.comments]}
    named = ts.hold_refs({"number": issue.ref.number, "comments": comments}, (owner, name))
    recorded = _line_keys(ts, issue) | issue.blockers | issue.children
    # a #0 names no issue, so never an open one to print (S-153-8)
    refs = (ItemRef(f"{o}/{n}", k) for o, n, k in named if k >= 1)
    found = {ref.key: ref for ref in refs if ref.key not in recorded}
    return sorted(found.values(), key=lambda ref: ref.key)


def unrecorded(ts: ModuleType, issue: OpenIssue, recorded: set[Key]) -> list[str]:
    """S-126-7, chains.py's unrecorded: each Depends on line whose wait no blocked-by relation
    (recorded) records: a malformed line, and a line naming a {Bk} placeholder, a pull request's
    URL, or an item recorded doesn't hold"""
    found: list[str] = []
    for _, line, refs, malformed in ts.depends_lines(issue.body):
        if malformed or ts.PLACEHOLDER.search(refs) is not None:
            found.append(line)
            continue
        for match in ts.DEPENDENCY.finditer(refs):
            # a #0 is never recorded (S-153-8)
            if "/pull/" in match.group(0) or int(match["num"]) < 1 or _target(match, issue.ref).key not in recorded:
                found.append(line)
                break
    return found


def _loop(graph: Mapping[Key, set[Key]], issue: Key, target: Key) -> list[Key] | None:
    """The cycle linking issue to target closes: issue, target, the fewest open issues between
    them along their holds, and issue again; None when target doesn't reach issue"""
    came: dict[Key, Key | None] = {target: None}
    queue = [target]
    for key in queue:
        for hold in sorted(graph.get(key, set())):
            if hold not in came:
                came[hold] = key
                queue.append(hold)
    if issue not in came:
        return None
    path: list[Key] = []
    step: Key | None = came[issue]
    while step is not None:
        path.insert(0, step)
        step = came[step]
    return [issue, *path, issue]


def _spelled(key: Key, refs: Mapping[Key, ItemRef]) -> str:
    return str(refs[key]) if key in refs else f"{key[0]}#{key[1]}"


def migrate(hub: MigrateHub, dry_run: bool) -> int:
    """Spec 126: for each strict Depends on line of an open issue naming an issue no blocked-by
    relation of it records, `chains.py link <issue> --blocked-by <target>`, which finds the line
    there and adds the relation (S-126-1); `text only:` when the forge refuses it (S-126-2);
    `skipped:` for the lines it can't carry and a link that closes a cycle (S-126-3); `prose only:`
    for a hold sentence no line or relation records, with no write (S-126-4); then text-wait set
    from what is left on each issue it read (S-126-7), and the summary. With dry_run it reads the
    same and writes nothing (S-126-5). Exit 0, or 1 at the first write that failed for a reason
    other than a refusal of the relation, naming it (S-126-6)"""
    ts = triage
    issues = sorted(hub.open_issues(), key=lambda issue: issue.ref.number)
    plans = {issue.ref.key: _lines(ts, issue) for issue in issues}
    prose = {issue.ref.key: _prose(ts, issue) for issue in issues}
    asked = [p.target for plan in plans.values() for p in plan if isinstance(p, _Pair)]
    kinds = hub.kinds([*asked, *(ref for refs in prose.values() for ref in refs)])
    open_keys = {issue.ref.key for issue in issues}
    graph = {
        issue.ref.key: (_line_keys(ts, issue) | issue.blockers | issue.children) & open_keys - {issue.ref.key}
        for issue in issues
    }
    spelled = {issue.ref.key: issue.ref for issue in issues}
    recorded = {issue.ref.key: set(issue.blockers) for issue in issues}
    carried = {issue.ref.key: TEXT_WAIT in issue.labels for issue in issues}
    tally = _Tally()

    def skip(issue: ItemRef, line: int, why: str) -> None:
        print(f"skipped: {issue} line {line}: {why}")
        tally.skipped += 1

    for issue in issues:
        key = issue.ref.key
        tried: set[Key] = set()
        for step in plans[key]:
            if isinstance(step, _Skip):
                skip(issue.ref, step.line, step.why)
                continue
            target = step.target
            if target.key in recorded[key] or target.key in tried:
                continue
            tried.add(target.key)
            if target.key == key:
                skip(issue.ref, step.line, "it names the issue itself")
                continue
            kind = kinds[target.key]
            if kind is Found.PULL_REQUEST:
                skip(issue.ref, step.line, f"{target} is a pull request, which takes no relation (S-017-9)")
                continue
            if kind is Found.UNREADABLE:
                skip(issue.ref, step.line, f"{target} is no issue it can read")
                continue
            loop = _loop(graph, key, target.key)
            if loop is not None:
                cycle = " -> ".join(_spelled(k, spelled) for k in loop)
                skip(issue.ref, step.line, f"linking {issue.ref} to {target} closes a cycle: {cycle}")
                continue
            if dry_run:
                print(f"would link: {issue.ref} is blocked by {target}")
                recorded[key].add(target.key)
                tally.linked += 1
                continue
            proc = hub.link(issue.ref, target)
            said = proc.stdout.splitlines()
            if f"added label {TEXT_WAIT} to {issue.ref}" in said:
                carried[key] = True
            if f"removed label {TEXT_WAIT} from {issue.ref}" in said:
                carried[key] = False
            if proc.returncode == 0:
                refused = next((s.removeprefix("text only: ") for s in said if s.startswith("text only: ")), None)
                if refused is not None:
                    print(f"text only: {issue.ref} on {target}: {refused}")
                    tally.text_only += 1
                    continue
                recorded[key].add(target.key)
                if any(s.startswith("linked: ") for s in said):
                    print(f"linked: {issue.ref} is blocked by {target}")
                    tally.linked += 1
                continue
            said_last = next((s for s in reversed(proc.stderr.splitlines()) if s.strip()), "")
            error = said_last.strip().removeprefix("error: ") or f"chains.py exited {proc.returncode}"
            error = CODED_LINE.sub("", error, count=1)  # S-147-9: its refusal's code, then the message
            if " closes a cycle: " in error:  # chains.py's walk across repos found one before any write
                skip(issue.ref, step.line, error)
                continue
            print(f"error: linking {issue.ref} to {target} failed: {error}", file=sys.stderr)
            print(tally.line(dry_run))
            return 1
        for ref in prose[key]:
            if kinds[ref.key] is Found.OPEN_ISSUE:
                print(f"prose only: {issue.ref} on {ref}")
                tally.prose_only += 1
    for issue in issues:
        key = issue.ref.key
        wanted = bool(unrecorded(ts, issue, recorded[key]))
        tally.labelled += wanted
        if wanted == carried[key]:
            continue
        if dry_run:
            print(f"would {'label' if wanted else 'unlabel'}: {issue.ref}")
            continue
        try:
            hub.label(issue.ref, wanted)
        except ReleaseError as exc:
            print(
                f"error: {'adding' if wanted else 'removing'} {TEXT_WAIT} on {issue.ref} failed: {exc}", file=sys.stderr
            )
            print(tally.line(dry_run))
            return 1
        print(f"added label {TEXT_WAIT} to {issue.ref}" if wanted else f"removed label {TEXT_WAIT} from {issue.ref}")
    print(tally.line(dry_run))
    return 0
