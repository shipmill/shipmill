"""#2009, #2225: item_status's readers of the watch's PLAN_STATE and OPPORTUNITY_STATE rows,
which the gate's walk reads for an issue's `answer_by` and `accept`, refuse a part they can't
read. `shipmill status --item` on a goal, a plan issue and a project head (S-106-25) went with
the command (#3048, D-205); without gh or the network"""

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import item_status
from shipmill.ops.status_report import Row

from .test_status_picture import REPO, facts


def test_2225_an_unreadable_plan_state_row_is_refused() -> None:
    bad = facts(Row("PLAN_STATE", REPO, "#1 SOMETHING", False, fix=None))
    with pytest.raises(ShipmillError, match="PLAN_STATE row is unreadable"):
        item_status.answer_dates(bad)


def test_2009_an_unreadable_opportunity_state_row_is_refused() -> None:
    bad = facts(Row("OPPORTUNITY_STATE", REPO, "#1 ACCEPTED_INTO goal=SECRET", False, fix=None))
    with pytest.raises(ShipmillError, match="OPPORTUNITY_STATE row is unreadable"):
        item_status.opportunity_states(bad)
