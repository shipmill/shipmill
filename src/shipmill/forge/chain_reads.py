"""The items of a chain of work as GitHub gives them (spec 017): an issue, what it waits on and what waits on
it, across repos, each a `domain.items.chain.ChainItem`; the starts a repo or a milestone gives; and whether a
repo's config sets up a gate. It writes nothing. A read that fails raises a ShipmillError, and an item that
can't be read is an item of its own"""

import base64
import datetime as dt
import functools
import json
import re
import subprocess
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from shipmill.domain import author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import LOGIN, RepoName
from shipmill.domain.items.chain import ChainItem, ChainRow, ChainScope, Items, rows_of
from shipmill.domain.items.item_rules import (
    PROJECT_HELD_LABEL,
    PROJECT_LABEL,
    is_check,
    native_holds,
    ref_state,
)
from shipmill.domain.items.item_text import (
    HUMAN_LABEL,
    ROLE_PREFIX,
    item_depends,
    label_roles,
    login,
    same_login,
    timestamp,
)
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.reference import ItemRef
from shipmill.forge import gh_call
from shipmill.forge.graphql_pages import Runner, Variables, advance
from shipmill.forge.item_facts import COMMENT, PULL_DEPENDS, WINDOW_INFO, complete_thread, pull_depends
from shipmill.forge.permission import RepoPermission
from shipmill.forge.triage_answers import UNDEFINED, GhFailed, graphql_cmd
from shipmill.policy.table import CONFIG_PATH, raw

type Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]

CHUNK = 20
"""The items one query reads, each under an alias"""

LINKS = 100
"""One page of an item's connection; an item with more fails the read rather than reading short"""

CLOSERS = "closedByPullRequestsReferences"
RELATIONS = ("blockedBy", "subIssues", "blocking", "parent")
NAMED = re.compile(r"\b(?:" + "|".join(RELATIONS) + r")\b")
HTTP_404 = re.compile(r"\bHTTP 404\b")
NO_ITEM = frozenset({"NOT_FOUND", "FORBIDDEN"})

STATED = "number state stateReason repository { nameWithOwner }"
# a sub-issue's title and body, and a parent's state and labels, tell a started project from its check issue
NATIVE = f"""
    blockedBy(first: {LINKS}) {{ pageInfo {{ hasNextPage }} nodes {{ {STATED} }} }}
    subIssues(first: {LINKS}) {{ pageInfo {{ hasNextPage }} nodes {{ {STATED} title body }} }}
    blocking(first: {LINKS}) {{ pageInfo {{ hasNextPage }} nodes {{ number repository {{ nameWithOwner }} }} }}
    parent {{ number state repository {{ nameWithOwner }}
      labels(first: {LINKS}) {{ pageInfo {{ hasNextPage }} nodes {{ name }} }} }}"""


def items_query(count: int, native: bool = True) -> str:
    """The query of `count` items, the i-th under alias i<i> by $o<i>, $n<i> and $k<i>; without `native` for a
    forge that has no issue relations"""
    fields = f"""__typename
  ... on Issue {{
    number title state stateReason body updatedAt createdAt lastEditedAt
    author {{ __typename login }} authorAssociation repository {{ nameWithOwner }} milestone {{ title }}
    comments(last: 50) {{ {WINDOW_INFO} nodes {{ {COMMENT} }} }}
    labels(first: {LINKS}) {{ pageInfo {{ hasNextPage }} nodes {{ name }} }}
    assignees(first: {LINKS}) {{ pageInfo {{ hasNextPage }} nodes {{ login }} }}
    {CLOSERS}(first: {LINKS}) {{ pageInfo {{ hasNextPage }} nodes {{ state updatedAt }} }}{NATIVE if native else ""}
  }}
  ... on PullRequest {{ title state repository {{ nameWithOwner }} {PULL_DEPENDS} }}"""
    params = ", ".join(f"$o{i}: String!, $n{i}: String!, $k{i}: Int!" for i in range(count))
    aliases = "\n".join(
        f"i{i}: repository(owner: $o{i}, name: $n{i}) {{ issueOrPullRequest(number: $k{i}) {{ {fields} }} }}"
        for i in range(count)
    )
    return f"query({params}) {{\n{aliases}\n}}"


# -- gh --------------------------------------------------------------------------------------------


def gh_graphql(query: str, variables: Variables, execute: Execute = gh_call.run) -> dict[str, Any]:
    """One `gh api graphql` call: GitHub's answer with its errors, which gh exits 1 on, for the caller to read"""
    proc = execute(graphql_cmd(query, variables))
    try:
        answer = json.loads(proc.stdout)
    except ValueError:
        answer = None
    if isinstance(answer, dict) and (proc.returncode == 0 or answer.get("errors")):
        return answer
    raise GhFailed(proc.stderr.strip() or f"gh api graphql exited {proc.returncode}")


