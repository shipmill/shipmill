"""#4045: what `items show` says about the item itself. A pull request's `detail.facts.closes`
names the issues its graph's `closes` edges go to, and every state an issue reads names its own
condition, never "its next step" """

import datetime as dt
import json
from collections.abc import Mapping

import pytest

from shipmill import present
from shipmill.domain.gate import start
from shipmill.domain.items.graph import EdgeType
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.state import Triaged, cleared_by
from shipmill.domain.items.triage_states import states
from shipmill.domain.reference import ItemRef
from shipmill.store.cache import Cache

from .test_s158_item_cache import REPO, ref
from .test_s158_items_show import BLOCKER, ISSUE, PULL, S149_3, Rules
from .test_s158_items_show import cache as cache  # noqa: F401  (a fixture)
from .test_s158_items_show import clock as clock  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)
from .test_s161_items_show import answer

NOW = dt.datetime(2027, 1, 2, 12, 0, tzinfo=dt.UTC)
N = ItemRef(REPO, 4040)
FALLBACK = "its next step"


# -- Check 1: for a pull request that closes an issue, no field of the answer says it closes none


def test_4045_a_closing_pull_requests_facts_name_the_issue_its_closes_edge_goes_to(cache: Cache) -> None:
    """#9 closes #11: the graph's `closes` edge from #9 and `detail.facts.closes` say the same"""
    found = answer(cache, PULL)
    edges = [str(e.dst) for e in found.edges if e.src == found.root and e.type is EdgeType.CLOSES]
    assert edges == [str(ref(BLOCKER))]
    facts = found.detail.facts
    assert isinstance(facts, Mapping) and facts["closes"] == edges


def test_4045_an_issues_facts_close_nothing_its_closes_edges_dont_say(cache: Cache) -> None:
    """#11 is closed by #9 and closes nothing: the pull request is a `closes` edge into it, a
    `closed by` line, and `detail.facts.closes` names no issue #11 closes"""
    found = answer(cache, BLOCKER)
    assert [e.src for e in found.edges if e.dst == found.root and e.type is EdgeType.CLOSES] == [ref(PULL)]
    assert not [e for e in found.edges if e.src == found.root and e.type is EdgeType.CLOSES]
    facts = found.detail.facts
    assert isinstance(facts, Mapping) and facts["closes"] == []


# -- Check 3: no answer contains "its next step", and a state with no condition of its own fails a test


@pytest.mark.parametrize("name", sorted(states()))
def test_4045_every_state_names_its_own_condition(name: str) -> None:
    """Each state of the table, read with no note, no walk reason and no start record, names what
    would move it in its take's one entry: words of its own, never the shared fallback"""
    row = states()[name]
    subject = start.IssueTake(N, True, name, row.holder, why=cleared_by(name, None))
    take = start.take(subject, NOW)
    (entry,) = take.because
    assert entry.clears and entry.clears != FALLBACK, name


def test_4045_new_and_triaged_say_different_things() -> None:
    """#4040 (NEW, nobody triaged it) and #4012 (TRIAGED, no condition a read names) shared "its
    next step"; each names its own case now"""
    new = start.take(start.IssueTake(N, True, "NEW", Holder.AGENT), NOW).because[0].clears
    triaged = start.take(start.IssueTake(N, True, "TRIAGED", Holder.NOBODY), NOW).because[0].clears
    assert "triage" in new and new != triaged
    assert "no read names" in triaged


def test_4045_an_issue_with_no_state_names_what_it_lacks() -> None:
    clears = start.take(start.IssueTake(N, True), NOW).because[0].clears
    assert clears and clears != FALLBACK


def test_4045_a_new_issues_answer_never_says_its_next_step(cache: Cache) -> None:
    """The whole answer for an untriaged issue, as `items show --json` prints it"""
    rules = Rules({**S149_3.issues, ISSUE: Triaged("NEW", None, Holder.AGENT)}, S149_3.pulls)
    found = answer(cache, ISSUE, rules)
    missing = [c.missing for c in found.nodes[found.root].conditions]  # #4046: the conditions say it once
    assert missing and FALLBACK not in missing
    assert FALLBACK not in json.dumps(present.json_of(found))
