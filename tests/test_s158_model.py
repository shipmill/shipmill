"""Spec 158: the item cache's model types. `model.ItemFacts` is one item's facts, held by
`model.Item` as `facts`; `model.LinkKind` its relations; `model.Known`, `model.ItemSource` the
read path; `model.derive` the readings from facts, the gate's own state and the clock, with the
reader's own rules"""

import ast
import dataclasses
import datetime as dt
from collections.abc import Mapping
from pathlib import Path

import pytest

import shipmill
from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item as items_item
from shipmill.domain.items import source, walk
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import Item, ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.link import LinkKind
from shipmill.domain.items.state import PullRow, Triaged
from shipmill.domain.items.walk import ClauseHold, GateRecord, Walk, WalkReading
from shipmill.domain.marks import codec, verdicts
from shipmill.domain.reference import GoalRef, ItemRef

from . import source_tree

SRC = Path(shipmill.__file__).parent
ROOT = SRC.parent.parent
REPO = "acme/widget"
NOW = dt.datetime(2026, 12, 15, 12, 0, tzinfo=dt.UTC)
HOUR = dt.timedelta(hours=1)
DAY = dt.timedelta(days=1)

# S-158-30: the facts' record, its relations, the read path's answer, a goal's reference, and the
# types of the markers the facts carry: declared in model.py alone
FACT_TYPES = {
    "ItemFacts",
    "LinkKind",
    "Known",
    "GoalRef",
    "Remark",
    "TextFacts",
    "PullFacts",
}
# Classes of other modules that share one of those names and are another concept
OTHER_CONCEPT = {
    ("watch_facts", "Known"),  # what the gate's change check read already (spec 046), not an item's facts
}


def ref(number: int, repo: str = REPO) -> ItemRef:
    return ItemRef(repo, number)


def facts(number: int, kind: Kind = Kind.ISSUE, **fields: object) -> ItemFacts:
    return ItemFacts(ref(number), kind, **fields)  # type: ignore[arg-type]


def test_s158_30_item_holds_its_facts_and_declares_none_of_their_fields() -> None:
    held = {f.name for f in dataclasses.fields(Item)}
    of_facts = {f.name for f in dataclasses.fields(ItemFacts)}
    assert "facts" in held
    assert not held & of_facts, held & of_facts
    assert of_facts >= {"ref", "kind", "title", "updated_at", "waits_on", "parent"}
    item = Item(facts(7, title="Plans page"), Holder.AGENT, None, None, "", "", None, ())
    assert (item.number, item.kind, item.facts.title) == (7, Kind.ISSUE, "Plans page")


def classes(path: Path) -> set[str]:
    return {n.name for n in source_tree.nodes(path) if isinstance(n, ast.ClassDef)}


def test_s158_30_no_module_but_model_declares_an_items_facts_or_a_marker_type() -> None:
    # spec 166: GoalRef is lifted into domain.reference with the marker codec (build 2), and the facts,
    # their relations and the read path's answer into domain.items.item, link and source (build 3)
    domain = source_tree.SRC / "domain"
    lifted = {
        "GoalRef": domain / "reference.py",
        "LinkKind": domain / "items" / "link.py",
        "Known": domain / "items" / "source.py",
    }
    lifted |= {name: domain / "items" / "item.py" for name in ("ItemFacts", "Remark", "TextFacts", "PullFacts")}
    assert all(name in classes(path) for name, path in lifted.items())
    for path in source_tree.files():
        if path in lifted.values():
            continue
        found = {c for c in classes(path) & FACT_TYPES if (path.stem, c) not in OTHER_CONCEPT}
        assert not found, (path.relative_to(source_tree.SRC), found)


def test_s158_30_no_module_outside_the_cache_imports_a_class_of_it() -> None:
    cache = source_tree.SRC / "store" / "cache.py"
    declared = classes(cache)
    assert "Cache" in declared
    opens = {"commands/items_show.py", "commands/item_read.py"}  # each command that opens the cache itself
    for path in source_tree.files():
        name = path.relative_to(source_tree.SRC).as_posix()
        if path == cache or name in opens or name.startswith("store/"):
            continue
        for node in source_tree.nodes(path):
            if isinstance(node, ast.ImportFrom) and node.module == "shipmill.store.cache":
                assert not {a.name for a in node.names} & declared, name


def imports(path: Path) -> set[str]:
    found: set[str] = set()
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.ImportFrom) and n.module is not None:
            found.add(n.module)
            found |= {f"{n.module}.{a.name}" for a in n.names}
        elif isinstance(n, ast.Import):
            found |= {a.name for a in n.names}
    return found