def gh_config(repo: str, execute: Execute = gh_call.run) -> str | None:
    """The repo's shipmill config on its default branch; None when it has none"""
    what = f"reading {CONFIG_PATH} of {repo}"
    proc = execute(["gh", "api", f"repos/{repo}/contents/{CONFIG_PATH}"])
    if proc.returncode != 0:
        if HTTP_404.search(proc.stderr):
            return None
        raise ShipmillError(f"{what}: {proc.stderr.strip() or f'gh api exited {proc.returncode}'}")
    try:
        found = json.loads(proc.stdout)
        if found["encoding"] != "base64":
            raise ShipmillError(f"{what}: not a base64 file in the contents API's answer")
        return base64.b64decode(found["content"]).decode("utf-8")
    except (ValueError, KeyError, TypeError) as exc:
        raise ShipmillError(f"{what}: GitHub answered no file ({type(exc).__name__}: {exc})") from None


def gh_collaborator(repo: str, user: str, execute: Execute = gh_call.run) -> bool:
    """Whether user is a collaborator of repo: GitHub's 204 or 404; any other answer fails the read"""
    proc = execute(["gh", "api", f"repos/{repo}/collaborators/{user}"])
    if proc.returncode != 0 and not HTTP_404.search(proc.stderr):
        why = proc.stderr.strip() or f"gh api exited {proc.returncode}"
        raise ShipmillError(f"reading whether {user} is a collaborator of {repo}: {why}")
    return proc.returncode == 0


@dataclass(frozen=True, slots=True)
class ChainGh:
    """What a chain is read through: GraphQL, a repo's config, whether a login is a repo's collaborator, and a
    repo's permission read (D-223)"""

    graphql: Runner = gh_graphql
    config: Callable[[str], str | None] = gh_config
    collaborator: Callable[[str, str], bool] = gh_collaborator
    permission: Callable[[str], author.Permission] = RepoPermission


GH = ChainGh()
"""GitHub through gh"""


def gated(repo: str, config: Callable[[str], str | None]) -> bool:
    """Whether the repo's config has an `[agents]` table, so a gate takes up its ready issues. It is another
    repo's config, so its other keys aren't checked"""
    text = config(repo)
    if text is None:
        return False
    where = f"{repo}:{CONFIG_PATH}"
    agents = raw(text, where).get("agents")
    if agents is not None and not isinstance(agents, dict):
        raise ShipmillError(f"{where}: agents is not a table")
    return agents is not None


# -- whose text counts -----------------------------------------------------------------------------


@dataclass
class Trust:
    """D-16 under --trusted-only, judged against the origins, the repos of the starts, and never against the
    item's own repo, where an outsider may own theirs. Each login is asked of an origin once"""

    gh: ChainGh
    origins: tuple[str, ...]
    bot_login: str | None = None
    asked: dict[tuple[str, str], bool] = field(default_factory=dict)
    permissions: dict[str, author.Permission] = field(default_factory=dict)

    def __call__(self, ref: ItemRef, who: str, association: str) -> bool:
        """Whether an item by `who` is trusted: the bot's; in an origin by its association, or the write access
        D-223 asks for; elsewhere when its author owns an origin or is its collaborator"""
        if self.bot_login is not None and same_login(who, self.bot_login):
            return True
        home = [origin for origin in self.origins if origin.casefold() == ref.repo.casefold()]
        if any(author.trusted(association, who, permission=self.permission(origin)) for origin in home):
            return True
        if who == "ghost" or who.endswith("[bot]"):
            return False
        return any(self.belongs(ref, who, origin) for origin in self.origins if origin not in home)

    def permission(self, origin: str) -> author.Permission:
        if origin not in self.permissions:
            self.permissions[origin] = self.gh.permission(origin)
        return self.permissions[origin]

    def belongs(self, ref: ItemRef, who: str, origin: str) -> bool:
        if same_login(who, origin.partition("/")[0]):
            return True
        if LOGIN.fullmatch(who) is None:
            raise ShipmillError(f"{ref}: GitHub gave its author as no login it can check")  # its text isn't echoed
        key = (origin, who.lower())
        if key not in self.asked:
            self.asked[key] = self.gh.collaborator(origin, who)
        return self.asked[key]


# -- an item ---------------------------------------------------------------------------------------


