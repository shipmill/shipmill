"""Spec 160 part 3c-4 (#2960): the plan kinds are pairs product intake's session prints with
`shipmill marker render`, and every plan reader reads them through `plan_marks` alone: the plan's
goal, revision and Work ids, a filed item's plan and Work id, a revision, a replacement, a
re-check, an outcome's goal check and a goal's overdue horizon. A plan's answers come from a
relay's keys and a person's reading, never from a relay's line, so a send-back is answer=edit
whatever its reason says. A filed item is found by the sub-issue relation. Legacy lines count for
nothing"""

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

import pytest

from shipmill import cli, item_marks, plan_marks, question_family, readings
from shipmill.agent_marker import marked
from shipmill.errors import ReleaseError
from shipmill.model import ItemRef, Marker
from shipmill.operations import Code, Refused
from shipmill.scripts import plans as PLANS
from shipmill.state import intake

from . import plans

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "product-intake"
REPO = plans.REPO
BOT = "shipmill-app[bot]"
MAINTAINERS = frozenset({"amy"})


def render(capsys: pytest.CaptureFixture[str], kind: str, *keys: str) -> str:
    assert cli.main(["marker", "render", kind, *keys, "-R", REPO]) == 0
    return capsys.readouterr().out.strip()


# -- the writers: the skills' templates print each pair with marker render


RENDERED = [
    ("plan", ("goal=G-2", "rev=3", "work=W-1,W-2"), {"goal": "G-2", "rev": 3, "work": ["W-1", "W-2"]}),
    ("plan-item", ("plan=#5", "work=W-2"), {"plan": "#5", "work": "W-2"}),
    ("plan-revised", ("rev=2",), {"rev": 2}),
    ("plan-replaced", ("by=#9",), {"by": "#9"}),
    ("plan-recheck", (), {}),
    ("plan-outcome", ("goal_check=holds",), {"goal_check": "holds"}),
    ("plan-outcome", (), {}),
    ("goal-overdue", ("goal=G-1", "by=2026-12-31"), {"goal": "G-1", "by": "2026-12-31"}),
    ("goal-overdue", ("goal=G-1", "release=yes"), {"goal": "G-1", "release": True}),
]


@pytest.mark.parametrize(("kind", "args", "keys"), RENDERED, ids=[f"{k}-{' '.join(a)}" for k, a, _ in RENDERED])
def test_s160_3_marker_render_prints_each_plan_pair_plan_marks_writes(
    capsys: pytest.CaptureFixture[str], kind: str, args: tuple[str, ...], keys: dict[str, object]
) -> None:
    assert render(capsys, kind, *args) == plan_marks.pair(kind, REPO, **keys)


def test_s160_7_the_skills_print_every_plan_pair_with_marker_render() -> None:
    texts = "\n".join(p.read_text(encoding="utf-8") for p in (SKILL / "SKILL.md", *(SKILL / "references").glob("*.md")))
    for kind in plan_marks.KINDS:
        assert f"marker render {kind}" in texts, kind
    for line in texts.splitlines():
        assert not re.match(r"\s*<!-- shipmill:(plan|goal-overdue)", line), line  # no pair by hand
    plan_md = (SKILL / "references" / "plan.md").read_text(encoding="utf-8")
    pairs = re.findall(r"^\{item pair: .*\}\n\{plan-item pair: .*\}$", plan_md, re.MULTILINE)
    assert pairs, "a filed item opens with its item pair, the plan-item pair right under it"


def test_s160_3_marker_render_refuses_a_work_list_of_no_w_ids() -> None:
    for work in ("work=W-1,#3", "work=W-1,W-1", "work=1"):
        with pytest.raises(Refused) as refused:
            cli.main(["marker", "render", "plan", "goal=G-1", "rev=1", work, "-R", REPO])
        assert refused.value.refusals[0].code is Code.BAD_ARGUMENTS


@pytest.mark.parametrize("keys", [("goal=G-1",), ("goal=G-1", "by=2026-12-31", "release=yes")], ids=["none", "both"])
def test_s160_3_goal_overdue_takes_exactly_one_of_by_and_release(keys: tuple[str, ...]) -> None:
    with pytest.raises(Refused, match="exactly one of by, release"):
        cli.main(["marker", "render", "goal-overdue", *keys, "-R", REPO])


