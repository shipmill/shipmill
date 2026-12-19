"""Spec 161 part 1b: `shipmill items show N` answers one `model.ItemAnswer` from the item cache,
with the start predicate, the conditions that keep it open and its hand-off's step, printed by
`present.py` through `views.ITEM`"""

import ast
import dataclasses
import datetime as dt
import json
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill import cli, items_show, marker_text, model, present, views
from shipmill.app import Openssl, UrllibApi
from shipmill.errors import ReleaseError
from shipmill.item_cache import ANSWER_AGE, Cache, Mode
from shipmill.model import GateRecord, Holder, ItemFacts, ItemRef, Kind, PullRow, Triaged
from shipmill.start import Clause

from . import threads
from .test_s158_item_cache import REPO, T0, Clock, Forge, issue, pull, ref
from .test_s158_items_show import BLOCKER, DAY, ISSUE, NOW, PULL, S149_3, Rules
from .test_s158_items_show import cache as cache  # noqa: F401  (a fixture)
from .test_s158_items_show import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_items_show import clock as clock  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)
from .test_s158_triage_rules import GROUPS as TRIAGE_GROUPS
from .test_s158_triage_rules import held_facts, rules, run_read

SRC = Path(items_show.__file__).parent
CANDIDATE = {"unheld": "NEEDS_PR", "holds": []}
BOT = "shipmill-demo[bot]"
NO_LIMITS = items_show.Limits()
NO_TICK = GateRecord()


