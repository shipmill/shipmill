"""Spec 161 part 1b: `shipmill items show N` from the item cache, with the start predicate, what
keeps an issue open and its hand-off's step. Spec 162 (D-213) made its answer the item graph: the
tests of spec 161's criteria it amends moved onto spec 162's (S-161-4 onto S-162-10, S-161-24 and
S-161-31 onto S-162-19, S-161-3, S-161-19, S-161-21 and S-161-22's -v onto S-162-16 and S-162-17)"""

import ast
import dataclasses
import datetime as dt
import json
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill import present
from shipmill.commands.items_show import ItemsShown
from shipmill.domain import author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import start as start_rules
from shipmill.domain.gate.start_record import Hold, parse_start
from shipmill.domain.items import graph as items_graph
from shipmill.domain.items import item, item_rules, item_text, label, state
from shipmill.domain.items import walk as items_walk
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.graph import EdgeType, ItemGraph, Node
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.state import PullRow, Triaged
from shipmill.domain.items.walk import GateRecord
from shipmill.domain.marks import codec
from shipmill.domain.reference import ItemRef
from shipmill.forge.app_api import UrllibApi
from shipmill.host.app_key import Openssl
from shipmill.host.git import Git
from shipmill.ops import item_answer
from shipmill.store.answers import ANSWER_AGE
from shipmill.store.cache import Cache, Mode

from . import item_commands, source_tree, threads, triage_rules
from . import test_s158_triage_context as context
from .conftest import at_origin_head
from .test_s158_item_cache import REPO, T0, Clock, Forge, issue, pull, ref
from .test_s158_items_show import BLOCKER, DAY, ISSUE, NOW, PULL, S149_3, Rules
from .test_s158_items_show import cache as cache  # noqa: F401  (a fixture)
from .test_s158_items_show import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_items_show import clock as clock  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)
from .test_s158_triage_rules import GROUPS as TRIAGE_GROUPS
from .test_s158_triage_rules import Group, held_facts, rules, run_read
from .test_triage_state import pull_ref

SRC = Path(item_answer.__file__).parents[1]
CANDIDATE = {"unheld": "NEEDS_PR", "holds": []}
BOT = "shipmill-demo[bot]"
NO_LIMITS = item_answer.Limits()
NO_TICK = GateRecord()


def candidate(derivation: state.Derivation) -> Callable[[ItemFacts], Mapping[str, object] | None]:
    return lambda facts: CANDIDATE if facts.number == ISSUE else None


def never(derivation: state.Derivation) -> Callable[[ItemFacts], None]:
    return lambda facts: None


def only(number: int, record: Mapping[str, object]) -> item_answer.StartOf:
    """The start records that give ``record`` for issue ``number`` alone"""
    return lambda derivation: lambda facts: record if facts.number == number else None


def answer(
    cache: Cache,
    number: int,
    rules: state.Rules = S149_3,
    *,
    start_of: item_answer.StartOf = never,
    limits: item_answer.Limits = NO_LIMITS,
    gate_state: GateRecord = NO_TICK,
    max_age: dt.timedelta = DAY,
    bot_login: str | None = None,
) -> ItemGraph:
    return answered(
        cache,
        number,
        rules,
        start_of=start_of,
        limits=limits,
        gate_state=gate_state,
        max_age=max_age,
        bot_login=bot_login,
    ).graph


def answered(
    cache: Cache,
    number: int,
    rules: state.Rules = S149_3,
    *,
    start_of: item_answer.StartOf = never,
    limits: item_answer.Limits = NO_LIMITS,
    gate_state: GateRecord = NO_TICK,
    max_age: dt.timedelta = DAY,
    bot_login: str | None = None,
) -> item_answer.Answered:
    """N's graph and, beside it, its take, which `claim N --build` reads (spec 162 section 9)"""
    return item_answer.answered(
        cache,
        ref(number),
        gate_state,
        rules,
        NOW,
        max_age,
        start_of=start_of,
        listed=cache.refresh,
        later=ANSWER_AGE,
        open_age=DAY,
        limits=limits,
        bot_login=bot_login,
    )


