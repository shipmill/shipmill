"""Spec 131: the four moves write no state label, and print no state line (D-192); spec 117's
zone is the newest trusted question's. S-131-7 and S-131-8 (`queue`, `status --summary` and
`status --item --json`) are dropped in #3048, see D-205"""

import datetime as dt
from collections.abc import Sequence
from pathlib import Path

import pytest

from shipmill import question_family
from shipmill.agent_marker import marked
from shipmill.cli import main
from shipmill.decision_label import Comment, known_zones, question_zone

from . import questions
from .test_answer import FakeGh as PlanGh
from .test_app_gh import Host, checkout
from .test_app_token import MintApi
from .test_moves import URL, FakeGh, cli
from .test_moves import host as host
from .write_world import CONFIG, World, comment

BASE = '[agents]\nprompt = "/t"\nidentity = "host"\n'
KEYS = {"unset": "", "false": "state_labels = false\n", "true": "state_labels = true\n"}
GOALS = (
    "# Demo\n\n## Mission\n\nShip widgets.\n\n## Users\n\n- U-1: Buyers\n\n## Goals\n\n"
    "- G-6: Buyers can track a widget. Check: `track` names its van. By: 2026-12-31\n\n"
    "## Non-goals\n\n- N-1: Vans\n\n## Quality bar\n\n- Q-1: Tests pass\n"
)
STATE_PREFIXES = ("holder:", "step:", "zone:")
BOT = "shipmill-demo[bot]"


def asked(zone: str | None, author: str = "amy", association: str = "OWNER") -> Comment:
    """A question as `shipmill decision ask` posts it, naming zone in its needs-decision marker"""
    keys = {"to": "amy"} | ({} if zone is None else {"zone": zone})
    return Comment(
        author, association, marked(f"{question_family.pair('needs-decision', **keys)}\nDecision needed: which?")
    )


def no_label_command(calls: Sequence[Sequence[str]]) -> bool:
    """No call names a state label, and none reads or writes the item's own labels"""
    for call in calls:
        for part in call:
            if any(prefix in part for prefix in STATE_PREFIXES) or "/issues/7/labels" in part:
                return False
    return True


# -- S-131-6: the moves


@pytest.mark.parametrize("key", list(KEYS))
@pytest.mark.parametrize(
    ("entity", "args"),
    [("project", ("focus",)), ("opportunity", ("accept", "7", "G-6"))],
)
def test_s131_6_project_and_opportunity_print_no_state_line_and_run_no_label_command(
    tmp_path: Path,
    host: Host,
    capsys: pytest.CaptureFixture[str],
    key: str,
    entity: str,
    args: tuple[str, ...],
) -> None:
    root = checkout(tmp_path, BASE + KEYS[key])
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs" / "product.md").write_text(GOALS, encoding="utf-8")
    gh = FakeGh(labels=(entity,))
    assert cli(root, host, gh, *args, entity=entity) == 0
    assert capsys.readouterr().out.splitlines() == [URL]
    assert no_label_command(gh.calls)


@pytest.mark.parametrize("key", list(KEYS))
def test_s131_6_decision_answer_prints_no_state_line_and_runs_no_label_command(tmp_path: Path, key: str) -> None:
    """The deprecated key, which the old reader passed over, is refused with its edit (spec 171, choice 4)"""
    config = CONFIG.replace('identity = "host"\n', f'identity = "host"\n{KEYS[key]}')
    posed = comment(101, BOT, questions.question("which way?", ("Take it", "Keep it"), to="amy"))
    world = World.at(tmp_path, labels=("needs-decision",), comments=(posed,), config=config)
    done = world.run("decision", "answer", "7", "1", "--by", "amy", tty=True)
    if KEYS[key]:
        assert (done.code, world.steps) == (2, []) and "take state_labels out of" in done.out
        return
    assert (done.code, done.out.count("\n")) == (0, 1) and done.out.startswith("https://")
    assert no_label_command(world.replay.state["calls"])


@pytest.mark.parametrize("key", list(KEYS))
def test_s131_6_goal_plan_answer_prints_no_state_line_and_runs_no_label_command(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], key: str
) -> None:
    root = checkout(tmp_path, BASE + KEYS[key])
    gh = PlanGh()
    code = main(
        ["--repo", str(root), "goal-plan", "answer", "7", "accept", "--by", "amy"],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        login=lambda: "amy",
    )
    assert code == 0
    assert not any(line.startswith("state:") for line in capsys.readouterr().out.splitlines())
    assert no_label_command(gh.calls)


def test_s117_5_the_zone_is_the_newest_trusted_questions() -> None:
    known = known_zones()
    assert question_zone([asked("scope")], BOT, known) == "scope"
    assert question_zone([asked("scope", BOT, "NONE")], BOT, known) == "scope"  # the App's own
    assert question_zone([asked("scope"), asked("security")], BOT, known) == "security"  # the newest
    assert question_zone([asked("scope")], None, known) == "scope"  # no App: a person's question
    # no such question, no zone line, or an unknown id: none
    assert question_zone([asked("scope", "mallory", "NONE")], BOT, known) is None
    assert question_zone([Comment("amy", "OWNER", "just a comment")], BOT, known) is None
    assert question_zone([asked(None)], BOT, known) is None
    assert question_zone([asked("no-such-zone")], BOT, known) is None
    # spec 160: the legacy zone line is no marker, so it names no zone
    legacy = marked("<!-- shipmill:needs-decision -->\n<!-- shipmill:zone scope -->\nDecision needed: which?")
    assert question_zone([Comment("amy", "OWNER", legacy)], BOT, known) is None
    assert question_zone([], BOT, known) is None
