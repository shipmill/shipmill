"""#4036 (spec 009): `next` lists what can be taken now before what waits for a retry, and says how many of each; every
`status` command the answer prints names the repository; an item's link says whether it is a pull request, with `url`
in each section's JSON; and the text says a step a kind shares once, a wait for a retry once, and a goal in short"""

import re
from typing import Any

from shipmill import cli_command
from shipmill.commands.status import Status, StatusSection
from shipmill.domain.gate.status_report import DEFAULT_LIMIT, Gap, GapPart, Limit, Report, Section
from shipmill.domain.gate.taken_again import AgainOn
from shipmill.domain.gate.watch_row import made
from shipmill.domain.items.item import MergeState
from shipmill.domain.reference import ItemRef
from shipmill.ops.status_report import Facts, GoalSeen, Issue, Pull, Row, report
from shipmill.present.render import json_of
from shipmill.views.base import View
from tests.status_said import valid
from tests.test_4028_gate_waits import HOUR, after, timed, waiting
from tests.test_status_picture import NOW, OPEN_PULL, REPO, facts

URL = f"https://github.com/{REPO}"
RETRIED = range(1, 11)  # ten items the gate handed out, each waiting for its retry
TAKEABLE = (11, 12)  # two it takes at once, numbered after them so the gate's order alone would put them last


def text(found: Report, limit: Limit = DEFAULT_LIMIT) -> list[str]:
    answer = Status.of(found, limit)
    valid(json_of(answer))
    shown = View.of(answer).exception
    assert shown is not None
    return shown(answer, ())


def json_answer(found: Report, limit: Limit) -> Any:
    """The whole answer as `--json` prints it"""
    shown = json_of(Status.of(found, limit))
    assert isinstance(shown, dict)
    return shown


def part(found: Report, section: Section, limit: Limit = DEFAULT_LIMIT) -> list[str]:
    answer = StatusSection.of(found, section, limit)
    valid(json_of(answer))
    shown = View.of(answer).exception
    assert shown is not None
    return shown(answer, ())


def retrying(**changed: object) -> Facts:
    """#1 waits longest, #10 the least; #11 and #12 were never handed out"""
    again = {f"ISSUES NEW #{n}": timed(NOW + (11 - n) * HOUR) for n in RETRIED}
    issues = [Issue(n, "NEW") for n in (*RETRIED, *TAKEABLE)]
    return facts(gate=after("QUIET", "nothing", again=again), issues=issues, **changed)


def test_4036_what_can_be_taken_now_comes_first_and_the_counts_say_how_many_wait() -> None:
    found = report(retrying())
    assert [w.ref.number for w in found.next.items if w.ref is not None] == [11, 12, *reversed(RETRIED)]
    assert [w.retry_on for w in found.next.items[:2]] == [None, None]
    assert (found.next.total, found.next.now, found.next.waits_for_retry) == (12, 2, 10)
    for limit in (0, DEFAULT_LIMIT, None):  # S-009-38: the same counts at every limit
        shown = json_answer(found, limit)
        assert (shown["next"]["now"], shown["next"]["waits_for_retry"]) == (2, 10)
    said = text(found)
    at = said.index("  next: 12 (2 now, 10 wait for a retry)")
    assert said[at + 1].endswith(f"{URL}/issues/11") and said[at + 2].endswith(f"{URL}/issues/12")


def test_4036_every_printed_status_command_names_the_repository() -> None:
    unread = (Gap.of(GapPart.GOALS_REPORT),)
    found = report(retrying(skipped=(Gap.of(GapPart.WORKFLOW_RUNS),), unread=unread))
    said = [
        *text(found),
        *text(found, 1),
        *part(found, Section.NEXT),
        *part(found, Section.RUNNING),
        *part(found, Section.MACHINERY, 1),
    ]
    commands = re.findall(rf"{re.escape(cli_command())} status(?: (\S+))?", "\n".join(said))
    assert len(commands) >= 5 and set(commands) == {REPO}, commands
    fresh = f"{cli_command()} status {REPO} --fresh"
    assert f"  running: no gate session (workflow runs not read; {fresh} reads them)" in text(found)
    assert any(line.endswith(f"status {REPO} --section next --limit all") for line in text(found))


