"""`domain.items.pool_hub` on GitHub: the reads through each repo's own token, and the writes through one
`Writer`"""

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Commented, Created, ItemClosed, Rewritten
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_rules import WorkReads
from shipmill.domain.items.listing import Listing
from shipmill.domain.items.pool_item import Pool, PoolItem
from shipmill.domain.items.pool_record import PoolRecord
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_list
from shipmill.forge.move_hub import MoveHub
from shipmill.forge.plan_reads import read_plan_state
from shipmill.forge.pool_reads import Meter, author, read_full, read_record, self_found_facts
from shipmill.forge.relation import Reach, Relations
from shipmill.forge.work_reads import LiveWork
from shipmill.forge.write_answers import item_closed
from shipmill.forge.writer import Writer
from shipmill.policy.agents import ProductConfig

type Read = Callable[[str, Mapping[str, str | int]], dict[str, Any]]
"""A repo's GraphQL: a query and its variables to GitHub's answer"""

LINKS = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      timelineItems(itemTypes: [BLOCKED_BY_ADDED_EVENT], last: 100) {
        nodes { ... on BlockedByAddedEvent {
          actor { login __typename } blockingIssue { number repository { nameWithOwner } }
        } }
      }
    }
  }
}"""


class PoolReader:
    """The pool's reads: `readers` gives each repo's GraphQL by its name, the home's first"""

    def __init__(self, readers: Mapping[str, Read], say: Callable[[str], object]) -> None:
        self._meters = {repo: Meter(graphql) for repo, graphql in readers.items()}
        self._home = next(iter(readers))
        self._read = readers[self._home]
        self._say = say

    @classmethod
    def of(cls, writer: Writer, product: ProductConfig | None, say: Callable[[str], object]) -> PoolReader:
        """The reads of the writer's repo and, given a product, of each repo it lists, by the App's token
        over them (S-145-17)"""
        readers: dict[str, Read] = {writer.repo: writer.graphql}
        if product is not None:
            for repo in product.repos:
                listed = product.coordinated(repo, writer.command)
                readers[repo] = writer.over(repo, listed, writer.repo).graphql
        return cls(readers, say)

    def record(self) -> PoolRecord:
        return read_record(self._home, self._meters[self._home])

    def listings(self, record: PoolRecord) -> Mapping[str, Listing]:
        return {repo: item_list.read(repo, meter) for repo, meter in self._meters.items()}

    def pool(self, record: PoolRecord) -> Pool:
        home = self._home.lower()
        items: dict[ItemRef, PoolItem] = {}
        partial = False
        for repo, meter in self._meters.items():
            found, cut = read_full(repo, meter)
            partial = partial or cut
            items |= {i.ref: i for i in found if not (i.ref.repo == home and i.ref.number == record.number)}
        return Pool(home, items, partial)

    def self_found(self, items: Sequence[PoolItem], bot: str) -> Mapping[ItemRef, ItemFacts]:
        return self_found_facts(self._meters[self._home], self._home, items, bot)

    def work(self) -> WorkReads:
        return LiveWork(self._read, read_plan_state, self._say)

    @property
    def points(self) -> int:
        return sum(meter.points for meter in self._meters.values())

    @property
    def calls(self) -> int:
        return sum(meter.calls for meter in self._meters.values())


class PoolWriter(Relations):
    """The pool's writes, a member's link among them"""

    def __init__(self, writer: Writer) -> None:
        super().__init__(Reach(writer))
        self._labels = MoveHub(writer)
        self.rest_calls = 0

    # -- the record's calls, counted for the spend ---------------------------------------------------

    def comment(self, ref: ItemRef, body: str) -> Commented:
        self.rest_calls += 1
        return super().comment(ref, body)

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> Created:
        self.rest_calls += 1
        return super().create_issue(title, body, labels)

    def rewrite(self, ref: ItemRef, body: str) -> Rewritten:
        self.rest_calls += 1
        return super().rewrite(ref, body)

    def has_label(self, name: str) -> bool:
        self.rest_calls += 1
        return self._labels.has_label(name)

    def ensure_label(self, name: str) -> None:
        self.rest_calls += 1
        self._labels.ensure_label(name)

    # -- who made a write that is there --------------------------------------------------------------

    def closed(self, ref: ItemRef) -> ItemClosed | None:
        route = f"repos/{ref.repo}/issues/{ref.number}"
        try:
            answer = json.loads(self._writer.read("api", route))
        except json.JSONDecodeError:
            raise ShipmillError(f"gh api {route} answered no JSON, so {ref} can't be read") from None
        if answer.get("state") == "open":
            return None
        return item_closed(ref, answer, f"gh api {route}")

    def linked_by(self, item: ItemRef, blocker: ItemRef) -> str | None:
        owner, _, name = item.repo.partition("/")
        answer = self._writer.graphql(LINKS, {"owner": owner, "name": name, "number": item.number})
        if answer.get("errors"):
            raise ShipmillError(f"who linked {item} can't be read: {json.dumps(answer['errors'])[:200]}")
        issue: dict[str, Any] = item_list.repository(answer).get("issue") or {}
        for event in reversed((issue.get("timelineItems") or {}).get("nodes") or []):
            on = event.get("blockingIssue")
            if on is not None and ItemRef(on["repository"]["nameWithOwner"], on["number"]) == blocker:
                return author(event.get("actor"))
        return None
