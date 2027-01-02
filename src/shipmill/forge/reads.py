"""Spec 158, S-161-28: GitHub's reads the item cache reads through, an item's full read
(`GitHubReads`, `store.cache.Reads`) and the direction's (`GitHubDirection`,
`domain.items.goal.DirectionReads`), over GitHub's GraphQL API through the runner the caller passes in.

Spec 166 (S-1, build 8) lifted them from the old `item_cache.py` as they were.
`DirectionTree` is `domain.items.goal`'s since build 4.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.goal import DirectionTree
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.listing import Listing, RecordedWaits
from shipmill.domain.items.source import Unread
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts, item_list

REPOSITORY = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {"
# #3095: items per batched query. An item's selection asks at most about 1,600 connection nodes (an
# issue's labels, assignees, comments, blockers and sub-issues, and its 50 timeline events' 10
# labels each; a pull request's), so a query asks about 40,000, well under GitHub's 500,000
BATCH = 25


def words(said: str) -> str:
    """A failure's message on one line, as an `Unread` carries its why"""
    return " ".join(said.split()) or "the read failed"


class GitHubReads:
    """Reads: the list read through item_list, and an item's full read, an issue's by the
    triage read's own fields and a pull request's by PULL_FACTS, each turned into facts by the
    triage read's extraction (spec 158), with the --bot-login whose App alone writes shipmill's
    own text (D-62) where it names one. Spec 166 (S-8) dropped its `marker` parameter, which no
    extraction read"""

    def __init__(self, graphql: item_list.GraphQL, bot_login: Callable[[], str | None] = lambda: None) -> None:
        self._graphql = graphql
        self._bot_login = bot_login

    def listing(self, repo: str, recorded: Mapping[int, RecordedWaits]) -> Listing:
        return item_list.read(repo, self._graphql, recorded)

    @staticmethod
    def selection(number: int) -> str:
        """An item's full read as a field of the repository: the triage read's issue fields, with
        its comments' pageInfo and an issue's last close event (CLOSE_EVENT, #4076), or PULL_FACTS; the
        one selection a single read and a batched one ask"""
        # #2960: with its comments' pageInfo, so the older ones are paged back (complete_thread)
        newest = f"comments(last: {item_facts.COMMENTS_CAP}) {{ nodes {{"
        fields = item_facts.issue_fields(native=True)
        if newest not in fields:
            raise ShipmillError(f"the triage read's issue fields no longer ask for {newest!r}")
        fields = fields.replace(newest, newest.replace("{ nodes", "{ " + item_facts.WINDOW_INFO + " nodes"), 1)
        # #3173: with the sub-issues' totalCount, so a parent's child count is GitHub's
        subs = "subIssues(first: 50) { pageInfo"
        if subs not in fields:
            raise ShipmillError(f"the triage read's issue fields no longer ask for {subs!r}")
        fields = fields.replace(subs, subs.replace("{ pageInfo", "{ totalCount pageInfo"), 1)
        return (
            f"issueOrPullRequest(number: {number}) {{ __typename"
            f" ... on Issue {{ state stateReason closedAt {fields} {item_facts.CLOSE_EVENT} }}"
            f" ... on PullRequest {{ {item_facts.PULL_FACTS} }} }}"
        )

    def item(self, ref: ItemRef) -> ItemFacts:
        query = f"{REPOSITORY} {self.selection(ref.number)} }} }}"
        node = self._node(ref, query)
        if node is None:
            raise ShipmillError(f"{ref} can't be read: GitHub has no such issue or pull request")
        return self._facts(ref, node)

    def _facts(self, ref: ItemRef, node: dict[str, Any]) -> ItemFacts:
        """An item's node as facts: its older comments paged back and an issue's later blockers,
        sub-issues and timeline events paged forward where it shows more (#3173, #3344), then the
        triage read's extraction (item_facts)"""
        owner, _, name = ref.repo.partition("/")
        repo = (owner, name)
        item_facts.complete_thread(node, repo, self._graphql)
        if node.get("__typename") != "PullRequest":
            item_facts.complete_relations(node, repo, self._graphql)
        if node.get("__typename") == "PullRequest":
            return item_facts.pull_facts(node, repo, bot_login=self._bot_login())
        return item_facts.issue_facts(node, repo, bot_login=self._bot_login())

    def items(self, refs: Sequence[ItemRef]) -> dict[ItemRef, ItemFacts | Unread]:
        """#3095: each ref's full read, a repo's refs in aliased queries of BATCH items each, every
        item asked the selection item asks; no refs, no query"""
        by_repo: dict[str, dict[int, ItemRef]] = {}
        for ref in refs:
            by_repo.setdefault(ref.repo.casefold(), {}).setdefault(ref.number, ref)
        found: dict[ItemRef, ItemFacts | Unread] = {}
        for numbered in by_repo.values():
            batch = list(numbered.values())
            for at in range(0, len(batch), BATCH):
                found |= self._batch(batch[at : at + BATCH])
        return found

    def _batch(self, refs: Sequence[ItemRef]) -> dict[ItemRef, ItemFacts | Unread]:
        """One query's items, all of one repo: a query that fails, or an error GitHub ties to no
        item, leaves each `Unread` with why; an item GitHub answers null or with an error of its
        own is `Unread`, and the others are read"""
        repo = refs[0].repo
        owner, _, name = repo.partition("/")
        aliases = {f"i{ref.number}": ref for ref in refs}
        query = REPOSITORY + "".join(f" {alias}: {self.selection(r.number)}" for alias, r in aliases.items()) + " } }"
        try:
            answer = self._graphql(query, {"owner": owner, "name": name})
        except ShipmillError as error:
            return {ref: Unread(ref, words(str(error))) for ref in refs}
        errors = answer.get("errors") or []
        own: dict[str, list[object]] = {}
        loose: list[object] = []
        for said in errors:
            path = said.get("path") if isinstance(said, dict) else None
            alias = path[1] if isinstance(path, list) and len(path) > 1 and path[0] == "repository" else None
            if isinstance(alias, str) and alias in aliases:
                own.setdefault(alias, []).append(said)
            else:
                loose.append(said)
        data = (answer.get("data") or {}).get("repository")
        if loose or not isinstance(data, dict):
            why = json.dumps(loose)[:200] if loose else "GitHub gave no repository"
            return {ref: Unread(ref, words(f"{ref} can't be read: {why}")) for ref in refs}
        found: dict[ItemRef, ItemFacts | Unread] = {}
        for alias, ref in aliases.items():
            node = data.get(alias)
            if alias in own:
                found[ref] = Unread(ref, words(f"{ref} can't be read: {json.dumps(own[alias])[:200]}"))
            elif not isinstance(node, dict):
                found[ref] = Unread(ref, f"{ref} can't be read: GitHub has no such issue or pull request")
            else:
                try:
                    found[ref] = self._facts(ref, node)
                except ShipmillError as error:
                    found[ref] = Unread(ref, words(str(error)))
        return found

    def _node(self, ref: ItemRef, query: str) -> dict[str, Any] | None:
        """The item an answer to query holds, issueOrPullRequest; None for one GitHub doesn't have"""
        owner, _, name = ref.repo.partition("/")
        answer = self._graphql(query, {"owner": owner, "name": name})
        errors = answer.get("errors")
        if errors:
            raise ShipmillError(f"{ref} can't be read: {json.dumps(errors)[:200]}")
        node = ((answer.get("data") or {}).get("repository") or {}).get("issueOrPullRequest")
        return node if isinstance(node, dict) else None


