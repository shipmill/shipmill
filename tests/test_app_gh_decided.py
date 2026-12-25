"""S-030-25 as spec 150 amends it, D-104: a decided comment is written by `shipmill decision
decide` (`test_decision_decide.py` has its `ADVISORY` rule); `shipmill gh` refuses one by hand with
`DECIDED_BY_OPERATION`, whatever the item names"""

import pytest

from shipmill import question_family
from shipmill.app_gh import hold_record_by_operation
from shipmill.operations import Code, Refused

DECIDED = (
    f"{question_family.pair('decided', zone='security', until='2026-11-25T10:00:00Z')}\n"
    "@romamo Decided without waiting: keep it"
)


@pytest.mark.parametrize(
    "args",
    [
        ["issue", "comment", "5", "--body", DECIDED],
        ["pr", "comment", "5", "--body", DECIDED],
        ["api", "repos/o/r/issues/5/comments", "-f", f"body={DECIDED}"],
    ],
    ids=["issue", "pr", "api"],
)
def test_s030_25_a_decided_comment_by_hand_is_refused_whatever_the_item_names(args: list[str]) -> None:
    with pytest.raises(Refused) as refused:
        hold_record_by_operation(args, False)
    assert [r.code for r in refused.value.refusals] == [Code.DECIDED_BY_OPERATION]
