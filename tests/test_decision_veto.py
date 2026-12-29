"""`decision veto`'s own rules; `test_relay_commands` holds what it shares with every relay"""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.items import item_rules
from shipmill.domain.items.item_rules import comment_tuples
from shipmill.domain.marks import question_family, thread_marks
from shipmill.domain.marks.agent_marker import marked

from . import questions, threads
from .write_world import BOT, REPO, World, comment

UNTIL = dt.datetime(2026, 12, 27, tzinfo=dt.UTC)
DECIDED = questions.decided("contract-change", UNTIL, "rename the flag", to="amy")
TAKEN = comment(102, BOT, DECIDED)
VETO = ("decision", "veto", "7", "--by", "amy")
LATER = "2026-12-20T10:05:00Z"


def vetoed(world: World) -> str | None:
    """Who vetoed the item's decision, as triage and the merge gate read it"""
    found = item_rules.vetoed(comment_tuples(world.node(), BOT), BOT, frozenset({"amy"}))
    assert found is None or isinstance(found, str)
    return found


# proves: S-171-26, S-143-7
def test_s143_7_a_veto_is_one_relay_read_as_the_maintainers(tmp_path: Path) -> None:
    world = World.at(tmp_path, comments=(TAKEN,))
    done = world.run(*VETO, "--text", "keep the flag", "--note", "said in chat")
    assert (done.code, done.json["command"], done.json["label_removed"]) == (0, "decision veto", False)
    assert world.bodies[-1] == marked(
        "Decision by `@amy`: their own answer: a veto.\n<!-- shipmill:relay by=amy own=yes veto=yes -->\n\n"
        "Relayed by Claude Code.\nInstead: keep the flag\nNote: said in chat"
    )
    assert vetoed(world) == "amy"


# proves: S-143-4, S-171-2
@pytest.mark.parametrize(
    ("comments", "by", "codes", "said"),
    [
        ((), "amy", ["NO_DECIDED_COMMENT"], "no decided comment"),
        ((), "zed", ["NOT_MAINTAINER", "NO_DECIDED_COMMENT"], "is not the maintainer"),
        ((comment(102, "stranger", DECIDED),), "amy", ["NO_DECIDED_COMMENT"], "no decided comment"),
        ((TAKEN, comment(103, BOT, questions.relay(own="no", by="amy"), LATER)), "amy", [], ""),
    ],
    ids=["none", "none, and no maintainer", "an outsider's", "a relay that is no veto"],
)
def test_s143_7_a_veto_with_no_decision_to_stop_is_refused(
    tmp_path: Path, comments: tuple[dict[str, Any], ...], by: str, codes: list[str], said: str
) -> None:
    world = World.at(tmp_path, comments=comments)
    done = world.run("decision", "veto", "7", "--by", by)
    if not codes:
        assert done.code == 0
        return
    assert (done.code, done.codes, world.steps) == (2, codes, [])
    assert said in done.json["refusals"][0]["message"]
    assert done.json["refusals"][-1]["rule"] == "D-230"


def test_s143_7_a_decision_vetoed_already_takes_no_second_veto(tmp_path: Path) -> None:
    world = World.at(tmp_path, comments=(TAKEN,))
    first = world.run(*VETO, "--text", "keep the flag")
    same = world.run(*VETO, "--text", "keep the flag")
    assert (same.json["already"], same.json["comment"]) == (True, first.json["comment"])
    other = world.run(*VETO, "--text", "drop it")
    assert other.codes == ["NO_DECIDED_COMMENT"] and "vetoed already" in other.json["refusals"][0]["message"]
    assert len(world.steps) == 1


# proves: S-171-47
def test_s171_47_a_veto_the_maintainer_wrote_stands_as_one(tmp_path: Path) -> None:
    said = comment(104, "amy", "No, keep the flag", LATER, "OWNER")
    read = comment(105, BOT, threads.reading(104, LATER, repo=REPO, veto=True), LATER)
    world = World.at(tmp_path, comments=(TAKEN, said, read))
    assert world.run(*VETO).codes == ["NO_DECIDED_COMMENT"]
    handled = comment(106, BOT, marked(thread_marks.pair(thread_marks.VETO_HANDLED, zone="contract-change")), LATER)
    world.item["comments"].append(handled)
    assert world.run(*VETO).code == 0  # handled, so a new veto stops the decision again


def test_2960_a_legacy_veto_relay_is_no_veto(tmp_path: Path) -> None:
    legacy = comment(103, BOT, marked("Decision by `@amy`, relayed by Claude Code\n\nown: veto"), LATER)
    world = World.at(tmp_path, comments=(TAKEN, legacy))
    assert vetoed(world) is None
    assert world.run(*VETO).code == 0
    assert question_family.relay(world.bodies[-1], REPO) is not None and vetoed(world) == "amy"
