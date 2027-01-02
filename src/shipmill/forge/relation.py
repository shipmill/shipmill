"""The native relations of `domain.items.relations` on GitHub. An item is read as the host's login,
which sees the owner's other repos, and written with the token the link's repos call for"""

import functools
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from shipmill.domain.author import Author, app_of
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_marks
from shipmill.domain.items.chain import ChainItem, linked
from shipmill.domain.items.change import Linked, Rewritten, Unlinked
from shipmill.domain.items.command_marks import Said
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_text import ANY_APP, app_keeps, facts_own_waits, facts_waits, held_items
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label_registry import GOAL_PLAN
from shipmill.domain.items.link import LinkKind
from shipmill.domain.items.relations import ItemUnread, Linkable, OwnWait
from shipmill.domain.items.relations import RelationFailed as RelationFailed
from shipmill.domain.marks import plan_marks
from shipmill.domain.reference import ItemRef
from shipmill.forge.chain_reads import ChainReader, first_line, named
from shipmill.forge.graphql_pages import Runner, Variables
from shipmill.forge.item_facts import PULL_DEPENDS, app_pull_depends, author_of, complete_thread, remarks
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.triage_answers import UNDEFINED
from shipmill.forge.writer import Writer
from shipmill.policy.agents import ProductConfig

PAGE = 100
REFUSED = frozenset({"UNPROCESSABLE", "FORBIDDEN"})
"""The errors by which the forge declines one relation; any other but NOT_FOUND fails the call"""
NOT_FOUND = "NOT_FOUND"
UNREADABLE = frozenset({NOT_FOUND, "FORBIDDEN"})
"""The errors by which the forge keeps an item from a token"""

ITEM = f"""
query($owner: String!, $name: String!, $number: Int!) {{
  repository(owner: $owner, name: $name) {{
    nameWithOwner isPrivate
    issueOrPullRequest(number: $number) {{
      __typename
      ... on Issue {{ id state labels(first: 100) {{ nodes {{ name }} }} {PULL_DEPENDS} }}
      ... on PullRequest {{ id state {PULL_DEPENDS} }}
    }}
  }}
}}"""
BLOCKERS = """
query($id: ID!, $size: Int!, $cursor: String) {
  node(id: $id) {
    ... on Issue {
      blockedBy(first: $size, after: $cursor) {
        pageInfo { hasNextPage endCursor } nodes { number repository { nameWithOwner } }
      }
    }
  }
}"""
PARENT = """
query($id: ID!) { node(id: $id) { ... on Issue { parent { number repository { nameWithOwner } } } } }"""


def _mutation(name: str, other: str) -> str:
    fields = f"input: {{issueId: $one, {other}: $other}}"
    return f"mutation($one: ID!, $other: ID!) {{ {name}({fields}) {{ issue {{ id }} }} }}"


ADD = {
    LinkKind.WAITS_ON: _mutation("addBlockedBy", "blockingIssueId"),
    LinkKind.CHILD: _mutation("addSubIssue", "subIssueId"),
}
REMOVE = {
    LinkKind.WAITS_ON: _mutation("removeBlockedBy", "blockingIssueId"),
    LinkKind.CHILD: _mutation("removeSubIssue", "subIssueId"),
}


@dataclass(frozen=True, slots=True)
class Reach:
    """The tokens a link goes through: `writer` for its writes, and for its reads the host's login, but
    each repo of `tokens`, by its name in lower case, through that writer's own"""

    writer: Writer
    tokens: Mapping[str, Writer] = field(default_factory=dict)

    @classmethod
    def of(
        cls, writer: Writer, link: tuple[ItemRef, ItemRef], product: ProductConfig | None, *, coordinated: bool
    ) -> Reach:
        """The tokens of a link from the checkout of the writer's repo. In a product's home, the coordinator
        reads a listed repo with the App's token over its owner's listed repos, which covers the home of the
        same owner too, and writes with it where either item is in one it covers"""
        if product is None or not product.repos or not coordinated:
            return cls(writer)
        item, other = link
        home = writer.repo
        owners: dict[str, Writer] = {}
        for repo in product.repos:
            owner = _owner(repo)
            if owner not in owners:
                owners[owner] = writer.over(repo, product.coordinated(repo, writer.command), home)
        tokens = {repo.casefold(): owners[_owner(repo)] for repo in product.repos}
        same = owners.get(_owner(home))
        writes = tokens.get(item.repo.casefold())
        if writes is None:
            covering = tokens.get(other.repo.casefold())
            writes = covering if covering is not None and covering is same else writer
        return cls(writes, tokens)

    def reads(self, ref: ItemRef) -> Runner:
        own = self.token(ref)
        return self.writer.host_graphql if own is None else own.graphql

    def token(self, ref: ItemRef) -> Writer | None:
        return self.tokens.get(ref.repo.casefold())

    def covers(self, ref: ItemRef) -> bool:
        """Whether an item that was read was read with the writing token"""
        return self.token(ref) is self.writer


