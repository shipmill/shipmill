"""Spec 145: the pool review.

tests/fixtures/pool/2026-12-13.json holds shipmill/shipmill's open issues and pull requests as
the full read's query (`pool.ISSUE_FIELDS`, `pool.PULL_FIELDS`) returned them on 2026-12-13,
with #2700 (closed that day) added back, then turned into the pool before that day's hand
moves: the blocked-by relations and `Depends on` lines #2631, #2549 and #2622 gained on #2727,
#2722 on #2645 and #2407 on #2649 removed; `focus` on #2279 instead of #2646 (and the `held`
#2279 and the `project` #2646 gained in the same move taken off); #2700's closing comment
dropped. Comments a review never reads (no triage verdict, relay or hold phrase) are trimmed.
"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

from shipmill import pool
from shipmill.pr_plan import _gate
from tests.test_triage_state import open_issue as triage_issue
from tests.test_triage_state import run_script as triage_run

FIXTURE = Path(__file__).parent / "fixtures" / "pool" / "2026-12-13.json"
REPO = "o/r"
BOT = "app[bot]"
T0 = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)


def fixture() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return found


def fixture_pool() -> tuple[pool.Pool, str]:
    data = fixture()
    items = [pool.item_of(n, data["repo"], False) for n in data["issues"]]
    items += [pool.item_of(n, data["repo"], True) for n in data["pulls"]]
    return pool.Pool(data["repo"], {i.ref: i for i in items}), data["viewer"]


def ref(number: int, repo: str = REPO) -> pool.Ref:
    return pool.Ref.of(repo, number)


def issue(
    number: int,
    body: str = "",
    *,
    day: int = 1,
    labels: tuple[str, ...] = (),
    parent: int | None = None,
    blockers: tuple[int, ...] = (),
    comments: tuple[pool.Said, ...] = (),
    edited: str | None = None,
) -> pool.Item:
    at = T0 + dt.timedelta(days=day)
    return pool.Item(
        ref(number),
        False,
        f"issue {number}",
        body,
        at,
        at,
        edited,
        frozenset(labels),
        None if parent is None else ref(parent),
        tuple(ref(b) for b in blockers),
        comments,
    )


def pull(number: int, body: str = "", *, closes: tuple[int, ...] = (), head: str = "a" * 40) -> pool.Item:
    return pool.Item(
        ref(number), True, f"pull {number}", body, T0, T0, None, frozenset(), head=head, closes=tuple(map(ref, closes))
    )


def pool_of(*items: pool.Item) -> pool.Pool:
    return pool.Pool(REPO, {i.ref: i for i in items})


def words(start: int, count: int) -> str:
    """A run of words no other run shares"""
    return " ".join(f"w{start + k}" for k in range(count))


def plan(serves: str) -> str:
    return f"## Plan\n\nServes: {serves}\nFiles: a\nOrder: b\nProof: c\n"


def find(p: pool.Pool, direction: pool.Direction | None = None, slots: int | None = None) -> pool.Findings:
    return pool.find(p, BOT, direction, slots, _gate().plan_serves)


def dupes(p: pool.Pool) -> list[tuple[int, int, int]]:
    return [
        (x.items[0].number, x.items[1].number, int(x.evidence["shared"]))
        for x in find(p).proposals
        if x.kind is pool.Kind.DUPLICATE
    ]


# -- S-145-2: the fixture ------------------------------------------------------------------------


def test_s145_2_the_fixture_proposes_2700_as_a_duplicate_of_2622_first_and_seeds_2727() -> None:
    p, viewer = fixture_pool()
    found = pool.find(p, viewer, None, None, _gate().plan_serves)
    duplicates = [x for x in found.proposals if x.kind is pool.Kind.DUPLICATE]
    assert duplicates[0].items == (pool.Ref.of("shipmill/shipmill", 2700), pool.Ref.of("shipmill/shipmill", 2622))
    assert duplicates[0].evidence["shared"] == 99
    assert all(d.score <= duplicates[0].score for d in duplicates)
    assert {"item": "#2727", "names": "#2622"} in [{k: r[k] for k in ("item", "names")} for r in found.references]


# -- S-145-3: duplicates -------------------------------------------------------------------------


def test_s145_3_twenty_shared_phrases_make_a_duplicate_the_newer_closed() -> None:
    text = words(0, 27)  # 20 eight-word phrases
    assert dupes(pool_of(issue(1, text, day=1), issue(2, text, day=2))) == [(2, 1, 20)]


def test_s145_3_fewer_than_twenty_shared_phrases_make_none() -> None:
    text = words(0, 26)  # 19 phrases
    assert dupes(pool_of(issue(1, text, day=1), issue(2, text, day=2))) == []


def test_s145_3_a_phrase_a_third_open_item_holds_doesnt_count() -> None:
    text = words(0, 27)
    third = issue(3, words(0, 9), day=3)  # holds two of the twenty phrases
    assert dupes(pool_of(issue(1, text), issue(2, text, day=2), third)) == []
    held_by_a_pull = pull(9, words(0, 9))
    assert dupes(pool_of(issue(1, text), issue(2, text, day=2), held_by_a_pull)) == []


def test_s145_3_the_older_is_closed_when_only_the_newer_has_an_open_pull_request() -> None:
    text = words(0, 30)
    items = (issue(1, text, day=1), issue(2, text, day=2))
    assert dupes(pool_of(*items, pull(9, closes=(2,)))) == [(1, 2, 23)]
    assert dupes(pool_of(*items, pull(9, closes=(1, 2)))) == [(2, 1, 23)]


def test_s145_3_a_joined_pair_is_never_a_duplicate() -> None:
    text = words(0, 30)
    hold = pool.Said("maintainer", "OWNER", "On hold: this waits on #1 landing first.", "2026-12-03T00:00:00Z")
    outsider = pool.Said("someone", "NONE", "On hold: this waits on #1 landing first.", "2026-12-03T00:00:00Z")
    joined = {
        "parent": issue(2, text, day=2, parent=1),
        "blocked-by": issue(2, text, day=2, blockers=(1,)),
        "depends on": issue(2, text + "\n\nDepends on #1", day=2),
        "hold sentence": issue(2, text, day=2, comments=(hold,)),
    }
    for how, second in joined.items():
        assert dupes(pool_of(issue(1, text), second)) == [], how
    assert dupes(pool_of(issue(1, text), issue(2, text, day=2, comments=(outsider,)))) == [(2, 1, 23)]


def test_s145_3_each_issue_joins_one_duplicate_and_the_most_shared_ranks_first() -> None:
    a, b, c = words(0, 40), words(100, 30), words(200, 35)
    items = (issue(1, a + " " + b), issue(2, a, day=2), issue(3, b, day=3), issue(4, c, day=4), issue(5, c, day=5))
    assert dupes(pool_of(*items)) == [(2, 1, 33), (5, 4, 28)]  # #1 joins #2 alone, never #3 too


def test_s145_3_fences_and_depends_lines_are_left_out() -> None:
    fenced = "```\n" + words(0, 30) + "\n```"
    assert dupes(pool_of(issue(1, fenced), issue(2, fenced, day=2))) == []


# -- S-145-6: focus ------------------------------------------------------------------------------


def project(head: int, sub: int, held: tuple[int, ...], *, labels: tuple[str, ...] = ()) -> list[pool.Item]:
    """A head, one sub-issue of it, and the open items outside it that the sub-issue holds"""
    return [
        issue(head, labels=("project", *labels)),
        issue(sub, parent=head),
        *(issue(n, blockers=(sub,)) for n in held),
    ]


def focus(*items: pool.Item, slots: int | None = None) -> list[dict[str, Any]]:
    return [dict(x.evidence) for x in find(pool_of(*items), slots=slots).proposals if x.kind is pool.Kind.FOCUS]


def test_s145_6_focus_is_proposed_on_the_head_that_holds_three_when_none_is_in_focus() -> None:
    found = focus(*project(1, 2, (10, 11, 12)), *project(3, 4, (13,)))
    assert [(f["focus"], f["unfocus"], f["slot"]) for f in found] == [("#1", None, {"active": True})]
    assert focus(*project(1, 2, (10, 11)), *project(3, 4, (13,))) == []


def test_s145_6_focus_moves_only_at_twice_what_the_head_in_focus_holds() -> None:
    held = project(3, 4, (20, 21), labels=("focus",))
    assert focus(*project(1, 2, (10, 11, 12)), *held) == []  # 3 < 2 * 2
    found = focus(*project(1, 2, (10, 11, 12, 13)), *held)
    assert [(f["focus"], f["unfocus"]) for f in found] == [("#1", "#3")]


def test_s145_6_a_held_head_takes_a_free_slot_or_holds_the_active_head_holding_fewest() -> None:
    items = [*project(1, 2, (10, 11, 12), labels=("held",)), *project(3, 4, (13,)), *project(5, 6, ())]
    assert focus(*items, slots=3)[0]["slot"] == {"free": True}
    assert focus(*items, slots=2)[0]["slot"] == {"hold": "#5"}
    assert focus(*items)[0]["slot"] == {"free": True}


def test_s145_6_items_inside_the_project_dont_count() -> None:
    inside = [
        issue(10, parent=1, blockers=(2,)),
        issue(11, parent=1, blockers=(2,)),
        issue(12, parent=1, blockers=(2,)),
    ]
    assert focus(issue(1, labels=("project",)), issue(2, parent=1), *inside) == []


# -- S-145-7: the pool against the direction ------------------------------------------------------


def verdict(goals: str) -> pool.Said:
    return pool.Said(BOT, "NONE", f"Triage: **implement**. Serves: {goals}. Why.", "2026-12-02T00:00:00Z")


DIRECTION = pool.Direction(frozenset({"G-1", "G-2", "G-3"}), frozenset({"G-9"}), "d")


def kinds(p: pool.Pool, kind: pool.Kind) -> list[dict[str, Any]]:
    return [dict(x.evidence) for x in find(p, DIRECTION).proposals if x.kind is kind]


def test_s145_7_an_open_goal_no_verdict_or_plan_serves_is_idle() -> None:
    p = pool_of(issue(1, comments=(verdict("G-1"),)), pull(5, plan("G-2")))
    assert [e["goal"] for e in kinds(p, pool.Kind.IDLE_GOAL)] == ["G-3"]


def test_s145_7_a_pull_request_serving_only_goals_not_open_is_no_goal() -> None:
    p = pool_of(
        pull(5, plan("G-7, G-8")),
        pull(6, plan("G-7, G-1")),
        pull(7, plan("G-9")),
        pull(8, plan("quality bar")),
        pull(9, plan("G-7, quality bar (Q-4)")),
        pull(10, "no plan"),
    )
    assert [e["pull"] for e in kinds(p, pool.Kind.NO_GOAL)] == ["#5"]


def test_s145_7_without_a_direction_nothing_is_proposed_against_it() -> None:
    assert [x for x in find(pool_of(pull(5, plan("G-7")))).proposals if x.kind is pool.Kind.NO_GOAL] == []


# -- the ids, fingerprints and seeds --------------------------------------------------------------


def test_a_proposal_keeps_its_id_and_its_fingerprint_follows_its_evidence() -> None:
    text = words(0, 30)
    first = find(pool_of(issue(1, text), issue(2, text, day=2))).proposals[0]
    again = find(pool_of(issue(1, text), issue(2, text, day=2))).proposals[0]
    edited = find(pool_of(issue(1, text), issue(2, text, day=2, edited="2026-12-05T00:00:00Z"))).proposals[0]
    assert first.id == again.id == edited.id and first.fingerprint == again.fingerprint != edited.fingerprint
    assert first.id == pool.proposal_id(pool.Kind.DUPLICATE, (ref(1), ref(2)))


def test_near_seeds_pair_issues_by_their_rare_code_spans_and_skip_joined_ones() -> None:
    a = issue(1, "Run `gate --tick` with `walk.py` and `queue`.")
    b = issue(2, "Then `gate --tick` and `walk.py` fail.")
    c = issue(3, "Unrelated `queue`.")
    found = find(pool_of(a, b, c))
    assert found.near[0]["items"] == ["#1", "#2"] and found.near[0]["spans"] == ["gate --tick", "walk.py"]
    joined = find(pool_of(a, issue(2, "Then `gate --tick` and `walk.py` fail.", parent=1), c))
    assert all(n["items"] != ["#1", "#2"] for n in joined.near)


def test_the_digest_lists_every_item_with_its_joins_pulls_and_spans() -> None:
    found = find(
        pool_of(issue(1, "See `x.py`.", comments=(verdict("G-1"),)), issue(2, blockers=(1,)), pull(5, closes=(1,)))
    )
    first = found.items[0]
    assert first["number"] == "#1" and first["serves"] == ["G-1"] and first["joins"] == ["#2"]
    assert first["pulls"] == ["#5"] and first["spans"] == ["x.py"] and first["kind"] == "issue"


# -- S-145-16: triage reads the record as a proposal ---------------------------------------------


def record_node(author: str, association: str) -> dict[str, Any]:
    node = triage_issue(7, labels=("shipmill-pool-review",))
    node["body"] = "<!-- shipmill:pool-review -->\nPool review"
    node["author"] = {"__typename": "Bot" if author.endswith("[bot]") else "User", "login": author.removesuffix("[bot]")}
    node["authorAssociation"] = association
    node["updatedAt"] = "2026-12-13T10:00:00Z"
    return node


def test_s145_16_triage_state_reads_the_record_as_a_proposal_never_as_work(tmp_path: Path) -> None:
    proc = triage_run(tmp_path, [record_node("shipmill-app[bot]", "NONE")], "--bot-login", "shipmill-app[bot]")
    rows = [json.loads(r) for r in proc.stdout.splitlines()]
    assert [(r["state"], r.get("proposal"), r["note"]) for r in rows] == [
        ("TRIAGED", True, "pool review record: its proposals wait on the maintainer")
    ], proc.stderr


def test_s145_16_an_outsiders_issue_with_the_label_is_work_to_triage(tmp_path: Path) -> None:
    proc = triage_run(tmp_path, [record_node("someone", "NONE")], "--bot-login", "shipmill-app[bot]")
    rows = [json.loads(r) for r in proc.stdout.splitlines()]
    assert [(r["state"], r.get("proposal")) for r in rows] == [("NEW", None)], proc.stderr
