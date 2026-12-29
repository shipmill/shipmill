"""#3192: one `items show N` derives each item once. N's reading, detail and verdict key come
from the graph pass's derivation rather than one of N's drill of their own, and an issue's start
record reads its derivation's reading rather than asking the rule again"""

import datetime as dt
from collections import Counter
from collections.abc import Mapping

from shipmill.commands.item_read import start_of
from shipmill.domain.items import graph, item_rules
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.state import PullRow, Triaged
from shipmill.domain.items.walk import GateRecord
from shipmill.domain.reference import ItemRef
from shipmill.ops import item_answer
from shipmill.store.answers import ANSWER_AGE
from shipmill.store.cache import Cache

from . import triage_rules
from .test_s158_item_cache import ref
from .test_s158_items_show import BLOCKER, DAY, ISSUE, NOW, PULL
from .test_s158_items_show import cache as cache  # noqa: F401  (a fixture)
from .test_s158_items_show import clock as clock  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)


class Counting(item_rules.TriageRules):
    """The triage rules, counting each item's rule calls"""

    def __init__(self) -> None:
        super().__init__(item_rules.Setup(bot_login="shipmill-demo[bot]"), triage_rules.Answers(None, None, ()), DAY)
        self.calls: Counter[ItemRef] = Counter()

    def read_issue(
        self,
        facts: ItemFacts,
        known: Mapping[ItemRef, ItemFacts],
        now: dt.datetime,
        reader: item_rules.Reader,
    ) -> Triaged:
        self.calls[facts.ref] += 1
        return super().read_issue(facts, known, now, reader)

    def pull(self, facts: ItemFacts, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> PullRow:
        self.calls[facts.ref] += 1
        return super().pull(facts, known, now)


def shown(cache: Cache, number: int, rules: Counting) -> graph.ItemGraph:
    return item_answer.answer(
        cache,
        ref(number),
        GateRecord(),
        rules,
        NOW,
        DAY,
        start_of=start_of(rules),
        listed=cache.refresh,
        later=ANSWER_AGE,
        open_age=DAY,
    )


def test_3192_items_show_n_derives_each_item_once(cache: Cache) -> None:
    for number in (ISSUE, BLOCKER, PULL):
        rules = Counting()
        found = shown(cache, number, rules)
        assert found.nodes[found.root].open
        assert {ref(ISSUE), ref(BLOCKER), ref(PULL)} <= set(rules.calls)
        assert {r: c for r, c in rules.calls.items() if c != 1} == {}, number
