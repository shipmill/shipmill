"""Spec 117: every condition names the kind of step that clears it. `queue --json` and `status
--item --json`, which carried it as `step_kind`, were dropped in #3048 (see D-205)"""

from collections.abc import Callable

import pytest

from shipmill.domain.items.holder import Condition, Who
from shipmill.domain.items.step import Step


@pytest.mark.parametrize("who", [Who.MAINTAINER, Who.AGENT, Who.PERSON])
def test_s117_1_a_condition_somebody_clears_carries_exactly_one_step_kind(who: Who) -> None:
    with pytest.raises(ValueError, match="needs its step kind"):
        Condition("r", who, "c")
    assert Condition("r", who, "c", step=Step.DECIDE).step is Step.DECIDE


@pytest.mark.parametrize(
    "build",
    [
        lambda: Condition("r", Who.EVENT, "c", step=Step.LAND),
        lambda: Condition("r", Who.AGENT, "c", held=True, step=Step.BUILD),
        lambda: Condition("r", Who.MAINTAINER, "c", held=True, step=Step.DECIDE),
    ],
)
def test_s117_1_an_event_or_the_gates_record_carries_none(build: Callable[[], Condition]) -> None:
    assert Condition("r", Who.EVENT, "c").step is None
    assert Condition("r", Who.AGENT, "c", held=True).step is None
    assert Condition("r", Who.MAINTAINER, "c", held=True).step is None
    with pytest.raises(ValueError, match="has no step kind"):
        build()
