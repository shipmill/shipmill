"""#2133, #2139: the text of `shipmill queue` names the item a line counts with, says on which item
the question is, puts an item others wait behind first in its section with how many, and counts
the things the maintainer acts on once; the JSON keeps its keys, and its clears names the item as
the text does (#2551)"""

import json

from shipmill.autonomy import Autonomy, AutonomyPolicy
from shipmill.queue import items, queue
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


def section(text: str, label: str) -> list[str]:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"  {label}"))
    end = next((i for i in range(start + 1, len(lines)) if not lines[i].startswith("    ")), len(lines))
    return lines[start:end]


# proves: S-094-7
def test_s094_7_a_question_on_a_pull_request_is_one_line_its_issues_name_it_and_it_leads() -> None:
    text = queue(picture(), lambda _: NONE, None).text()
    assert section(text, "waits on you") == [
        "  waits on you: 3 to act on, 5 items",
        f"    #20 pull: {QUESTION} (clears: answer the question on it) [2 wait behind it: #11, #12]",
        f"    #5 issue: {QUESTION} (clears: answer the question on it)",
        f"    #11 issue: via #20: {QUESTION} (clears: answer the question on #20)",
        f"    #12 issue: via #20: {QUESTION} (clears: answer the question on #20)",
        f"    #30 issue: {QUESTION} (clears: answer the question on it)",
    ]
    assert sum(1 for line in text.splitlines() if "(clears: answer the question on it)" in line) == 3


# proves: S-094-7
def test_s094_7_the_most_waited_on_item_leads_then_by_number() -> None:
    issues = [
        Issue(3, "IN_PROGRESS", note="#21:open"),
        Issue(4, "IN_PROGRESS", note="#20:open"),
        Issue(6, "BLOCKED", note=f"waits on {REPO}#21:open"),
    ]
    rows = [Row("PRS_OPEN", REPO, "#20 #21", False), Row("NEEDS_DECISION", REPO, "#20 #21", False)]
    pulls = [Pull(n, False, "CLEAN", "main") for n in (20, 21)]
    text = queue(facts(*rows, issues=issues, pulls=pulls, autonomy=ACT), lambda _: NONE, None).text()
    assert [line.split(":")[0] for line in section(text, "waits on you")[1:]] == [
        "    #21 pull",
        "    #20 pull",
        "    #3 issue",
        "    #4 issue",
        "    #6 issue",
    ]
    assert section(text, "waits on you")[1].endswith("[2 wait behind it: #3, #6]")
    assert section(text, "waits on you")[2].endswith("[1 waits behind it: #4]")


# proves: S-094-7
def test_s094_7_a_section_with_no_item_placed_through_another_keeps_its_bare_label() -> None:
    issues = [Issue(5, "NEEDS_DECISION")]
    text = queue(facts(issues=issues, autonomy=ACT), lambda _: NONE, None).text()
    assert section(text, "waits on you") == [
        "  waits on you",
        f"    #5 issue: {QUESTION} (clears: answer the question on it)",
    ]


# proves: S-094-9
def test_the_json_keeps_why_and_via_and_its_clears_names_the_carrier_as_the_text_does() -> None:
    record = queue(picture(), lambda _: NONE, None).record()
    found = {i["number"]: i for i in json.loads(json.dumps(record))["items"]}
    assert (found[11]["via"], found[11]["why"], found[11]["clears"]) == (20, QUESTION, "answer the question on #20")
    assert (found[20]["via"], found[20]["clears"]) == (None, "answer the question on it")
    assert [b["ref"] for b in found[20]["blocks"]] == [f"{REPO}#12"]


def chain() -> Facts:
    """#2551's shape, two links on: #12 waits on #13, whose pull request #20 asks the question"""
    issues = [Issue(12, "BLOCKED", note=f"waits on {REPO}#13:open"), Issue(13, "IN_PROGRESS", note="#20:open")]
    rows = [Row("PRS_OPEN", REPO, "#20", False), Row("NEEDS_DECISION", REPO, "#20", False)]
    return facts(*rows, issues=issues, pulls=[Pull(20, False, "CLEAN", "main")], autonomy=ACT)


# proves: S-094-7, S-094-8
def test_2551_a_record_two_links_on_names_the_carrier_in_its_json_clears_and_item_matches() -> None:
    got = queue(chain(), lambda _: NONE, None)
    found = {i["number"]: i for i in json.loads(json.dumps(got.record()))["items"]}
    assert (found[12]["via"], found[12]["why"], found[12]["clears"]) == (13, QUESTION, "answer the question on #20")
    assert (found[13]["via"], found[13]["clears"]) == (20, "answer the question on #20")
    assert (found[20]["via"], found[20]["clears"]) == (None, "answer the question on it")
    assert "    #12 issue: via #13: " + QUESTION + " (clears: answer the question on #20)" in got.text().splitlines()
    for n in (12, 13, 20):  # S-094-8: status --item N --json builds its record by the same code
        alone = items(chain(), lambda _: NONE, None, [n])[n]
        assert json.loads(json.dumps(alone.placing())) == {k: found[n][k] for k in alone.placing()}
