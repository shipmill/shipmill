"""Spec 117: every condition names the kind of step that clears it, and `queue --json` and
`status --item --json` carry it as `step_kind`"""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill.item_status import Check, PullDetail
from shipmill.model import Condition, Holder, Labels, Step, Who
from shipmill.queue import items
from shipmill.status import Facts, Issue, Pull, Row
from tests.test_status_item import NONE, run_item
from tests.test_status_picture import REPO, facts, repo_with_release
from tests.test_status_records import run_queue
from tests.test_status_summary import configured

OTHER = "other/lib"
NO = Labels()  # a pull request with no labels


def placed(found: Facts, number: int, detail: PullDetail = NONE) -> tuple[Holder, Step | None]:
    item = items(found, lambda _: detail, None)[number]
    return item.holder, item.step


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


@pytest.mark.parametrize(
    ("issue", "placing"),
    [
        (Issue(5, "NEEDS_DECISION"), (Holder.MAINTAINER, Step.DECIDE)),
        (Issue(5, "TRIAGED", verdict="needs a decision"), (Holder.MAINTAINER, Step.DECIDE)),
        (Issue(5, "TRIAGED", verdict="won't fix"), (Holder.MAINTAINER, Step.DECIDE)),
        (Issue(5, "TRIAGED", verdict="opportunity", proposal=True), (Holder.MAINTAINER, Step.ACCEPT)),
        (Issue(5, "TRIAGED", verdict="plan"), (Holder.MAINTAINER, Step.ACCEPT)),
        (Issue(5, "TRIAGED", verdict="opportunity"), (Holder.AGENT, Step.INTAKE)),  # a request intake groups
        (Issue(5, "TRIAGED", verdict="feature"), (Holder.AGENT, Step.TRIAGE)),  # the spec gate
        (Issue(5, "WITH_PERSON", assignees=("amy",)), (Holder.PEOPLE, Step.PERSON)),
        (Issue(5, "TRIAGED", verdict="clarify"), (Holder.PEOPLE, Step.PERSON)),  # the reporter's answer
        # an event clears these, so no step of the table moves them
        (Issue(5, "POSTPONED"), (Holder.POSTPONED, None)),
        (Issue(5, "BLOCKED", note=f"waits on {OTHER}#2:open"), (Holder.ELSEWHERE, None)),
        (Issue(5, "BLOCKED", note="veto window of #8 until 2026-11-26T10:00:00Z"), (Holder.NOBODY, None)),
    ],
)
def test_s117_2_an_issues_condition_carries_the_kind_of_the_table(
    issue: Issue, placing: tuple[Holder, Step | None]
) -> None:
    assert placed(facts(issues=[issue]), 5) == placing


@pytest.mark.parametrize(
    ("pull", "detail", "placing"),
    [
        (Pull(9, False, "DIRTY", "main"), NONE, (Holder.AGENT, Step.LAND)),  # a session rebases it
        (Pull(9, False, "BEHIND", "main"), NONE, (Holder.AGENT, Step.LAND)),
        (Pull(9, False, "CLEAN", "main"), PullDetail((Check("check", "FAILURE"),), "", NO), (Holder.AGENT, Step.LAND)),
        (Pull(9, False, "CLEAN", "main"), PullDetail((), "CHANGES_REQUESTED", NO), (Holder.AGENT, Step.LAND)),
        # the maintainer's own review and merge
        (Pull(9, False, "CLEAN", "main"), PullDetail((), "REVIEW_REQUIRED", NO), (Holder.MAINTAINER, Step.LAND)),
        (Pull(9, False, "CLEAN", "main"), PullDetail((Check("check", "PENDING"),), "", NO), (Holder.NOBODY, None)),
    ],
)
def test_s117_2_a_pull_requests_condition_carries_land(
    pull: Pull, detail: PullDetail, placing: tuple[Holder, Step | None]
) -> None:
    assert placed(facts(pulls=[pull]), 9, detail) == placing


@pytest.mark.parametrize(
    ("state", "kind"),
    [("NEEDS_PR", Step.BUILD), ("UNTRIAGED", Step.TRIAGE)],
)
def test_s117_2_an_issue_the_gate_takes_up_carries_its_stages_kind(state: str, kind: Step) -> None:
    found = facts(Row("ISSUES", REPO, f"{state} #2", True), issues=[Issue(2, state)])
    assert placed(found, 2) == (Holder.AGENT, kind)


@pytest.mark.parametrize(
    "row",
    [
        Row("GATE_RETRY", "ISSUES NEEDS_PR #2", "after 2026-11-25T12:15:00+00:00 (1 error end in a row)", False),
        Row("GATE_IDLE", "ISSUES NEEDS_PR #2", "idle since 2026-11-24", False),
    ],
)
def test_s117_2_what_the_gates_record_holds_carries_none(row: Row) -> None:
    found = facts(Row("ISSUES", REPO, "NEEDS_PR #2", True), row, issues=[Issue(2, "NEEDS_PR")])
    assert placed(found, 2) == (Holder.ATTENTION, None)


def test_s117_3_an_item_counts_with_the_kind_of_the_item_it_counts_with() -> None:
    found = facts(issues=[Issue(2, "IN_PROGRESS", note="#9:open")], pulls=[Pull(9, False, "DIRTY", "main")])
    got = items(found, lambda _: NONE, None)
    assert got[2].via == 9 and got[2].step is got[9].step is Step.LAND
    assert got[2].record()["step_kind"] == "land"
    assert [c.record()["step_kind"] for c in got[9].conditions] == ["land"]


def test_s117_3_queue_json_carries_step_kind_and_its_text_stays(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    code, out, _ = run_queue(root, capsys, "--json")
    found = json.loads(out)
    assert code == 0 and found["schema"] == 1
    kinds = {i["number"]: i["step_kind"] for i in found["items"]}
    assert kinds == {4: "accept", 9: "land"}
    for record in found["items"]:
        placing = next(c for c in record["conditions"] if c["holder"] == record["holder"])
        assert placing["step_kind"] == record["step_kind"]
        assert all(set(c) == {"reason", "who", "clears", "holder", "step_kind"} for c in record["conditions"])
    code, out, _ = run_queue(root, capsys)
    assert code == 0 and "step" not in out and "accept or decline the opportunity)" in out


def test_s117_3_status_item_json_carries_step_kind_beside_its_step(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    code, out, _ = run_item(root, capsys, "4", "--json")
    found = json.loads(out)
    assert code == 0 and found["schema"] == 1
    assert found["step"] is None  # spec 088's hand-off keeps its key and its meaning
    assert found["step_kind"] == "accept" and [c["step_kind"] for c in found["conditions"]] == ["accept"]
    code, out, _ = run_item(root, capsys, "4")
    assert code == 0 and "step_kind" not in out and "accept" in out