def nodes(node: dict[str, Any], connection: str, ref: ItemRef) -> list[dict[str, Any]]:
    """A connection's nodes, none when the read didn't ask for it"""
    found = node.get(connection)
    if found is None:
        return []
    if found["pageInfo"]["hasNextPage"]:
        raise ShipmillError(f"{ref} has more than {LINKS} {connection}, which a chain does not page")
    listed: list[dict[str, Any]] = found["nodes"]
    return listed


def named(node: dict[str, Any]) -> ItemRef:
    return ItemRef(str(node["repository"]["nameWithOwner"]), int(node["number"]))


def refs_of(found: Iterable[tuple[str, str, int]]) -> list[ItemRef]:
    return [ItemRef(f"{owner}/{name}", number) for owner, name, number in found]


def started(head: dict[str, Any], ref: ItemRef) -> bool:
    """An open project that isn't held, which never waits on its own check issue (S-106-29)"""
    labels = {str(n["name"]) for n in nodes(head, "labels", ref)}
    return head.get("state") == "OPEN" and PROJECT_LABEL in labels and PROJECT_HELD_LABEL not in labels


def checks(node: dict[str, Any], head: ItemRef) -> bool:
    """Whether node is an open check issue in head's repo"""
    return node.get("state") == "OPEN" and is_check(node) and named(node).repo.casefold() == head.repo.casefold()


def executor_of(labels: Labels, logins: Sequence[str]) -> str:
    """Who does an issue: the agent, or for one labelled human or role:<name> its assignees, else its roles"""
    roles = sorted({label.key for label in labels.prefixed(ROLE_PREFIX)})
    if HUMAN_LABEL not in labels and not roles:
        return "agent"
    return f"person: {','.join(f'@{name}' for name in logins)}" if logins else ",".join(roles) or "person: none"


def item_of(node: dict[str, Any], trust: Trust | None, bot_login: str | None) -> ChainItem:
    """The item a node gives. What a pull request waits on is read from a trusted author's alone, and of an
    issue `trust` refuses nothing but its state; with no `trust` every item is taken"""
    ref = named(node)
    trusted = trust is None or trust(ref, login(node.get("author")), str(node.get("authorAssociation") or "NONE"))
    repo = (ref.repo.partition("/")[0], ref.repo.partition("/")[2])
    state = ref_state(node)
    if node["__typename"] == "PullRequest":
        waits = refs_of(pull_depends(node, repo, bot_login, trust is not None)) if trusted else []
        holds = tuple((hold, None) for hold in dict.fromkeys(waits) if hold != ref)
        return ChainItem(ref, Kind.PULL, str(node["title"]), state, "pull request", holds, trusted=trusted)
    if not trusted:
        return ChainItem(ref, Kind.ISSUE, state=state, trusted=False)
    names = [str(n["name"]) for n in nodes(node, "labels", ref)]
    labels = Labels.of(names)
    for relation in ("blockedBy", "subIssues"):
        nodes(node, relation, ref)  # fails past a page, which native_holds would read short
    found: dict[ItemRef, tuple[ItemRef, str | None]] = {
        hold: (hold, None) for hold in refs_of(item_depends(node, repo, bot_login))
    }
    for (owner, name, number), (_, given, _) in native_holds(node).items():
        hold = ItemRef(f"{owner}/{name}", number)
        found[hold] = (found.get(hold, (hold, None))[0], given)
    if started(node, ref):
        for sub in nodes(node, "subIssues", ref):
            if checks(sub, ref):
                found.pop(named(sub), None)
    waiting = [named(n) for n in nodes(node, "blocking", ref)]
    parent = node.get("parent")
    if parent and not (checks(node, named(parent)) and started(parent, ref)):
        waiting.append(named(parent))
    closers = [n for n in nodes(node, CLOSERS, ref) if n["state"] == "OPEN"]
    milestone = node["milestone"]
    return ChainItem(
        ref,
        Kind.ISSUE,
        str(node["title"]),
        state,
        executor_of(labels, [str(n["login"]) for n in nodes(node, "assignees", ref)]),
        tuple(hold for of, hold in found.items() if of != ref),
        tuple(waits for waits in dict.fromkeys(waiting) if waits != ref),
        frozenset(names),
        tuple(label_roles(labels)),
        None if milestone is None else str(milestone["title"]),
        timestamp(str(node["updatedAt"])),
        tuple(timestamp(str(n["updatedAt"])) for n in closers),
    )


# -- the walk --------------------------------------------------------------------------------------


def first_line(errors: Sequence[Any]) -> str:
    """The first error's message, on one line"""
    error = errors[0] if errors and isinstance(errors[0], dict) else {}
    message = str(error.get("message") or json.dumps(errors))
    return (message.strip().splitlines() or [message])[0]