class Relations(ItemHub):
    """The hub of `link`, `unlink` and `wait`. `bot_login` is whose texts count as shipmill's own where
    it isn't the login that writes"""

    def __init__(self, reach: Reach, bot_login: str | None = None) -> None:
        super().__init__(reach.writer)
        self._reach = reach
        self._as_writer: set[str] = set()
        self._given = bot_login
        self.app = functools.cache(self._app)

    def _app(self) -> str | None:
        """The login whose texts alone are shipmill's own; None where no App writes, and its agent
        marker tells them"""
        return self._given if self._given is not None else self.bot()

    # -- reads ---------------------------------------------------------------------------------------

    def item(self, ref: ItemRef, *, as_writer: bool = False) -> Linkable:
        if as_writer:
            self._as_writer.add(ref.repo.casefold())
        run = self._reads(ref)
        owner, _, name = ref.repo.partition("/")
        answer = run(ITEM, {"owner": owner, "name": name, "number": ref.number})
        errors = answer.get("errors") or []
        if errors:
            types = {e.get("type") if isinstance(e, dict) else None for e in errors}
            said = f"{'no issue' if types == {NOT_FOUND} else 'reading'} {ref}: {first_line(errors)}"
            raise ItemUnread(said) if types <= UNREADABLE else ShipmillError(said)
        repository = (answer.get("data") or {}).get("repository") or {}
        node = repository.get("issueOrPullRequest")
        if node is None:
            raise ItemUnread(f"no issue {ref}")
        complete_thread(node, (owner, name), lambda query, names: run(query, dict(names)))
        return self._linkable(ItemRef(str(repository.get("nameWithOwner") or ref.repo), ref.number), node, repository)

    def _reads(self, ref: ItemRef) -> Runner:
        """What reads ref: the token that writes for a repo an item was once read with it in, else its reach's"""
        return self._reach.writer.graphql if self._written(ref) else self._reach.reads(ref)

    def _written(self, ref: ItemRef) -> bool:
        return ref.repo.casefold() in self._as_writer

    def _linkable(self, ref: ItemRef, node: dict[str, Any], repository: Mapping[str, Any]) -> Linkable:
        owner, _, name = ref.repo.partition("/")
        repo = (owner, name)
        bot = self.app()
        body = str(node["body"] or "")
        kind = Kind.PULL if node["__typename"] == "PullRequest" else Kind.ISSUE
        facts = _link_facts(ref, kind, node, bot)
        own = _own_body(body, facts.author, bot)
        if kind is Kind.PULL:
            waits = facts_own_waits(facts, bot)
            depends = tuple(ItemRef(f"{o}/{n}", k) for o, n, k in app_pull_depends(node, repo, bot))
            pair: tuple[ItemRef, ...] = ()
        else:
            waits = facts_waits(facts, bot)
            pair = item_marks.depends(body, ref.repo) if own else ()
            depends = tuple(dict.fromkeys((*pair, *held_items([wait for _, wait in waits]))))
        labels = frozenset(str(n["name"]) for n in (node.get("labels") or {}).get("nodes") or [])
        comments = node["comments"]["nodes"]
        return Linkable(
            ref=ref,
            node=str(node["id"]),
            kind=kind,
            open=node["state"] == "OPEN",
            private=repository.get("isPrivate") is True,
            body=body,
            own=own,
            plan=kind is Kind.ISSUE and (GOAL_PLAN in labels or (own and plan_marks.plan(body) is not None)),
            pair=pair,
            depends=depends,
            waits=tuple(OwnWait(wait.item, _id(ref, said.id), wait.holds) for said, wait in waits),
            newest=str(comments[-1]["body"] or "") if comments else None,
        )

    def related(self, one: Linkable, other: Linkable, kind: LinkKind) -> bool:
        if kind is LinkKind.CHILD:
            node = self._native(self._reach.reads(other.ref), PARENT, {"id": other.node}).get("node") or {}
            if "parent" not in node:
                raise RelationFailed(f"{other.ref} has no parent field")
            return node["parent"] is not None and named(node["parent"]) == one.ref
        return other.ref in self._blockers(self._blocking_reads(one.ref, other.ref), one)

    def _blocking_reads(self, one: ItemRef, other: ItemRef) -> Runner:
        """The other's token sees a private blocker the host's login may not, where it covers one's repo"""
        seen = self._written(other) or self._reach.covers(other)
        return self._reads(other) if seen else self._reads(one)

    def _blockers(self, run: Runner, one: Linkable) -> frozenset[ItemRef]:
        found: set[ItemRef] = set()
        cursors: set[str] = set()
        variables: Variables = {"id": one.node, "size": PAGE}
        while True:
            node = self._native(run, BLOCKERS, variables).get("node") or {}
            if "blockedBy" not in node:
                raise RelationFailed(f"{one.ref} has no blockedBy")
            page = node["blockedBy"]
            found.update(named(blocker) for blocker in page["nodes"])
            if not page["pageInfo"]["hasNextPage"]:
                return frozenset(found)
            cursor = str(page["pageInfo"]["endCursor"])
            if cursor in cursors:
                raise ShipmillError(f"GitHub gave the same page of {one.ref}'s blocked-by relations twice")
            cursors.add(cursor)
            variables = {**variables, "cursor": cursor}

    def loop(self, one: Linkable, other: Linkable) -> tuple[ItemRef, ...] | None:
        """Walks what other waits on, the fewest steps first, by the holds `script chains show` reads;
        between two pull requests, by what open pull requests depend on. Each item is read once"""
        readers: dict[int, ChainReader] = {}
        items: dict[ItemRef, ChainItem] = {}
        pulls = other.kind is Kind.PULL

        def walked(item: ChainItem) -> bool:
            return item.open_pull if pulls else item.open_issue

        def read(refs: Sequence[ItemRef]) -> None:
            asked: dict[int, list[ItemRef]] = {}
            for ref in dict.fromkeys(ref for ref in refs if ref not in items):
                token = self._reach.writer if self._written(ref) else self._reach.token(ref)
                readers.setdefault(id(token), ChainReader(self._reads(ref)))
                asked.setdefault(id(token), []).append(ref)
            for token_id, group in asked.items():
                for ref, item in readers[token_id].read(group).items():
                    items.setdefault(ref, item)

        read([other.ref])
        start = items[other.ref]
        paths: dict[ItemRef, tuple[ItemRef, ...]] = {start.ref: (one.ref, other.ref)}
        frontier = [start]
        while frontier:
            read([hold for item in frontier if walked(item) for hold, _ in item.holds])
            later = []
            for item in frontier:
                for hold in linked(item, items, walked):
                    if hold.ref in paths:
                        continue
                    paths[hold.ref] = (*paths[item.ref], hold.ref)
                    if hold.ref == one.ref:
                        return paths[hold.ref]
                    later.append(hold)
            frontier = later
        return None

    def unlinked(self, title: str, body: str) -> ItemRef | None:
        route = f"repos/{self.repo}/issues?state=open&per_page={PAGE}&creator={quote(self.viewer(), safe='')}"
        for found in json.loads(self._writer.read("api", route)):
            same = found["title"] == title and str(found["body"] or "").startswith(body)  # a call's pair may follow
            if "pull_request" in found or not same:
                continue
            ref = ItemRef(self.repo, found["number"])
            node = self._native(self._reach.reads(ref), PARENT, {"id": self.item(ref).node}).get("node") or {}
            if node.get("parent") is None:
                return ref
        return None

    def _native(self, run: Runner, query: str, variables: Variables) -> dict[str, Any]:
        return self._data(run(query, variables))

    def _data(self, answer: Mapping[str, Any], unread: tuple[ItemRef, ...] = ()) -> dict[str, Any]:
        """A relation query's or mutation's data. unread are the items a blocked-by write names that the
        writing token may not read: both were read before it, so NOT_FOUND means one of them"""
        errors = answer.get("errors") or []
        if errors and all(_declined(error) for error in errors):
            raise RelationFailed(first_line(errors))
        if unread and errors and all(isinstance(e, dict) and e.get("type") == NOT_FOUND for e in errors):
            raise RelationFailed(f"the writing token can't read {' or '.join(map(str, unread))}", unread)
        if errors:
            raise ShipmillError(f"gh: {first_line(errors)}")
        data: dict[str, Any] = answer.get("data") or {}
        return data

    # -- writes --------------------------------------------------------------------------------------

    def relate(self, one: Linkable, other: Linkable, kind: LinkKind) -> Linked:
        unread: tuple[ItemRef, ...] = ()
        if kind is LinkKind.WAITS_ON:
            both = (other.ref, one.ref)
            unread = tuple(ref for ref in both if not self._reach.covers(ref)) or both
        self._data(self._mutated(ADD[kind], one, other), unread)
        return Linked(one.ref, other.ref, kind)

    def unrelate(self, one: Linkable, other: Linkable, kind: LinkKind) -> Unlinked:
        self._data(self._mutated(REMOVE[kind], one, other))
        return Unlinked(one.ref, other.ref, kind)

    def _mutated(self, mutation: str, one: Linkable, other: Linkable) -> dict[str, Any]:
        return self._writer.mutate(one.ref, mutation, {"one": one.node, "other": other.node})

    def rewrite(self, ref: ItemRef, body: str) -> Rewritten:
        fields = json.dumps({"body": self._writer.sent(body)})
        self._writer.write(ref, ["api", _issue(ref), "--silent", "-X", "PATCH", "--input", "-"], fields)
        return Rewritten(ref)

    def delete_comment(self, ref: ItemRef, comment: int) -> Rewritten:
        route = f"repos/{ref.repo}/issues/comments/{comment}"
        self._writer.write(ref, ["api", route, "--silent", "-X", "DELETE"])
        return Rewritten(ref)


