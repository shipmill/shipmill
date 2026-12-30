"""Spec 165, build 3: the pool review lists the held pool (the self-found issues the triage read
holds) under `held`, proposes `held-stale` for one not updated for 30 days within S-145-11's caps,
and `pool take` closes a `held-stale` issue as not planned at the level D-184 sets.

The forge and the hub are pool_world's; the forge here also answers the self-found
candidates' query of what each blocks, as the triage read asks it (triage_reads.blocking_reads)"""

import dataclasses
import datetime as dt
from collections.abc import Mapping
from typing import Any

import pytest

from shipmill.domain.items import item_marks, pool_held
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.reference import ItemRef
from shipmill.ops.refusal import Refused
from tests import pool_world, questions
from tests.pool_world import NOW, RECORD, REPO, Forge, Hub, Settings, codes, gnode, pnode, reader, settings, take

SINCE = dt.date(2026, 10, 1)
CREATED = "2026-10-02T00:00:00Z"
APP = {"login": "app", "__typename": "Bot"}  # test_pool's BOT, app[bot], as GitHub gives a Bot
PERSON = {"login": "romamo", "__typename": "User"}


class NoWork:
    """item_rules.WorkReads with no accepted spec or plan"""

    def spec_status(self, repo: str, path: str) -> str | None:
        return None

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        return None


