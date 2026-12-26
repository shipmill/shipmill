"""Spec 146: one domain model module, `shipmill.model`, with the one `Holder`, the open item record
and the rules that fill its holder and chain; the modules that built them before declare none.
`queue --json`'s and `status --summary`'s reads of it (S-146-5, S-146-6) went with those
commands (#3048, D-205)"""

import ast
import itertools
from pathlib import Path

from shipmill import model
from shipmill.model import PRECEDENCE, Condition, Holder, Who, carrier, own_holder, placed

SRC = Path(model.__file__).parent
MOVED = {"Holder", "Step", "Kind", "Who", "Condition", "ItemRef", "Waiter", "Item"}
FORMER = (
    "triage_states",
    "domain/gate/item_status",
    "domain/items/item_links",
)  # status_summary went with #3048, item_records with spec 173
# S-146-1: item_links.Step is the hand-off's sentence (S-088-13, inventory 2.4), another concept
OTHER_CONCEPT = {("domain/items/item_links", "Step")}
READERS = {"item_status", "item_links", "status_summary", "status", "walk", "gate"}
FOLDED_ORDER = (Holder.ATTENTION, Holder.MAINTAINER, Holder.AGENT, Holder.NOBODY)  # spec 091's four


def tree(name: str) -> ast.Module:
    return ast.parse((SRC / f"{name}.py").read_text(encoding="utf-8"))


def test_s146_1_model_declares_the_concepts_and_no_former_module_does() -> None:
    declared = {n.name for n in tree("model").body if isinstance(n, ast.ClassDef)}
    # spec 166: a concept lifted into domain/ (ItemRef, with the marker codec) model imports back
    declared |= {
        a.name
        for n in tree("model").body
        if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("shipmill.domain.")
        for a in n.names
    }
    assert declared >= MOVED
    for name in FORMER:
        body = tree(name).body
        classes = {n.name for n in body if isinstance(n, ast.ClassDef)} - {c for m, c in OTHER_CONCEPT if m == name}
        assert not classes & MOVED, (name, classes & MOVED)
        bound = {t.id for n in body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        assert not bound & (MOVED | {"FOLD", "PRECEDENCE"}), (name, bound)
        aliased = {
            a.name
            for n in ast.walk(tree(name))
            if isinstance(n, ast.ImportFrom)
            for a in n.names
            if a.asname is not None and a.name in MOVED | {"FOLD", "PRECEDENCE"}
        }
        assert not aliased, (name, aliased)


def test_s146_1_model_imports_none_of_its_readers() -> None:
    imported: set[str] = set()
    for n in ast.walk(tree("model")):
        if isinstance(n, ast.ImportFrom) and n.module is not None:
            imported.add(n.module.removeprefix("shipmill."))
            if n.module == "shipmill":
                imported |= {a.name for a in n.names}
        elif isinstance(n, ast.Import):
            imported |= {a.name.removeprefix("shipmill.") for a in n.names}
    assert not imported & READERS, imported & READERS


def test_s146_2_holder_has_seven_values_and_line_folds_to_the_summary_s_four() -> None:
    assert [h.value for h in Holder] == [
        "maintainer",
        "agent",
        "attention",
        "people",
        "elsewhere",
        "postponed",
        "nobody",
    ]
    assert {h: h.line for h in Holder} == {
        Holder.MAINTAINER: Holder.MAINTAINER,
        Holder.AGENT: Holder.AGENT,
        Holder.ATTENTION: Holder.ATTENTION,
        Holder.PEOPLE: Holder.NOBODY,
        Holder.ELSEWHERE: Holder.NOBODY,
        Holder.POSTPONED: Holder.NOBODY,
        Holder.NOBODY: Holder.NOBODY,
    }


def test_s146_3_own_holder_placed_and_carrier_give_holder_link_and_chain_end() -> None:
    asked = Condition("asks", Who.MAINTAINER, "answer", step=model.Step.DECIDE)
    assert own_holder([Condition("ci", Who.EVENT, "checks finish"), asked]) is Holder.MAINTAINER
    assert own_holder([]) is Holder.NOBODY
    # #1 waits on #2, which waits on #3, which the maintainer holds: placed through two links
    own = {1: Holder.NOBODY, 2: Holder.PEOPLE, 3: Holder.MAINTAINER}
    lines = placed(own, {1: (2,), 2: (3,)}, PRECEDENCE)
    assert lines == {1: (Holder.MAINTAINER, 2), 2: (Holder.MAINTAINER, 3), 3: (Holder.MAINTAINER, None)}
    assert (carrier(lines, 1), carrier(lines, 2), carrier(lines, 3)) == (3, 3, 3)
    # a cycle of links: each item on it counts by its own holder alone
    looped = placed({4: Holder.AGENT, 5: Holder.MAINTAINER}, {4: (5,), 5: (4,)}, PRECEDENCE)
    assert looped == {4: (Holder.AGENT, None), 5: (Holder.MAINTAINER, None)}
    assert (carrier(looped, 4), carrier(looped, 5)) == (4, 5)


def test_s146_4_placing_then_line_is_placing_the_folded_holders() -> None:
    numbers = (1, 2, 3)
    pairs = [(a, b) for a in numbers for b in numbers if a != b]
    for edges in itertools.product((False, True), repeat=len(pairs)):
        links: dict[int, tuple[int, ...]] = {}
        for (a, b), on in zip(pairs, edges, strict=True):
            if on:
                links[a] = (*links.get(a, ()), b)
        for held in itertools.product(Holder, repeat=len(numbers)):
            own = dict(zip(numbers, held, strict=True))
            finer = {n: h.line for n, (h, _) in placed(own, links, PRECEDENCE).items()}
            folded = {n: h for n, (h, _) in placed({n: h.line for n, h in own.items()}, links, FOLDED_ORDER).items()}
            assert finer == folded, (own, links)
