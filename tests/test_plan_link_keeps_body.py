"""#2100: a hold link on an accepted goal plan keeps its body as accepted (spec 028), so the
accept stays read; a plan's item sentence asks for no link; a plan edited after its accept counts
its answer date from the edit; and `status --item` on a plan names its own intake state beside
triage's; without gh or the network"""

from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.model import Who

from . import verdicts
from .test_chains import APP_AUTHOR, COORDINATOR, Forge, link, run_link
from .test_chains import ch as ch  # noqa: F401  (the fixture)
from .test_intake_plans import at, full_plan, open_plan, owner
from .test_intake_plans import ist as ist  # noqa: F401  (the fixture)
from .test_intake_plans_answer_by import on, read
from .test_status_comment_readers import HOLDS, by_bot, day, issue
from .test_status_comment_readers import ts as ts  # noqa: F401  (the fixture)
from .test_status_goal_states import conditions, status_rows
from .test_status_goal_states import ws as ws  # noqa: F401  (the fixture)
from .test_status_picture import REPO, facts
from .test_status_plan_waits import intake_lines
from .test_watch_goal_states import plan as planned

PLAN = full_plan()  # it opens with the plan pair product intake writes (spec 160)


class LabelledForge(Forge):
    """The fake forge, its resolve read answering each issue's labels too"""

    def __init__(self, ch: ModuleType) -> None:
        super().__init__(ch)
        self.labels: dict[tuple[str, str, int], tuple[str, ...]] = {}

    def label(self, ref: str, *names: str) -> None:
        repo, _, number = ref.partition("#")
        owner_, _, name = repo.partition("/")
        self.labels[(owner_.lower(), name.lower(), int(number))] = names

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        response = super().__call__(query, variables)
        if query == self.ch.RESOLVE:
            node = ((response.get("data") or {}).get("repository") or {}).get("issueOrPullRequest")
            if node is not None and node["__typename"] == "Issue":
                key = (str(variables["owner"]).lower(), str(variables["name"]).lower(), int(variables["number"]))
                node["labels"] = {"nodes": [{"name": n} for n in self.labels.get(key, ())]}
        return response


@pytest.fixture
def forge(ch: ModuleType) -> LabelledForge:
    return LabelledForge(ch)


@pytest.mark.parametrize("child", [True, False])
@pytest.mark.parametrize("by", ["label", "marker"])
def test_2100_a_link_on_a_goal_plan_writes_the_relation_alone(
    ch: ModuleType, forge: LabelledForge, capsys: pytest.CaptureFixture[str], child: bool, by: str
) -> None:
    body = PLAN if by == "marker" else "The plan, as accepted\n"
    p, c = forge.add("o/r#1", body), forge.add("o/r#2")
    if by == "label":
        forge.label("o/r#1", "goal-plan")
    how = "--child" if child else "--blocked-by"
    assert link(ch, forge, "o/r#1", how, "o/r#2") == 0
    assert (forge.parents.get(c) == p) if child else ((p, c) in forge.blocked)
    assert forge.body("o/r#1") == body
    assert forge.writes() == ["addSubIssue" if child else "addBlockedBy"]
    out = capsys.readouterr().out
    relation = "o/r#2 is a sub-issue of o/r#1" if child else "o/r#1 is blocked by o/r#2"
    assert f"linked: {relation}" in out
    assert "o/r#1 is a goal plan: its body kept as accepted (spec 028)" in out
    assert "added to" not in out

    forge.calls.clear()  # again: the relation is there, nothing is written
    assert link(ch, forge, "o/r#1", how, "o/r#2") == 0
    assert forge.writes() == []
    assert "already linked" in capsys.readouterr().out