def _owner(repo: str) -> str:
    return repo.partition("/")[0].casefold()


def _issue(ref: ItemRef) -> str:
    return f"repos/{ref.repo}/issues/{ref.number}"


def _link_facts(ref: ItemRef, kind: Kind, node: Mapping[str, Any], bot_login: str | None) -> ItemFacts:
    """#3430: what `link` reads of an item's node as facts: its author and each comment's remark,
    read with the App's login (app_of; with ANY_APP none, so the agent marker alone tells shipmill's
    own, and the typed forms keep a Bot's texts alone, app_keeps)"""
    owner, _, name = ref.repo.partition("/")
    app = app_of(None if bot_login == ANY_APP else bot_login)
    return ItemFacts(ref, kind, author=author_of(node), comments=remarks(node["comments"]["nodes"], (owner, name), app))


def _own_body(body: str, author: Author | None, bot_login: str | None) -> bool:
    """D-62, as `readings.own_body` reads an item's node through `app_texts`: its body carries the agent
    marker on a line of its own, and where the --bot-login names the App, the App wrote it; with ANY_APP
    a Bot's body alone, by the marker"""
    bot = author is not None and author.bot
    kept = body if app_keeps(bot, bot_login) else ""
    return Said(kept, author).own(app_of(None if bot_login == ANY_APP else bot_login))


def _id(ref: ItemRef, found: int | None) -> int:
    if found is None:
        raise ShipmillError(f"reading {ref}: GitHub gave a waits-on comment without its databaseId")
    return found


def _declined(error: object) -> bool:
    """Whether the forge declines the relation: it has no such field or mutation, or won't take this one"""
    if not isinstance(error, dict):
        return False
    extensions = error.get("extensions")
    if isinstance(extensions, dict) and extensions.get("code") == "undefinedField":
        return True
    return error.get("type") in REFUSED or UNDEFINED.search(str(error.get("message", ""))) is not None
