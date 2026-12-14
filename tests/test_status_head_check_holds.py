"""#2188: `status --item` on a closing project head whose check issue waits on an open item
names that item and leaves the step to whoever holds it; a check with nothing open under it
waits to be run, a person's step, as before"""

from types import ModuleType

import pytest

from shipmill.item_records import items
from shipmill.item_status import Ref, explain
from shipmill.model import Holder, Who
from shipmill.status import Facts, Issue

from .test_status_goal_states import status_rows
from .test_status_item import NONE
from .test_status_picture import facts
from .test_status_plan_waits import INTAKE_STATE, intake_lines, load
from .test_watch_goal_states import head
from .test_watch_plans import WATCH_STATE

OTHER = "cloudfall-dev/cloudfall#646"
HEAD = Issue(19, "BLOCKED", note="project #19: check #24 due")
TO_RUN = (
    "closing: its work is done, and check #24 waits to be run",
    Who.PERSON,
    "someone other than the builder runs check #24 and closes it",
)


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_head_check_holds")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return load(INTAKE_STATE, "intake_state_head_check_holds")


def closing(ws: ModuleType, ist: ModuleType, *issues: Issue) -> Facts:
    """Head #19 closing with check #24, and the issues triage reads"""
    text = intake_lines(head(ist, 19, "PROJECT_CLOSING", "check #24 open; its work is done", check=24))
    return facts(*status_rows(ws, text), issues=[HEAD, *issues])


def read(found: Facts) -> list[tuple[str, Who, str]]:
    return [(c.reason, c.who, c.clears) for c in explain(found, Ref("19", 19, None), lambda _: NONE, None).conditions]


def test_a_head_whose_check_waits_on_another_repos_open_item_names_it(ws: ModuleType, ist: ModuleType) -> None:
    found = closing(ws, ist, Issue(24, "BLOCKED", note=f"{OTHER}:open"))
    assert read(found) == [
        (
            f"closing: its work is done, and check #24 waits on {OTHER} (open)",
            Who.EVENT,
            f"{OTHER} closing or merging, then someone other than the builder runs check #24 and closes it",
        )
    ]
    why = explain(found, Ref("19", 19, None), lambda _: NONE, None)
    assert f"  why:  closing: its work is done, and check #24 waits on {OTHER} (open)\n" in why.text()
    assert "a person" not in why.text()
    # --json: the explanation's record with the record the summary gives the item
    record = {**why.record(), **items(found, lambda _: NONE, None, [19])[19].placing()}
    assert record["holder"] == Holder.ELSEWHERE.value
    assert record["why"] == f"closing: its work is done, and check #24 waits on {OTHER} (open)"
    assert record["step_kind"] is None
    conditions = record["conditions"]
    assert isinstance(conditions, list) and [c["who"] for c in conditions] == ["event"]
    assert [c["holder"] for c in conditions] == ["elsewhere"]
    # the check reads the same holder
    check = explain(found, Ref("24", 24, None), lambda _: NONE, None).conditions
    assert [(c.reason, c.who, c.holder) for c in check] == [(f"waits on {OTHER} (open)", Who.EVENT, Holder.ELSEWHERE)]


def test_a_head_whose_check_waits_on_several_open_items_names_each(ws: ModuleType, ist: ModuleType) -> None:
    note = f"waits on {OTHER}:open, o/lib#2:closed, o/lib#3:open"
    found = closing(ws, ist, Issue(24, "BLOCKED", note=note))
    ((reason, who, _),) = read(found)
    assert (reason, who) == (
        f"closing: its work is done, and check #24 waits on {OTHER} (open), o/lib#3 (open)",
        Who.EVENT,
    )


def test_a_head_whose_checks_hold_closed_waits_to_be_run_again(ws: ModuleType, ist: ModuleType) -> None:
    found = closing(ws, ist, Issue(24, "BLOCKED", note=f"{OTHER}:closed"))
    assert read(found) == [TO_RUN]
    record = items(found, lambda _: NONE, None, [19])[19]
    assert (record.holder, record.why) == (Holder.PEOPLE, TO_RUN[0])


def test_a_head_whose_check_has_no_hold_waits_to_be_run(ws: ModuleType, ist: ModuleType) -> None:
    for check in (Issue(24, "TRIAGED"), Issue(24, "WITH_PERSON")):
        assert read(closing(ws, ist, check))[0] == TO_RUN
    unread = closing(ws, ist)  # a check the facts don't hold keeps today's reading
    assert read(unread) == [TO_RUN]
    record = items(unread, lambda _: NONE, None, [19])[19]
    assert (record.holder, record.why) == (Holder.PEOPLE, TO_RUN[0])


def item_json(found: Facts, number: int) -> dict[str, object]:
    """`status --item <number> --json`'s record: the explanation's with the summary's placing"""
    why = explain(found, Ref(str(number), number, None), lambda _: NONE, None)
    return {**why.record(), **items(found, lambda _: NONE, None, [number])[number].placing()}


def test_a_closing_heads_json_waits_on_names_the_open_item_its_check_waits_on(ws: ModuleType, ist: ModuleType) -> None:
    # the report's shape: check #24 holds on another repo's open issue
    found = closing(ws, ist, Issue(24, "BLOCKED", note=f"{OTHER}:open"))
    assert item_json(found, 19)["waits_on"] == [OTHER]
    assert item_json(found, 24)["waits_on"] == [OTHER]  # the check's own, as before
    several = closing(ws, ist, Issue(24, "BLOCKED", note=f"waits on {OTHER}:open, o/lib#2:closed, o/lib#3:open"))
    assert item_json(several, 19)["waits_on"] == [OTHER, "o/lib#3"]


def test_a_closing_heads_json_waits_on_is_empty_once_its_checks_items_close(ws: ModuleType, ist: ModuleType) -> None:
    found = closing(ws, ist, Issue(24, "BLOCKED", note=f"{OTHER}:closed"))
    assert item_json(found, 19)["waits_on"] == []
    for check in (Issue(24, "TRIAGED"), Issue(24, "WITH_PERSON")):
        assert item_json(closing(ws, ist, check), 19)["waits_on"] == []
    assert item_json(closing(ws, ist), 19)["waits_on"] == []  # a check the facts don't hold: as today


def test_a_closing_heads_json_waits_on_names_a_ref_its_own_note_names_once(ws: ModuleType, ist: ModuleType) -> None:
    text = intake_lines(head(ist, 19, "PROJECT_CLOSING", "check #24 open; its work is done", check=24))
    own = Issue(19, "BLOCKED", note=f"waits on {OTHER}:open, o/lib#5:open")
    found = facts(*status_rows(ws, text), issues=[own, Issue(24, "BLOCKED", note=f"{OTHER}:open, o/lib#3:open")])
    assert item_json(found, 19)["waits_on"] == [OTHER, "o/lib#5", "o/lib#3"]


def test_an_active_heads_json_waits_on_is_its_own_notes_alone(ws: ModuleType, ist: ModuleType) -> None:
    text = intake_lines(head(ist, 19, "PROJECT_ACTIVE", "check #24 open", check=24))
    found = facts(*status_rows(ws, text), issues=[HEAD, Issue(24, "BLOCKED", note=f"{OTHER}:open")])
    assert item_json(found, 19)["waits_on"] == []
