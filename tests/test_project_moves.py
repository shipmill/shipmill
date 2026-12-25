"""The seven moves of `project`: their own rules; `test_relay_commands` holds what they share"""

from pathlib import Path
from typing import Any

import pytest

from shipmill import question_family
from shipmill.agent_marker import marked
from shipmill.commands import project_add, project_focus, project_hold
from shipmill.commands.frame import Desk, desk
from shipmill.domain.items import project_rows
from shipmill.ops.moves import MoveHub
from shipmill.ops.project_moves import Heads
from shipmill.state import intake

from . import questions
from .test_intake_projects import check, head
from .write_world import BOT, REPO, World, comment, heads_in, item

ASKED = comment(101, BOT, questions.question("idle", ("continue", "hold", "stop"), to="amy"))
MARKER = "Triage:"


def asked_again(second: str) -> tuple[dict[str, Any], ...]:
    """An ask answered at one head, then asked at this one"""
    first, again = (questions.question(zone="scope", head=head, asked_for=("a",), to="amy") for head in (HEAD, second))
    taken = marked(question_family.relay_pair(REPO, by="amy", question="101", option=1))
    return comment(101, BOT, first), comment(102, BOT, taken), comment(103, BOT, again)


HEAD = "a" * 40
ASKED_AGAIN = asked_again("b" * 40)


def world_of(tmp_path: Path, labels: tuple[str, ...], *, heads: Heads | None = None, **kw: Any) -> World:
    """Item 7 with these labels, its open check issue #50 and the closed #51"""
    world = World.at(tmp_path, labels=labels, **kw)
    for number, state in ((50, "open"), (51, "closed")):
        world.replay.state["items"][str(number)] = {"issue": {**item(state=state), "number": number}, "comments": []}
    if heads is not None:
        world.heads = heads
    return world


def relay(word: str | None = None, *prose: str, **keys: object) -> str:
    lines = [] if word is None else [f"Move: {word}"]
    pair = question_family.relay_pair(REPO, by="amy", **keys)
    return marked("\n".join((pair, "", "Relayed by Claude Code.", *lines, *prose)))


def state(labels: tuple[str, ...], subs: tuple[dict[str, Any], ...] = ()) -> tuple[str, str]:
    """The head's state as intake reads it with these labels"""
    row = project_rows.project_row(head(labels=labels, association="NONE", author="x", labelled_by=BOT, subs=subs), BOT)
    assert row is not None
    return row.state, row.note


# proves: S-171-26, S-108-1, S-108-2
@pytest.mark.parametrize(
    ("verb", "before", "body", "after", "reads"),
    [
        ("add", (), relay("project"), ("project",), "PROJECT_ACTIVE"),
        ("focus", ("project",), relay("focus"), ("project", "focus"), "PROJECT_FOCUS"),
        ("unfocus", ("project", "focus"), relay("unfocus"), ("project",), "PROJECT_ACTIVE"),
        ("continue", ("project",), relay(answer="continue"), ("project",), "PROJECT_ACTIVE"),
        ("hold", ("project",), relay(answer="hold"), ("project", "held"), "PROJECT_HELD"),
        ("resume", ("project", "held"), relay("resume"), ("project",), "PROJECT_ACTIVE"),
    ],
)
def test_s108_2_a_move_posts_its_relay_and_moves_its_label(
    tmp_path: Path, verb: str, before: tuple[str, ...], body: str, after: tuple[str, ...], reads: str
) -> None:
    world = world_of(tmp_path, before)
    done = world.run("project", verb, "7", "--by", "amy")
    assert (done.code, done.json["command"]) == (0, f"project {verb}")
    assert (world.bodies, tuple(world.labels)) == ([body], after)
    assert state(after, (check(),))[0] == reads


# proves: S-107-6, S-160-31
def test_s107_6_a_stop_gives_its_reason_to_intake(tmp_path: Path) -> None:
    world = world_of(tmp_path, ("project",))
    assert world.run("project", "stop", "7", "--reason", "merged elsewhere", "--by", "amy").code == 0
    assert world.bodies == [relay(answer="stop", reason="merged elsewhere")]
    assert intake.stop_reason(world.node(), BOT, MARKER, frozenset({"amy"})) == "merged elsewhere"


@pytest.mark.parametrize(("verb", "after"), [("continue", ["project"]), ("hold", ["project", "held"])])
def test_s108_2_an_answer_to_the_idle_question_takes_its_label_off(tmp_path: Path, verb: str, after: list[str]) -> None:
    asked = world_of(tmp_path / "asked", ("project", "needs-decision"), comments=(ASKED,))
    assert asked.run("project", verb, "7", "--by", "amy").json["label_removed"]
    assert asked.labels == after
    stale = world_of(tmp_path / "stale", ("project", "needs-decision"))
    done = stale.run("project", verb, "7", "--by", "amy")
    assert (done.code, done.json["label_removed"]) == (0, False)  # the label stays: no question to answer
    assert "needs-decision" in stale.labels