def test_s160_7_a_goal_overdue_line_with_both_or_neither_is_malformed() -> None:
    from shipmill import marker_text

    for line in (
        "<!-- shipmill:goal-overdue goal=G-1 -->",
        "<!-- shipmill:goal-overdue goal=G-1 by=2026-12-31 release=yes -->",
    ):
        (found,) = marker_text.opening(marked(f"G-1 is overdue.\n{line}"), REPO)
        assert not isinstance(found, Marker)
        assert "exactly one of by, release" in found.why


# -- the readers


def test_s160_7_each_reader_reads_its_pair() -> None:
    body = plans.body("G-2", rev=3, work=("W-1 feature: A", "W-2 fix: B"))
    assert plan_marks.plan(body) == plan_marks.Plan("G-2", 3, ("W-1", "W-2"))
    filed = plans.item(5, "W-2", serves=("G-2",))
    assert plan_marks.item(filed, REPO) == plan_marks.Filed(ItemRef(REPO, 5), "W-2")
    found = item_marks.read(filed, REPO)  # the item pair opens it; each reader finds its own kind
    assert found is not None and [str(g) for g in found.serves] == ["G-2"]
    assert plan_marks.revised(plans.revised(4)) == 4
    assert plan_marks.replaced(plans.replaced(9), REPO) == ItemRef(REPO, 9)
    assert plan_marks.recheck(plans.recheck())
    assert plan_marks.outcome(plans.outcome(goal_check="holds: it shows")) == plan_marks.Outcome("holds")
    assert plan_marks.outcome(plans.outcome(goal_check="can't be run by an agent")) == plan_marks.Outcome("unknown")
    assert plan_marks.outcome(plans.outcome()) == plan_marks.Outcome(None)
    assert plan_marks.overdue(plans.overdue("G-1", "2026-12-31")) == plan_marks.Overdue(
        "G-1", dt.date(2026, 12, 31), False
    )
    released = plan_marks.overdue(plans.overdue("G-1", "1.2.0"))
    assert released is not None and released.horizon == plan_marks.RELEASE


LEGACY = [
    ("plan", "<!-- shipmill:plan goal=G-1 rev=1 -->\n## Goal"),
    ("plan-item", "<!-- shipmill:plan-item #5 W-1 -->\nThe item."),
    ("plan-revised", "<!-- shipmill:plan-revised rev=2 -->\nRevised."),
    ("plan-replaced", "<!-- shipmill:plan-replaced #9 -->"),
    ("plan-recheck", "<!-- shipmill:plan-recheck -->\nNothing."),
    ("plan-outcome", "<!-- shipmill:plan-outcome -->\nGoal check: holds"),
    ("goal-overdue", "<!-- shipmill:goal-overdue G-1 by=2026-12-31 -->"),
]


def _read(kind: str, body: str) -> object:
    """What kind's reader reads from body, None for nothing"""
    if kind == plan_marks.PLAN:
        return plan_marks.plan(body)
    if kind == plan_marks.ITEM:
        return plan_marks.item(body, REPO)
    if kind == plan_marks.REVISED:
        return plan_marks.revised(body)
    if kind == plan_marks.REPLACED:
        return plan_marks.replaced(body)
    if kind == plan_marks.RECHECK:
        return plan_marks.recheck(body) or None
    if kind == plan_marks.OUTCOME:
        return plan_marks.outcome(body)
    return plan_marks.overdue(body)


@pytest.mark.parametrize(("kind", "legacy"), LEGACY, ids=[k for k, _ in LEGACY])
def test_s160_7_a_legacy_line_counts_for_nothing_signed_or_not(kind: str, legacy: str) -> None:
    assert _read(kind, legacy) is None
    assert _read(kind, marked(legacy)) is None


