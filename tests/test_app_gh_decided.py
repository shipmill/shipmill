"""S-030-25 as spec 150 amends it, D-104: a decided comment is written by `shipmill decision
decide`, which refuses `ADVISORY` on an item whose body, comments, or given text name a CVE or
GHSA id, so a decision on a known vulnerability is asked; `shipmill gh` refuses a decided comment
by hand with `DECIDED_BY_OPERATION`, whatever the item names"""

import datetime as dt

import pytest

from shipmill import asking, question_family
from shipmill.app_gh import hold_record_by_operation
from shipmill.asking import Row
from shipmill.operations import Code, Refused

from .test_s150_ask_decide import Hub, decide_request

NOW = dt.datetime(2026, 12, 13, 12, 0, tzinfo=dt.UTC)
DECIDED = (
    f"{question_family.pair('decided', zone='security', until='2026-11-25T10:00:00Z')}\n"
    "@romamo Decided without waiting: keep it"
)


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("CVE-2024-3094", "CVE-2024-3094"),
        ("(cve-2021-44228)", "cve-2021-44228"),
        ("https://nvd.nist.gov/vuln/detail/CVE-2024-3094", "CVE-2024-3094"),
        ("GHSA-jfh8-c2jp-5v3q", "GHSA-jfh8-c2jp-5v3q"),
        ("CVE-24-3094", None),
        ("CVE-2024-123", None),
        ("GHSA-abcd-efgh-ijkl", None),  # a, b, d, e, i, k, l: no GHSA letters
        ("xCVE-2024-3094", None),
    ],
)
@pytest.mark.parametrize("where", ["body", "comment", "text", "why", "not-taken"])
def test_s030_25_decide_refuses_an_item_naming_an_advisory(text: str, found: str | None, where: str) -> None:
    hub = Hub(body=text if where == "body" else "")
    if where == "comment":
        hub.comments = [Row("amy", "OWNER", f"see {text}", "u")]
    given = {"text": "text", "why": "why", "not-taken": "not_taken"}
    request = decide_request(**({given[where]: f"about {text}"} if where in given else {}))
    if found is None:
        asking.decide(request, hub, lambda _line: None, lambda: NOW)
        assert [w[0] for w in hub.writes] == ["comment", "label"]
        return
    with pytest.raises(Refused) as refused:
        asking.decide(request, hub, lambda _line: None, lambda: NOW)
    [refusal] = refused.value.refusals
    assert refusal.code is Code.ADVISORY and found in refusal.message
    assert hub.writes == []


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