# S-161-28: the default branch's commit and the blob SHA of each direction file, in one read:
# docs/product.md and the Markdown files under docs/product/, two levels down
DIRECTION_TREE = (
    "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {"
    ' commit: object(expression: "HEAD") { oid }'
    ' direction: object(expression: "HEAD:docs/product.md") { oid }'
    ' sections: object(expression: "HEAD:docs/product") { ... on Tree { entries { path type oid'
    " object { ... on Tree { entries { path type oid } } } } } } } }"
)
DIRECTION_TEXT = (
    "query($owner: String!, $name: String!, $at: String!) { repository(owner: $owner, name: $name) {"
    " object(expression: $at) { ... on Blob { text isBinary } } } }"
)


class GitHubDirection:
    """S-161-28: model.DirectionReads through GitHub's GraphQL API: one tree read of the default branch,
    and a file's text at that read's commit"""

    def __init__(self, graphql: item_list.GraphQL) -> None:
        self._graphql = graphql

    def _repository(self, repo: str, query: str, variables: Mapping[str, str], what: str) -> dict[str, Any]:
        owner, _, name = repo.partition("/")
        answer = self._graphql(query, {"owner": owner, "name": name, **variables})
        if answer.get("errors"):
            raise ShipmillError(f"{repo}'s {what} can't be read: {json.dumps(answer['errors'])[:200]}")
        found = (answer.get("data") or {}).get("repository")
        if not isinstance(found, dict):
            raise ShipmillError(f"{repo}'s {what} can't be read: GitHub gave no repository")
        return found

    def tree(self, repo: str) -> DirectionTree:
        found = self._repository(repo, DIRECTION_TREE, {}, "direction tree")
        commit = (found.get("commit") or {}).get("oid")
        if not isinstance(commit, str) or not commit:
            raise ShipmillError(f"{repo}'s direction tree can't be read: its default branch names no commit")
        shas: dict[str, str] = {}
        direction = found.get("direction")
        if isinstance(direction, dict):
            shas["docs/product.md"] = str(direction["oid"])
        entries = list((found.get("sections") or {}).get("entries") or [])
        while entries:
            entry = entries.pop(0)
            if entry.get("type") == "tree":
                entries += list((entry.get("object") or {}).get("entries") or [])
            elif entry.get("type") == "blob" and str(entry.get("path", "")).endswith(".md"):
                shas[str(entry["path"])] = str(entry["oid"])
        return DirectionTree(commit, shas)

    def text(self, repo: str, commit: str, path: str) -> str | None:
        found = self._repository(repo, DIRECTION_TEXT, {"at": f"{commit}:{path}"}, path)
        blob = found.get("object")
        if blob is None:
            return None
        if not isinstance(blob, dict) or blob.get("isBinary") or not isinstance(blob.get("text"), str):
            raise ShipmillError(f"{repo}:{path} can't be read: GitHub gave no text for it")
        return str(blob["text"])