@pytest.mark.parametrize(("kind", "keys"), [(k, v) for k, _, v in RENDERED], ids=[k for k, _, _ in RENDERED])
def test_s160_6_a_persons_quoted_or_malformed_pair_counts_for_nothing(kind: str, keys: dict[str, object]) -> None:
    pair = plan_marks.pair(kind, REPO, **keys)
    assert _read(kind, marked(pair)) is not None
    assert _read(kind, pair) is None  # no agent marker: a person's prose
    assert _read(kind, marked(f"A reply quoting it:\n\n{pair}")) is None  # it opens nothing
    visible, line = pair.splitlines()
    assert _read(kind, marked(f"{visible} (edited)\n{line}")) is None  # its visible line differs


# -- intake reads the pairs alone


def at(hour: int) -> str:
    return f"2026-10-01T{hour:02d}:00:00Z"


def node(
    body: str, hour: int, *, author: str = BOT, association: str = "NONE", cid: int | None = None
) -> dict[str, Any]:
    found: dict[str, Any] = {
        "body": body,
        "createdAt": at(hour),
        "author": {"__typename": "Bot" if author.endswith("[bot]") else "User", "login": author.removesuffix("[bot]")},
        "authorAssociation": association,
    }
    if cid is not None:
        found |= {"databaseId": cid, "lastEditedAt": None}
    return found


def plan_issue(*comments: dict[str, Any], body: str | None = None, state: str = "OPEN") -> dict[str, Any]:
    return {
        "number": 5,
        "title": "Plan for G-1",
        "url": f"https://github.com/{REPO}/issues/5",
        "state": state,
        "stateReason": None if state == "OPEN" else "COMPLETED",
        "createdAt": at(9),
        "lastEditedAt": None,
        "closedAt": None if state == "OPEN" else at(10),
        "body": plans.body(work=("W-1 feature: A", "W-2 fix: B")) if body is None else body,
        "author": {"__typename": "Bot", "login": "shipmill-app"},
        "authorAssociation": "NONE",
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "goal-plan"}]},
        "comments": {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": list(comments)},
    }


def state(issue: dict[str, Any]) -> intake.PlanRow | None:
    return intake.plan_state(
        issue,
        marker="Triage:",
        bot_login=BOT,
        filing=lambda issue, kept: ("PLAN_FILED", f"kept: {', '.join(kept)}"),
        maintainers=MAINTAINERS,
        holds=lambda hold: intake.HoldMet(None, hold.until),
    )


def test_s160_7_plan_state_reads_the_plan_pair_not_the_body() -> None:
    # the pair names W-1 and W-2; the sections no reader reads
    accept = node("accept", 11, author="amy", association="OWNER", cid=31)
    row = state(plan_issue(accept, readings_comment(12, 31, answer="accept")))
    assert row is not None and (row.state, row.goal, row.kept) == ("PLAN_FILED", "G-1", ("W-1", "W-2"))


def test_plan_malformed_is_retired_a_body_with_no_plan_pair_reads_no_row() -> None:
    assert "PLAN_MALFORMED" not in intake.PLAN_ORDER and "PLAN_MALFORMED" not in intake.PLAN_ACTION
    legacy = marked("<!-- shipmill:plan goal=G-1 rev=1 -->\n## Goal\n\nG-1: text\n")
    assert state(plan_issue(body=legacy)) is None
    assert intake.plan_goal(plan_issue(body=legacy)) is None


def test_s160_7_revision_recheck_replacement_and_outcome_count_from_their_pairs_by_the_bot() -> None:
    legacy = node("<!-- shipmill:plan-revised rev=2 -->", 12)
    person = node(plans.revised(2), 12, author="amy", association="OWNER")
    assert intake.revision_at(plan_issue(legacy, person), BOT) == dt.datetime(2026, 10, 1, 9, tzinfo=dt.UTC)
    assert intake.revision_at(plan_issue(node(plans.revised(2), 12)), BOT) == dt.datetime(
        2026, 10, 1, 12, tzinfo=dt.UTC
    )
    assert intake.replaced(plan_issue(node(plans.replaced(9), 12)), BOT)
    assert not intake.replaced(plan_issue(node("<!-- shipmill:plan-replaced #9 -->", 12)), BOT)
    closed = plan_issue(node(plans.outcome(goal_check="holds: yes"), 11), state="CLOSED")
    outcome = intake.plan_outcome(closed, BOT)
    assert outcome is not None and intake.goal_check_holds(outcome["body"])
    hand = plan_issue(node("<!-- shipmill:plan-outcome -->\nGoal check: holds", 11, author="amy", association="OWNER"))
    assert intake.plan_outcome({**hand, "state": "CLOSED", "closedAt": at(10)}, BOT) is None


