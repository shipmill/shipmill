"""intake_state.py --plans reads a goal plan the maintainer held until a condition (spec 098,
#1729), without gh or the network"""

import datetime as dt
import json
import re
from types import ModuleType
from typing import Any

import pytest

from shipmill.commands import state_intake
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import intake_rows, plan_rows
from shipmill.forge import intake_queries, intake_reads, plan_reads, repo_reads
from shipmill.state import intake as intake_module

from . import intake_out, plans, triage_rules
from .given import some
from .moved_commands import refusal
from .test_intake_plans import (
    BOT,
    BY_HAND,
    GOALS,
    MAINTAINERS,
    Fake,
    at,
    comment,
    full_plan,
    open_plan,
    owner,
    relay,
    undated_json,
)


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return intake_module


# the plan opens at 09:00 on 2026-10-01; comments are at that day's hours
BEFORE = dt.datetime(2026, 10, 1, 23, 59, tzinfo=dt.UTC)
NOW = dt.datetime(2026, 10, 2, 12, tzinfo=dt.UTC)
Item = tuple[str, str, int]


class Held(Fake):
    """Fake, also answering a held item's read and the tags read"""

    def __init__(
        self,
        *args: Any,
        items: dict[Item, dict[str, Any] | None] | None = None,
        tags: list[tuple[str, str]] | None = None,
        errors: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.items = items or {}
        self.tags = tags or []  # (name, time), oldest first
        self.errors = errors  # what an item read answers with, instead of its node
        self.reads: list[Item | str] = []

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        if "issueOrPullRequest(" in query:
            key = (variables["owner"], variables["name"], variables["number"])
            self.reads.append(key)
            if self.errors is not None:
                return {"data": {"repository": None}, "errors": self.errors}
            node = self.items.get(key)
            return {"data": {"repository": {"issueOrPullRequest": node}}}
        if 'refPrefix: "refs/tags/"' in query:
            self.reads.append("tags")
            nodes = [{"name": n, "target": {"tagger": {"date": t}}} for n, t in self.tags]
            info = {"hasPreviousPage": False, "startCursor": None}
            return {"data": {"repository": {"tags": {"pageInfo": info, "nodes": nodes}}}}
        return super().__call__(query, variables)


def rows(fake: Fake, now: dt.datetime = NOW, **kwargs: Any) -> dict[int, dict[str, Any]]:
    """Each plan issue's --json line, by number"""
    intake = intake_reads.fetch(
        "o/r",
        label="opportunity",
        accepted="planned",
        skip=set(intake_rows.SKIP_LABELS),
        categories=None,
        autonomy="propose",
        run=fake,
    )
    found = plan_reads.fetch_plans(
        "o/r",
        intake,
        goals=lambda: [plan_rows.Goal(i, t) for i, t in GOALS],
        bot_login=kwargs.pop("bot_login", BOT),
        wip=None,
        room=lambda limit: 1,
        run=fake,
        filing=lambda issue, kept: ("PLAN_ACCEPTED", "unfiled"),
        now=now,
        **kwargs,
    )
    return {
        some(r.number): undated_json(plan_rows.plan_json(r)) for r in found if r.kind == "plan"
    }  # spec 106's date aside


def held(*comments: str | dict[str, Any], now: dt.datetime = NOW, **kwargs: Any) -> dict[str, Any]:
    """Plan #20's --json line with these comments"""
    fake_args = {k: kwargs.pop(k) for k in ("items", "tags", "errors") if k in kwargs}
    opener = BY_HAND if "bot_login" in kwargs and kwargs["bot_login"] is None else {}
    found: dict[str, Any] = rows(Held(plans=[open_plan(20, *comments, **opener)], **fake_args), now, **kwargs)[20]
    return found


def state(row: dict[str, Any]) -> tuple[str, str]:
    return row["state"], row["note"]


def recheck(hour: int, *, bot: bool = True, day: int = 2) -> dict[str, Any]:
    body = f"{plans.recheck()}\n\n<!-- shipmill:agent -->"
    found = comment(body, hour, author="shipmill-app", bot=True) if bot else owner(body, hour)
    found["createdAt"] = f"2026-10-{day:02d}T{hour:02d}:00:00Z"
    return found


OPEN_ITEM = {"state": "OPEN", "closedAt": None}


def closed(when: str, state: str = "CLOSED") -> dict[str, Any]:
    return {"state": state, "closedAt": when}


@pytest.mark.parametrize(
    ("first", "until", "items"),
    [
        ("hold until 2026-12-15", "2026-12-15", {}),
        ("Hold until 2026-12-15.", "2026-12-15", {}),
        ("hold until #12", "#12", {("o", "r", 12): OPEN_ITEM}),
        ("HOLD UNTIL o/r#12", "#12", {("o", "r", 12): OPEN_ITEM}),  # an item of the plan's repo, as a relay shows it
        ("hold until other/x#5.", "other/x#5", {("other", "x", 5): OPEN_ITEM}),
        ("hold until release", "release", {}),
        ("Hold until release.", "release", {}),
    ],
)
def test_s098_1_a_hold_reads_held_until_its_condition(first: str, until: str, items: dict[Item, Any]) -> None:
    row = held(owner(f"{first}\nAfter the release settles.", 10), items=items)
    assert state(row) == ("PLAN_HELD", f"until {until}")
    assert row["hold"] == {"until": until, "met_at": None}


def test_s098_1_held_is_no_action_so_a_run_with_only_it_exits_0() -> None:
    assert "PLAN_HELD" not in plan_rows.PLAN_ACTION
    assert "PLAN_HOLD_MET" in plan_rows.PLAN_ACTION
    row = plan_rows.PlanRow("G-1", "PLAN_HELD", "Plan 20", "until release", 20, "plan", BOT, "NONE")
    assert not any(p.state in plan_rows.PLAN_ACTION for p in [row])


def test_s098_2_a_date_hold_is_met_at_that_days_midnight_utc() -> None:
    hold = owner("hold until 2026-12-15", 10)
    midnight = dt.datetime(2026, 12, 15, tzinfo=dt.UTC)
    before = held(hold, now=midnight - dt.timedelta(seconds=1))
    assert state(before) == ("PLAN_HELD", "until 2026-12-15")
    for now in (midnight, midnight + dt.timedelta(days=3)):
        row = held(hold, now=now)
        assert state(row) == ("PLAN_HOLD_MET", "hold met: 2026-12-15; re-check due")
        assert row["hold"] == {"until": "2026-12-15", "met_at": "2026-12-15T00:00:00Z"}


def test_s098_2_a_date_already_past_is_met_at_once() -> None:
    row = held(owner("hold until 2026-09-01", 10))
    assert state(row) == ("PLAN_HOLD_MET", "hold met: 2026-09-01; re-check due")


@pytest.mark.parametrize("closing", ["CLOSED", "MERGED"])
@pytest.mark.parametrize(
    ("first", "key", "ref"),
    [("hold until #12", ("o", "r", 12), "#12"), ("hold until other/x#5", ("other", "x", 5), "other/x#5")],
)
def test_s098_3_an_item_hold_is_met_once_the_item_closes(closing: str, first: str, key: Item, ref: str) -> None:
    hold = owner(first, 10)
    fake = Held(plans=[open_plan(20, hold)], items={key: OPEN_ITEM})
    assert state(rows(fake)[20]) == ("PLAN_HELD", f"until {ref}")
    assert fake.reads == [key]  # one read for the held item
    row = held(hold, items={key: closed("2026-10-01T14:30:00+02:00", closing)})
    assert state(row) == ("PLAN_HOLD_MET", f"hold met: {ref} closed; re-check due")
    assert row["hold"] == {"until": ref, "met_at": "2026-10-01T12:30:00Z"}
    already = held(hold, items={key: closed("2026-09-30T08:00:00Z", closing)})  # closed before the hold
    assert state(already) == ("PLAN_HOLD_MET", f"hold met: {ref} closed; re-check due")


def test_s098_4_a_release_hold_is_met_by_a_stable_tag_after_the_hold() -> None:
    hold = owner("hold until release", 10)
    older = [("v1.0.0", "2026-10-01T09:30:00Z")]  # before the hold
    pre = [*older, ("v1.1.0-rc.1", "2026-10-01T11:00:00Z"), ("v1.1.0rc1", "2026-10-01T11:30:00Z")]
    assert state(held(hold, tags=older)) == ("PLAN_HELD", "until release")
    assert state(held(hold, tags=pre)) == ("PLAN_HELD", "until release")  # a pre-release counts for nothing
    shipped = [*pre, ("v1.1.0", "2026-10-01T13:00:00+01:00"), ("v1.2.0", "2026-10-02T09:00:00Z")]
    row = held(hold, tags=shipped)
    assert state(row) == ("PLAN_HOLD_MET", "hold met: v1.1.0; re-check due")
    assert row["hold"] == {"until": "release", "met_at": "2026-10-01T12:00:00Z"}


def test_s098_4_stable_is_triage_states_and_the_flag_is_too() -> None:
    for tag in ("v1.2.3", "1.2.3", "v1.2.3-rc.1", "v1.2", "1.2.3.4", "x1.2.3", "2026.10"):
        assert bool(re.match(state_intake.STABLE, tag)) is bool(triage_rules.STABLE.match(tag)), tag
    assert intake_queries.TAG_NODES == repo_reads.TAG_NODES
    # --stable-tag-regex: CalVer tags count, and the default's vX.Y.Z don't
    hold = owner("hold until release", 10)
    calver = [("v1.1.0", "2026-10-01T11:00:00Z"), ("2026.10", "2026-10-01T12:00:00Z")]
    fake = Held(plans=[open_plan(20, hold)], tags=calver)
    row = rows(fake, stable=re.compile(r"^\d{4}\.\d{2}"))[20]
    assert state(row) == ("PLAN_HOLD_MET", "hold met: 2026.10; re-check due")
    assert "--stable-tag-regex" in refusal("state", "intake", "o/r", "--plans", "--stable-tag-regex", "(")


def test_s098_4_the_tags_are_read_once_a_run() -> None:
    # two goals' plans: two open plans of one goal would read the older replaced (spec 106)
    second = open_plan(21, owner("hold until release", 11), body=full_plan("G-2"))
    plans = [open_plan(20, owner("hold until release", 10)), second]
    fake = Held(plans=plans, tags=[("v2.0.0", "2026-10-01T10:30:00Z")])
    found = rows(fake)
    assert [found[n]["state"] for n in (20, 21)] == ["PLAN_HOLD_MET", "PLAN_HELD"]
    assert fake.reads == ["tags"]


def test_s098_5_only_a_held_row_has_a_hold_key() -> None:
    held_row = held(owner("hold until 2026-12-15", 10))
    assert held_row["hold"] == {"until": "2026-12-15", "met_at": None}
    met = held(owner("hold until #12", 10), items={("o", "r", 12): closed("2026-10-01T12:00:00Z")})
    assert met["hold"] == {"until": "#12", "met_at": "2026-10-01T12:00:00Z"}
    rechecked = held(owner("hold until 2026-10-02", 10), recheck(10))
    assert rechecked["state"] == "PLAN_OPEN"
    assert rechecked["hold"] == {"until": "2026-10-02", "met_at": "2026-10-02T00:00:00Z"}
    for others in (
        held(),
        held(owner("accept", 10)),
        held(owner("decline", 10)),
        held(owner("Split W-2", 10)),
        held(owner("hold until next week", 10)),
        held(owner("hold until #404", 10), items={("o", "r", 404): None}),
    ):
        assert "hold" not in others
    line = json.dumps(held_row, sort_keys=True)
    assert json.loads(line)["hold"]["met_at"] is None  # null in the JSON line


@pytest.mark.parametrize(
    "author",
    [
        {"association": "CONTRIBUTOR", "author": "drive-by"},
        {"association": "NONE", "author": "stranger"},
        {"association": "FIRST_TIME_CONTRIBUTOR", "author": "new"},
        {"association": "MEMBER", "author": "shipmill-app", "bot": True},  # the --bot-login, no relay
    ],
)
def test_s098_6_an_untrusted_hold_changes_nothing(author: dict[str, Any]) -> None:
    hold = comment("hold until 2026-12-15", 11, **author)
    assert state(held(hold)) == ("PLAN_OPEN", "")
    assert state(held(owner("decline", 10), hold)) == ("PLAN_ANSWERED", "decline")


def test_s098_6_a_relayed_hold_naming_a_maintainer_reads_held() -> None:
    row = held(relay("hold until release", 10), maintainers=MAINTAINERS)
    assert state(row) == ("PLAN_HELD", "until release")
    anyone = held(relay("hold until release", 10, named="someone"), maintainers=MAINTAINERS)
    assert state(anyone) == ("PLAN_OPEN", "")
    no_roles = held(relay("hold until release", 10))
    assert state(no_roles) == ("PLAN_OPEN", "")


@pytest.mark.parametrize(
    ("keys", "shown"),
    [
        ({}, "hold"),
        ({"until": "2026-12-15", "item": "#12"}, "hold until 2026-12-15"),
        ({"release": "yes", "item": "#12"}, "hold until #12"),
    ],
)
def test_s098_7_a_malformed_hold_reads_open_never_answered(keys: dict[str, str], shown: str) -> None:
    """Spec 160 section 3: a reading's hold names exactly one of until, item and release; the
    typed condition's own grammar is the session's to read"""
    row = held(owner("hold until we see\nLet's wait.", 10, read={"answer": "hold", **keys}))
    assert state(row) == ("PLAN_OPEN", f"hold not read: {shown}")


@pytest.mark.parametrize(
    "errors",
    [
        [{"type": "NOT_FOUND", "message": "Could not resolve to a Repository"}],
        [{"type": "FORBIDDEN", "message": "Resource not accessible"}],
    ],
)
def test_s098_8_an_item_github_answers_null_for_holds_nothing(errors: list[dict[str, Any]]) -> None:
    gone = held(owner("hold until #404", 10), items={("o", "r", 404): None})
    assert state(gone) == ("PLAN_OPEN", "hold not read: #404 can't be read")
    hidden = held(owner("hold until secret/x#3", 10), errors=errors)
    assert state(hidden) == ("PLAN_OPEN", "hold not read: secret/x#3 can't be read")


def test_s098_8_any_other_failed_read_exits_2() -> None:
    with pytest.raises(ShipmillError):
        held(owner("hold until #12", 10), errors=[{"type": "RATE_LIMITED", "message": "slow down"}])


@pytest.mark.parametrize(
    ("later", "expected"),
    [
        ("accept", ("PLAN_ACCEPTED", "unfiled")),
        ("decline: not now", ("PLAN_ANSWERED", "decline")),
        ("Split W-2", ("PLAN_ANSWERED", "edit")),
        ("hold until 2026-12-15", ("PLAN_HELD", "until 2026-12-15")),
    ],
)
def test_s098_9_a_newer_answer_replaces_the_hold(later: str, expected: tuple[str, str]) -> None:
    assert state(held(owner("hold until release", 10), owner(later, 11))) == expected
    # and a hold replaces an older answer
    assert state(held(owner(later, 10), owner("hold until release", 11))) == ("PLAN_HELD", "until release")


def test_s098_9_a_hand_edit_after_a_hold_leaves_it_held() -> None:
    edited = open_plan(20, owner("hold until release", 10), edited=at(12))
    assert state(rows(Held(plans=[edited]))[20]) == ("PLAN_HELD", "until release")
    met = open_plan(20, owner("hold until 2026-09-01", 10), edited=at(12))
    assert state(rows(Held(plans=[met]))[20]) == ("PLAN_HOLD_MET", "hold met: 2026-09-01; re-check due")


def test_s098_15_the_bot_logins_recheck_after_met_at_reads_open() -> None:
    hold = owner("hold until 2026-10-02", 10)  # met at 2026-10-02T00:00Z
    assert state(held(hold)) == ("PLAN_HOLD_MET", "hold met: 2026-10-02; re-check due")
    after = held(hold, recheck(8))
    assert state(after) == ("PLAN_OPEN", "hold met: 2026-10-02")
    assert after["hold"] == {"until": "2026-10-02", "met_at": "2026-10-02T00:00:00Z"}


def test_s098_15_anyone_elses_or_an_older_recheck_changes_nothing() -> None:
    hold = owner("hold until 2026-10-02", 10)
    due = ("PLAN_HOLD_MET", "hold met: 2026-10-02; re-check due")
    assert state(held(hold, recheck(8, bot=False))) == due  # a maintainer's marker
    assert state(held(hold, recheck(23, day=1))) == due  # before met_at
    item = owner("hold until #12", 10)
    closing = {("o", "r", 12): closed("2026-10-02T10:00:00Z")}
    assert state(held(item, recheck(9), items=closing)) == ("PLAN_HOLD_MET", "hold met: #12 closed; re-check due")
    assert state(held(item, recheck(11), items=closing)) == ("PLAN_OPEN", "hold met: #12 closed")
    # no --bot-login: no re-check, and the App's reading of the hold counts for nothing either
    assert state(held(hold, recheck(8), bot_login=None)) == ("PLAN_OPEN", "")


def test_s098_15_a_recheck_of_an_earlier_hold_is_not_this_ones() -> None:
    """A past date is met before the hold was posted: only a re-check after the hold counts"""
    first = owner("hold until 2026-09-01", 10)
    again = owner("hold until 2026-09-15", 12)
    found = held(first, recheck(11, day=1), again)
    assert state(found) == ("PLAN_HOLD_MET", "hold met: 2026-09-15; re-check due")


def test_s098_15_the_recheck_marker_is_never_an_answer() -> None:
    hold = owner("hold until 2026-10-02", 10)
    assert state(held(hold, recheck(8, bot=False))) == ("PLAN_HOLD_MET", "hold met: 2026-10-02; re-check due")
    assert state(held(recheck(8, bot=False))) == ("PLAN_OPEN", "")


def test_s098_15_text_output_names_the_state() -> None:
    row = plan_rows.PlanRow("G-1", "PLAN_HOLD_MET", "Plan 20", "hold met: v1.2.0; re-check due", 20, "plan")
    assert intake_out.text(intake_out.answer(planned=[row]))[1:] == [
        "#20    PLAN_HOLD_MET    Plan 20  [G-1; hold met: v1.2.0; re-check due]"
    ]


def test_a_held_plan_is_an_open_plan_so_its_goal_reads_no_plan_due() -> None:
    fake = Held(plans=[open_plan(20, owner("hold until release", 10))])
    intake = intake_reads.fetch(
        "o/r",
        label="opportunity",
        accepted="planned",
        skip=set(intake_rows.SKIP_LABELS),
        categories=None,
        autonomy="propose",
        run=fake,
    )
    found = plan_reads.fetch_plans(
        "o/r",
        intake,
        goals=lambda: [plan_rows.Goal(i, t) for i, t in GOALS],
        bot_login=BOT,
        wip=None,
        room=lambda limit: 1,
        run=fake,
        now=BEFORE,
    )
    goals = {r.goal for r in found if r.kind == "goal"}
    assert "G-1" not in goals