TO_MERGE = made("PRS_PARKED", REPO, "TO_MERGE #8", to_merge=(8,))
PARKED = made("PRS_PARKED", REPO, "WITH_PERSON #8 @rita", people=((8, ("@rita",)),))
LAND_DUE = made("LAND_DUE", "#8", "queued", "land it", named=(8,))


def test_4036_a_pull_request_is_linked_as_one_in_every_section() -> None:
    for row, section in (
        (TO_MERGE, Section.WAITS_ON_YOU),
        (PARKED, Section.WAITS_ON_OTHERS),
        (LAND_DUE, Section.NEXT),
    ):
        found = report(facts(row, pulls=[OPEN_PULL]))
        shown = json_answer(found, None)
        assert [item["url"] for item in shown[section.value]["items"]] == [f"{URL}/pull/8"], section
        said = "\n".join(text(found))
        assert f"{URL}/pull/8" in said and f"{URL}/issues/8" not in said, section


def test_4036_the_text_says_a_step_a_kind_shares_once_and_each_items_own() -> None:
    asked = Row("NEEDS_DECISION", REPO, "#6 #7", False, named=(6, 7))
    merged = made("PRS_PARKED", REPO, "TO_MERGE #8 #9", to_merge=(8, 9))
    pulls = [OPEN_PULL, Pull(9, False, MergeState.CLEAN, "main")]
    found = report(facts(asked, merged, issues=[Issue(6, "NEEDS_DECISION"), Issue(7, "NEEDS_DECISION")], pulls=pulls))
    assert [s.action.value for s in found.waits_on_you.items] == ["answer", "answer", "merge", "merge"]
    said = "\n".join(text(found))
    assert said.count("merge it once you have read it") == 1
    assert said.count("answer its question") == 1
    for number in (6, 7):
        assert said.count(f"read it: gh issue view {number} -R {REPO} --json title,body,comments") == 1


def test_4036_a_wait_for_a_retry_that_next_shows_is_said_once() -> None:
    found = report(waiting("QUIET", "nothing"))
    first, second = "after 2026-10-08 02:00 UTC", "after 2026-10-08 08:00 UTC"
    assert all(w.retry_on is AgainOn.TIME for w in found.next.items)
    whole = "\n".join(text(found, None))
    assert (whole.count(first), whole.count(second)) == (1, 1)
    assert "notice: the gate handed out work" not in whole
    # next shows #3430 alone: the notice keeps #4014, whose time is next's to give
    cut = text(found, 1)
    assert "\n".join(cut).count(first) == 1 and second not in "\n".join(cut)
    (notice,) = [line for line in cut if line.startswith("    notice: ")]
    assert "#4014" in notice and "#3430" not in notice
    assert notice.endswith(f"status {REPO} --section next --limit all")
    # the JSON keeps the notice whole
    assert [n.refs for n in found.machinery.notices] == [(ItemRef(REPO, 3430), ItemRef(REPO, 4014))]


LONG = "a reader finds every page of the site from its search box, in the words they use, within two clicks of a result"


def test_4036_a_goal_is_short_in_the_whole_text_and_whole_in_its_section() -> None:
    found = report(facts(goals=(GoalSeen("G-1", LONG, "2027-02-28"),)))
    (goal,) = [line for line in text(found) if line.startswith("    G-1 ")]
    assert LONG not in goal and goal.endswith("…") and len(goal.partition(": ")[2]) <= 60
    assert any(line.endswith(f": {LONG}") for line in part(found, Section.GOALS))
    assert found.goals[0].title == LONG  # the JSON keeps it