def run(checkout: Path, forge: Forge, *words: str) -> int:
    return item_commands.main(
        ["items", "show", *words, "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        item_rules=lambda settings, top, repo, cache, fresh: S149_3,
        now=NOW,
    )


def root(found: ItemGraph) -> Node:
    return found.nodes[found.root]


def held(found: item_answer.Answered) -> dict[str, tuple[str, str, str]]:
    """The root's take's entries by clause: who, clears and reason"""
    return {b.clause: (b.who.value, b.clears, b.reason) for b in found.take.because}


def taken(found: item_answer.Answered) -> tuple[str, str]:
    return found.take.answer.value, found.take.action.value


def kept_open(found: ItemGraph) -> dict[ItemRef, Node]:
    """Spec 162 section 1's `conditions`: the `dst` of the root's blocking edges and its direct
    members over `part_of`, each open or unread"""
    ends = [e.dst for e in found.edges if e.src == found.root and e.type.blocking]
    ends += [e.src for e in found.edges if e.dst == found.root and e.type is EdgeType.PART_OF]
    return {r: found.nodes[r] for r in ends if found.nodes[r].open is not False}


def handoff(step: str, login: str, association: author.Association, minute: int = 0) -> item.Remark:
    who = author.Author(login, association, login.endswith("[bot]"))
    at = T0 + dt.timedelta(minutes=minute)
    body = threads.handoff("> go", step=step, repo=REPO)
    parsed = codec.parse(body, who, at, REPO)  # no App set: D-62 reads the marker on its line
    marks = tuple(m for m in parsed if isinstance(m, codec.Marker))
    return item.Remark(who, at, agent=True, marks=marks)


# -- S-161-1, S-161-6, S-161-8: the reads


def test_s161_1_a_warm_cache_lists_n_s_repo_once_under_fresh_and_reads_each_open_item_again(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    """Amended in #3116 (D-211): the list read on every call is --fresh's; amended in #3197
    (D-217, S-161-40): --fresh reads the open set with max_age 0, so each open item again"""
    for n in range(100, 114):  # 14 open pull requests
        forge.put(pull(n))
    assert run(checkout, forge, str(ISSUE)) == 0
    lists = len(forge.list_reads)
    del forge.item_reads[:]
    assert run(checkout, forge, str(ISSUE), "--fresh") == 0
    assert len(forge.list_reads) == lists + 1 and {ref(n) for n in range(100, 114)} <= set(forge.item_reads)
    capsys.readouterr()


def test_s161_1_items_show_runs_no_gate_watch_state_or_pr_gate() -> None:
    tree = ast.parse((SRC / "ops" / "item_answer.py").read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not {"subprocess", "os", "shipmill.gate_main"} & imported


def test_s161_6_a_moved_updated_at_reads_n_again_with_no_fresh(cache: Cache, forge: Forge) -> None:
    answer(cache, ISSUE)
    del forge.item_reads[:]
    forge.put(issue(ISSUE, T0 + dt.timedelta(minutes=2), waits_on=(ref(BLOCKER),), labels=label.Labels.of(["moved"])))
    found = answer(cache, ISSUE)
    assert forge.item_reads == [ref(ISSUE)] and "moved" in str(found.detail.facts)


def test_s161_8_fresh_reads_n_and_its_drill_with_max_age_0(cache: Cache, forge: Forge) -> None:
    answer(cache, ISSUE)
    del forge.item_reads[:]
    found = answer(cache, ISSUE, max_age=dt.timedelta(0))
    assert forge.item_reads == [ref(ISSUE), ref(BLOCKER), ref(PULL)] and found.root == ref(ISSUE)


# -- S-161-3, S-161-19, S-161-21, S-161-22, amended by spec 162: the output is the graph alone


# proves: S-161-3 (amended by S-162-16)
def test_s162_16_json_is_json_of_the_graph_with_its_keys_alone(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(checkout, forge, str(ISSUE), "--json") == 0
    printed = json.loads(capsys.readouterr().out)
    assert list(printed) == ["ok", "command", "root", "as_of", "nodes", "edges", "detail"]
    assert printed["root"] == f"{REPO}#{ISSUE}" and printed["detail"]["own"] == "postponed"
    # S-162-35 (#4046): the who of its one condition, its state's own words, not the chain's placement
    assert printed["nodes"][f"{REPO}#{ISSUE}"]["holder"] == "postponed"
    keys: set[str] = set()

    def walk(value: object) -> None:
        if isinstance(value, dict):
            keys.update(value)
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    walk(printed)
    # S-162-16 as #4046 amends it: a node's own `conditions` is section 9's; spec 161's top-level one stays gone
    assert not keys & {"chain", "blocks", "children", "start", "plans", "projects", "take", "needs"}
    assert "conditions" not in printed and "conditions" not in printed["detail"]


# proves: S-161-3 (amended by S-162-17)
def test_s162_17_text_is_graph_text_of_the_graph(
    checkout: Path, cache: Cache, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    found = answer(cache, ISSUE)
    assert run(checkout, forge, str(ISSUE), "--view", "tree", "--text") == 0
    printed = capsys.readouterr().out
    assert printed == present.render(
        ItemsShown.of(found), present.Format.TEXT
    )  # D-216: no cache line, so nothing differs
    assert printed.startswith(f"{REPO}#{ISSUE} issue BLOCKED postponed ready=no issue 4\n")


def test_s162_17_off_a_terminal_json_both_flags_exit_2_and_v_is_refused(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(checkout, forge, str(ISSUE)) == 0
    assert json.loads(capsys.readouterr().out)["root"] == f"{REPO}#{ISSUE}"  # capsys is no terminal
    assert run(checkout, forge, str(ISSUE), "--json", "--text") == 2
    assert "not allowed with argument" in capsys.readouterr().out
    for words in (("-v",), ("--text", "-v")):
        assert run(checkout, forge, str(ISSUE), *words) == 2
        assert "unrecognized arguments: -v" in capsys.readouterr().out


def test_s161_22_a_terminal_reads_text_unless_json_is_forced() -> None:
    assert present.chosen(as_json=False, as_text=False, tty=True) is present.Format.TEXT
    assert present.chosen(as_json=True, as_text=False, tty=True) is present.Format.JSON
    assert present.chosen(as_json=False, as_text=True, tty=False) is present.Format.TEXT


# -- S-161-4 and S-161-23, amended by spec 162: the start predicate in the root's take


WIP = Rules(
    {
        ISSUE: Triaged("NEEDS_PR", None, Holder.AGENT),
        BLOCKER: Triaged("IN_PROGRESS", f"#{PULL}:open", Holder.NOBODY),
    },
    {PULL: PullRow("NEEDS_DECISION")},
)


@pytest.fixture
def lone(forge: Forge) -> Forge:
    """#4 a build candidate of its own, #11 another issue in progress, #9 its pull request asked"""
    forge.put(issue(ISSUE))
    forge.put(pull(PULL))
    return forge


def test_s162_10_a_candidate_at_the_wip_limit_is_held_by_the_wip_clause(cache: Cache, lone: Forge) -> None:
    found = answered(cache, ISSUE, WIP, start_of=candidate, limits=item_answer.Limits(wip=1))
    assert taken(found) == ("no", "build") and held(found)["wip"][0] == "agent"
    assert "#11" in held(found)["wip"][2]


def test_s162_10_a_candidate_at_the_questions_limit_is_held_by_the_questions_clause(cache: Cache, lone: Forge) -> None:
    found = answered(cache, ISSUE, WIP, start_of=candidate, limits=item_answer.Limits(questions=1))
    assert taken(found) == ("no", "build") and set(held(found)) == {"questions"}
    assert held(found)["questions"][0] == "maintainer"


def test_s162_10_under_the_limits_a_candidate_is_taken_and_a_non_candidate_is_not(cache: Cache, lone: Forge) -> None:
    limits = item_answer.Limits(wip=5, questions=5)
    assert taken(answered(cache, ISSUE, WIP, start_of=candidate, limits=limits)) == ("yes", "build")
    found = answered(cache, ISSUE, WIP, start_of=never, limits=limits)
    assert taken(found) == ("no", "none") and set(held(found)) == {"state"}


# proves: S-161-4 (amended by S-162-10 and S-162-16)
def test_s162_16_the_open_set_is_read_through_the_cache_always(cache: Cache, lone: Forge) -> None:
    """S-161-4's read of the open set for a limited candidate alone, amended by spec 162 section 2
    (D-213): the graph reads it always, through the cache, so the reverse walks have its rows"""
    answer(cache, ISSUE, WIP, start_of=candidate)
    assert ref(BLOCKER) in lone.item_reads  # no wip or questions: the open set is read all the same
    del lone.item_reads[:]
    answer(cache, ISSUE, WIP, start_of=candidate, limits=item_answer.Limits(wip=1))
    assert ref(BLOCKER) not in lone.item_reads  # kept: no read again


def test_s162_10_a_hold_opened_after_the_kept_answers_holds_the_next_call(cache: Cache, lone: Forge) -> None:
    assert taken(answered(cache, ISSUE, WIP, start_of=candidate)) == ("yes", "build")
    lone.put(issue(77, labels=label.Labels.of(["shipmill-hold"])))
    found = answered(cache, ISSUE, WIP, start_of=candidate)
    # who: the holder of #77's own node (spec 162 sections 3 and 9), the holder its state names
    hold_holder = found.graph.nodes[ref(77)].holder
    assert hold_holder is not None
    assert held(found) == {"hold": (hold_holder.value, "#77 closing", "the release hold #77 is open")}
    assert [(e.src, e.dst) for e in found.graph.edges if e.type is EdgeType.HOLD] == [(ref(ISSUE), ref(77))]


def test_s161_23_the_hold_clause_is_start_py_s_own() -> None:
    assert Clause.HOLD.value == "hold" and "hold" in items_walk.DIRECT_CLAUSES


# -- S-161-5 and S-161-7, amended by spec 162: the verdict and the walk in the root's detail


# proves: S-161-5 (amended by S-162-11 and S-162-19)
def test_s162_19_a_pull_request_carries_no_verdict_until_the_gate_judges_its_head(cache: Cache) -> None:
    found = answered(cache, PULL)
    assert found.graph.detail.verdict is None
    assert found.graph.detail.verdict_error == f"not judged at {threads_head()[:7]}: the gate hasn't judged it yet"
    sha7 = threads_head()[:7]
    assert taken(found) == ("unknown", "review")  # no stored verdict at its head: the gate judges it
    assert held(found) == {"verdict": ("agent", f"the gate's run of pr_gate.py at {sha7}", f"not judged at {sha7}")}
    # S-162-28, S-162-35: the item misses a merge verdict at its head, and that is the agent's move
    node = root(found.graph)
    assert [(c.missing, c.who) for c in node.conditions] == [(f"a merge verdict at {sha7}", Holder.AGENT)]
    assert node.holder is Holder.AGENT and node.ready is False


def threads_head() -> str:
    facts = pull(PULL).pull
    assert facts is not None
    return facts.head


# proves: S-161-7 (amended by S-162-19)
def test_s162_19_an_items_detail_names_no_walk_and_its_holder_is_its_conditions(cache: Cache) -> None:
    """S-161-7's walk reading in the detail, amended by #4046 (section 9): the detail names no walk,
    and the holder is its condition's `who`, whatever the gate record holds"""
    found = answer(cache, ISSUE)
    assert not {"walk", "walk_error", "reason", "until", "session", "tier"} & {
        f.name for f in dataclasses.fields(found.detail)
    }
    assert (root(found).holder, found.detail.own) == (Holder.POSTPONED, "postponed")
    assert answer(cache, ISSUE, gate_state=GateRecord(at=T0)) == found


# -- S-161-24, amended by spec 162: what keeps an issue open is the graph's edges, and its step


def test_s162_19_what_keeps_it_open_names_the_open_and_unread_items_and_not_the_closed(
    cache: Cache, forge: Forge
) -> None:
    a, b, closed, broken = 21, 22, 23, 24
    forge.put(issue(a))
    forge.put(issue(b))
    forge.put(issue(closed, open=False))
    forge.put(issue(broken))
    forge.broken.add(ref(broken))
    forge.put(issue(ISSUE, waits_on=(ref(a), ref(b), ref(closed), ref(broken))))
    rules = Rules(
        {
            ISSUE: Triaged("BLOCKED", f"waits on {REPO}#{a}:open", Holder.NOBODY),
            a: Triaged("IN_PROGRESS", None, Holder.AGENT),
            b: Triaged("NEEDS_DECISION", None, Holder.MAINTAINER),
        }
    )
    found = answer(cache, ISSUE, rules)
    kept = kept_open(found)
    assert set(kept) == {ref(a), ref(b), ref(broken)}
    assert (kept[ref(a)].state, kept[ref(a)].holder) == ("IN_PROGRESS", "agent")
    assert (kept[ref(b)].state, kept[ref(b)].holder) == ("NEEDS_DECISION", "maintainer")
    why = kept[ref(broken)].unread
    assert why is not None and "can't be read" in why
    assert found.nodes[ref(closed)].open is False  # the closed blocker is a node, and keeps nothing open


@pytest.mark.parametrize(
    ("login", "association", "step"),
    [("amy", author.Association.OWNER, "run the migration"), ("eve", author.Association.NONE, None)],
)
def test_s161_24_the_step_is_the_newest_trusted_hand_offs(
    login: str, association: author.Association, step: Any
) -> None:
    facts = issue(ISSUE, assignees=("bob",), comments=(handoff("run the migration", login, association),))
    assert item_answer.step_of(facts, BOT) == step


def test_s162_19_the_newest_trusted_hand_off_is_detail_step(cache: Cache, forge: Forge) -> None:
    comments = (
        handoff("old step", "amy", author.Association.OWNER, 0),
        handoff("run the migration", "amy", author.Association.OWNER, 1),
        handoff("untrusted", "eve", author.Association.NONE, 2),
    )
    forge.put(issue(ISSUE, assignees=("bob",), comments=comments))
    assert answer(cache, ISSUE).detail.step == "run the migration"


# -- S-161-16, amended by spec 162: one path to the answer, and start.py's take alone


def test_s162_9_items_show_answers_through_item_answer_and_the_runner_prints() -> None:
    """S-162-9, S-169-16: the command answers through `ops.item_answer` alone and prints nothing"""
    tree = ast.parse((SRC / "commands" / "items_show.py").read_text(encoding="utf-8"))
    (found,) = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "read"]
    called = {n.func.id for n in ast.walk(found) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert {"answer", "goal_graph", "shown"} <= called and "print" not in called
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert "shipmill.ops.item_answer" in imported and "shipmill.present" not in imported


def test_s162_9_only_start_py_builds_a_start_hold() -> None:
    """No module but start.py builds a `start.Held` (milestones.py's own Held is a milestone's)"""
    builders = []
    for path in source_tree.files():
        if path == Path(start_rules.__file__):
            continue
        walked = source_tree.nodes(path)
        imported = any(
            isinstance(n, ast.ImportFrom)
            and n.module == start_rules.__name__
            and any(a.name == "Held" for a in n.names)
            for n in walked
        )
        for node in walked:
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute) and func.attr == "Held" and getattr(func.value, "id", "") == "start"
            ) or (imported and isinstance(func, ast.Name) and func.id == "Held"):
                builders.append(path.name)
    assert builders == []


# -- part 1a review notes F-5 to F-8: the answer's fields and the presenter


def test_s162_16_the_graph_refuses_a_field_of_the_wrong_type(cache: Cache) -> None:
    found = answer(cache, ISSUE)
    for name, wrong in (("root", 3), ("edges", [1]), ("as_of", "2026-12-15"), ("detail", {}), ("cache", None)):
        with pytest.raises((ValueError, TypeError, ShipmillError)):
            dataclasses.replace(found, **{name: wrong})  # type: ignore[arg-type]


def test_s162_16_a_close_time_is_a_moment_printed_as_iso(cache: Cache) -> None:
    """#4046: the detail's `until` went with the gate's walk reading; a closed item's `at` is a
    moment printed as ISO in its place"""
    found = answer(cache, ISSUE)
    shown = items_graph.ClosedShown(items_graph.Outcome.COMPLETED, T0, None)
    found = dataclasses.replace(found, detail=dataclasses.replace(found.detail, closed=shown))
    assert present.json_of(found)["detail"]["closed"]["at"] == "2026-12-15T09:00:00+00:00"  # type: ignore[index]


def test_s161_21_a_title_s_control_characters_print_escaped() -> None:
    assert present.shown("a\nb\x1b[31mc\x7f") == "a\\nb\\u001b[31mc\\u007f"


def test_s161_21_a_list_whose_item_holds_a_comma_prints_as_json() -> None:
    assert present.shown(["#3", "#5"]) == "#3, #5"
    assert present.shown(["x, y", "z"]) == '["x, y", "z"]'


def test_s161_19_plain_refuses_a_set_a_non_str_key_and_nan() -> None:
    with pytest.raises(TypeError):
        present.plain(frozenset({1}))
    with pytest.raises(TypeError):
        present.plain({1: "a"})
    with pytest.raises(ValueError):
        json.dumps(present.plain(float("nan")), allow_nan=False)


def test_s161_1_n_s_repo_is_listed_first_and_the_drill_lists_other_repos_by_the_kept_age(
    forge: Forge, cache: Cache
) -> None:
    calls: list[dt.timedelta | None] = []

    class Spy:
        def read(self, refs: Any, *, max_age: dt.timedelta, list_age: dt.timedelta | None = None) -> Any:
            calls.append(list_age)
            return cache.read(refs, max_age=max_age, list_age=list_age)

        def __getattr__(self, name: str) -> Any:
            return getattr(cache, name)

    item_answer.answer(
        Spy(),
        ref(ISSUE),
        NO_TICK,
        S149_3,
        NOW,
        DAY,
        start_of=never,
        listed=cache.refresh,
        later=ANSWER_AGE,
        open_age=DAY,
    )
    assert forge.list_reads == [REPO] and set(calls) == {ANSWER_AGE}  # one list read, by listed


# -- the review of #3056: F-2 to F-5, F-11, F-12 and the stack clause


def test_s162_10_under_fresh_a_hold_opened_since_still_holds(cache: Cache, lone: Forge) -> None:
    """F-2: --fresh (max_age 0) reads no list in the cache's read, and the hold is still read live"""
    lone.put(issue(77, labels=label.Labels.of(["shipmill-hold"])))
    found = answered(cache, ISSUE, WIP, start_of=candidate, max_age=dt.timedelta(0))
    assert set(held(found)) == {"hold"}


def test_s162_10_a_read_only_cache_still_lists_n_s_repo(tmp_path: Path, lone: Forge, clock: Clock) -> None:
    """F-2, F-14: a cache that opens read-only (a rollback-journal cache, as on a network file
    system, in a folder not writable) still list-reads N's repo, so an open hold holds"""
    folder = tmp_path / "ro"
    network = f"fileserver:/x on {tmp_path.resolve()} (nfs, nodev)\n/dev/disk3s5 on / (apfs, local)\n"
    Cache(folder, lone, clock, listed_mounts=network).close()
    folder.chmod(0o500)
    try:
        cache = Cache(folder, lone, clock, listed_mounts=network)
        assert cache.mode is Mode.READ_ONLY
        lists = len(lone.list_reads)
        lone.put(issue(77, labels=label.Labels.of(["shipmill-hold"])))
        assert set(held(answered(cache, ISSUE, WIP, start_of=candidate))) == {"hold"}
        assert len(lone.list_reads) == lists + 1
        cache.close()
    finally:
        folder.chmod(0o700)


def test_s161_1_a_failed_list_read_of_n_s_repo_fails_the_answer(cache: Cache) -> None:
    from .test_s158_items_show import Unlisted

    with pytest.raises(ShipmillError, match="acme/widget#4 can't be read: the list read of acme/widget failed"):
        item_answer.answer(
            cache,
            ref(ISSUE),
            NO_TICK,
            S149_3,
            NOW,
            DAY,
            start_of=never,
            listed=Unlisted(REPO).listing,
            later=ANSWER_AGE,
            open_age=DAY,
        )


def test_s161_23_the_land_levels_hold_read_is_live(checkout: Path, cache: Cache) -> None:
    """F-3, spec 161 section 3: the land level's hold read serves no kept answer; amended in
    #3116 (D-211): under --fresh"""
    (checkout / ".github").mkdir()
    (checkout / ".github" / "shipmill.toml").write_text(
        'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/t"\n\n[autonomy]\nland = "act"\n', encoding="utf-8"
    )
    at_origin_head(checkout)
    cmd = ["gh", "issue", "list", "-R", REPO, "--label", "shipmill-hold", "--state", "open", "--json", "number"]
    cache.keep_answer(json.dumps({"command": cmd}), json.dumps({"stdout": "[]", "stderr": ""}), NOW)
    asked: list[list[str]] = []

    def held_3(found: list[str]) -> subprocess.CompletedProcess[str]:
        asked.append(found)
        return subprocess.CompletedProcess(found, 0, '[{"number": 3}]', "")

    rules_of = item_commands.rules_on(lambda: "maint", "", Openssl(), UrllibApi(), checkout, execute=held_3)
    assert rules_of(checkout, REPO, cache, True).land == "propose"  # type: ignore[attr-defined]
    assert asked == [cmd]


def test_s162_10_an_issue_waiting_on_the_maintainer_counts_toward_questions(cache: Cache, lone: Forge) -> None:
    """F-4: an issue's NEEDS_DECISION is its state, with no row"""
    lone.put(issue(30))
    rules = Rules({**WIP.issues, 30: Triaged("NEEDS_DECISION", None, Holder.MAINTAINER)}, {})
    found = answered(cache, ISSUE, rules, start_of=candidate, limits=item_answer.Limits(questions=1))
    assert "1 item(s) wait on your answer" in held(found)["questions"][2]  # #30 alone: no pull row asks


def test_s161_4_fresh_reads_the_open_set_within_cache_days(cache: Cache, lone: Forge) -> None:
    """F-5: --fresh reads N and its drill again, the open set within cache_days"""
    for n in (31, 32):
        lone.put(issue(n))
    limits = item_answer.Limits(wip=5)
    answer(cache, ISSUE, WIP, start_of=candidate, limits=limits)
    del lone.item_reads[:]
    answer(cache, ISSUE, WIP, start_of=candidate, limits=limits, max_age=dt.timedelta(0))
    assert ref(31) not in lone.item_reads and ref(32) not in lone.item_reads


def test_s161_4_an_unread_open_item_fails_the_start_answer(cache: Cache, lone: Forge) -> None:
    """F-7: the predicate never counts an item it couldn't read as absent"""
    lone.put(issue(33))
    lone.broken.add(ref(33))
    with pytest.raises(ShipmillError, match="can't count the open acme/widget#33"):
        answer(cache, ISSUE, WIP, start_of=candidate, limits=item_answer.Limits(wip=5))


def test_s162_10_a_stack_base_reads_as_stacked_from_the_list_reads_branch(cache: Cache, lone: Forge) -> None:
    """The review's point 4: the list read carries each pull request's head branch and fork, so a
    base whose pull request waits on the maintainer holds by the stack clause, not the blocker;
    its entry is on the base's pull request, over the `stack` edge"""
    lone.put(issue(BLOCKER))
    lone.put(dataclasses.replace(pull(PULL), labels=label.Labels.of(["needs-decision"])))
    base = {"kind": "blocker", "on": f"{REPO}#{BLOCKER}", "state": "open", "until": None, "vetoed": None}
    record = {"unheld": "NEEDS_PR", "holds": [{**base, "pr": f"#{PULL}"}]}
    found = answered(cache, ISSUE, WIP, start_of=only(ISSUE, record))
    assert set(held(found)) == {"stack"}
    assert found.take.because[0].on == ref(PULL)
    assert [e.dst for e in found.graph.edges if e.type is EdgeType.STACK] == [ref(PULL)]
    (condition,) = root(found.graph).conditions  # section 9: said once, on the node at the stack edge's end
    assert (condition.missing, condition.on) == (found.take.because[0].clears, ref(PULL))


def test_s161_21_a_bidi_control_prints_escaped() -> None:
    assert present.shown("a‮b") == "a\\u202eb"


def test_s161_21_separators_and_zero_width_characters_print_escaped() -> None:
    """F-17: U+2028, U+2029, U+200B to U+200D and U+FEFF"""
    assert present.shown("a b c​d‍e﻿f") == "a\\u2028b\\u2029c\\u200bd\\u200de\\ufefff"


# -- the review of #3056's F-9: TriageRules.start gives the triage read's own start record


@pytest.mark.parametrize("name", sorted(TRIAGE_GROUPS))
def test_s161_4_triage_rules_start_gives_the_triage_reads_start_record(tmp_path: Path, name: str) -> None:
    """On each fixture group of spec 158's triage parity, the start record `items show` builds over
    facts is the one the triage read prints for each of its open issues, or None where it prints none"""
    group = TRIAGE_GROUPS[name]
    rows = run_read(tmp_path, group)
    now = dt.datetime.now(dt.UTC)
    found_held = held_facts(group, now, tmp_path / "shipmill")
    known = {f.ref: f for f in found_held}
    rule = rules(group)
    for number, row in rows.items():
        found = rule.start(known[ItemRef("o/r", number)], state.Derivation(known, now, {}))
        assert found == row.get("start"), (number, row.get("start"), found)


def test_s161_4_the_triage_groups_compare_start_records_with_holds() -> None:
    """The parity above is not vacuous: its groups reach start records, some of them held"""
    now = dt.datetime.now(dt.UTC)
    records = []
    for group in TRIAGE_GROUPS.values():
        found_held = held_facts(group, now, None)
        known = {f.ref: f for f in found_held}
        rule = rules(group)
        derived = state.Derivation(known, now, {})
        records += [rule.start(known[ItemRef("o/r", int(n["number"]))], derived) for n in group.nodes]
    found = [r for r in records if r is not None]
    assert found and any(r["holds"] for r in found)


# -- #3058: the wip count and what keeps an issue open as the start rules read them (F-6, F-8)


def test_s162_10_a_persons_issue_in_progress_is_not_agents_work(cache: Cache, lone: Forge) -> None:
    """F-6: as `triage.wip_room` counts (S-130-9), a person's item never counts in progress"""
    lone.put(issue(BLOCKER, closes=(ref(PULL),), labels=label.Labels.of(["human"])))
    found = answered(cache, ISSUE, WIP, start_of=candidate, limits=item_answer.Limits(wip=1))
    assert taken(found) == ("yes", "build")
    lone.put(issue(BLOCKER, T0 + dt.timedelta(minutes=1), closes=(ref(PULL),), labels=label.Labels.of(["role:design"])))
    assert "wip" not in held(answered(cache, ISSUE, WIP, start_of=candidate, limits=item_answer.Limits(wip=1)))


def test_s162_10_an_agents_issue_in_progress_still_counts(cache: Cache, lone: Forge) -> None:
    found = answered(cache, ISSUE, WIP, start_of=candidate, limits=item_answer.Limits(wip=1))
    assert "wip" in held(found)
    # S-162-29: the wip limit is the gate's queue's, no condition of the item, which reads ready
    assert root(found.graph).ready is True and root(found.graph).conditions == ()


def test_s162_19_an_issues_closing_pull_request_keeps_nothing_open(cache: Cache, forge: Forge) -> None:
    """F-8: #11 is closed by #9; what keeps #11 open is not the pull request that closes it, which
    is a `closes` edge into it, a `closed by` line"""
    found = answer(cache, BLOCKER, WIP)
    assert kept_open(found) == {}
    assert [(e.src, e.dst, e.type) for e in found.edges if e.dst == ref(BLOCKER)] == [
        (ref(ISSUE), ref(BLOCKER), EdgeType.WAITS_ON),  # #4 waits on #11: a waiter, no condition of #11
        (ref(PULL), ref(BLOCKER), EdgeType.CLOSES),
    ]


def test_s162_10_a_held_clauses_item_is_a_blocking_edge_from_the_root(cache: Cache, lone: Forge) -> None:
    """F-8: the item a holding start clause names (here a blocker the start record holds on, and
    an open release hold) keeps the candidate open, with its own derived reading"""
    lone.put(issue(40))
    lone.put(issue(77, labels=label.Labels.of(["shipmill-hold"])))
    base = {"kind": "blocker", "on": f"{REPO}#40", "state": "open", "until": None, "vetoed": None, "pr": None}
    closed = {**base, "on": f"{REPO}#41", "state": "closed"}
    record = {"unheld": "NEEDS_PR", "holds": [base, closed]}
    found = answer(cache, ISSUE, WIP, start_of=only(ISSUE, record))
    kept = kept_open(found)
    assert set(kept) == {ref(40), ref(77)}
    assert (kept[ref(40)].state, kept[ref(40)].holder) == ("TRIAGED", "agent")


def test_3065_a_held_item_that_cant_be_read_is_a_node_named_unread(cache: Cache, lone: Forge) -> None:
    """#3060: the item an open hold is on that can't be read keeps the candidate open as unread,
    with why, never as absent"""
    lone.put(issue(40))
    lone.broken.add(ref(40))
    base = {"kind": "blocker", "on": f"{REPO}#40", "state": "open", "until": None, "vetoed": None, "pr": None}
    found = answer(
        cache,
        ISSUE,
        WIP,
        start_of=only(ISSUE, {"unheld": "NEEDS_PR", "holds": [base]}),
    )
    assert kept_open(found)[ref(40)].unread == f"{REPO}#40 can't be read: HTTP 502"


@pytest.mark.parametrize(
    "hold",
    [
        {"kind": "blocker", "state": "open"},  # no on
        {"kind": "blocker", "on": f"{REPO}#40", "state": "open", "until": None, "vetoed": None},  # no pr
        {"kind": "blocker", "on": "40", "state": "open", "until": None, "vetoed": None, "pr": None},
    ],
)
def test_3065_items_show_refuses_a_hold_the_start_predicate_refuses(
    cache: Cache, lone: Forge, hold: dict[str, object]
) -> None:
    """A start record's hold is read by start's own parser, so `items show` and the gate accept and
    refuse the same records: a malformed hold is a ReleaseError (exit 2), never a KeyError"""
    lone.put(issue(40))
    with pytest.raises(ShipmillError, match="a hold"):
        answer(cache, ISSUE, WIP, start_of=lambda derivation: lambda facts: {"unheld": "NEEDS_PR", "holds": [hold]})


# -- S-161-31, amended by spec 162: an issue's open sub-issues are its members


def test_s162_19_children_are_the_open_members_over_part_of(cache: Cache, forge: Forge) -> None:
    a, b, closed, broken = 51, 52, 53, 54
    for n in (a, b, broken):
        forge.put(issue(n, parent=ref(60)))
    forge.put(issue(closed, open=False, parent=ref(60)))
    forge.broken.add(ref(broken))
    forge.put(issue(60, children=(ref(a), ref(b), ref(closed), ref(broken))))
    rules = Rules(
        {
            60: Triaged("TRIAGED", None, Holder.AGENT),
            a: Triaged("IN_PROGRESS", None, Holder.AGENT),
            b: Triaged("NEEDS_DECISION", None, Holder.MAINTAINER),
        }
    )
    found = answer(cache, 60, rules)
    members = [e.src for e in found.edges if e.type is EdgeType.PART_OF and e.dst == ref(60)]
    shown = [
        (r, found.nodes[r].kind, found.nodes[r].title, found.nodes[r].state, found.nodes[r].holder) for r in members
    ]
    assert [s for s in shown if found.nodes[s[0]].open] == [
        (ref(a), Kind.ISSUE, "issue 51", "IN_PROGRESS", Holder.AGENT),
        (ref(b), Kind.ISSUE, "issue 52", "NEEDS_DECISION", Holder.MAINTAINER),
    ]
    assert found.nodes[ref(broken)].unread is not None  # an unread member is a node with why
    assert not [e for e in answer(cache, ISSUE).edges if e.type is EdgeType.PART_OF and e.dst == ref(ISSUE)]


# -- #3062: a check issue whose project head has a parent of its own outside the drill


def test_3062_a_check_issue_answers_though_its_parent_has_a_parent_outside_the_drill(
    cache: Cache, forge: Forge
) -> None:
    """The project head #71's own parent, the goal's issue #72, is no link of the check issue
    #70: the drill reads #71 as #70's parent, and the triage rules, which build a person reading
    for every open issue they derive, read #71's parent among the facts too. Spec 162: the parent
    is no blocker of it, but an ancestor over `part_of`"""

    from . import verdicts

    check, head, goal = 70, 71, 72
    owner = author.Author("amy", author.Association.OWNER)
    postpone = threads.remark(verdicts.verdict("postponed", repo=REPO), owner, T0, repo=REPO, id=41)
    forge.put(issue(goal, children=(ref(head),)))
    forge.put(issue(head, children=(ref(check),), parent=ref(goal)))
    forge.put(issue(check, parent=ref(head), labels=label.Labels.of(["postponed"]), comments=(postpone,)))
    rules = item_rules.TriageRules(item_rules.Setup(), triage_rules.Answers(), dt.timedelta(hours=4))
    found = answer(cache, check, rules)
    assert (root(found).state, root(found).holder, found.detail.own) == ("POSTPONED", Holder.POSTPONED, "postponed")
    assert not [e for e in found.edges if e.dst == ref(check) and e.type.blocking]
    assert (ref(check), ref(head), EdgeType.PART_OF) in {(e.src, e.dst, e.type) for e in found.edges}
    assert found.nodes[ref(head)].truncated and found.nodes[ref(goal)].truncated  # ancestors


def test_3062_a_parents_parent_that_cant_be_read_is_named_with_why(cache: Cache, forge: Forge) -> None:
    """A parent the read path couldn't give is named as unread, not as a disagreement"""

    check, head, goal = 70, 71, 72
    forge.put(issue(goal, children=(ref(head),)))
    forge.put(issue(head, children=(ref(check),), parent=ref(goal)))
    forge.put(issue(check, parent=ref(head)))
    forge.broken.add(ref(goal))
    rules = item_rules.TriageRules(item_rules.Setup(), triage_rules.Answers(), dt.timedelta(hours=4))
    with pytest.raises(ShipmillError, match=r"acme/widget#71: its parent acme/widget#72 can't be read: "):
        answer(cache, check, rules)


def test_3062_a_real_disagreement_names_both_parents() -> None:

    with pytest.raises(ShipmillError, match="the read gives none, the facts name acme/widget#6$"):
        item_text.person_facts(issue(5, parent=ref(6)), None, None)
    with pytest.raises(ShipmillError, match=r"the read gives a parent \(OPEN\), the facts name none$"):
        item_text.person_facts(issue(5), None, item_text.Parent("OPEN", None, None))


# -- #3096: the rules' direction, read in-process in the --repo checkout at its origin/HEAD

DIRECTED = """\
# Acme

## Mission

Acme ships widgets.

## Users

- U-1: A widget buyer

## Goals

- G-7: Widgets reach buyers in a day

## Non-goals

- N-2: Widgets for cats

## Quality bar

- Q-1: Every widget is tested
"""
BROKEN = "# Acme\n\n## Goals\n\n- X-1: not an id of the Goals\n"


def git(checkout: Path, *words: str) -> None:
    from .test_s158_item_cache import GIT_ENV

    subprocess.run(["git", "-C", str(checkout), *words], check=True, capture_output=True, env=GIT_ENV)


def directed(checkout: Path, committed: str | None, working: str | None = None) -> None:
    """The checkout's origin/HEAD with committed as its docs/product.md (none when None), and
    working, when given, written over it in the working tree and left uncommitted"""
    path = checkout / "docs" / "product.md"
    path.parent.mkdir(exist_ok=True)
    if committed is not None:
        path.write_text(committed, encoding="utf-8")
        git(checkout, "add", "docs/product.md")
        git(checkout, "commit", "-q", "-m", "direction")
    git(checkout, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(checkout, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    if working is not None:
        path.write_text(working, encoding="utf-8")


def no_process(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    raise AssertionError(f"the rules ran {cmd}")


def test_3096_the_rules_read_the_repo_checkouts_direction_at_origin_head_from_another_folder(
    checkout: Path, cache: Cache
) -> None:
    """Run from this repo's folder, not the checkout: the rules read the checkout's direction as
    committed at origin/HEAD, never the current folder's, and run no `uvx shipmill product show`"""
    directed(checkout, DIRECTED, working=DIRECTED.replace("G-7", "G-8"))
    assert Path.cwd().resolve() != checkout.resolve()
    rules = item_commands.rules_on(lambda: "maint", "", Openssl(), UrllibApi(), checkout, execute=no_process)(
        checkout, REPO, cache, False
    )
    direction = rules.reads.direction(REPO)  # type: ignore[attr-defined]
    assert direction is not None and direction.ids() == ({"G-7": None}, frozenset({"N-2"}))


def test_3096_the_rules_read_the_direction_through_the_reader_passed_in(checkout: Path, cache: Cache) -> None:
    """D-208: the direction's reader is passed in, given the --repo checkout; no process is run"""
    directed(checkout, DIRECTED)
    asked: list[Path] = []

    def read(top: Path) -> dict[str, object]:
        asked.append(top)
        return {"goals": [{"id": "G-5", "state": "met"}], "non_goals": []}

    rules_of = item_commands.rules_on(
        lambda: "maint", "", Openssl(), UrllibApi(), checkout, execute=no_process, direction=read
    )
    direction = rules_of(checkout, REPO, cache, False).reads.direction(REPO)  # type: ignore[attr-defined]
    assert direction is not None and direction.ids() == ({"G-5": "met"}, frozenset())
    assert asked == [checkout]


@pytest.mark.parametrize(
    ("committed", "working", "named"),
    [
        (None, DIRECTED, "has no docs/product.md at origin/HEAD"),
        (BROKEN, None, "docs/product.md on its default branch breaks the grammar of spec 024"),
    ],
    ids=["missing", "malformed"],
)
def test_3096_a_missing_or_malformed_direction_exits_2_naming_it(
    checkout: Path,
    forge: Forge,
    committed: str | None,
    working: str | None,
    named: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A direction read that fails is a refusal naming the read: items show exits 2 (spec 169), its answer
    on stdout, never the bare SystemExit(2) of `triage.fail` raised inside model.derive"""
    from . import verdicts

    directed(checkout, committed, working)
    owner = author.Author("roman", author.Association.OWNER)
    said = threads.remark(verdicts.verdict("implement", serves=("G-7",), repo=REPO), owner, T0, repo=REPO, id=11)
    forge.put(issue(ISSUE, comments=(said,)))
    code = item_commands.main(
        ["items", "show", str(ISSUE), "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        item_rules=item_commands.on_this_host(lambda: "maint"),
        now=NOW,
    )
    said_out = capsys.readouterr()
    assert code == 2, said_out.err
    answer = json.loads(said_out.out)
    assert answer["ok"] is False and answer["command"] == "items show" and named in answer["refusals"][0]["message"]


# -- #3176, #3186: a parent's open sub-issue in progress is its member, never its stack base

PARENT, BUSY, IDLE, DEPENDENT, CLOSER = 30, 31, 32, 33, 40


def sub_of(node: dict[str, Any]) -> dict[str, Any]:
    """The triage read's node, as a sub-issue of PARENT"""
    node["parent"] = {"number": PARENT, "state": "OPEN", "closedAt": None, "repository": {"nameWithOwner": "o/r"}}
    return node


def parent_group(children: tuple[int, ...]) -> Group:
    """PARENT with its open sub-issues (BUSY in progress through its open closer CLOSER, and IDLE
    when named), and DEPENDENT, blocked by BUSY and no parent of it"""
    busy = sub_of(context.triaged(BUSY, prs=(pull_ref(CLOSER, "OPEN", f"Fixes #{BUSY}"),)))
    idle = sub_of(context.triaged(IDLE))
    subs = {BUSY: busy, IDLE: idle}
    parent = context.triaged(PARENT, subs=tuple(context.as_sub(subs[n]) for n in children))
    dependent = context.triaged(DEPENDENT, blocked=(context.related(BUSY),))
    return Group([parent, *(subs[n] for n in children), dependent])


def on_forge(record: Mapping[str, Any]) -> dict[str, Any]:
    """The triage read's record of o/r, named in the forge's repo"""
    return dict(json.loads(json.dumps(record).replace('"o/r#', f'"{REPO}#')))


def gate_holds(number: int, record: Mapping[str, Any]) -> tuple[tuple[Hold, ...], tuple[start_rules.Held, ...]]:
    """What the gate's walk reads of a start record (start.gather, as walk.py gathers it, with
    CLOSER open on a branch a stack can build from): its stack bases and its holding clauses"""
    ((_, parsed),) = parse_start({str(number): dict(record)})
    candidate = start_rules.Candidate(number, parsed)
    facts = start_rules.gather(REPO, [start_rules.OpenPull(CLOSER, f"fix/{BUSY}", False, False)], ())
    return start_rules.stack_bases(candidate, facts), start_rules.holds(candidate, facts, NOW)


@pytest.mark.parametrize("children", [(BUSY,), (BUSY, IDLE)], ids=["one open child", "two open children"])
def test_3176_a_parents_open_sub_issue_is_never_its_stack_base(
    tmp_path: Path, cache: Cache, forge: Forge, children: tuple[int, ...]
) -> None:
    """#3176, #3186, spec 162 section 1 (S-162-10): a sub-issue is its parent's member, never a
    dependency a stack builds on, so its open closing pull request holds the parent by the
    blocker clause (its `pr` stays null) and the parent's needs keep each open child; an issue
    blocked by the same sub-issue, no parent of it, still stacks on that pull request. The triage
    read, the rules over facts (`items show`'s start record) and the gate's walk read one record,
    and `items show` and the gate give the same take"""
    group = parent_group(children)
    rows = run_read(tmp_path, group)
    assert rows[BUSY]["state"] == "IN_PROGRESS" and rows[BUSY]["parent"] == f"o/r#{PARENT}"
    assert [(h["on"], h["pr"]) for h in rows[PARENT]["start"]["holds"]] == [(f"o/r#{n}", None) for n in children]
    assert [(h["on"], h["pr"]) for h in rows[DEPENDENT]["start"]["holds"]] == [(f"o/r#{BUSY}", f"#{CLOSER}")]
    now = dt.datetime.now(dt.UTC)
    known = {f.ref: f for f in held_facts(group, now, None)}
    rule, derived = rules(group), state.Derivation(known, now, {})
    for number in (PARENT, DEPENDENT):
        assert rule.start(known[ItemRef("o/r", number)], derived) == rows[number]["start"], number

    # the gate's walk: no stack base for the parent, so stacks() hands no `UNBLOCKED stack on #P`
    record = on_forge(rows[PARENT]["start"])
    bases, gate_held = gate_holds(PARENT, record)
    assert bases == ()
    assert [(h.clause, h.on, h.clears) for h in gate_held] == [
        (Clause.BLOCKER, ref(n), f"{ref(n)} closing") for n in children
    ]
    dependent_bases, dependent_held = gate_holds(DEPENDENT, on_forge(rows[DEPENDENT]["start"]))
    assert [b.pr for b in dependent_bases] == [CLOSER] and not dependent_held

    # items show over the same facts and record: the same take, each open child in its needs
    forge.put(issue(PARENT, children=tuple(ref(n) for n in children)))
    forge.put(issue(BUSY, parent=ref(PARENT), closes=(ref(CLOSER),)))
    if IDLE in children:
        forge.put(issue(IDLE, parent=ref(PARENT)))
    forge.put(pull(CLOSER))
    shown = Rules({BUSY: Triaged("IN_PROGRESS", f"#{CLOSER}:open", Holder.NOBODY)})
    answered_parent = answered(cache, PARENT, shown, start_of=only(PARENT, record))
    found = answered_parent.graph
    take = answered_parent.take
    assert [(b.clause, b.on, b.clears) for b in take.because] == [(h.clause, h.on, h.clears) for h in gate_held]
    assert [(c.on, c.missing) for c in root(found).conditions] == [(h.on, h.clears) for h in gate_held]
    assert not [e for e in found.edges if e.type is EdgeType.STACK]
    members = {e.src for e in found.edges if e.type is EdgeType.PART_OF and e.dst == ref(PARENT)}
    assert {ref(n) for n in children} <= members


def test_3167_items_show_reads_the_checkouts_tags_before_the_compare(checkout: Path, cache: Cache) -> None:
    """The rules list the files changed between two tags from the --repo checkout: no process of gh runs"""
    git = Git(checkout, "ana", "ana@example.com")
    for tag, path in (("v1.2.0", "one.py"), ("v1.3.0", "two.py")):
        (checkout / path).write_text("x = 1\n", encoding="utf-8")
        git.run("add", path)
        git.run("commit", "-q", "-m", tag)
        git.run("tag", tag)
    rules = item_commands.rules_on(lambda: "maint", "", Openssl(), UrllibApi(), checkout, execute=no_process)(
        checkout, REPO, cache, False
    )
    assert rules.reads.revisits(REPO).changed("v1.2.0", "v1.3.0") == ["two.py"]  # type: ignore[attr-defined]
