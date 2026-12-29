"""Spec 041, #715: chains.py show marks a cycle; link
refuses a link that would close a cycle, before any write"""

import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from . import chains_out
from .test_chains_show import GATED, shown
from .test_chains_show import Forge as ShowForge
from .test_chains_show import show as run_show

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts"


@pytest.fixture(scope="module")
def ch() -> ModuleType:
    return chains_out


@pytest.fixture
def forge(ch: ModuleType) -> ShowForge:
    return ShowForge(ch)


def text(ch: ModuleType, forge: ShowForge, capsys: pytest.CaptureFixture[str], *refs: str) -> tuple[int, list[str]]:
    code = run_show(ch, forge, *refs)
    return code, capsys.readouterr().out.splitlines()


def loop_of_three(forge: ShowForge) -> None:
    """o/r#1 and o/r#2 hold each other, o/r#3 is on the longer loop through both, and o/r#4
    waits on the cycle without being on it"""
    forge.issue("o/r#1", depends=["#2"])
    forge.issue("o/r#2", depends=["#1", "#3"])
    forge.issue("o/r#3", depends=["#1"])
    forge.issue("o/r#4", depends=["#3"])
    forge.configs = {"o/r": GATED}


def test_s041_7_show_prints_cycle_with_the_shortest_loop_from_its_least_reference(
    ch: ModuleType, forge: ShowForge, capsys: pytest.CaptureFixture[str]
) -> None:
    loop_of_three(forge)
    code, lines = text(ch, forge, capsys, "o/r#4")
    assert lines == [
        "o/r#4  title of o/r#4  agent  BLOCKED (o/r#3)",  # waits on the cycle, not on it
        "o/r#3  title of o/r#3  agent  CYCLE (o/r#1 -> o/r#2 -> o/r#3 -> o/r#1)",
        "o/r#1  title of o/r#1  agent  CYCLE (o/r#1 -> o/r#2 -> o/r#1)",
        "o/r#2  title of o/r#2  agent  CYCLE (o/r#1 -> o/r#2 -> o/r#1)",
    ]
    assert code == 1  # no NO_GATE row: the cycle alone
    assert forge.read == []  # no READY row, so no config read


def test_s041_7_a_tie_goes_to_the_least_sequence_and_any_kind_of_hold_counts(
    ch: ModuleType, forge: ShowForge, capsys: pytest.CaptureFixture[str]
) -> None:
    # B/x#5 is on two loops of two: through its sub-issue B/x#3 and through B/x#2, which a
    # native relation says it is blocked by; and on one through a/y#7, the least reference
    # with case ignored
    forge.issue("B/x#5", children=["B/x#3"], blocked_by=["B/x#2"])
    forge.issue("B/x#3", depends=["B/x#5"])
    forge.issue("B/x#2", blocked_by=["B/x#5"])
    forge.issue("a/y#7", depends=["B/x#5"])
    forge.items[("b", "x", 5)]["depends"] = ["a/y#7"]
    code, rows = shown(ch, forge, capsys, "B/x#5")
    cycles = {r["ref"]: r["cycle"] for r in rows}
    assert cycles["B/x#5"] == ["a/y#7", "B/x#5", "a/y#7"]  # a/y#7 sorts before B/x#2
    assert cycles["B/x#3"] == ["B/x#3", "B/x#5", "B/x#3"]
    assert cycles["B/x#2"] == ["B/x#2", "B/x#5", "B/x#2"]
    assert cycles["a/y#7"] == ["a/y#7", "B/x#5", "a/y#7"]
    assert code == 1
    # the same rows, whichever item the walk starts from
    forge.asked.clear()
    assert {r["ref"]: r["cycle"] for r in shown(ch, forge, capsys, "B/x#3")[1]} == cycles


def test_s041_7_the_loop_search_is_deterministic(ch: ModuleType) -> None:
    a, b, c, d = ("o", "r", 1), ("o", "r", 2), ("o", "r", 3), ("o", "r", 4)
    # d is on d->b->d and d->c->d (both of two) and on d->a->b->d: the least of the shortest
    graph = {d: [c, b, a], a: [b], b: [d], c: [d]}
    assert ch.shortest_loop(graph, d) == [b, d]
    assert ch.shortest_loop(graph, a) == [a, b, d]
    assert ch.shortest_loop({a: [b], b: []}, a) is None
    assert ch.shortest_loop({a: [a]}, a) == [a]


