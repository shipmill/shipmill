"""Spec 131: the four moves write no state label, and print no state line (D-192). S-131-7 and S-131-8
(`queue`, `status --summary` and `status --item --json`) are dropped in #3048, see D-205"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from . import questions
from .test_plans import POSTED as PLAN
from .write_world import BOT, CONFIG, World, comment

BASE = '[agents]\nprompt = "/t"\nidentity = "host"\n'
KEYS = {"unset": "", "false": "state_labels = false\n", "true": "state_labels = true\n"}
GOALS = (
    "# Demo\n\n## Mission\n\nShip widgets.\n\n## Users\n\n- U-1: Buyers\n\n## Goals\n\n"
    "- G-6: Buyers can track a widget. Check: `track` names its van. By: 2026-12-31\n\n"
    "## Non-goals\n\n- N-1: Vans\n\n## Quality bar\n\n- Q-1: Tests pass\n"
)
STATE_PREFIXES = ("holder:", "step:", "zone:")


def no_label_command(calls: Sequence[Sequence[str]]) -> bool:
    """No call names a state label, and none reads or writes the item's own labels"""
    for call in calls:
        for part in call:
            if any(prefix in part for prefix in STATE_PREFIXES) or "/issues/7/labels" in part:
                return False
    return True


# -- S-131-6: the moves


POSED = comment(101, BOT, questions.question("which way?", ("Take it", "Keep it"), to="amy"))


@pytest.mark.parametrize("key", list(KEYS))
@pytest.mark.parametrize(
    ("args", "item"),
    [
        (("decision", "answer", "7", "1"), {"labels": ("needs-decision",), "comments": (POSED,)}),
        (("goal-plan", "answer", "7", "accept"), {"labels": ("goal-plan",), "body": PLAN}),
        (("project", "focus", "7"), {"labels": ("project",)}),
        (("opportunity", "accept", "7", "new"), {"labels": ("opportunity",)}),
    ],
)
def test_s131_6_a_move_prints_no_state_line_and_runs_no_label_command(
    tmp_path: Path, args: tuple[str, ...], item: dict[str, Any], key: str
) -> None:
    """The deprecated key, which the old reader passed over, is refused with its edit (spec 171, choice 4)"""
    config = CONFIG.replace('identity = "host"\n', f'identity = "host"\n{KEYS[key]}')
    world = World.at(tmp_path, config=config, **item)
    done = world.run(*args, "--by", "amy", tty=True)
    if KEYS[key]:
        assert (done.code, world.steps) == (2, []) and "take state_labels out of" in done.out
        return
    assert (done.code, done.out.count("\n")) == (0, 1) and done.out.startswith("https://")
    assert no_label_command(world.replay.state["calls"])
