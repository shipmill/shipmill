"""Spec 146: one domain model module, `shipmill.model`, with the one `Holder`, the open item record
and the rules that fill its holder and chain; the modules that built them before declare none"""

import ast
import itertools
import json
from pathlib import Path

from shipmill import model, status_summary
from shipmill.item_records import items
from shipmill.model import PRECEDENCE, Condition, Holder, Who, carrier, own_holder, placed
from shipmill.status import Facts, Issue, parse_issues
from shipmill.status_summary import split
from tests.test_one_holder_rule import ROLES, handed
from tests.test_queue_via_and_order import ACT, QUESTION
from tests.test_status_item import NONE
from tests.test_status_picture import REPO, facts
from tests.test_triage_human import run_script
from tests.test_triage_state import first_page

SRC = Path(model.__file__).parent
MOVED = {"Holder", "Step", "Kind", "Who", "Condition", "ItemRef", "Waiter", "Item"}
FORMER = ("triage_states", "item_status", "item_links", "item_records", "status_summary")
# S-146-1: item_links.Step is the hand-off's sentence (S-088-13, inventory 2.4), another concept
OTHER_CONCEPT = {("item_links", "Step")}
READERS = {"item_status", "item_links", "item_records", "status_summary", "status", "walk", "gate"}
FOLDED_ORDER = (Holder.ATTENTION, Holder.MAINTAINER, Holder.AGENT, Holder.NOBODY)  # spec 091's four


def tree(name: str) -> ast.Module:
    return ast.parse((SRC / f"{name}.py").read_text(encoding="utf-8"))


def test_s146_1_model_declares_the_concepts_and_no_former_module_does() -> None:
    declared = {n.name for n in tree("model").body if isinstance(n, ast.ClassDef)}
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
            assert status_summary.resolve({n: h.line for n, h in own.items()}, links) == folded


def assigned(tmp_path: Path, people: tuple[str, ...]) -> tuple[str, tuple[int, ...] | None, tuple[int, ...] | None]:
    """#8, a person's item assigned people: its holder in queue's JSON, and the summary's lines
    holding it"""
    tmp_path.mkdir()
    proc = run_script(tmp_path, first_page([handed(8, people)]), *ROLES)
    assert proc.returncode in (0, 1), proc.stderr
    text = "".join(line + "\n" for line in proc.stdout.splitlines() if '"number": 8' in line)
    found = facts(issues=parse_issues(text), maintainer=())
    queued = json.loads(json.dumps(items(found, lambda _: NONE, None)[8].record()))["holder"]
    summary = split(found, lambda _: NONE, None).issues
    return queued, summary.get(Holder.MAINTAINER), summary.get(Holder.NOBODY)


def test_s146_5_a_persons_item_reads_people_in_queue_and_nobody_in_the_summary(tmp_path: Path) -> None:
    assert assigned(tmp_path / "ana", ("ana",)) == ("people", None, (8,))
    assert assigned(tmp_path / "maria", ("maria",)) == ("maintainer", (8,), None)


def blocked() -> Facts:
    """#12 waits on #13, whose needs-decision question waits on the maintainer"""
    issues = [Issue(12, "BLOCKED", note=f"waits on {REPO}#13:open"), Issue(13, "NEEDS_DECISION")]
    return facts(issues=issues, autonomy=ACT)


def test_s146_6_an_issue_blocked_by_a_question_reads_the_maintainer_via_its_blocker() -> None:
    got = items(blocked(), lambda _: NONE, None)
    found = {n: json.loads(json.dumps(i.record())) for n, i in got.items()}
    assert (found[12]["holder"], found[12]["via"], found[12]["why"]) == ("maintainer", 13, QUESTION)
    assert (found[13]["holder"], found[13]["via"], found[13]["why"]) == ("maintainer", None, QUESTION)
    record = items(blocked(), lambda _: NONE, None)
    lines = {n: (i.holder, i.via) for n, i in record.items()}
    assert carrier(lines, 12) == 13