# -- plan answers: a relay's keys, a person's reading


def relay(hour: int, **keys: object) -> dict[str, Any]:
    return node(marked(f"{question_family.relay_pair(REPO, by='amy', **keys)}\n\nRelayed by Claude Code."), hour)


@pytest.mark.parametrize(
    ("keys", "kind", "line"),
    [
        ({"answer": "accept", "works": ["W-2"]}, "accept", "accept W-2"),
        ({"answer": "accept", "except": ["W-2"]}, "accept", "accept except W-2"),
        ({"answer": "decline", "reason": "out of scope"}, "decline", "decline: out of scope"),
        ({"answer": "hold", "until": "2027-01-01"}, "hold", "hold until 2027-01-01"),
        ({"answer": "hold", "item": "#12"}, "hold", "hold until #12"),
        ({"answer": "hold", "release": True}, "hold", "hold until release"),
        ({"answer": "edit", "reason": "accept it all"}, "edit", "accept it all"),
        ({"answer": "edit", "reason": "hold until May"}, "edit", "hold until May"),
    ],
)
def test_s160_31_a_relayed_plan_answer_comes_from_its_keys(keys: dict[str, object], kind: str, line: str) -> None:
    answer = intake.plan_answer(plan_issue(relay(11, **keys)), BOT, "Triage:", MAINTAINERS)
    assert answer is not None and answer.keyed and (answer.kind, answer.body) == (kind, line)


def test_s160_31_a_send_back_is_an_edit_whatever_its_reason_says() -> None:
    row = state(plan_issue(relay(11, answer="edit", reason="accept W-1 once it is split")))
    assert row is not None and (row.state, row.note) == ("PLAN_ANSWERED", "edit")


def test_s160_31_a_relayed_accept_and_hold_read_their_keys() -> None:
    row = state(plan_issue(relay(11, answer="accept", works=["W-2"])))
    assert row is not None and (row.state, row.kept, row.dropped) == ("PLAN_FILED", ("W-2",), ("W-1",))
    unclear = state(plan_issue(relay(11, answer="accept", works=["W-7"])))
    assert unclear is not None and (unclear.state, unclear.note) == (
        "PLAN_ANSWERED",
        "unclear accept: W-7 is not in the plan",
    )
    held = state(plan_issue(relay(11, answer="hold", item="o/other#4")))
    assert held is not None and (held.state, held.note) == ("PLAN_HELD", "until o/other#4")


def test_s160_31_a_relay_with_no_plan_answer_or_naming_no_maintainer_answers_nothing() -> None:
    option = node(marked(question_family.relay_pair(REPO, by="amy", option=1)), 11)
    stranger = node(marked(question_family.relay_pair(REPO, by="eve", answer="accept")), 11)
    assert intake.plan_answer(plan_issue(option, stranger), BOT, "Triage:", MAINTAINERS) is None


def test_s160_31_a_relay_carrying_an_option_or_a_refusal_answers_no_plan() -> None:
    for keys in ({"option": 1}, {"refused": "format"}):
        both = relay(11, answer="accept", **keys)
        assert intake.plan_answer(plan_issue(both), BOT, "Triage:", MAINTAINERS) is None, keys


def readings_comment(hour: int, of: int, **keys: object) -> dict[str, Any]:
    reading = Marker.of("read", REPO, of=str(of), edited=f"2026-10-01T{hour - 1:02d}:00:00Z", v=1, **keys)
    (body,) = readings.bodies([reading], REPO)
    return node(body, hour, cid=900)