def without_relations(error: object) -> bool:
    """Whether an error is the schema refusing one of the relation fields, as a GitHub Enterprise Server
    without issue dependencies does"""
    if not isinstance(error, dict):
        return False
    extensions = error.get("extensions")
    message = str(error.get("message", ""))
    if isinstance(extensions, dict) and extensions.get("code") == "undefinedField":
        return extensions.get("fieldName") in RELATIONS or NAMED.search(message) is not None
    return UNDEFINED.search(message) is not None and NAMED.search(message) is not None


def unread_alias(error: object, count: int) -> int | None:
    """The alias of an item an error says isn't there or may not be read; None for any other error, one
    deeper in an item among them"""
    path = error.get("path") if isinstance(error, dict) and error.get("type") in NO_ITEM else None
    if not isinstance(path, list) or not 1 <= len(path) <= 2:
        return None
    return next((i for i in range(count) if path[0] == f"i{i}"), None)


@dataclass
class ChainReader:
    """The items one runner reads, CHUNK to a query. `native` turns off, with a note, once the forge refuses
    the relation fields: the rest is read from recorded waits alone"""

    graphql: Runner
    trust: Trust | None = None
    bot_login: str | None = None
    native: bool = True
    notes: list[str] = field(default_factory=list)

    def read(self, refs: Iterable[ItemRef]) -> dict[ItemRef, ChainItem]:
        """Each item by the reference it was asked by, and by its own, which a renamed repo changes"""
        asked = list(dict.fromkeys(refs))
        found: dict[ItemRef, ChainItem] = {}
        for start in range(0, len(asked), CHUNK):
            chunk = asked[start : start + CHUNK]
            found.update(zip(chunk, self.chunk(chunk), strict=True))
        for item in list(found.values()):
            found.setdefault(item.ref, item)
        return found

    def chunk(self, refs: Sequence[ItemRef]) -> list[ChainItem]:
        variables: Variables = {}
        for i, ref in enumerate(refs):
            owner, _, name = ref.repo.partition("/")
            variables.update({f"o{i}": owner, f"n{i}": name, f"k{i}": ref.number})
        answer = self.answer(len(refs), variables)
        unread = set()
        for error in answer.get("errors") or []:
            alias = unread_alias(error, len(refs))
            if alias is None:
                raise ShipmillError(f"gh: {first_line([error])}")
            unread.add(alias)
        data = answer.get("data") or {}
        return [
            ChainItem(ref, None, trusted=None) if i in unread else self.item(ref, data.get(f"i{i}"))
            for i, ref in enumerate(refs)
        ]

    def answer(self, count: int, variables: Variables) -> dict[str, Any]:
        answer = self.graphql(items_query(count, self.native), variables)
        errors = answer.get("errors") or []
        if self.native and errors and all(without_relations(error) for error in errors):
            self.notes.append(f"native relations unavailable: {first_line(errors)}")
            self.native = False
            answer = self.graphql(items_query(count, self.native), variables)
        return answer

    def item(self, ref: ItemRef, repository: dict[str, Any] | None) -> ChainItem:
        node = (repository or {}).get("issueOrPullRequest")
        if node is None:
            raise ShipmillError(f"gh: no item {ref} in the response and no error naming it")
        owner, _, name = ref.repo.partition("/")
        complete_thread(node, (owner, name), lambda query, names: self.graphql(query, dict(names)))
        return item_of(node, self.trust, self.bot_login)


def walk(reader: ChainReader, starts: Sequence[ItemRef]) -> tuple[list[ChainItem], dict[ItemRef, ChainItem]]:
    """The chain of the starts, the starts first and each item once in the order found, and every item read:
    the chain's, and what an issue that waits on it also waits on, read for its state"""
    items: dict[ItemRef, ChainItem] = {}

    def read(refs: Iterable[ItemRef]) -> None:
        for ref, item in reader.read(ref for ref in refs if ref not in items).items():
            items.setdefault(ref, item)

    read(starts)
    for ref in starts:
        if items[ref].kind is None:
            raise ShipmillError(f"can't read {ref}: no such issue, or no access to it")
        if items[ref].kind is Kind.PULL:
            raise ShipmillError(f"{ref} is a pull request, not an issue")
    chain: dict[ItemRef, ChainItem] = {}
    up, down = list(starts), list(starts)
    above: dict[ItemRef, ChainItem] = {}
    below: dict[ItemRef, ChainItem] = {}
    while up or down:
        read([*up, *down])
        upper = {items[ref].ref: items[ref] for ref in up if items[ref].ref not in above}
        lower = {items[ref].ref: items[ref] for ref in down if items[ref].ref not in below}
        above |= upper
        below |= lower
        chain = {**chain, **upper, **{ref: item for ref, item in lower.items() if ref not in upper}}
        up = [hold for item in upper.values() for hold, _ in item.holds]
        down = [ref for item in lower.values() for ref in item.waited_on_by]
    read([hold for item in chain.values() for hold, given in item.holds if given is None])
    return list(chain.values()), items