# proves: S-171-3
def test_s171_3_changed_a_second_continue_posts_nothing(tmp_path: Path) -> None:
    world = world_of(tmp_path, ("project",))
    assert not world.run("project", "continue", "7", "--by", "amy").json["already"]
    again = world.run("project", "continue", "7", "--by", "amy")
    assert (again.code, again.json["already"], len(world.bodies)) == (0, True, 1)


# proves: S-108-3, S-108-4, S-171-2
@pytest.mark.parametrize(
    ("verb", "kw", "heads", "code", "said"),
    [
        ("focus", {"labels": ("project",), "pull": True}, None, "NOT_THIS_KIND", "is a pull request"),
        ("focus", {"labels": ("project",), "state": "closed"}, None, "ITEM_CLOSED", "is closed"),
        ("continue", {"labels": ("project",), "state": "closed"}, None, "ITEM_CLOSED", "is closed"),
        ("continue", {"labels": ()}, None, "NOT_THIS_KIND", "isn't labelled `project`"),
        ("stop", {"labels": ("project",)}, None, "BAD_ARGUMENTS", "needs --reason"),
        ("focus", {"labels": ("project",), "comments": (ASKED,)}, None, "OPEN_QUESTION", "open needs-decision"),
        ("add", {"labels": (), "comments": (ASKED,)}, None, "OPEN_QUESTION", "open needs-decision"),
        ("focus", {"labels": ("project",), "comments": ASKED_AGAIN}, None, "OPEN_QUESTION", "open needs-decision"),
        ("add", {"labels": ("goal-plan",)}, None, "NOT_THIS_KIND", "is a goal's plan"),
        ("add", {"labels": (), "title": "Check: it shows"}, None, "NOT_THIS_KIND", "is a check issue"),
        ("add", {"labels": ("project",)}, None, "NOT_THIS_KIND", "labelled `project` already"),
        ("focus", {"labels": ("project",)}, Heads(), "NOT_THIS_KIND", "no project head"),
        ("hold", {"labels": ("project",)}, Heads(), "NOT_THIS_KIND", "no project head"),
        ("focus", {"labels": ("project",)}, heads_in("PROJECT_STOP_DUE"), "MOVE_CONFLICT", "stop pending"),
        ("hold", {"labels": ("project",)}, heads_in("PROJECT_STOP_DUE"), "MOVE_CONFLICT", "stop pending"),
        ("resume", {"labels": ("project", "held")}, heads_in("PROJECT_STOP_DUE"), "MOVE_CONFLICT", "stop pending"),
        ("focus", {"labels": ("project", "focus")}, None, "MOVE_CONFLICT", "in focus already"),
        ("unfocus", {"labels": ("project",)}, None, "MOVE_CONFLICT", "no focus to take off"),
        ("hold", {"labels": ("project", "held")}, None, "MOVE_CONFLICT", "labelled `held` already"),
        ("resume", {"labels": ("project",)}, None, "MOVE_CONFLICT", "no hold to lift"),
        ("resume", {"labels": ("project", "held")}, heads_in("PROJECT_HELD", None), "MOVE_CONFLICT", "no open check"),
        ("resume", {"labels": ("project", "held")}, heads_in("PROJECT_HELD", 51), "MOVE_CONFLICT", "no open check"),
        (
            "resume",
            {"labels": ("project", "held")},
            heads_in("PROJECT_HELD", room=0),
            "MOVE_CONFLICT",
            "(2 of 2 active)",
        ),
    ],
)
def test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused(
    tmp_path: Path, verb: str, kw: dict[str, Any], heads: Heads | None, code: str, said: str
) -> None:
    world = world_of(tmp_path, heads=heads, **kw)
    done = world.run("project", verb, "7", "--by", "amy")
    assert (done.code, done.codes, world.steps) == (2, [code], [])
    assert said in done.json["refusals"][0]["message"]


def test_2737_a_question_its_earlier_answer_settles_holds_no_move(tmp_path: Path) -> None:
    world = world_of(tmp_path, ("project",), comments=asked_again(HEAD))
    assert world.run("project", "focus", "7", "--by", "amy").code == 0


def test_s171_2_a_move_names_every_rule_it_breaks_at_once(tmp_path: Path) -> None:
    world = world_of(tmp_path, ("project",), comments=(ASKED,), heads=heads_in("PROJECT_STOP_DUE"))
    done = world.run("project", "resume", "7", "--by", "bob", "--note", "a\nb")
    assert done.codes == ["NOT_MAINTAINER", "BAD_ARGUMENTS", "OPEN_QUESTION", "MOVE_CONFLICT", "MOVE_CONFLICT"]