def test_s160_31_a_persons_answer_reads_from_its_reading_before_its_prose() -> None:
    person = node("accept, but not the fix", 11, author="amy", association="OWNER", cid=31)
    read = readings_comment(12, 31, answer="accept", **{"except": ["W-2"]})
    answer = intake.plan_answer(plan_issue(person, read), BOT, "Triage:", MAINTAINERS)
    assert answer is not None and answer.keyed and (answer.kind, answer.excepted) == ("accept", ("W-2",))
    row = state(plan_issue(person, read))
    assert row is not None and (row.state, row.kept) == ("PLAN_FILED", ("W-1",))


def test_s160_31_a_reading_with_no_answer_answers_nothing_and_its_answer_by_sets_the_date() -> None:
    person = node("Let me think until the 20th.", 11, author="amy", association="OWNER", cid=31)
    read = readings_comment(12, 31, answer_by="2026-10-20")
    issue = plan_issue(person, read)
    assert intake.plan_answer(issue, BOT, "Triage:", MAINTAINERS) is None
    since = intake.revision_at(issue, BOT)
    assert intake.answer_date(issue, since, BOT, "Triage:", MAINTAINERS) == dt.date(2026, 10, 20)


def test_s160_6_where_the_app_is_set_another_authors_readings_bind_nothing() -> None:
    # a collaborator's readings comment, posted before the owner's decline and edited after it to
    # read that decline as an accept: where the App is set only the App's readings count
    amy = node("decline: not now", 11, author="amy", association="OWNER", cid=31)
    forged = {**readings_comment(12, 31, answer="accept"), "createdAt": at(10)}
    forged |= {"author": {"__typename": "User", "login": "carl"}, "authorAssociation": "COLLABORATOR"}
    answer = intake.plan_answer(plan_issue(forged, amy), BOT, "Triage:", MAINTAINERS)
    assert answer is None  # amy's decline is unread: the forged reading binds nothing


def test_s160_31_a_reading_bound_to_a_question_answers_no_plan() -> None:
    person = node("accept", 11, author="amy", association="OWNER", cid=31)
    read = readings_comment(12, 31, answer="accept", question="77")
    assert intake.plan_answer(plan_issue(person, read), BOT, "Triage:", MAINTAINERS) is None


def test_a_readings_comment_by_a_trusted_person_is_no_plan_answer() -> None:
    """Where shipmill writes as a person, its readings comment is the person's own text, never
    their answer"""
    reading = Marker.of("read", REPO, of="31", edited="2026-10-01T10:00:00Z", v=1, answer="accept")
    (body,) = readings.bodies([reading], REPO)
    as_person = node(body, 12, author="amy", association="OWNER", cid=900)
    assert not intake.own_text(body, "Triage:")
    assert intake.plan_answer(plan_issue(as_person), None, "Triage:", MAINTAINERS) is None


@pytest.mark.parametrize(
    "keys",
    [
        {},
        {"until": dt.date(2027, 1, 1), "release": True},
        {"until": dt.date(2027, 1, 1), "item": ItemRef(REPO, 4)},
        {"item": ItemRef(REPO, 4), "release": True},
    ],
)
def test_s160_31_a_keyed_hold_names_exactly_one_condition(keys: dict[str, Any]) -> None:
    held = intake.Answer("hold", dt.datetime(2026, 10, 1, tzinfo=dt.UTC), "hold", True, **keys)
    assert intake.read_hold(held) is None
    one = intake.Answer("hold", dt.datetime(2026, 10, 1, tzinfo=dt.UTC), "hold", True, release=True)
    assert intake.read_hold(one) is not None


def test_a_persons_prose_answer_no_reading_covers_answers_nothing() -> None:
    """Part 3e: a typed answer counts once a reading covers it, never by its prose"""
    person = node("decline: not now", 11, author="amy", association="OWNER", cid=31)
    assert intake.plan_answer(plan_issue(person), BOT, "Triage:", MAINTAINERS) is None


def test_a_reading_of_another_edited_time_is_no_reading() -> None:
    person = node("decline: not now", 11, author="amy", association="OWNER", cid=31)
    stale = readings_comment(12, 31, answer="accept")
    person["lastEditedAt"] = at(13)  # edited after it was read
    assert intake.plan_answer(plan_issue(person, stale), BOT, "Triage:", MAINTAINERS) is None


