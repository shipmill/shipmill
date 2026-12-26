"""#2665: the decision line names the tiers a walk read, so a walk that skipped tiers 4 and 6
by its list read (D-154) no longer reads as `read tiers 1-7`"""

import pytest

from shipmill.domain.gate.walk_order import span


@pytest.mark.parametrize(
    ("tiers", "named"),
    [
        ((1, 2, 3, 5, 7), "1-3, 5, 7"),
        ((1, 2, 3, 4, 5, 6, 7), "1-7"),
        ((1, 2), "1-2"),
        ((4, 5), "4-5"),
        ((3,), "3"),
        ((), "none"),
    ],
)
def test_2665_span_names_each_run_of_tiers_read_and_each_gap(tiers: tuple[int, ...], named: str) -> None:
    assert span(tiers) == named
