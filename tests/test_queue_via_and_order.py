"""#2133, #2551: spec 094's records (item_records, which `status --item --json` and the summary
read) keep why and via, and the clears of an item placed through another names the carrier.
`shipmill queue`'s own text went with spec 141, which made it the gate's dry-run walk"""

import json

from shipmill.autonomy import Autonomy, AutonomyPolicy
from shipmill.item_records import items
from shipmill.status import Facts, Issue, Pull, Row
from tests.test_status_item import NONE
from tests.test_status_picture import REPO, facts

QUESTION = "waits on the answer to its needs-decision question"
ACT = AutonomyPolicy(land=Autonomy.ACT)  # no land-propose condition beside the question


def picture() -> Facts:
    """#20 asks a needs-decision question; #11 counts with it as its pull request, #12 waits on
    it; #5 and #30 ask their own"""
    issues = [
        Issue(5, "NEEDS_DECISION"),
        Issue(11, "IN_PROGRESS", note="#20:open"),
        Issue(12, "BLOCKED", note=f"waits on {REPO}#20:open"),
        Issue(30, "NEEDS_DECISION"),
    ]
    rows = [Row("PRS_OPEN", REPO, "#20", False), Row("NEEDS_DECISION", REPO, "#20", False)]
    return facts(*rows, issues=issues, pulls=[Pull(20, False, "CLEAN", "main")], autonomy=ACT)


# proves: S-094-9
def test_the_json_keeps_why_and_via_and_its_clears_names_the_carrier() -> None:
    found = {n: json.loads(json.dumps(i.record())) for n, i in items(picture(), lambda _: NONE, None).items()}
    assert (found[11]["via"], found[11]["why"], found[11]["clears"]) == (20, QUESTION, "answer the question on #20")
    assert (found[20]["via"], found[20]["clears"]) == (None, "answer the question on it")
    assert [b["ref"] for b in found[20]["blocks"]] == [f"{REPO}#12"]


def chain() -> Facts:
    """#2551's shape, two links on: #12 waits on #13, whose pull request #20 asks the question"""
    issues = [Issue(12, "BLOCKED", note=f"waits on {REPO}#13:open"), Issue(13, "IN_PROGRESS", note="#20:open")]
    rows = [Row("PRS_OPEN", REPO, "#20", False), Row("NEEDS_DECISION", REPO, "#20", False)]
    return facts(*rows, issues=issues, pulls=[Pull(20, False, "CLEAN", "main")], autonomy=ACT)


# proves: S-094-8
def test_2551_a_record_two_links_on_names_the_carrier_in_its_json_clears_and_item_matches() -> None:
    found = {n: json.loads(json.dumps(i.record())) for n, i in items(chain(), lambda _: NONE, None).items()}
    assert (found[12]["via"], found[12]["why"], found[12]["clears"]) == (13, QUESTION, "answer the question on #20")
    assert (found[13]["via"], found[13]["clears"]) == (20, "answer the question on #20")
    assert (found[20]["via"], found[20]["clears"]) == (None, "answer the question on it")
    for n in (12, 13, 20):  # S-094-8: status --item N --json builds its record by the same code
        alone = items(chain(), lambda _: NONE, None, [n])[n]
        assert json.loads(json.dumps(alone.placing())) == {k: found[n][k] for k in alone.placing()}
