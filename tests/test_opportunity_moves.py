"""`opportunity accept` and `decline`: their own rules; `test_relay_commands` holds what they share"""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill import question_family
from shipmill.agent_marker import marked
from shipmill.domain.items import intake_rows
from shipmill.state import intake

from . import questions, threads
from .write_world import BOT, CONFIG, REPO, World, comment, landed

MARKER = "Triage:"
MAINTAINERS = frozenset({"amy"})
ASKED = comment(101, BOT, questions.question("which goal?", ("G-5", "a new one"), to="amy"))
ACCEPT = ("opportunity", "accept", "7")
DECLINE = ("opportunity", "decline", "7", "--by", "amy", "--reason")
DIRECTION = (
    "# Demo\n\n## Mission\n\nShip widgets.\n\n## Users\n\n- U-1: Buyers\n\n## Goals\n\n"
    "- G-1: Held: Releases ship each week. Threshold: one a week. Source: `shipmill metrics`\n"
    "- G-2: Buyers can track a widget. Check: `track` names its van. By: 2026-10-31. Met: 2026-10-20\n"
    "- G-3: Buyers can pay. Check: `pay` takes a card. By: 2026-10-31. Dropped: 2026-10-21: no buyers\n"
    "- G-4: Widgets are fast\n"
    "- G-5: Buyers can return a widget. Check: `return` files it. By: 2026-12-31\n\n"
    "## Non-goals\n\n- N-1: Vans\n\n## Quality bar\n\n- Q-1: Tests pass\n"
)


def wish(tmp_path: Path, **kw: Any) -> World:
    world = World.at(tmp_path, **{"labels": ("opportunity",), **kw})
    (world.root / "docs").mkdir()
    (world.root / "docs" / "product.md").write_text(DIRECTION, encoding="utf-8")
    landed(world.root, CONFIG)
    return world


def relay(**keys: object) -> str:
    return marked(f"{question_family.relay_pair(REPO, by='amy', **keys)}\n\nRelayed by Claude Code.")


# proves: S-171-26, S-107-7, S-108-7, S-160-31
@pytest.mark.parametrize(
    ("goal", "keys", "reads"),
    [
        ("G-5", {"goal": "G-5"}, "G-5"),
        ("g-5", {"goal": "G-5"}, "G-5"),
        ("G-1", {"goal": "G-1"}, "G-1"),  # a standing measure (#2404, D-173)
        ("new", {"new_goal": True}, intake.NEW_GOAL),
    ],
)
def test_s108_7_accept_names_the_goal_and_labels_it_planned(
    tmp_path: Path, goal: str, keys: dict[str, object], reads: str
) -> None:
    world = wish(tmp_path)
    done = world.run(*ACCEPT, goal, "--by", "amy")
    assert (done.code, world.bodies, world.labels) == (
        0,
        [relay(answer="accept", **keys)],
        ["opportunity", "planned"],
    )
    assert intake_rows.opportunity_state(world.node(), "planned", BOT)[0] == "ACCEPTED"
    assert intake.accept_goal(world.node(), MARKER, BOT, MAINTAINERS) == reads


def test_s108_7_accept_on_a_planned_one_names_its_goal_alone(tmp_path: Path) -> None:
    world = wish(tmp_path, labels=("opportunity", "planned", "needs-decision"), comments=(ASKED,))
    done = world.run(*ACCEPT, "G-5", "--by", "amy")
    assert (done.code, done.json["label_removed"]) == (0, True)  # the question that asked for the goal
    assert len(world.steps) == 2 and world.labels == ["opportunity", "planned"]


