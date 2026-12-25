"""#2100: a hold link on an accepted goal plan keeps its body as accepted (spec 028), so the
accept stays read; a plan's item sentence asks for no link; a plan edited after its accept counts
its answer date from the edit; without gh or the network"""

from types import ModuleType

from . import verdicts
from .test_intake_plans import full_plan, open_plan, owner
from .test_intake_plans import ist as ist  # noqa: F401  (the fixture)
from .test_intake_plans_answer_by import on, read
from .test_status_comment_readers import HOLDS, by_bot, day, issue
from .test_status_comment_readers import ts as ts  # noqa: F401  (the fixture)

PLAN = full_plan()  # it opens with the plan pair product intake writes (spec 160)


def test_2100_a_plans_item_sentence_asks_for_no_link(ts: ModuleType) -> None:
    # the App's filed comment says an item of the plan waits on another issue: that item's hold,
    # which its own link records, never the plan's
    filed = verdicts.filed("W-1 #12, W-2 #13\n\nW-2 is blocked by #12 until it closes.")
    plan = issue(by_bot(filed, day(2)), labels=("goal-plan",))
    found = ts.classify_open(plan, "Triage:", "postponed", HOLDS, None, ("o", "r"), "shipmill-o[bot]", issues=HOLDS)
    assert found[0] != "HOLD_UNLINKED"
    # the same comment on an issue without the label holds nothing either: it is prose (S-160-23)
    other = issue(by_bot(filed, day(2)))
    held = ts.classify_open(other, "Triage:", "postponed", HOLDS, None, ("o", "r"), "shipmill-o[bot]", issues=HOLDS)
    assert held[0] != "HOLD_UNLINKED"


def test_2100_a_plan_edited_after_its_accept_counts_its_answer_date_from_the_edit(ist: ModuleType) -> None:
    edited = open_plan(20, owner("accept", 10), edited="2026-10-20T10:00:00Z")
    row = read(ist, edited, on("2026-10-21"))
    assert (row.state, row.answer_by) == ("PLAN_OPEN", "2026-10-27")
    assert row.note == "edited after accept; answer by 2026-10-27"
    late = read(ist, edited, on("2026-10-28"))
    assert (late.state, late.answer_by) == ("PLAN_OVERDUE", "2026-10-27")
    # a plan opened without an answer still counts from its revision (S-106-7)
    assert read(ist, open_plan(20, edited="2026-10-20T10:00:00Z"), on("2026-10-02")).answer_by == "2026-10-08"