class HeldForge(Forge):
    """test_pool's forge, its issues carrying their authors, which also answers the self-found
    candidates' query of what each blocks"""

    def __init__(self, issues: list[dict[str, Any]]) -> None:
        super().__init__(REPO, issues, [])

    def graphql(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        if " blocking(" not in query:
            return super().graphql(query, variables)
        found: dict[str, Any] = {
            f"a{n}": {"blocking": {"nodes": []}} for n in self.issues if f"a{n}: issue(number: {n})" in query
        }
        return self.answer("blocking", 1, {"repository": found})


def ago(days: float) -> str:
    return (NOW - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def accepted(name: str, *, by: dict[str, str] = APP) -> dict[str, Any]:
    """The comment `decision note --accept` posts in a login's name"""
    body = questions.note("build it", by=name, accept=True)
    return {"author": by, "authorAssociation": "NONE", "body": body, "createdAt": CREATED, "databaseId": 9}


def found(
    number: int,
    days: float,
    *,
    author: dict[str, str] = APP,
    created: str = CREATED,
    said: tuple[dict[str, Any], ...] = (),
) -> dict[str, Any]:
    """An issue the App filed itself, not updated for days"""
    text = marked(f"Found while working: issue {number} words of its own.")
    node = gnode(number, text, created=created, comments=said)
    return node | {"author": author, "updatedAt": ago(days)}


def held_settings(**more: Any) -> Settings:
    s = settings(**more).but(self_found_since=SINCE, maintainers=("romamo", "amy"))
    return dataclasses.replace(s, work=NoWork)


def review(forge: Forge, hub: Hub, s: Settings | None = None) -> dict[str, Any]:
    return pool_world.review((s or held_settings()).but(now=forge.clock), reader(forge), hub, False)


def stale_ids(result: Mapping[str, Any]) -> list[str]:
    return [p["items"][0] for p in result["proposals"] if p["kind"] == "held-stale"]


# -- S-165-9: the held pool and its held-stale proposals --------------------------------------------


def test_s165_9_review_lists_every_self_found_issue_under_held_and_proposes_ten_least_recently_updated() -> None:
    stale = [found(100 + k, 40 + k) for k in range(25)]  # #124, not updated for 64 days, the least recently
    fresh = [found(200, 5, said=(accepted("someone"),)), found(201, 29, said=(accepted("amy", by=PERSON),))]
    others = [
        found(300, 90, author=PERSON),  # a person's
        found(301, 90, said=(accepted("Amy"),)),  # accepted by a maintainer
        found(302, 90, created="2026-09-30T00:00:00Z"),  # filed before the date
        gnode(303, "Found by the App with no marker.") | {"author": APP, "updatedAt": ago(90), "createdAt": CREATED},
    ]
    forge = HeldForge([*stale, *fresh, *others])
    result = review(forge, Hub(forge))
    held = result["held"]
    assert {h["number"] for h in held} == {f"#{100 + k}" for k in range(25)} | {"#200", "#201"}
    assert held[0] == {"number": "#124", "title": "issue 124", "created": CREATED, "days": 64}
    assert [h["days"] for h in held] == sorted((h["days"] for h in held), reverse=True)
    assert stale_ids(result) == [f"#{n}" for n in range(124, 114, -1)]  # 10, the least recently updated first
    assert all(p["evidence"]["days"] >= 30 for p in result["proposals"])
    assert any(e.startswith("proposed P-") and "close #124 as not planned" in e for e in result["events"])


def test_s165_9_without_the_key_held_is_empty_and_nothing_is_proposed() -> None:
    forge = HeldForge([found(100, 90)])
    result = review(forge, Hub(forge), settings())
    assert result["held"] == [] and result["proposals"] == [] and "blocking" not in forge.calls


def test_s165_9_one_an_open_pull_request_closes_is_not_held_and_its_take_refuses() -> None:
    forge = HeldForge([found(100, 45)])
    hub = Hub(forge)
    pid = review(forge, hub)["proposals"][0]["id"]
    forge.pulls[7] = pnode(7, "Fixes #100", closes=(100,))  # the triage read reads #100 as having its pull
    forge.later(60)
    hub.writes.clear()
    try:
        take(held_settings().but(now=forge.clock), reader(forge), hub, pid, False)
    except Refused as exc:
        assert codes(exc) == ["PROPOSAL_STALE"] and hub.writes == []
    else:
        raise AssertionError("an issue an open pull request closes was closed as not planned")
    result = review(forge, hub)
    assert result["held"] == [] and stale_ids(result) == []


def on_100(keys: Mapping[str, str], author: Mapping[str, str], association: str) -> dict[str, Any]:
    """An open pull request whose body opens with an `item` pair of keys, signed, by author"""
    body = marked(f"{item_marks.pair(REPO, **{k: ItemRef.parse(v, home=REPO) for k, v in keys.items()})}\nThe work.")
    return pnode(7, body) | {"author": dict(author), "authorAssociation": association}


@pytest.mark.parametrize(
    ("keys", "author", "association", "is_held"),
    [
        ({"part_of": "#100"}, APP, "NONE", False),
        ({"part_of": "#100"}, PERSON, "OWNER", True),  # D-62: a pair a person pasted is prose
        ({"part_of": "#101"}, APP, "NONE", True),  # another issue's
        ({"spec_for": "#100"}, APP, "NONE", False),
        ({"spec_for": "#100"}, PERSON, "OWNER", False),
        ({"spec_for": "#100"}, {"login": "someone", "__typename": "User"}, "NONE", True),  # #2478
        ({"spec_for": "#101"}, APP, "NONE", True),
    ],
)
def test_s165_9_one_an_open_pull_request_builds_part_of_or_specifies_is_not_held_and_its_take_refuses(
    keys: dict[str, str], author: dict[str, str], association: str, is_held: bool
) -> None:
    """The triage read's own rules: covers_part reads it IN_PROGRESS, spec_prs BLOCKED on its spec"""
    forge = HeldForge([found(100, 45)])
    hub = Hub(forge)
    pid = review(forge, hub)["proposals"][0]["id"]
    forge.pulls[7] = on_100(keys, author, association)
    forge.later(60)
    hub.writes.clear()
    if is_held:
        assert [h["number"] for h in review(forge, hub)["held"]] == ["#100"]
        return
    with pytest.raises(Refused) as refused:
        take(held_settings().but(now=forge.clock), reader(forge), hub, pid, False)
    assert codes(refused.value) == ["PROPOSAL_STALE"] and hub.writes == []
    result = review(forge, hub)
    assert result["held"] == [] and stale_ids(result) == []


def test_s165_9_held_stale_shares_the_caps_so_the_record_never_holds_more_than_thirty() -> None:
    forge = HeldForge([found(100 + k, 40 + k) for k in range(45)] + [found(900, 1)])
    hub = Hub(forge)
    counts = []
    for _ in range(4):
        counts.append(len(review(forge, hub)["proposals"]))
        forge.later(5)
        forge.issues[900]["updatedAt"] = forge.stamp()  # a change, so the next run reads in full
    assert counts == [10, 20, 30, 30]
    assert forge.record is not None and forge.record["body"].count("- **P-") == 30


# -- S-165-10: the take ------------------------------------------------------------------------------


def take_stale(verdict: str | None, triage: str = "act") -> tuple[Hub, HeldForge, str, dict[str, Any] | Refused]:
    forge = HeldForge([found(100, 45), found(101, 3)])
    hub = Hub(forge)
    pid = review(forge, hub)["proposals"][0]["id"]
    hub.writes.clear()
    s = held_settings(verdict=verdict, triage=triage).but(now=forge.clock)
    try:
        return hub, forge, pid, take(s, reader(forge), hub, pid, False)
    except Refused as exc:
        return hub, forge, pid, exc


def item_writes(hub: Hub) -> list[tuple[Any, ...]]:
    kinds = ("comment", "label", "close not planned", "create-label")
    return [w for w in hub.writes if w[0] in kinds and w[1] != RECORD]


def test_s165_10_at_act_it_closes_as_not_planned_with_a_comment_naming_the_proposal() -> None:
    hub, forge, pid, outcome = take_stale("act")
    assert isinstance(outcome, dict) and outcome["proposal"]["state"] == "taken"
    assert (outcome["zone"], outcome["zone_level"]) == ("triage-verdict", "act")
    writes = item_writes(hub)
    assert [w[0] for w in writes] == ["close not planned", "comment"] and writes[0] == ("close not planned", 100)
    assert writes[1][2].startswith(f"Pool review {pid}: closed as not planned.")
    assert 100 not in forge.issues and ("body", RECORD) in hub.writes
    assert forge.record is not None and pid not in forge.record["body"]
    assert any(f"taken {pid}" in c["body"] and "by the App" in c["body"] for c in forge.record_comments)


def test_s165_10_at_notify_and_at_ask_it_adds_the_decided_comment_and_label() -> None:
    for at in ("notify", "ask"):
        hub, _, pid, _ = take_stale(at)
        writes = item_writes(hub)
        assert [w[0] for w in writes] == ["close not planned", "comment", "create-label", "comment", "label"], at
        decided = writes[3][2]
        assert decided.startswith("Decided in zone triage-verdict, open to a veto until 2026-12-14 10:00."), at
        assert f"closed #100 as not planned ({pid})" in decided
        assert writes[4] == ("label", 100, "decided")
        assert all("needs-decision" not in str(w) for w in hub.writes), at


def test_s165_10_at_never_it_writes_nothing() -> None:
    hub, forge, _, outcome = take_stale("never")
    assert isinstance(outcome, Refused) and codes(outcome) == ["LEVEL_PROPOSES"]
    assert hub.writes == [] and 100 in forge.issues


def test_s165_10_after_a_reopen_the_next_run_records_it_declined_undone_and_it_still_reads_held() -> None:
    hub, forge, pid, _ = take_stale("act")
    forge.later(10)
    forge.issues[100] = forge.closed.pop(100) | {"updatedAt": forge.stamp()}  # the reopen moves updatedAt
    result = review(forge, hub)
    assert any(e.startswith(f"declined (undone) {pid}") for e in result["events"])
    assert "#100" in [h["number"] for h in result["held"]] and stale_ids(result) == []
    forge.later(STALE_MINUTES)  # 30 days on with no update: the undone close still declines it
    forge.issues[101]["updatedAt"] = forge.stamp()
    again = review(forge, hub)
    assert stale_ids(again) == [] and "#100" in [h["number"] for h in again["held"]]


STALE_MINUTES = pool_held.STALE_DAYS * 24 * 60 + 60


def test_s165_10_take_refuses_one_the_maintainer_accepted_since() -> None:
    forge = HeldForge([found(100, 45)])
    hub = Hub(forge)
    pid = review(forge, hub)["proposals"][0]["id"]
    forge.issues[100]["comments"]["nodes"].append(accepted("romamo"))  # updatedAt left: the acceptance alone refuses
    hub.writes.clear()
    s = held_settings().but(now=forge.clock)
    try:
        take(s, reader(forge), hub, pid, False)
    except Refused as exc:
        assert codes(exc) == ["PROPOSAL_STALE"] and hub.writes == []
    else:
        raise AssertionError("an accepted issue was closed")


# -- S-165-13: the unchanged short-cut notices a 30-day crossing --------------------------------------


def test_s165_13_a_crossing_since_the_newest_run_is_no_unchanged_run_and_proposes_held_stale() -> None:
    forge = HeldForge([found(100, 29.5), found(101, 2)])
    hub = Hub(forge)
    first = review(forge, hub)
    assert stale_ids(first) == [] and [h["number"] for h in first["held"]] == ["#100", "#101"]
    assert "Held: 2 self-found issues" in forge.record_comments[-1]["body"]
    forge.later(24 * 60)  # nothing on GitHub changes; #100 crosses 30 days without an update
    forge.calls.clear()
    result = review(forge, hub)
    assert forge.calls[:2] == ["record", "list"] and forge.calls[2] in ("issues", "pullRequests")
    assert result["unchanged"] is False and stale_ids(result) == ["#100"]


def test_s165_13_with_no_crossing_it_prints_unchanged_and_reads_only_the_record_and_the_list() -> None:
    forge = HeldForge([found(100, 10), found(101, 2)])
    hub = Hub(forge)
    review(forge, hub)
    forge.later(24 * 60)  # a day on: neither crosses 30 days
    forge.calls.clear()
    before = len(hub.writes)
    result = review(forge, hub)
    assert forge.calls == ["record", "list"] and hub.writes[before:] == []
    assert result["unchanged"] is True and [h["number"] for h in result["held"]] == ["#100", "#101"]


def test_s165_13_setting_or_unsetting_the_key_is_no_unchanged_run() -> None:
    forge = HeldForge([found(100, 90)])
    hub = Hub(forge)
    review(forge, hub, settings())  # the run before the key: its comment has no `Held:` line
    forge.later(60)
    forge.calls.clear()
    result = review(forge, hub)  # nothing on GitHub changed, but the key is set now
    assert forge.calls[:2] == ["record", "list"]
    assert result["unchanged"] is False and stale_ids(result) == ["#100"]
    forge.later(60)
    again = review(forge, hub, settings())  # the key unset again: nothing is held
    assert again["unchanged"] is False and again["held"] == []


def test_s165_13_after_a_crossing_was_proposed_the_next_quiet_run_is_unchanged() -> None:
    forge = HeldForge([found(100, 29.5)])
    hub = Hub(forge)
    review(forge, hub)
    forge.later(24 * 60)
    assert stale_ids(review(forge, hub)) == ["#100"]
    forge.later(60)
    forge.calls.clear()
    result = review(forge, hub)
    assert result["unchanged"] is True and forge.calls == ["record", "list"]
    assert stale_ids(result) == ["#100"]