# proves: S-108-8, S-108-9, S-171-2
@pytest.mark.parametrize(
    ("kw", "args", "codes", "said"),
    [
        ({"labels": ()}, (*ACCEPT, "G-5"), ["NOT_THIS_KIND"], "isn't labelled `opportunity`"),
        ({"state": "closed"}, (*ACCEPT, "G-5"), ["ITEM_CLOSED"], "is closed"),
        ({"comments": (ASKED,)}, (*ACCEPT, "G-5"), ["OPEN_QUESTION"], "open needs-decision question"),
        ({}, (*ACCEPT, "G-2"), ["GOAL_NOT_OPEN"], "G-2 is no open goal"),
        ({}, (*ACCEPT, "G-3"), ["GOAL_NOT_OPEN"], "G-3 is no open goal"),
        ({}, (*ACCEPT, "G-4"), ["GOAL_NOT_OPEN"], "G-4 is no open goal"),
        ({}, (*ACCEPT, "G-9"), ["GOAL_NOT_OPEN"], "G-9 is no open goal"),
        ({}, (*ACCEPT, " "), ["BAD_ARGUMENTS"], "is empty"),
        (
            {"labels": ("opportunity", "planned")},
            ("opportunity", "decline", "7", "--reason", "no"),
            ["MOVE_CONFLICT"],
            "is accepted",
        ),
        ({}, ("opportunity", "decline", "7", "--reason", " "), ["BAD_ARGUMENTS"], "is empty"),
        ({}, ("opportunity", "decline", "7", "--reason", "one\ntwo"), ["BAD_ARGUMENTS"], "several lines"),
        ({}, ("opportunity", "decline", "7"), ["BAD_ARGUMENTS"], "--reason"),
        ({"pull": True}, ("opportunity", "decline", "7", "--reason", "no"), ["NOT_THIS_KIND"], "pull request"),
    ],
)
def test_s108_8_a_move_its_reader_wouldnt_count_is_refused(
    tmp_path: Path, kw: dict[str, Any], args: tuple[str, ...], codes: list[str], said: str
) -> None:
    world = wish(tmp_path, **kw)
    done = world.run(*args, "--by", "amy")
    assert (done.code, done.codes, world.steps) == (2, codes, [])
    assert said in done.json["refusals"][0]["message"]


# proves: S-108-9
def test_s108_9_decline_closes_it_and_intake_reads_its_reason(tmp_path: Path) -> None:
    world = wish(tmp_path)
    assert world.run(*DECLINE, "another tool covers it").code == 0
    assert world.bodies == [relay(answer="decline", reason="another tool covers it")]
    assert (world.item["issue"]["state"], world.item["issue"]["state_reason"]) == ("closed", "not_planned")
    read = intake_rows.opportunity_state(world.node(), "planned", BOT)
    assert read == ("DECLINED", "another tool covers it")


def typed(at: str, *, read: bool) -> list[dict[str, Any]]:
    """amy's own decline, and with read the App's reading of it with its reason (spec 160 section 3)"""
    said = "Not for now: the tool covers it."
    reading = threads.reading(501, at, repo=REPO, answer="decline", why=said)
    return [comment(501, "amy", said, at, "OWNER"), *([comment(502, BOT, reading, at)] if read else [])]


@pytest.mark.parametrize(
    ("minutes", "read", "code"),
    [(10, True, 2), (10, False, 0), (90, True, 0)],
    ids=["read in the hour before", "read by nobody", "older than the hour"],
)
def test_s108_9_a_reason_intake_would_read_first_refuses_another(
    tmp_path: Path, minutes: int, read: bool, code: int
) -> None:
    at = f"{dt.datetime(2026, 12, 24, 12, tzinfo=dt.UTC) - dt.timedelta(minutes=minutes):%Y-%m-%dT%H:%M:%SZ}"
    world = wish(tmp_path, comments=(comment(500, "bob", "+1", at), *typed(at, read=read)))
    done = world.run(*DECLINE, "no")
    assert done.code == code
    if code:
        assert (done.codes, world.steps) == (["NOT_READ_BACK"], [])
        assert "oldest comment of the hour before the close" in done.json["refusals"][0]["message"]


def test_s108_9_a_retry_after_the_hour_posts_the_reason_again(tmp_path: Path) -> None:
    world = wish(tmp_path)
    world.fail(1, "HTTP 502: Bad Gateway")
    assert world.run(*DECLINE, "no").code == 2
    world.item["comments"][0]["created_at"] = "2026-12-24T10:00:00Z"
    done = world.run(*DECLINE, "no")
    assert (done.code, done.json["already"], len(world.bodies)) == (0, False, 2)
    assert intake_rows.opportunity_state(world.node(), "planned", BOT) == ("DECLINED", "no")


@pytest.mark.parametrize(("labels", "code"), [(("human",), 2), (("role:legal",), 2), (("bug",), 0)])
def test_1313_a_decline_never_closes_over_a_persons_open_step(
    tmp_path: Path, labels: tuple[str, ...], code: int
) -> None:
    world = wish(tmp_path)
    world.item["subs"] = [
        {
            "html_url": f"https://github.com/{REPO}/issues/{number}",
            "state": state,
            "labels": [{"name": name} for name in names],
        }
        for number, state, names in ((8, "open", labels), (9, "closed", ("human",)))
    ]
    done = world.run(*DECLINE, "no")
    assert done.code == code
    if code:
        assert (done.codes, world.steps) == (["MOVE_CONFLICT"], [])
        assert "#8" in done.json["refusals"][0]["message"] and "#9" not in done.json["refusals"][0]["message"]