def test_s158_24_item_source_is_a_protocol_and_the_model_walk_and_gate_import_no_cache() -> None:
    """The gate is what decides a tick, all of `reconcile`; its command wires the cache in"""
    assert source.ItemSource.__mro__[1].__name__ == "Protocol" or getattr(source.ItemSource, "_is_protocol", False)
    decides = [f"reconcile/{path.stem}" for path in sorted((SRC / "reconcile").glob("*.py"))]
    assert "reconcile/tick" in decides
    for name in ("domain/gate/listing", "domain/gate/tick_items", *decides):
        found = imports(SRC / f"{name}.py")
        assert not found & {"sqlite3", "shipmill.store.cache"}, (name, found & {"sqlite3", "shipmill.store.cache"})


def test_s158_25_link_kind_has_exactly_the_four_relations() -> None:
    assert [k.value for k in LinkKind] == ["waits_on", "parent", "child", "closes"]


def test_s158_25_the_inventory_places_the_cache_and_lists_the_facts_and_links() -> None:
    inventory = (ROOT / "docs" / "domain-inventory.md").read_text(encoding="utf-8")
    part1 = inventory.split("## Part 1", 1)[1].split("## Part 2", 1)[0]
    assert "| `domain/items/item.ItemFacts` |" in part1 and "| `domain/items/link.LinkKind` |" in part1
    assert "| `store/cache` | Adapter |" in inventory.split("### Where each module sits", 1)[1]
    assert "`domain/reference.GoalRef`" in part1 and "`item_status.GoalRef`" not in inventory


def test_s158_25_goal_ref_is_the_models_and_refuses_what_is_no_goal() -> None:

    assert "GoalRef" not in classes(SRC / "domain" / "gate" / "item_status.py")
    assert GoalRef.parse("G-3") == GoalRef("G-3", "G-3")  # item_status.parse_item went with status --item (#3048)
    for bad in ("G-0", "g-3", "G-3 ", "N-1"):
        with pytest.raises(ShipmillError):
            GoalRef.parse(bad)


def test_s158_2_facts_refuse_what_is_no_fact_of_github() -> None:
    with pytest.raises(ShipmillError, match="updated_at"):
        facts(1, updated_at="yesterday")
    with pytest.raises(ShipmillError, match="itself"):
        facts(1, waits_on=(ref(1),))
    with pytest.raises(ShipmillError, match="twice"):
        facts(1, waits_on=(ref(2), ItemRef("ACME/widget", 2)))
    with pytest.raises(ShipmillError, match="only a pull request"):
        facts(1, pull=items_item.PullFacts("a" * 40, "main", False, items_item.MergeState.CLEAN))
    with pytest.raises(ShipmillError, match="no GitHub login"):
        Author("not a login", Association.OWNER)
    with pytest.raises(ShipmillError, match="open item has no closed_at"):
        facts(1, closed_at="2026-12-01T00:00:00Z")


# Logins GitHub serves that today's sign-up grammar refuses (#2926): a legacy login's trailing
# hyphen and double hyphen, an Enterprise Managed User's `<handle>_<shortcode>`
SERVED_LOGINS = ("legacy-", "old--name", "jane_acme", "jane_acme[bot]", "a" * 39)


def signed(spot: codec.MarkSpot) -> codec.Marker:
    """The agent pair's marker a text of shipmill's own carries since spec 160 (D-199: without it
    a text before model.LEGACY_CUTOFF is a legacy text, its marks none)"""
    return dataclasses.replace(codec.Marker.of(codec.AGENT_KIND, "acme/widget"), spot=spot)


@pytest.mark.parametrize("login", SERVED_LOGINS)
def test_model_a_login_github_serves_is_an_author_a_decider_and_a_fact(login: str) -> None:
    author = Author(login, Association.MEMBER)
    note = codec.Marker.of("decision-note", "acme/widget", by=login, choice="ship it")
    spot = codec.MarkSpot(2, True, author, NOW)
    remark = items_item.Remark(author, NOW, True, marks=(dataclasses.replace(note, spot=spot), signed(spot)))
    found = facts(1, author=author, comments=(remark,))
    assert found.author == author
    assert found.comments[0].opening is not None and found.comments[0].opening.values == note.values


@pytest.mark.parametrize(
    "login", ["", "two words", "tab\there", "line\n", "nul\x00", "@roman", "acme/widget", "a" * 40]
)
def test_model_what_cant_be_a_login_is_still_refused(login: str) -> None:
    with pytest.raises(ShipmillError, match="no GitHub login"):
        Author(login, Association.MEMBER)
    with pytest.raises(ShipmillError, match="no login"):
        codec.Marker.of("decision-note", "acme/widget", by=login, choice="ship it")