def candidate(facts: ItemFacts, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> Mapping[str, object]:
    return CANDIDATE


def never(facts: ItemFacts, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> None:
    return None


def answer(
    cache: Cache,
    number: int,
    rules: model.Rules = S149_3,
    *,
    start_of: items_show.StartOf = never,
    limits: items_show.Limits = NO_LIMITS,
    gate_state: GateRecord = NO_TICK,
    max_age: dt.timedelta = DAY,
    bot_login: str | None = None,
) -> model.ItemAnswer:
    return items_show.answer(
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


def run(checkout: Path, forge: Forge, *words: str, start_of: items_show.StartOf | None = None) -> int:
    del start_of  # the CLI reads the start record through its rules; the fixture rules give none
    return cli.main(
        ["items", "show", *words, "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        item_rules=lambda top, repo, cache, fresh: S149_3,
        now=NOW,
    )


def handoff(step: str, login: str, association: model.Association, minute: int = 0) -> model.Remark:
    who = model.Author(login, association, login.endswith("[bot]"))
    at = T0 + dt.timedelta(minutes=minute)
    body = threads.handoff("> go", step=step, repo=REPO)
    parsed = marker_text.parse(body, who, at, REPO)  # no App set: D-62 reads the marker on its line
    marks = tuple(m for m in parsed if isinstance(m, model.Marker))
    return model.Remark(who, at, agent=True, marks=marks)


# -- S-161-1, S-161-6, S-161-8: the reads


def test_s161_1_a_warm_cache_lists_n_s_repo_once_under_fresh_and_reads_no_open_item(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    """Amended in #3116 (D-211): the list read on every call is --fresh's"""
    for n in range(100, 114):  # 14 open pull requests
        forge.put(pull(n))
    assert run(checkout, forge, str(ISSUE)) == 0
    lists = len(forge.list_reads)
    assert run(checkout, forge, str(ISSUE), "--fresh") == 0
    assert len(forge.list_reads) == lists + 1 and not set(forge.item_reads) & {ref(n) for n in range(100, 114)}
    capsys.readouterr()


def test_s161_1_items_show_runs_no_gate_watch_state_or_pr_gate() -> None:
    tree = ast.parse((SRC / "items_show.py").read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not {"subprocess", "os", "shipmill.gate_main"} & imported


def test_s161_6_a_moved_updated_at_reads_n_again_with_no_fresh(cache: Cache, forge: Forge) -> None:
    answer(cache, ISSUE)
    del forge.item_reads[:]
    forge.put(issue(ISSUE, T0 + dt.timedelta(minutes=2), waits_on=(ref(BLOCKER),), labels=model.Labels.of(["moved"])))
    found = answer(cache, ISSUE)
    assert forge.item_reads == [ref(ISSUE)] and "moved" in str(found.facts["labels"])


def test_s161_8_fresh_reads_n_and_its_drill_with_max_age_0(cache: Cache, forge: Forge) -> None:
    answer(cache, ISSUE)
    del forge.item_reads[:]
    found = answer(cache, ISSUE, max_age=dt.timedelta(0))
    assert forge.item_reads == [ref(ISSUE), ref(BLOCKER), ref(PULL)] and found.cache.fresh


# -- S-161-3, S-161-19, S-161-21, S-161-22: the output


def test_s161_3_and_19_json_is_json_of_the_answer_with_every_field(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(checkout, forge, str(ISSUE), "--json") == 0
    printed = json.loads(capsys.readouterr().out)
    assert list(printed) == [f.name for f in dataclasses.fields(model.ItemAnswer)]
    assert printed["ref"] == f"{REPO}#{ISSUE}" and (printed["holder"], printed["own"]) == ("maintainer", "postponed")
    assert printed["chain"] == [BLOCKER, PULL]


def test_s161_3_and_21_text_is_text_of_by_views_item(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(checkout, forge, str(ISSUE), "--text") == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split(":")[0] for line in lines] == list(views.ITEM.text)
    assert lines[0] == f"ref: {REPO}#{ISSUE}" and lines[2] == "title: issue 4"
    assert run(checkout, forge, str(ISSUE), "--text", "-v") == 0
    names = [line.split(":")[0] for line in capsys.readouterr().out.splitlines()]
    assert names == [f.name for f in dataclasses.fields(model.ItemAnswer)]


def test_s161_3_the_cli_prints_what_present_renders_of_answer(
    checkout: Path, cache: Cache, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    found = answer(cache, ISSUE)
    assert run(checkout, forge, str(ISSUE), "--text") == 0
    printed = capsys.readouterr().out.splitlines(keepends=True)
    # the cache line differs alone: the fixture's cache is another file, read at another time
    assert printed[:-1] == present.text_of(found, views.ITEM).splitlines(keepends=True)[:-1]
    assert printed[-1].startswith("cache: {")


def test_s161_22_off_a_terminal_json_and_both_flags_exit_2(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(checkout, forge, str(ISSUE)) == 0
    assert json.loads(capsys.readouterr().out)["kind"] == "issue"  # capsys is no terminal
    with pytest.raises(SystemExit) as raised:
        run(checkout, forge, str(ISSUE), "--json", "--text")
    assert raised.value.code == 2 and "not allowed with argument" in capsys.readouterr().err


def test_s161_22_a_terminal_reads_text_unless_json_is_forced() -> None:
    assert present.chosen(as_json=False, as_text=False, tty=True) is present.Format.TEXT
    assert present.chosen(as_json=True, as_text=False, tty=True) is present.Format.JSON
    assert present.chosen(as_json=False, as_text=True, tty=False) is present.Format.TEXT


# -- S-161-4, S-161-23: the start predicate


WIP = Rules(
    {
        ISSUE: Triaged("NEEDS_PR", None, Holder.AGENT),
        BLOCKER: Triaged("IN_PROGRESS", f"#{PULL}:open", Holder.NOBODY),
    },
    {PULL: PullRow("NEEDS_DECISION")},
)


def held(found: model.ItemAnswer) -> dict[str, tuple[str, str, str]]:
    return {h.clause.value: (h.holder, h.clears, h.reason) for h in found.start.holds}


@pytest.fixture
def lone(forge: Forge) -> Forge:
    """#4 a build candidate of its own, #11 another issue in progress, #9 its pull request asked"""
    forge.put(issue(ISSUE))
    forge.put(pull(PULL))
    return forge


def test_s161_4_a_candidate_at_the_wip_limit_is_held_by_the_wip_clause(cache: Cache, lone: Forge) -> None:
    found = answer(cache, ISSUE, WIP, start_of=candidate, limits=items_show.Limits(wip=1))
    assert found.start.candidate and held(found)["wip"][0] == "agent"
    assert "#11" in held(found)["wip"][2]


def test_s161_4_a_candidate_at_the_questions_limit_is_held_by_the_questions_clause(cache: Cache, lone: Forge) -> None:
    found = answer(cache, ISSUE, WIP, start_of=candidate, limits=items_show.Limits(questions=1))
    assert found.start.candidate and set(held(found)) == {"questions"}
    assert held(found)["questions"][0] == "maintainer"


def test_s161_4_under_the_limits_a_candidate_is_unheld_and_a_non_candidate_is_false(cache: Cache, lone: Forge) -> None:
    limits = items_show.Limits(wip=5, questions=5)
    assert answer(cache, ISSUE, WIP, start_of=candidate, limits=limits).start == model.StartAnswer(True)
    assert answer(cache, ISSUE, WIP, start_of=never, limits=limits).start == model.StartAnswer(False)


def test_s161_4_the_open_set_is_read_through_the_cache_only_for_a_limited_candidate(cache: Cache, lone: Forge) -> None:
    answer(cache, ISSUE, WIP, start_of=candidate)
    assert ref(BLOCKER) not in lone.item_reads  # no wip or questions: no read of the open set
    answer(cache, ISSUE, WIP, start_of=candidate, limits=items_show.Limits(wip=1))
    assert ref(BLOCKER) in lone.item_reads


def test_s161_23_a_hold_opened_after_the_kept_answers_holds_the_next_call(cache: Cache, lone: Forge) -> None:
    assert answer(cache, ISSUE, WIP, start_of=candidate).start == model.StartAnswer(True)
    lone.put(issue(77, labels=model.Labels.of(["shipmill-hold"])))
    found = answer(cache, ISSUE, WIP, start_of=candidate)
    assert held(found) == {"hold": ("maintainer", "#77 closing", "the release hold #77 is open")}


def test_s161_23_the_hold_clause_is_start_py_s_own() -> None:
    assert Clause.HOLD.value == "hold" and "hold" in model.DIRECT_CLAUSES


# -- S-161-5, S-161-7: the verdict and the walk


def test_s161_5_a_pull_request_carries_no_verdict_until_the_gate_judges_its_head(cache: Cache) -> None:
    found = answer(cache, PULL)
    assert found.verdict is None
    assert found.verdict_error == f"not judged at {threads_head()[:7]}: the gate hasn't judged it yet"


def threads_head() -> str:
    facts = pull(PULL).pull
    assert facts is not None
    return facts.head


def test_s161_7_an_item_with_no_tick_reads_no_tick_recorded(cache: Cache) -> None:
    found = answer(cache, ISSUE)
    assert found.walk is None and found.walk_error == "no tick recorded"
    assert (found.holder, found.own) == (Holder.MAINTAINER, "postponed")  # placed through its chain


def test_s161_7_an_item_the_last_tick_didnt_walk_names_its_time(cache: Cache) -> None:
    found = answer(cache, ISSUE, gate_state=GateRecord(at=T0))
    assert found.walk_error == "not walked by the last tick (2026-12-15 09:00 UTC)"


# -- S-161-24: what keeps an issue open, and its step


def test_s161_24_conditions_name_the_open_and_unread_items_and_not_the_closed(cache: Cache, forge: Forge) -> None:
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
    kept = {k.ref: k for k in found.conditions}
    assert set(kept) == {ref(a), ref(b), ref(broken)}
    assert (kept[ref(a)].state, kept[ref(a)].holder) == ("IN_PROGRESS", "agent")
    assert (kept[ref(b)].state, kept[ref(b)].holder) == ("NEEDS_DECISION", "maintainer")
    why = kept[ref(broken)].unread
    assert why is not None and "can't be read" in why


@pytest.mark.parametrize(
    ("login", "association", "step"),
    [("amy", model.Association.OWNER, "run the migration"), ("eve", model.Association.NONE, None)],
)
def test_s161_24_the_step_is_the_newest_trusted_hand_offs(
    login: str, association: model.Association, step: Any
) -> None:
    facts = issue(ISSUE, assignees=("bob",), comments=(handoff("run the migration", login, association),))
    assert items_show.step_of(facts, BOT) == step


def test_s161_24_the_newest_trusted_hand_off_wins(cache: Cache, forge: Forge) -> None:
    comments = (
        handoff("old step", "amy", model.Association.OWNER, 0),
        handoff("run the migration", "amy", model.Association.OWNER, 1),
        handoff("untrusted", "eve", model.Association.NONE, 2),
    )
    forge.put(issue(ISSUE, assignees=("bob",), comments=comments))
    assert answer(cache, ISSUE).step == "run the migration"


# -- S-161-16: one path to the answer


def test_s161_16_items_show_answers_through_items_show_answer() -> None:
    tree = ast.parse((SRC / "cli.py").read_text(encoding="utf-8"))
    (found,) = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_items_show"]
    called = {
        f"{n.func.value.id}.{n.func.attr}"
        for n in ast.walk(found)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
    }
    assert "items_show.answer" in called and "present.render" in called


def test_s161_16_only_start_py_builds_a_start_hold() -> None:
    """No module but start.py builds a `start.Held` (milestones.py's own Held is a milestone's)"""
    builders = []
    for path in SRC.rglob("*.py"):
        if path.name == "start.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imported = any(
            isinstance(n, ast.ImportFrom) and n.module == "shipmill.start" and any(a.name == "Held" for a in n.names)
            for n in ast.walk(tree)
        )
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute) and func.attr == "Held" and getattr(func.value, "id", "") == "start"
            ) or (imported and isinstance(func, ast.Name) and func.id == "Held"):
                builders.append(path.name)
    assert builders == []


# -- part 1a review notes F-5 to F-8: the answer's fields and the presenter


def test_s161_19_the_answer_refuses_a_field_of_the_wrong_type(cache: Cache) -> None:
    found = answer(cache, ISSUE)
    for name, wrong in (("title", 3), ("chain", [1]), ("open", "yes"), ("until", "2026-12-15"), ("step", 1)):
        with pytest.raises((ValueError, TypeError, ReleaseError)):
            dataclasses.replace(found, **{name: wrong})  # type: ignore[arg-type]


def test_s161_19_until_is_a_moment_printed_as_iso(cache: Cache) -> None:
    found = dataclasses.replace(answer(cache, ISSUE), until=T0)
    assert present.json_of(found)["until"] == "2026-12-15T09:00:00+00:00"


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

    items_show.answer(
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


def test_s161_23_under_fresh_a_hold_opened_since_still_holds(cache: Cache, lone: Forge) -> None:
    """F-2: --fresh (max_age 0) reads no list in the cache's read, and the hold is still read live"""
    lone.put(issue(77, labels=model.Labels.of(["shipmill-hold"])))
    found = answer(cache, ISSUE, WIP, start_of=candidate, max_age=dt.timedelta(0))
    assert set(held(found)) == {"hold"}


def test_s161_23_a_read_only_cache_still_lists_n_s_repo(tmp_path: Path, lone: Forge, clock: Clock) -> None:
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
        lone.put(issue(77, labels=model.Labels.of(["shipmill-hold"])))
        assert set(held(answer(cache, ISSUE, WIP, start_of=candidate))) == {"hold"}
        assert len(lone.list_reads) == lists + 1
        cache.close()
    finally:
        folder.chmod(0o700)


def test_s161_1_a_failed_list_read_of_n_s_repo_fails_the_answer(cache: Cache) -> None:
    from .test_s158_items_show import Unlisted

    with pytest.raises(ReleaseError, match="acme/widget#4 can't be read: the list read of acme/widget failed"):
        items_show.answer(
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
        '[agents]\nprompt = "/t"\n\n[autonomy]\nland = "act"\n', encoding="utf-8"
    )
    cmd = ["gh", "issue", "list", "-R", REPO, "--label", "shipmill-hold", "--state", "open", "--json", "number"]
    cache.keep(json.dumps({"command": cmd}), json.dumps({"stdout": "[]", "stderr": ""}), NOW)
    asked: list[list[str]] = []

    def held_3(found: list[str]) -> subprocess.CompletedProcess[str]:
        asked.append(found)
        return subprocess.CompletedProcess(found, 0, '[{"number": 3}]', "")

    rules_of = cli._item_rules_of(lambda: "maint", "", Openssl(), UrllibApi(), checkout, execute=held_3)
    assert rules_of(checkout, REPO, cache, True).land == "propose"  # type: ignore[attr-defined]
    assert asked == [cmd]


def test_s161_4_an_issue_waiting_on_the_maintainer_counts_toward_questions(cache: Cache, lone: Forge) -> None:
    """F-4: an issue's NEEDS_DECISION is its state, with no row"""
    lone.put(issue(30))
    rules = Rules({**WIP.issues, 30: Triaged("NEEDS_DECISION", None, Holder.MAINTAINER)}, {})
    found = answer(cache, ISSUE, rules, start_of=candidate, limits=items_show.Limits(questions=1))
    assert "1 item(s) wait on your answer" in held(found)["questions"][2]  # #30 alone: no pull row asks


def test_s161_4_fresh_reads_the_open_set_within_cache_days(cache: Cache, lone: Forge) -> None:
    """F-5: --fresh reads N and its drill again, the open set within cache_days"""
    for n in (31, 32):
        lone.put(issue(n))
    limits = items_show.Limits(wip=5)
    answer(cache, ISSUE, WIP, start_of=candidate, limits=limits)
    del lone.item_reads[:]
    answer(cache, ISSUE, WIP, start_of=candidate, limits=limits, max_age=dt.timedelta(0))
    assert ref(31) not in lone.item_reads and ref(32) not in lone.item_reads


def test_s161_4_an_unread_open_item_fails_the_start_answer(cache: Cache, lone: Forge) -> None:
    """F-7: the predicate never counts an item it couldn't read as absent"""
    lone.put(issue(33))
    lone.broken.add(ref(33))
    with pytest.raises(ReleaseError, match="can't count the open acme/widget#33"):
        answer(cache, ISSUE, WIP, start_of=candidate, limits=items_show.Limits(wip=5))


def test_s161_4_a_stack_base_reads_as_stacked_from_the_list_reads_branch(cache: Cache, lone: Forge) -> None:
    """The review's point 4: the list read carries each pull request's head branch and fork, so a
    base whose pull request waits on the maintainer holds by the stack clause, not the blocker"""
    lone.put(issue(BLOCKER))
    lone.put(dataclasses.replace(pull(PULL), labels=model.Labels.of(["needs-decision"])))
    base = {"kind": "blocker", "on": f"{REPO}#{BLOCKER}", "state": "open", "until": None, "vetoed": None}
    record = {"unheld": "NEEDS_PR", "holds": [{**base, "pr": f"#{PULL}"}]}
    found = answer(cache, ISSUE, WIP, start_of=lambda facts, known, now: record)
    assert set(held(found)) == {"stack"}


def test_s161_21_a_bidi_control_prints_escaped() -> None:
    assert present.shown("a\u202eb") == "a\\u202eb"


def test_s161_21_separators_and_zero_width_characters_print_escaped() -> None:
    """F-17: U+2028, U+2029, U+200B to U+200D and U+FEFF"""
    assert present.shown("a\u2028b\u2029c\u200bd\u200de\ufefff") == "a\\u2028b\\u2029c\\u200bd\\u200de\\ufefff"


def test_s161_22_v_with_json_exits_2(checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(checkout, forge, str(ISSUE), "--json", "-v") == 2
    assert "-v prints every field as text" in capsys.readouterr().err
    assert run(checkout, forge, str(ISSUE), "-v") == 2  # F-16: JSON off a terminal, never -v ignored
    assert "-v prints every field as text" in capsys.readouterr().err


# -- the review of #3056's F-9: TriageRules.start gives the triage read's own start record


@pytest.mark.parametrize("name", sorted(TRIAGE_GROUPS))
def test_s161_4_triage_rules_start_gives_the_triage_reads_start_record(tmp_path: Path, name: str) -> None:
    """On each fixture group of spec 158's triage parity, the start record `items show` builds over
    facts is the one the triage read prints for each of its open issues, or None where it prints none"""
    group = TRIAGE_GROUPS[name]
    rows = run_read(tmp_path, group)
    now = dt.datetime.now(dt.UTC)
    held = held_facts(group, now, tmp_path / "shipmill")
    known = {f.ref: f for f in held}
    rule = rules(group)
    for number, row in rows.items():
        found = rule.start(known[ItemRef("o/r", number)], known, now)
        assert found == row.get("start"), (number, row.get("start"), found)


def test_s161_4_the_triage_groups_compare_start_records_with_holds() -> None:
    """The parity above is not vacuous: its groups reach start records, some of them held"""
    now = dt.datetime.now(dt.UTC)
    records = []
    for group in TRIAGE_GROUPS.values():
        held = held_facts(group, now, None)
        known = {f.ref: f for f in held}
        rule = rules(group)
        records += [rule.start(known[ItemRef("o/r", int(n["number"]))], known, now) for n in group.nodes]
    found = [r for r in records if r is not None]
    assert found and any(r["holds"] for r in found)


# -- #3058: the wip count and the conditions as the start rules read them (F-6, F-8)


def test_s161_4_a_persons_issue_in_progress_is_not_agents_work(cache: Cache, lone: Forge) -> None:
    """F-6: as `triage.wip_room` counts (S-130-9), a person's item never counts in progress"""
    lone.put(issue(BLOCKER, closes=(ref(PULL),), labels=model.Labels.of(["human"])))
    found = answer(cache, ISSUE, WIP, start_of=candidate, limits=items_show.Limits(wip=1))
    assert found.start == model.StartAnswer(True)
    lone.put(issue(BLOCKER, T0 + dt.timedelta(minutes=1), closes=(ref(PULL),), labels=model.Labels.of(["role:design"])))
    assert answer(cache, ISSUE, WIP, start_of=candidate, limits=items_show.Limits(wip=1)).start.candidate
    assert "wip" not in held(answer(cache, ISSUE, WIP, start_of=candidate, limits=items_show.Limits(wip=1)))


def test_s161_4_an_agents_issue_in_progress_still_counts(cache: Cache, lone: Forge) -> None:
    found = answer(cache, ISSUE, WIP, start_of=candidate, limits=items_show.Limits(wip=1))
    assert "wip" in held(found)


def test_s161_24_an_issues_closing_pull_request_is_no_condition(cache: Cache, forge: Forge) -> None:
    """F-8: #11 is closed by #9; what keeps #11 open is not the pull request that closes it"""
    assert answer(cache, BLOCKER, WIP).conditions == ()


def test_s161_24_a_held_clauses_item_is_a_condition(cache: Cache, lone: Forge) -> None:
    """F-8: the item a holding start clause names (here a blocker the start record holds on, and
    an open release hold) keeps the candidate open, with its own derived reading"""
    lone.put(issue(40))
    lone.put(issue(77, labels=model.Labels.of(["shipmill-hold"])))
    base = {"kind": "blocker", "on": f"{REPO}#40", "state": "open", "until": None, "vetoed": None, "pr": None}
    closed = {**base, "on": f"{REPO}#41", "state": "closed"}
    record = {"unheld": "NEEDS_PR", "holds": [base, closed]}
    found = answer(cache, ISSUE, WIP, start_of=lambda facts, known, now: record)
    kept = {k.ref: k for k in found.conditions}
    assert set(kept) == {ref(40), ref(77)}
    assert (kept[ref(40)].state, kept[ref(40)].holder) == ("TRIAGED", "agent")


def test_3065_a_held_item_that_cant_be_read_is_a_condition_named_unread(cache: Cache, lone: Forge) -> None:
    """#3060: the item an open hold is on that can't be read keeps the candidate open as unread,
    with why, never as absent"""
    lone.put(issue(40))
    lone.broken.add(ref(40))
    base = {"kind": "blocker", "on": f"{REPO}#40", "state": "open", "until": None, "vetoed": None, "pr": None}
    found = answer(cache, ISSUE, WIP, start_of=lambda facts, known, now: {"unheld": "NEEDS_PR", "holds": [base]})
    kept = {k.ref: k for k in found.conditions}
    assert kept[ref(40)].unread == f"{REPO}#40 can't be read: HTTP 502"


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
    with pytest.raises(ReleaseError, match="a hold"):
        answer(cache, ISSUE, WIP, start_of=lambda facts, known, now: {"unheld": "NEEDS_PR", "holds": [hold]})


# -- S-161-31: an issue's open sub-issues, one line each


def test_s161_31_children_are_the_open_sub_issues_one_line_each(cache: Cache, forge: Forge) -> None:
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
    assert [(c.ref, c.kind, c.title, c.state, c.holder) for c in found.children] == [
        (ref(a), Kind.ISSUE, "issue 51", "IN_PROGRESS", Holder.AGENT),
        (ref(b), Kind.ISSUE, "issue 52", "NEEDS_DECISION", Holder.MAINTAINER),
    ]
    assert ref(broken) in {u.ref for u in found.unread}  # an unread child is in unread alone
    assert answer(cache, ISSUE).children == ()  # no sub-issues: none


# -- #3062: a check issue whose project head has a parent of its own outside the drill


def test_3062_a_check_issue_answers_though_its_parent_has_a_parent_outside_the_drill(
    cache: Cache, forge: Forge
) -> None:
    """The project head #71's own parent, the goal's issue #72, is no link of the check issue
    #70: the drill reads #71 as #70's parent, and the triage rules, which build a person reading
    for every open issue they derive, read #71's parent among the facts too"""
    from shipmill.state import triage

    from . import verdicts

    check, head, goal = 70, 71, 72
    owner = model.Author("amy", model.Association.OWNER)
    postpone = threads.remark(verdicts.verdict("postponed", repo=REPO), owner, T0, repo=REPO, id=41)
    forge.put(issue(goal, children=(ref(head),)))
    forge.put(issue(head, children=(ref(check),), parent=ref(goal)))
    forge.put(issue(check, parent=ref(head), labels=model.Labels.of(["postponed"]), comments=(postpone,)))
    rules = triage.TriageRules(triage.Setup(), triage.Releases(), dt.timedelta(hours=4))
    found = answer(cache, check, rules)
    assert (found.state, found.holder, found.own) == ("POSTPONED", Holder.POSTPONED, "postponed")
    assert found.clears is None and found.blocks == (ref(head),)  # a postponed issue names no revisit here


def test_3062_a_parents_parent_that_cant_be_read_is_named_with_why(cache: Cache, forge: Forge) -> None:
    """A parent the read path couldn't give is named as unread, not as a disagreement"""
    from shipmill.state import triage

    check, head, goal = 70, 71, 72
    forge.put(issue(goal, children=(ref(head),)))
    forge.put(issue(head, children=(ref(check),), parent=ref(goal)))
    forge.put(issue(check, parent=ref(head)))
    forge.broken.add(ref(goal))
    rules = triage.TriageRules(triage.Setup(), triage.Releases(), dt.timedelta(hours=4))
    with pytest.raises(ReleaseError, match=r"acme/widget#71: its parent acme/widget#72 can't be read: "):
        answer(cache, check, rules)


def test_3062_a_real_disagreement_names_both_parents() -> None:
    from shipmill.state import triage

    with pytest.raises(ReleaseError, match="the read gives none, the facts name acme/widget#6$"):
        triage.person_facts(issue(5, parent=ref(6)), None, None)
    with pytest.raises(ReleaseError, match=r"the read gives a parent \(OPEN\), the facts name none$"):
        triage.person_facts(issue(5), None, triage.Parent("OPEN", None, None))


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
    rules = cli._item_rules_of(lambda: "maint", "", Openssl(), UrllibApi(), checkout, execute=no_process)(
        checkout, REPO, cache, False
    )
    direction = rules.reads.direction(REPO)  # type: ignore[attr-defined]
    assert direction is not None and direction.ids() == ({"G-7": None}, frozenset({"N-2"}))


def test_3096_the_rules_read_the_direction_through_the_reader_passed_in(checkout: Path, cache: Cache) -> None:
    """D-208: the direction's reader is passed in, given the --repo checkout; no process is run"""
    directed(checkout, DIRECTED)
    asked: list[Path] = []

    def read(top: Path) -> str:
        asked.append(top)
        return json.dumps({"goals": [{"id": "G-5", "state": "met"}], "non_goals": []})

    rules_of = cli._item_rules_of(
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
def test_3096_a_missing_or_malformed_direction_exits_1_naming_it(
    checkout: Path,
    forge: Forge,
    committed: str | None,
    working: str | None,
    named: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A direction read that fails is a ReleaseError naming the read: items show exits 1, never
    the SystemExit(2) of `triage.fail` raised inside model.derive"""
    from . import verdicts

    directed(checkout, committed, working)
    owner = model.Author("roman", model.Association.OWNER)
    said = threads.remark(verdicts.verdict("implement", serves=("G-7",), repo=REPO), owner, T0, repo=REPO, id=11)
    forge.put(issue(ISSUE, comments=(said,)))
    code = cli.main(
        ["items", "show", str(ISSUE), "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        login=lambda: "maint",
        now=NOW,
    )
    err = capsys.readouterr().err
    assert code == 1, err
    assert "items show:" in err and named in err