# -- the starts a repo or a milestone gives ---------------------------------------------------------

PAGED = "first: 100, after: $cursor) { pageInfo { hasNextPage endCursor } nodes"
OPEN_ISSUES = f"""query($owner: String!, $name: String!, $cursor: String) {{
  repository(owner: $owner, name: $name) {{ issues(states: OPEN, {PAGED} {{ number }} }} }}
}}"""
OPEN_MILESTONES = f"""query($owner: String!, $name: String!, $cursor: String) {{
  repository(owner: $owner, name: $name) {{ milestones(states: OPEN, {PAGED} {{ number title }} }} }}
}}"""
MILESTONE_ISSUES = f"""query($owner: String!, $name: String!, $number: Int!, $cursor: String) {{
  repository(owner: $owner, name: $name) {{
    milestone(number: $number) {{ issues(states: OPEN, {PAGED} {{ number }} }} }}
  }}
}}"""


def whole(graphql: Runner, query: str, variables: Variables, what: str, *steps: str) -> list[dict[str, Any]]:
    """Every node of the connection `steps` lead to in the repository; an error, or no connection there, fails
    the read"""
    listed: list[dict[str, Any]] = []
    seen: set[str] = set()
    asked = dict(variables)
    while True:
        answer = graphql(query, asked)
        if answer.get("errors"):
            raise ShipmillError(f"reading {what}: {first_line(answer['errors'])}")
        page: Any = (answer.get("data") or {}).get("repository")
        for step in steps:
            page = (page or {}).get(step)
        if not isinstance(page, dict):
            raise ShipmillError(f"reading {what}: GitHub answered no {steps[-1]}")
        listed += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return listed
        asked["cursor"] = advance(page["pageInfo"]["endCursor"], seen, what)


def open_issues(graphql: Runner, repo: RepoName) -> list[ItemRef]:
    """Every open issue of the repo"""
    owner, _, name = repo.value.partition("/")
    found = whole(graphql, OPEN_ISSUES, {"owner": owner, "name": name}, f"the open issues of {repo}", "issues")
    return [ItemRef(repo.value, int(node["number"])) for node in found]


def milestone_issues(graphql: Runner, repo: RepoName, title: str) -> list[ItemRef]:
    """Every open issue in the repo's open milestone of exactly that title, which must exist"""
    owner, _, name = repo.value.partition("/")
    base: Variables = {"owner": owner, "name": name}
    milestones = whole(graphql, OPEN_MILESTONES, base, f"the milestones of {repo}", "milestones")
    number = next((int(node["number"]) for node in milestones if node["title"] == title), None)
    if number is None:
        raise ShipmillError(f'no open milestone "{title}" in {repo}')
    what = f'the open issues of milestone "{title}" in {repo}'
    found = whole(graphql, MILESTONE_ISSUES, {**base, "number": number}, what, "milestone", "issues")
    return [ItemRef(repo.value, int(node["number"])) for node in found]


@dataclass(frozen=True, slots=True)
class Walked:
    """One walk: a row per item of the chain, every item read, and what the read says of itself"""

    rows: tuple[ChainRow, ...]
    items: Items
    notes: tuple[str, ...]


def starts_of(scope: ChainScope, gh: ChainGh) -> tuple[ItemRef, ...]:
    """The issues a scope names and every open issue of its repos, each once"""
    listed = [ref for repo in scope.repos for ref in open_issues(gh.graphql, repo)]
    return tuple(dict.fromkeys((*scope.starts, *listed)))


def walked(scope: ChainScope, starts: Sequence[ItemRef], gh: ChainGh, now: dt.datetime) -> Walked:
    """The chain of the starts, its authors judged as the scope says and each repo's config read once"""
    trust = Trust(gh, scope.origins, scope.bot_login) if scope.trusted_only else None
    reader = ChainReader(gh.graphql, trust, scope.bot_login)
    chain, items = walk(reader, starts)
    return Walked(
        rows_of(chain, items, functools.cache(lambda repo: gated(repo, gh.config)), now), items, tuple(reader.notes)
    )
