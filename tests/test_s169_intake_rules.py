"""Spec 169, slice 15: the intake read's rules are in `domain/` and its GitHub reads in `forge/`,
and `state/intake.py` imports them back. A rule or a read refuses by raising `IntakeStopped`, which
the command turns into the line on stderr and the exit code it always gave"""

import json
import subprocess
from typing import Any

import pytest

from shipmill import release_marks
from shipmill.agent_marker import marked
from shipmill.domain.items import intake_rows, intake_text, item_rules, plan_answers, plan_rows, project_rows
from shipmill.domain.marks import intake_marks
from shipmill.forge import intake_runs
from shipmill.state import intake

BOT = "shipmill-app"


@pytest.mark.parametrize(
    ("name", "module"),
    [
        ("Accepted", intake_rows),
        ("PlanRow", plan_rows),
        ("ProjectRow", project_rows),
        ("read_hold", plan_answers),
        ("is_check", item_rules),
        ("paged", intake_runs),
    ],
)
def test_s169_intake_names_the_moved_rules_and_reads_as_the_same_objects(name: str, module: object) -> None:
    assert getattr(intake, name) is getattr(module, name)


def test_s169_a_rule_that_refuses_raises_and_the_command_prints_its_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(intake_text.IntakeStopped) as stopped:
        intake_runs.split_repo("no-slash")
    assert capsys.readouterr().err == ""
    with pytest.raises(SystemExit) as ended:
        intake.refusing(intake_runs.split_repo)("no-slash")
    assert ended.value.code == 2
    assert capsys.readouterr().err == stopped.value.said == f"error: {stopped.value}\n"


def test_s169_a_gh_run_that_failed_prints_what_gh_said_alone(capsys: pytest.CaptureFixture[str]) -> None:
    def failed() -> None:
        raise intake_runs.GhStopped("gh: Bad credentials (HTTP 401)\n")

    with pytest.raises(SystemExit) as ended:
        intake.refusing(failed)()
    assert ended.value.code == 2
    assert capsys.readouterr().err == "gh: Bad credentials (HTTP 401)\n"


def test_s169_gh_failing_under_a_plans_filing_read_prints_what_gh_said_alone(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The filing read names a refusal of its own with `error: `, never gh's"""

    def run(query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        raise intake_runs.GhStopped("gh: Not Found (HTTP 404)\n")

    with pytest.raises(SystemExit) as ended:
        intake.refusing(intake.gh_filing("o/r", BOT, run))({"number": 20}, ())
    assert ended.value.code == 2
    assert capsys.readouterr().err == "gh: Not Found (HTTP 404)\n"


def test_s169_the_triage_prefix_a_caller_still_passes_changes_nothing() -> None:
    """`--marker` is read by nothing since spec 160: past_marker drops it, by name or by position"""
    assert intake.own_text("words", "Triage:") is intake_text.own_text("words")
    assert intake.past_marker(lambda *args, **kwargs: (args, kwargs), 1)("a", "Triage:", "b", marker="x", c=1) == (
        ("a", "b"),
        {"c": 1},
    )


def test_s169_the_direction_is_read_once_and_only_when_an_id_is_asked_for() -> None:
    reads: list[int] = []

    def shown() -> str:
        reads.append(1)
        goals = [{"id": "G-1", "text": "x", "state": "dropped", "kind": "goal", "horizon": None}]
        return json.dumps({"goals": goals, "non_goals": []})

    ids = intake.DirectionIds(shown)
    assert reads == []
    assert ids.goal_gone("G-1") == "serves G-1, which the direction records as dropped"
    assert ids.non_goal_gone("N-1") and reads == [1]


def test_s169_a_gh_graphql_answer_that_failed_is_ghs_own_words() -> None:
    proc = subprocess.CompletedProcess(["gh"], 1, "", "gh: boom\n")
    with pytest.raises(intake_runs.GhStopped) as stopped:
        intake_runs.graphql_answer(proc)
    assert stopped.value.said == "gh: boom\n"


STOP, HELD = release_marks.stopped_pair("the goal moved"), release_marks.held_pair()


@pytest.mark.parametrize(
    ("body", "reason", "held"),
    [
        (marked(f"{STOP}\n\nStopped"), "the goal moved", False),
        (marked(f"{HELD}\n\nHeld"), None, True),
        (f"{STOP}\n\nStopped", None, False),  # no agent marker: a person's prose
        (marked(f"> quoted\n\n{HELD}"), None, False),  # a quoted pair says nothing
        (marked(f"{HELD}\n{STOP}"), None, True),  # the opening pair says what the text is
        (marked("{stopped}\n<!-- shipmill:project-stopped -->"), None, False),
        ("", None, False),
    ],
)
def test_s169_intakes_two_kinds_read_as_release_marks_reads_them(body: str, reason: str | None, held: bool) -> None:
    assert intake_marks.stop_reason(body) == release_marks.stop_reason(body) == reason
    assert intake_marks.held(body) is release_marks.held(body) is held