def test_2100_a_product_child_link_on_a_plan_writes_the_sub_issue_alone(
    ch: ModuleType, forge: LabelledForge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p, c = forge.add("acme/api#3", PLAN, author=APP_AUTHOR), forge.add("acme/web#7")  # #3067: the App's plan
    code, _ = run_link(
        ch, forge, tmp_path, COORDINATOR, "acme/product", "--product", "acme/api#3", "--child", "acme/web#7"
    )
    assert code == 0
    assert forge.parents[c] == p and forge.body("acme/api#3") == PLAN
    assert forge.writes() == ["addSubIssue"]
    assert "its body kept as accepted" in capsys.readouterr().out


def test_2100_a_refused_relation_on_a_plan_exits_2_with_nothing_written(
    ch: ModuleType, forge: LabelledForge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.add("o/r#1", PLAN)
    forge.add("someone/else#2")
    forge.refuse_write = "Issues must belong to the same owner"
    with pytest.raises(SystemExit) as exit_:
        link(ch, forge, "o/r#1", "--blocked-by", "someone/else#2")
    assert exit_.value.code == 2
    captured = capsys.readouterr()
    assert "Issues must belong to the same owner" in captured.err and "goal plan" in captured.err
    assert "text only" not in captured.out
    assert forge.body("o/r#1") == PLAN
    assert "PATCH" not in forge.writes()


def test_2100_an_ordinary_issue_and_a_pull_request_keep_their_body(
    ch: ModuleType, forge: LabelledForge, capsys: pytest.CaptureFixture[str]
) -> None:
    # S-160-23: a link writes no line, so a body quoting a plan pair stays as it is
    quoted = "Build it.\n\n<!-- shipmill:plan goal=G-1 rev=1 -->\n"
    forge.add("o/r#5", quoted)
    forge.label("o/r#5", "feature", "goal-planning")
    forge.add("o/r#4")
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.body("o/r#5") == quoted
    # S-160-23: shipmill's own pull request's link is a waits-on pair, its body kept, whatever it opens with
    forge.add("o/r#115", PLAN, kind="PullRequest")
    assert link(ch, forge, "o/r#115", "--blocked-by", "o/r#4") == 0
    assert forge.body("o/r#115") == PLAN
    assert capsys.readouterr().out.strip().endswith("added to o/r#115: a waits-on pair on o/r#4")


def test_2100_an_accepted_filed_plan_linked_blocked_by_still_reads_filed(
    ch: ModuleType, ist: ModuleType, forge: LabelledForge
) -> None:
    forge.add("o/r#20", PLAN)
    forge.label("o/r#20", "goal-plan")
    forge.add("o/r#30")
    assert link(ch, forge, "o/r#20", "--blocked-by", "o/r#30") == 0
    # the plan as intake_state.py --plans reads it after the link: edited only if its body changed
    edited = None if forge.body("o/r#20") == PLAN else at(11)
    plan = open_plan(20, owner("accept", 10), body=forge.body("o/r#20"), edited=edited)
    assert read(ist, plan, on("2026-10-21")).state == "PLAN_FILED"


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


def test_2100_status_item_on_a_blocked_plan_names_its_intake_state(ws: ModuleType, ist: ModuleType) -> None:
    from shipmill.status import Issue

    held = Issue(70, "BLOCKED", note=f"children 0/1 closed {REPO}#71:open(child)")
    overdue = planned(ist, 70, "PLAN_OVERDUE", "edited after accept; answer by 2026-11-02", "2026-11-02")
    found = facts(*status_rows(ws, intake_lines(overdue)), issues=[held])
    said = conditions(found, 70)
    assert said[0] == (
        "triaged as plan, edited after accept: answer due 2026-11-02, overdue",
        Who.MAINTAINER,
        "accept the plan again, or change, decline, or hold it; while it is overdue no held project of the"
        " product starts",
    )
    assert [r for r, _, _ in said[1:]] == [f"waits on {REPO}#71 (open)"]
    # open, not yet overdue
    due = planned(ist, 70, "PLAN_OPEN", "edited after accept; answer by 2026-12-10", "2026-12-10")
    found = facts(*status_rows(ws, intake_lines(due)), issues=[held])
    assert conditions(found, 70)[0][:2] == (
        "triaged as plan, edited after accept: waits on the maintainer's answer to the plan again,"
        " answer by 2026-12-10",
        Who.MAINTAINER,
    )
    # a plan edited after no accept is read as before
    plain = planned(ist, 70, "PLAN_OVERDUE", "answer by 2026-11-02", "2026-11-02")
    found = facts(*status_rows(ws, intake_lines(plain)), issues=[held])
    assert conditions(found, 70)[0][0] == "triaged as plan: answer due 2026-11-02, overdue"