def test_s171_2_each_refusal_of_a_resume_has_its_own_fix(tmp_path: Path) -> None:
    world = world_of(tmp_path, ("project", "held"), heads=heads_in("PROJECT_HELD", None, room=0))
    done = world.run("project", "resume", "7", "--by", "amy")
    check, slot = done.json["refusals"]
    assert "no open check" in check["message"] and "project check 7 --title" in check["fix"]
    assert "no slot free" in slot["message"] and slot["fix"] is None


def test_s108_4_resume_with_a_slot_free_starts_the_head(tmp_path: Path) -> None:
    world = world_of(tmp_path, ("project", "held"), heads=heads_in("PROJECT_HELD", room=1))
    assert world.run("project", "resume", "7", "--by", "amy").code == 0
    assert world.labels == ["project"]


# -- the label a move adds (#1828) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("verb", "before", "label"),
    [("add", (), "project"), ("focus", ("project",), "focus"), ("hold", ("project",), "held")],
)
def test_1828_a_label_the_repo_lacks_is_made_before_the_one_relay(
    tmp_path: Path, verb: str, before: tuple[str, ...], label: str
) -> None:
    world = world_of(tmp_path, before)
    world.replay.state["labels"] = []
    shown = world.run("project", verb, "7", "--by", "amy", "--dry-run")
    assert "the repo has no such label" in shown.json["lines"][-1] and world.steps == []
    assert world.run("project", verb, "7", "--by", "amy").code == 0
    assert world.steps == [f"LABEL {label}", f"POST repos/{REPO}/issues/7/comments", "EDIT issue 7"]
    [made] = [call for call in world.replay.state["calls"] if call[:2] == ["label", "create"]]
    assert made[2] == label and {"-R", REPO, "--color", "--description"} <= set(made)


@pytest.mark.parametrize("raced", [False, True])
def test_1828_a_label_that_cant_be_made_posts_no_relay_unless_a_concurrent_run_made_it(
    tmp_path: Path, raced: bool
) -> None:
    world = world_of(tmp_path, ("project",))
    world.replay.state["labels"] = []
    world.fail(0, "gh: Validation Failed (HTTP 422)", landed=raced)
    done = world.run("project", "hold", "7", "--by", "amy")
    assert done.code == (0 if raced else 2)
    assert len(world.bodies) == (1 if raced else 0)


def test_1828_a_label_of_another_case_is_there_and_a_move_that_removes_one_makes_none(tmp_path: Path) -> None:
    held = world_of(tmp_path / "held", ("project",))
    held.replay.state["labels"] = ["Held"]
    assert held.run("project", "hold", "7", "--by", "amy").code == 0
    lifted = world_of(tmp_path / "lifted", ("project", "held"))
    lifted.replay.state["labels"] = []
    assert lifted.run("project", "resume", "7", "--by", "amy").code == 0
    assert not any(step.startswith("LABEL") for step in (*held.steps, *lifted.steps))


# -- the heads --------------------------------------------------------------------------------


def test_the_heads_are_read_only_for_a_move_their_state_can_refuse(tmp_path: Path) -> None:
    asked: list[str] = []

    def heads(here: Desk[MoveHub], viewer: str) -> Heads:
        asked.append(viewer)
        return heads_in("PROJECT_ACTIVE")

    added, focused = world_of(tmp_path / "add", ()), world_of(tmp_path / "focus", ("project",))
    project_add.run(["7", "--by", "amy", "--repo", str(added.root)], added.desk, heads)
    assert asked == []
    words = ["7", "--by", "amy", "--repo", str(focused.root)]
    project_focus.run(words, focused.desk, heads)
    project_focus.run(words, focused.desk, heads)
    assert asked == [BOT]  # the second run finds its relay posted


def test_the_moves_read_the_heads_as_state_intake_does() -> None:
    assert project_hold.run.__defaults__ == (desk, project_focus.read)


# proves: S-108-14
@pytest.mark.parametrize(
    "doc",
    [
        "skills/product-intake/SKILL.md",
        "skills/product-intake/references/plan.md",
        "skills/github-issue-triage/references/needs-decision.md",
        "docs/flow.md",
    ],
)
def test_s108_14_the_skills_and_the_flow_name_the_moves(doc: str) -> None:
    text = (Path(__file__).resolve().parents[1] / doc).read_text(encoding="utf-8")
    assert "spec 108" in text
    for name in ("project add", "project check", "opportunity decline"):
        assert name in text, f"{doc} doesn't name `shipmill {name}`"