def test_s041_7_the_loop_search_stays_fast_on_a_dense_backlog() -> None:
    # 100 issues in ten layers of ten, each holding every issue of the next layer and the
    # last the first: 10**10 shortest loops through each, which enumerating them never
    # finished, while triage_state.py's cycles reads every open issue each gate tick. A child
    # process with a timeout fails here instead of hanging the suite
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); from shipmill.domain.items import item_rules as t; "
        "g = {('o', 'r', 1 + 10 * d + i): [('o', 'r', 1 + 10 * ((d + 1) % 10) + j) for j in range(10)] "
        "for d in range(10) for i in range(10)}; "
        "print([r[2] for r in t.shortest_loop(g, ('o', 'r', 100))], len([k for k in g if t.shortest_loop(g, k)]))"
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-c", code, str(SCRIPTS)], capture_output=True, text=True, timeout=30, check=True
    )
    assert proc.stdout.strip() == "[1, 11, 21, 31, 41, 51, 61, 71, 81, 100] 100"


def test_s041_8_show_json_gives_the_cycle_and_null_for_every_other_row(
    ch: ModuleType, forge: ShowForge, capsys: pytest.CaptureFixture[str]
) -> None:
    loop_of_three(forge)
    forge.issue("o/r#5", state="CLOSED", reason="COMPLETED")
    forge.items[("o", "r", 4)]["depends"] = ["#3", "#5"]
    code, rows = shown(ch, forge, capsys, "o/r#4")
    assert [(r["ref"], r["state"], r["cycle"], r["holds"]) for r in rows] == [
        ("o/r#4", "BLOCKED", None, ["o/r#3"]),
        ("o/r#3", "CYCLE", ["o/r#1", "o/r#2", "o/r#3", "o/r#1"], ["o/r#1"]),
        ("o/r#5", "CLOSED", None, []),
        ("o/r#1", "CYCLE", ["o/r#1", "o/r#2", "o/r#1"], ["o/r#2"]),
        ("o/r#2", "CYCLE", ["o/r#1", "o/r#2", "o/r#1"], ["o/r#1", "o/r#3"]),
    ]
    assert all(r["gate"] is None for r in rows)
    assert code == 1


def test_s041_8_rows_off_a_cycle_keep_their_output_with_the_two_new_keys(
    ch: ModuleType, forge: ShowForge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.issue("o/r#1", depends=["#2"])
    forge.issue("o/r#2")
    forge.configs = {"o/r": GATED}
    code, rows = shown(ch, forge, capsys, "o/r#1")
    impact = {"held", "held_direct", "milestones", "waiting_for", "idle_days"}  # spec 086's, tested there
    assert {k: v for k, v in rows[0].items() if k not in impact} == {
        "ref": "o/r#1",
        "title": "title of o/r#1",
        "executor": "agent",
        "state": "BLOCKED",
        "holds": ["o/r#2"],
        "waits_on": ["o/r#2"],
        "waited_on_by": [],
        "gate": None,
        "cycle": None,
        "kind": "issue",  # S-153-6: spec 153's two keys
        "trusted": True,
    }
    assert code == 0
    assert text(ch, forge, capsys, "o/r#1")[1] == [
        "o/r#1  title of o/r#1  agent  BLOCKED (o/r#2)",
        "o/r#2  title of o/r#2  agent  READY",
    ]


@pytest.mark.parametrize("through", ["closed", "untrusted", "unreadable"])
def test_s041_9_a_loop_through_a_closed_untrusted_or_unreadable_item_is_no_cycle(
    ch: ModuleType, forge: ShowForge, capsys: pytest.CaptureFixture[str], through: str
) -> None:
    # o/r#1 -> o/r#3 -> the item -> o/r#1, the item closed, by an outsider, or not there
    forge.issue("o/r#1", depends=["#3"])
    if through == "closed":
        forge.issue("o/r#3", depends=["#2"])
        forge.issue("o/r#2", state="CLOSED", reason="COMPLETED", depends=["#1"])
    elif through == "untrusted":
        forge.issue("o/r#3", depends=["#2"])
        forge.issue("o/r#2", author=("mallory", "NONE"), depends=["#1"])
    else:
        forge.issue("o/r#3", depends=["x/gone#2"])  # no such issue: nothing of it is read
    forge.configs = {"o/r": GATED}
    forge.writer = ("app[bot]", "Bot", "NONE")  # the App posts the waits-on comments
    code, rows = shown(ch, forge, capsys, "o/r#1", "--trusted-only", "--bot-login", "app[bot]")
    assert [r["state"] for r in rows if r["state"] == "CYCLE"] == []
    assert all(r["cycle"] is None for r in rows)
    assert {r["ref"]: r["state"] for r in rows}["o/r#1"] == "BLOCKED"
    assert code == 0
    if through == "untrusted":  # read without --trusted-only, the same loop is a cycle
        code, rows = shown(ch, forge, capsys, "o/r#1")
        assert {r["ref"]: r["state"] for r in rows} == {"o/r#1": "CYCLE", "o/r#3": "CYCLE", "o/r#2": "CYCLE"}
        assert code == 1


# -- link ----------------------------------------------------------------------------------