class Rules:
    """A fixture rule set: an issue waits on whoever `holder` names, or once its verdict is
    older than `parked`, goes back to triage; a pull request waits in no row"""

    def __init__(self, holder: Holder, parked: dt.timedelta = 30 * DAY, retry: dt.timedelta = 4 * HOUR) -> None:
        self.holder = holder
        self.parked = parked
        self._retry = retry

    @property
    def retry(self) -> dt.timedelta:
        return self._retry

    def triaged(self, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> Mapping[ItemRef, Triaged]:
        return {r: self.issue(f, now) for r, f in known.items() if f.kind is Kind.ISSUE and f.open}

    def issue(self, facts: ItemFacts, now: dt.datetime) -> Triaged:
        verdict = next((c for c in reversed(facts.comments) if verdicts.of(c.opening) is not None), None)
        said = None if verdict is None else verdicts.of(verdict.opening)
        postponed = said is not None and said.word == "postponed"
        if verdict is not None and postponed and verdict.at + self.parked <= now:
            return Triaged("NEW", "parked past parked_days", Holder.AGENT, "ISSUES_NEW", 6)
        if postponed:
            return Triaged("POSTPONED", None, Holder.POSTPONED)
        return Triaged("TRIAGED", None, self.holder)

    def pull(self, facts: ItemFacts, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> PullRow:
        return PullRow(None, draft=facts.pull is not None and facts.pull.draft)


def readings(found: tuple[tuple[walk.Reading, ...], object]) -> dict[int, walk.Reading]:
    return {r.number: r for r in found[0]}


def test_s158_21_two_rule_sets_derive_their_own_holders_from_the_same_facts() -> None:
    rows = (facts(1, title="one"), facts(2, waits_on=(ref(1),)))
    before = tuple(dataclasses.replace(f) for f in rows)
    mine = readings(walk.derive(rows, GateRecord(), NOW, Rules(Holder.MAINTAINER)))
    theirs = readings(walk.derive(rows, GateRecord(), NOW, Rules(Holder.PEOPLE)))
    assert {n: r.own for n, r in mine.items()} == {1: Holder.MAINTAINER, 2: Holder.MAINTAINER}
    assert {n: r.own for n, r in theirs.items()} == {1: Holder.PEOPLE, 2: Holder.PEOPLE}
    assert rows == before  # no row rewritten
    assert mine[2].item.facts is rows[1]  # the reading holds the facts it read, not a copy


def test_s158_20_what_lapses_with_the_clock_lapses_from_the_same_facts() -> None:
    triager = Author("roman", Association.OWNER)
    said = codec.Marker.of("verdict", "acme/widget", word="postponed")
    spot = codec.MarkSpot(2, True, triager, NOW - 10 * DAY)
    parked = facts(
        1,
        comments=(
            items_item.Remark(
                triager, NOW - 10 * DAY, True, marks=(dataclasses.replace(said, spot=spot), signed(spot))
            ),
        ),
    )
    idle, handed, held = facts(2), facts(3), facts(4)
    veto = facts(5)
    gate = GateRecord(
        at=NOW - HOUR,
        walked={
            ref(2): WalkReading(Walk.IDLE, "idle since ...", Holder.NOBODY, until=NOW + 2 * DAY, session="s2"),
            ref(3): WalkReading(Walk.HANDED, "handed ...", Holder.AGENT, session="s3"),
            ref(4): WalkReading(
                Walk.HELD, "veto: window open", Holder.MAINTAINER, until=NOW + HOUR, clause=ClauseHold(Clause.VETO)
            ),
            ref(5): WalkReading(Walk.CLAIMED, "claimed by gate s5", Holder.AGENT, until=NOW + 3 * HOUR),
        },
        handed={ref(3): NOW - 2 * HOUR},
    )
    rows = (parked, idle, handed, held, veto)
    rules = Rules(Holder.AGENT, parked=30 * DAY, retry=4 * HOUR)
    today = readings(walk.derive(rows, gate, NOW, rules))
    assert today[1].item.state == "POSTPONED" and today[1].own is Holder.POSTPONED
    assert (today[2].walk, today[3].walk, today[4].walk, today[5].walk) == (
        Walk.IDLE,
        Walk.HANDED,
        Walk.HELD,
        Walk.CLAIMED,
    )
    later = readings(walk.derive(rows, gate, NOW + 25 * DAY, rules))
    assert later[1].item.state == "NEW" and later[1].own is Holder.AGENT  # parked past parked_days
    for n in (2, 3, 4, 5):  # an idle past idle_days, a hand past retry, a closing veto window, a claim
        assert later[n].walk is None and "lapsed" in (later[n].reason or ""), later[n]
        assert later[n].own is Holder.AGENT  # the rule's waiting holder, read from the same facts


def test_s158_20_a_waiting_walk_reading_takes_the_rules_holder() -> None:
    gate = GateRecord(at=NOW, walked={ref(1): WalkReading(Walk.WAITING, None, Holder.NOBODY)})
    found = readings(walk.derive((facts(1),), gate, NOW, Rules(Holder.MAINTAINER)))
    assert (found[1].walk, found[1].own) == (Walk.WAITING, Holder.MAINTAINER)


def test_s158_5_derive_reads_only_open_items() -> None:
    closed = facts(1, open=False, closed_at="2026-12-01T00:00:00Z")
    assert readings(walk.derive((closed, facts(2)), GateRecord(), NOW, Rules(Holder.AGENT))).keys() == {2}
    assert Labels() == facts(2).labels