# -- plans.py finds a filed item by the sub-issue relation (D10)


def carriers_run(subs: list[dict[str, Any]], body: str, labelled: list[dict[str, Any]] | None = None) -> Any:
    """GitHub answering the items query with subs, the plan's sub-issues, and the `project`
    issues query with labelled, the repo's issues so labelled (newest first)"""
    asked: list[str] = []

    def run(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        asked.append(query)
        assert "search(" not in query  # never a search for the pair's text
        if "filedItems: issues" in query:
            assert 'labels: ["project"]' in query and "states: [OPEN, CLOSED]" in query
            listed = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": labelled or []}
            return {"data": {"repository": {"filedItems": listed}}}
        page = {"pageInfo": {"hasNextPage": False}, "nodes": subs}
        return {"data": {"repository": {"issue": {"number": 5, "body": body, "planItems": page}}}}

    return run


def sub(number: int, body: str, *, repo: str = REPO, association: str = "NONE") -> dict[str, Any]:
    return {
        "number": number,
        "body": body,
        "milestone": None,
        "author": {"__typename": "Bot", "login": "shipmill-app"},
        "authorAssociation": association,
        "repository": {"nameWithOwner": repo},
    }


def test_s160_7_plan_carriers_finds_filed_items_by_the_sub_issue_relation() -> None:
    body = plans.body(work=("W-1 feature: A", "W-2 fix: B", "W-3 fix: C"))
    subs = [
        sub(11, plans.item(5, "W-1", serves=("G-1",))),
        sub(12, plans.item(6, "W-2")),  # another plan's item, linked here by mistake
        sub(13, marked("<!-- shipmill:plan-item #5 W-3 -->\nlegacy")),  # a legacy line counts for nothing
        sub(14, plans.item(5, "W-2"), repo="o/other"),  # another repository's
    ]
    plan, found = PLANS.plan_carriers(f"{REPO}#5", BOT, carriers_run(subs, body))
    assert [(item.id, None if c is None else c.number) for item, c in found] == [
        ("W-1", 11),
        ("W-2", None),
        ("W-3", None),
    ]
    assert plan.goal == "G-1"


def test_s160_7_an_item_filed_and_not_linked_is_found_then_linked_never_filed_twice(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The run stopped between opening W-2's issue (#15, labelled project) and linking it under
    the plan, or the link exited 2: the next pass reads W-2 filed and not linked, links it, and
    files nothing for it"""
    body = plans.body(work=("W-1 feature: A", "W-2 fix: B", "W-3 fix: C"))
    linked = [sub(11, plans.item(5, "W-1"))]
    cut_off = [
        sub(16, plans.item(5, "W-2")) | {"author": {"__typename": "User", "login": "x"}},  # an outsider's copy
        sub(15, plans.item(5, "W-2")),  # opened, the link never ran
        sub(14, plans.item(5, "W-3")) | {"author": {"__typename": "User", "login": "x"}},  # an outsider's
        sub(4, plans.item(5, "W-3")),  # older than the plan: never a filed item, the read stops here
    ]
    _, found = PLANS.plan_carriers(f"{REPO}#5", BOT, carriers_run(linked, body, cut_off))
    assert [(item.id, None if c is None else (c.number, c.linked)) for item, c in found] == [
        ("W-1", (11, True)),
        ("W-2", (15, False)),
        ("W-3", None),
    ]
    assert (
        PLANS.main(["items", f"{REPO}#5", "--bot-login", BOT, "--json"], run=carriers_run(linked, body, cut_off)) == 0
    )
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(row["id"], row["issue"], row["linked"]) for row in rows] == [
        ("W-1", 11, True),
        ("W-2", 15, False),  # the skill links it (step 2) and never opens it again
        ("W-3", None, None),
    ]
    assert PLANS.main(["items", f"{REPO}#5", "--bot-login", BOT], run=carriers_run(linked, body, cut_off)) == 0
    assert capsys.readouterr().out.splitlines()[1].endswith("(not linked)")
    # once linked, it is the plan's sub-issue and reads linked; the labelled read is not asked
    now = [*linked, sub(15, plans.item(5, "W-2")), sub(17, plans.item(5, "W-3"))]
    asked: list[str] = []
    run = carriers_run(now, body, cut_off)

    def recorded(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        asked.append(query)
        return dict(run(query, variables))

    _, after = PLANS.plan_carriers(f"{REPO}#5", BOT, recorded)
    assert [(c.number, c.linked) for _, c in after if c is not None] == [(11, True), (15, True), (17, True)]
    assert len(asked) == 1 and "filedItems" not in asked[0]


def test_s160_7_the_labelled_read_pages_until_it_reaches_the_plan() -> None:
    body = plans.body(work=("W-1 feature: A",))
    pages = {
        None: ([sub(30, plans.item(5, "W-2"))], True, "c1"),
        "c1": ([sub(9, plans.item(5, "W-1")), sub(5, "the plan")], True, "c2"),
    }
    cursors: list[str | None] = []

    def run(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        if "filedItems" not in query:
            empty = {"pageInfo": {"hasNextPage": False}, "nodes": []}
            return {"data": {"repository": {"issue": {"number": 5, "body": body, "planItems": empty}}}}
        cursors.append(variables.get("cursor"))
        nodes, more, end = pages[variables.get("cursor")]
        listed = {"pageInfo": {"hasNextPage": more, "endCursor": end}, "nodes": nodes}
        return {"data": {"repository": {"filedItems": listed}}}

    _, found = PLANS.plan_carriers(f"{REPO}#5", BOT, run)
    assert [(c.number, c.linked) for _, c in found if c is not None] == [(9, False)]
    assert cursors == [None, "c1"]  # a page reaching the plan's number ends the read


def test_plans_parse_reads_a_pair_past_leading_blank_lines() -> None:
    body = plans.body(work=("W-1 feature: A",), signed=False)
    plan, problems = PLANS.parse("\n\n" + body, None)
    assert problems == [] and plan is not None and plan.goal == "G-1"
    _, stray = PLANS.parse("Note.\n" + body, None)
    assert stray and stray[0][0] == 1  # a line before the pair is still refused


def test_plans_check_refuses_a_pair_whose_work_differs_from_the_work_section() -> None:
    body = (
        plans.body(work=("W-1 feature: A", "W-2 fix: B"))
        .replace("work=W-1,W-2", "work=W-1")
        .replace("W-1, W-2.", "W-1.")
    )
    plan, problems = PLANS.parse(body, None)
    assert plan is None and any("work names W-1, and the Work section lists W-1, W-2" in rule for _, rule in problems)
    draft = plans.body(signed=False)  # a session's draft file, before shipmill gh marks it
    assert PLANS.parse(draft, None)[0] is not None


# -- goal-overdue's horizon: a date, or the next release


def test_s106_5_a_review_answers_its_date_or_any_release_horizon() -> None:
    issues = [
        {
            "number": 1,
            "body": plans.overdue("G-1", "2026-12-31"),
            "author": {"__typename": "Bot", "login": "shipmill-app"},
        },
        {"number": 2, "body": plans.overdue("G-2", "1.2.0"), "author": {"__typename": "Bot", "login": "shipmill-app"}},
        {"number": 3, "body": plans.overdue("G-3", "2026-12-31"), "author": {"__typename": "User", "login": "eve"}},
    ]

    def run(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": issues}
        return {"data": {"repository": {"issues": page}}}

    assert intake.reviewed(REPO, BOT, run) == {("G-1", "2026-12-31"), ("G-2", plan_marks.RELEASE)}
    dated = intake.Goal("G-1", "text", "goal", None, "2026-12-31", True)
    released = intake.Goal("G-2", "text", "goal", None, "v1.3.0", None)
    assert (intake.horizon_of(dated), intake.horizon_of(released)) == ("2026-12-31", plan_marks.RELEASE)


def test_plan_marks_refuses_a_kind_of_another_family() -> None:
    with pytest.raises(ReleaseError, match="no plan kind"):
        plan_marks.pair("verdict", word="plan")
