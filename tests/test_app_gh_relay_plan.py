"""#1962: a goal plan carries no needs-decision question, so `shipmill gh` refuses a relay on it
written by hand (#1947); the refusal names `goal-plan answer` beside `decision answer`, and
product-intake's skill relays a plan answer with that command, never by hand"""

from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks.question_family import relay_pair

from .test_app_gh import Host, ItemReads, Runner, as_app_1484, host
from .test_product_intake_skill_partial_accept import step

__all__ = ["host"]  # the fixture, shared with test_app_gh

PLAN_RELAY = f"{relay_pair('romamo/demo', by='romamo', answer='accept')}\n\nRelayed by Claude Code."


def test_1962_the_refusal_names_goal_plan_answer_beside_decision_answer(tmp_path: Path, host: Host) -> None:
    reads, runner = ItemReads([], kind="Issue"), Runner()
    with pytest.raises(ShipmillError) as raised:
        as_app_1484(tmp_path, host, ["issue", "comment", "41", "--body", PLAN_RELAY], reads, runner=runner)
    said = str(raised.value)
    assert "decision answer 41 <option> --by <login>" in said
    assert "goal-plan answer 41 accept|decline|hold|send-back --by <login>" in said
    assert runner.calls == []


def test_1962_product_intake_relays_a_plan_answer_with_goal_plan_answer() -> None:
    relay = step("**Answered in the session.**", "**PLAN_ACCEPTED")
    assert "with `shipmill goal-plan answer <plan> accept|decline|hold|send-back --by <login>`" in relay
    assert "comment it through `shipmill gh`" not in relay
    assert "Never write that comment by hand" in relay
    assert "prefer them to writing the comment by hand" not in relay
