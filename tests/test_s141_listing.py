"""Spec 141, section 1 (#2850): `gate --dry-run --walk` lists every open item with the walk's
reading of it, read by one more walk that reads every tier to its end, beside a decision that
stays the tick's own; each pull request carries pr_gate.py's verdict from one run"""

import datetime as dt
import io
import json
import os
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.autonomy import Autonomy
from shipmill.commands.script_pr__gate import NAME, Asked, Exit, Place, PrGate, PullVerdict, listing_verdicts
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Pull
from shipmill.domain.gate.claim import Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.gate_records import End, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.listing import LISTING_SCHEMA, GateVerdict, Listed, ListingReads, Verdicts, listing
from shipmill.domain.gate.walk_records import ListedMark
from shipmill.domain.gate.walked import Live
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.forge import gh_call
from shipmill.gate import Action, Ticked, state_dir, tick_lines, tick_record
from shipmill.host.git import Git
from shipmill.item_list import Blocker, Listing
from shipmill.item_list import Listed as ListedItem
from shipmill.model import Kind, Labels, Walk
from shipmill.ops.refusal import Code, Refusal, Refused
from shipmill.policy.role_table import parsed
from shipmill.store.gate_records import HANDED, save_handed
from shipmill.store.gate_snapshot import SNAPSHOT
from shipmill.store.walk_records import LISTED, save_listed
from shipmill.views.gate import lines

from .test_gate_switch import Host as SwitchHost
from .test_gate_switch import execute
from .test_gate_walk import NOW, REPO, Source, tick
from .test_gate_walk import checkout as checkout
from .tick_cases import tick_walk

RETRY = dt.timedelta(hours=24)
AT = NOW.replace(hour=9, minute=12)  # 2026-10-27 09:12 UTC
SHA = "a" * 40
PRS = Finding("PRS_OPEN", REPO, "#3 #4 #5 #6", False, tuple((n, SHA) for n in (3, 4, 5, 6)), None)
FIRST = Finding("ISSUES", REPO, "NEW #7", True, (), "triage")
NEXT = Finding("ISSUES", REPO, "UNBLOCKED #11", True, (), "triage")
LATER_ROW = Finding("ISSUES", REPO, "VERIFY_DUE #13", True, (), "triage")
ASKED = Finding("NEEDS_DECISION", REPO, "#8 #9", False, (), "answer")
BUILD = Finding("ISSUES", REPO, "NEEDS_PR #12", True, (), "triage")
PARKED = Finding("PRS_PARKED", REPO, "WITH_PERSON #20 (@romamo); TO_MERGE #21; WAITS_ON #22 (other/repo#5)", False)
OTHER = Holder("8d6e3a1b-2c4f-4e5d-9a7b-0c1d2e3f4a5b")
FLAGS = ("--role", "maintainer=romamo", "--trusted-only")
ROLES = parsed(["maintainer=romamo"])


def pull(updated: dt.datetime = NOW - dt.timedelta(days=3)) -> Pull:
    return Pull(Head(SHA, "SUCCESS"), updated)


def pull_verdict(number: int, word: str, head: str, *said: str) -> PullVerdict:
    return PullVerdict(number, word, 1, "OPEN", "MERGEABLE", "main", head, (), said)


def reading(number: int, state: str, note: str = "", **more: Any) -> dict[str, Any]:
    return {"number": number, "state": state, "note": note, "title": f"issue {number}", "updated": NOW.isoformat()}


def issues(*found: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {r["number"]: r for r in found}


def walked(
    state: Path,
    source: Source,
    hands: Mapping[str, Hand] | None = None,
    **keys: Any,
) -> Ticked:
    if hands:
        save_handed(state / HANDED, Handed(dict(hands)))
    return tick_walk(
        source,
        state,
        (),
        None,
        None,
        False,
        NOW,
        RETRY,
        48,
        keys.pop("land", Autonomy.ACT),
        repo=REPO,
        listing_walk=True,
        **keys,
    )


def listed(ticked: Ticked, triage: Mapping[int, Mapping[str, Any]], verdicts: Verdicts | None = None) -> Listed:
    walk = ticked.listing
    assert walk is not None
    reads = ListingReads("/checkout", triage, ROLES, walk.pull_waits, verdicts or Verdicts({}))
    return listing(REPO, walk.decided, walk.listed, walk.trace, walk.changes, reads, walk.lands, RETRY, 0)


def by_number(found: Listed) -> dict[int, dict[str, Any]]:
    items: list[dict[str, Any]] = json.loads(json.dumps(found.record()["items"]))
    return {r["number"]: r for r in items}


# S-149-5: spec 149 adds own, chain, root, and clears beside the placed holder; S-149-7: since, title, and clause
KEYS = [
    "number", "kind", "row", "tier", "state", "note", "walk", "reason", "until", "session", "holder", "own", "chain",
    "root", "clears", "verdict", "verdict_error", "waits_on", "accept", "parent", "blocks", "answer_by", "since",
    "title", "clause",
]  # fmt: skip


# -- S-141-1


def test_s141_1_the_listing_prints_schema_first_and_one_record_per_open_item(checkout: Git) -> None:
    state = state_dir(checkout)
    state.mkdir(parents=True, exist_ok=True)
    snapshot = {"flags": list(FLAGS), "triage": {"7": reading(7, "NEW"), "30": reading(30, "POSTPONED", "later")}}
    (state / SNAPSHOT).write_text(json.dumps(snapshot), encoding="utf-8")
    source = Source({3: [PRS], 6: [FIRST]}, pulls={n: pull() for n in (3, 4, 5, 6)})
    ran: list[Sequence[int]] = []

    def verdicts(numbers: Sequence[int], checkout: Path, bot: str | None) -> Verdicts:
        ran.append(numbers)
        return Verdicts({})

    decision = tick(checkout, source, dry_run=True, walk_now=True, verdicts=verdicts)
    record = json.loads(json.dumps(tick_record(decision, None, (), (), True)))
    assert list(record)[:6] == ["schema", "repo", "checkout", "totals", "split", "items"]
    assert record["schema"] == LISTING_SCHEMA == 2 and record["repo"] == REPO
    assert record["checkout"] == str(checkout.root)
    assert record["totals"] == {"issues": 2, "pulls": 4}
    assert [i["number"] for i in record["items"]] == [3, 4, 5, 6, 7, 30]
    assert all(list(i) == KEYS for i in record["items"])
    assert record["action"] == "LAUNCH" and record["reason"].startswith("PRS_OPEN")
    assert ran == [[3, 4, 5, 6]]  # S-141-5: one pr_gate.py run on every open pull request


def test_s141_1_the_decision_and_the_tick_s_state_are_the_walk_s_own(tmp_path: Path) -> None:
    rows = {3: [PRS], 4: [ASKED], 6: [FIRST, NEXT]}
    plain, listing_state = tmp_path / "plain", tmp_path / "listing"
    for folder in (plain, listing_state):
        folder.mkdir()
        save_handed(folder / HANDED, Handed({"PRS_OPEN #3": Hand(GateSession("s1"), AT, ended=End.OK)}))
    own = tick_walk(Source(rows), plain, (), None, None, False, NOW, RETRY, 48, Autonomy.ACT, repo=REPO)
    found = walked(listing_state, Source(rows))
    assert found.decision == own.decision
    assert (found.cursor, found.handed, found.rows, found.hand) == (own.cursor, own.handed, own.rows, own.hand)
    assert own.listing is None and found.listing is not None


def test_s141_1_a_real_tick_and_a_dry_run_without_walk_list_nothing_and_run_no_gate(checkout: Git) -> None:
    ran: list[Sequence[int]] = []

    def verdicts(numbers: Sequence[int], checkout: Path, bot: str | None) -> Verdicts:
        ran.append(numbers)
        return Verdicts({})

    source = Source({3: [PRS]}, pulls={3: pull()})
    runs: list[dict[str, Any]] = [{"dry_run": True}, {"walk_now": True}]
    for flags in runs:
        decision = tick(checkout, source, verdicts=verdicts, **flags)
        record = tick_record(decision, None, (), (), bool(flags.get("dry_run")))
        assert decision.listing is None and not {"schema", "items", "split", "checkout"} & set(record)
    assert ran == []


# -- S-141-2


def test_s141_2_each_status_of_the_table_with_its_holder_and_until(tmp_path: Path) -> None:
    hands = {
        "PRS_OPEN #3": Hand(GateSession("s1"), AT, ended=End.OK),
        "PRS_OPEN #4": Hand(GateSession("s2"), AT, ended=End.ERROR, errors=1, until=NOW + dt.timedelta(minutes=15)),
        "ISSUES VERIFY_DUE #13": Hand(GateSession("s4"), NOW - dt.timedelta(days=2), ended=End.OK),
    }
    source = Source(
        {3: [PRS], 6: [FIRST, NEXT, LATER_ROW]},
        pulls={n: pull() for n in (3, 4, 5, 6)},
        issued={13: NOW - dt.timedelta(days=3)},
    )
    claim = Claim(ClaimNumber(6), OTHER, Until.at(NOW + dt.timedelta(minutes=30)))
    live = Live({GateSession("s3"): NOW - dt.timedelta(minutes=5)}, numbers={5: GateSession("s3")})
    triage = issues(reading(7, "NEW"), reading(11, "UNBLOCKED"), reading(13, "VERIFY_DUE"))
    found = listed(walked(tmp_path, source, hands, live=live, claimed=lambda: {6: claim}), triage)
    items = by_number(found)
    assert (items[3]["walk"], items[3]["holder"], items[3]["until"]) == ("handed", "agent", (AT + RETRY).isoformat())
    assert items[3]["reason"] == (
        "handed to session s1 at 2026-10-27 09:12 UTC, ended ok; handed again after 2026-10-28 09:12 UTC,"
        " or when it changes"
    )
    assert (items[4]["walk"], items[4]["holder"], items[4]["until"]) == (
        "backoff",
        "attention",
        (NOW + dt.timedelta(minutes=15)).isoformat(),
    )
    assert (items[5]["walk"], items[5]["holder"], items[5]["session"]) == ("running", "agent", "s3")
    assert (items[6]["walk"], items[6]["holder"]) == ("claimed", "agent")
    assert items[6]["until"] == (NOW + dt.timedelta(minutes=30)).isoformat()
    assert (items[7]["walk"], items[7]["reason"], items[7]["tier"]) == ("hand", "would hand: tier 6 ISSUES NEW", 6)
    assert (items[11]["walk"], items[11]["reason"], items[11]["holder"]) == ("due", "due: after #7", "agent")
    assert (items[13]["walk"], items[13]["holder"]) == ("idle", "nobody")
    assert items[13]["reason"] == "idle since 2026-10-25 12:00 UTC: handed again once it changes"


def test_s141_2_a_build_row_the_questions_limit_holds_reads_held_on_the_maintainer(tmp_path: Path) -> None:
    source = Source({4: [ASKED], 6: [BUILD]})
    found = listed(walked(tmp_path, source, questions=2), {12: reading(12, "NEEDS_PR")})
    item = by_number(found)[12]
    assert (item["walk"], item["holder"], item["reason"]) == ("held", "maintainer", "questions limit: 2 wait on you")
    reading_of = next(r for r in found.readings if r.number == 12)
    assert (
        reading_of.walk is Walk.HELD and reading_of.clause is not None and str(reading_of.clause.clause) == "questions"
    )


def test_s141_2_a_land_row_under_land_observe_reads_observe(tmp_path: Path) -> None:
    source = Source({3: [PRS]}, pulls={n: pull() for n in (3, 4, 5, 6)})
    found = listed(walked(tmp_path, source, land=Autonomy.OBSERVE), {})
    assert {n: (i["walk"], i["holder"], i["reason"]) for n, i in by_number(found).items()} == {
        n: ("observe", "maintainer", "land is observe") for n in (3, 4, 5, 6)
    }


# -- S-141-3


def test_s141_3_the_listing_reads_tiers_4_and_6_though_the_list_shows_nothing_due(tmp_path: Path) -> None:
    source = Source({4: [ASKED], 6: [FIRST]})
    listing_state, plain = tmp_path / "listing", tmp_path / "plain"
    for folder in (listing_state, plain):
        folder.mkdir()
        save_listed(folder / LISTED, ListedMark(NOW, frozenset({7})))  # read since: nothing is due
    found = walked(listing_state, source, listing=lambda: Listing({}))
    own = tick_walk(Source({4: [ASKED], 6: [FIRST]}), plain, (), None, None, False, NOW, RETRY, 48, Autonomy.ACT,
                    repo=REPO, listing=lambda: Listing({}))  # fmt: skip
    assert found.decision == own.decision
    assert own.decision.walk is not None and not {4, 6} & set(own.decision.walk.tiers)  # D-154 skips them
    assert found.listing is not None and {4, 6} <= set(found.listing.listed.tiers)
    assert source.reads.count("tier 4") == source.reads.count("tier 6") == 1


# -- S-141-4


def test_s141_4_a_waiting_item_s_holder_is_its_row_s(tmp_path: Path) -> None:
    source = Source({3: [PARKED], 4: [ASKED]}, pulls={n: pull() for n in (8, 20, 21, 22, 23)})
    triage = issues(
        reading(9, "NEEDS_DECISION", "asked"),
        reading(30, "WITH_PERSON") | {"assignees": ["romamo"]},
        reading(31, "WITH_PERSON") | {"assignees": ["ann"]},
        reading(32, "POSTPONED", "later"),
    )
    found = by_number(listed(walked(tmp_path, source), triage))
    holders = {n: (i["walk"], i["holder"]) for n, i in found.items()}
    assert holders == {
        8: ("waiting", "maintainer"),  # NEEDS_DECISION
        9: ("waiting", "maintainer"),
        20: ("waiting", "people"),  # WITH_PERSON, not labelled role:maintainer
        21: ("waiting", "maintainer"),  # TO_MERGE
        22: ("waiting", "elsewhere"),  # WAITS_ON another repo's item
        23: ("waiting", "nobody"),  # in no row
        30: ("waiting", "maintainer"),  # a person's item assigned the maintainer
        31: ("waiting", "people"),
        32: ("waiting", "postponed"),
    }
    assert found[20]["row"] == "PRS_PARKED WITH_PERSON" and found[20]["reason"] == (
        "PRS_PARKED WITH_PERSON: WITH_PERSON #20 (@romamo)"
    )
    assert found[32]["reason"] == "POSTPONED: later" and found[32]["state"] == "POSTPONED"


def test_s141_4_a_pull_request_labelled_role_maintainer_and_assigned_the_maintainer_waits_on_you(
    tmp_path: Path,
) -> None:
    source = Source({3: [PARKED]}, pulls={20: pull()})
    ticked = walked(tmp_path, source)
    assert ticked.listing is not None
    known = {"prs": [{"number": 20, "labels": [{"name": "role:maintainer"}], "assignees": [{"login": "romamo"}]}]}
    walk = replace(ticked.listing, changes=replace(ticked.listing.changes, known=known))
    reads = ListingReads("/checkout", {}, ROLES, {}, Verdicts({}))
    found = listing(REPO, walk.decided, walk.listed, walk.trace, walk.changes, reads, walk.lands, RETRY, 0)
    assert by_number(found)[20]["holder"] == "maintainer"  # D-153


# -- S-141-5


def test_s141_5_each_pull_request_carries_its_verdict_and_a_failed_run_its_error(tmp_path: Path) -> None:
    source = Source({3: [PRS]}, pulls={n: pull() for n in (3, 4, 5, 6)})
    printed = ("#3 BLOCKED head=" + SHA, "  refused: an open incident: #1", "  behind: origin/main moved")
    read = Verdicts({3: GateVerdict("BLOCKED", SHA, printed)}, "pr_gate.py exited 1: #4 unreadable")
    items = by_number(listed(walked(tmp_path, source), {}, read))
    assert items[3]["verdict"] == {"verdict": "BLOCKED", "head": SHA, "lines": list(printed)}
    assert items[3]["verdict_error"] is None
    assert {n: (items[n]["verdict"], items[n]["verdict_error"]) for n in (4, 5, 6)} == {
        n: (None, "pr_gate.py exited 1: #4 unreadable") for n in (4, 5, 6)
    }


def test_s141_5_the_verdicts_are_one_read_without_park_or_wait(tmp_path: Path) -> None:
    """One read in this process with the tick's environment, which writes nothing: no park, no wait, no fact
    kept, and nothing on stderr (S-173-20)"""
    seen: list[tuple[Asked, Place, Mapping[str, str]]] = []

    def judge(asked: Asked, place: Place) -> PrGate:
        seen.append((asked, place, gh_call.environ()))
        behind = pull_verdict(3, "BLOCKED", SHA.upper(), f"#3 BLOCKED head={SHA}", "  behind: origin/main moved")
        return PrGate(NAME, Exit.BLOCKED, (behind, pull_verdict(4, "READY", "none", "#4 READY head=none")))

    found = listing_verdicts(REPO, lambda: {"GH_TOKEN": "tick"}, judge)([3, 4], tmp_path, "shipmill-x[bot]")
    [(asked, place, env)] = seen
    assert asked == Asked((3, 4), REPO, str(tmp_path), "shipmill-x[bot]", cache=False)
    assert not asked.park and not asked.wait
    assert env == {"GH_TOKEN": "tick"} and gh_call.environ() == dict(os.environ)  # the tick's, for the read alone
    assert isinstance(place.notes, io.StringIO)
    assert found.read[3] == GateVerdict("BLOCKED", SHA, (f"#3 BLOCKED head={SHA}", "  behind: origin/main moved"))
    assert found.read[4].head is None and found.error is None


def test_s173_20_a_fault_of_the_gates_own_code_is_not_hidden(tmp_path: Path) -> None:
    def judge(asked: Asked, place: Place) -> PrGate:
        raise KeyError("a bug")

    with pytest.raises(KeyError, match="a bug"):
        listing_verdicts(REPO, lambda: None, judge)([3], tmp_path, None)


@pytest.mark.parametrize(
    ("failed", "said"),
    [
        (ShipmillError("gh: rate limited\nmore"), "pr_gate.py exited 2: gh: rate limited"),
        (Refused([Refusal(Code.FAILED, "one"), Refusal(Code.FAILED, "two")]), "pr_gate.py exited 2: one"),
        (FileNotFoundError("no gh"), "pr_gate.py exited 1: FileNotFoundError: no gh"),
    ],
)
def test_s141_5_a_read_that_judges_nothing_leaves_every_verdict_unread(
    tmp_path: Path, failed: Exception, said: str
) -> None:
    def judge(asked: Asked, place: Place) -> PrGate:
        raise failed

    assert listing_verdicts(REPO, lambda: None, judge)([3], tmp_path, None) == Verdicts({}, said)


# -- S-141-6


def test_s141_6_the_text_by_holder_and_by_tier(tmp_path: Path) -> None:
    hands = {"PRS_OPEN #3": Hand(GateSession("s1"), AT, ended=End.OK)}
    source = Source({3: [PRS], 6: [FIRST, NEXT]}, pulls={n: pull() for n in (3, 4, 5, 6)})
    printed = (f"#3 BLOCKED head={SHA}", "  behind: origin/main moved")
    triage = issues(reading(7, "NEW"), reading(11, "UNBLOCKED"), reading(30, "BLOCKED", "waits on romamo/demo#7:open"))
    found = listed(walked(tmp_path, source, hands), triage, Verdicts({3: GateVerdict("BLOCKED", SHA, printed)}))
    text = lines(found, "holder")[len(found.next.lines()) :]  # S-149-9: next comes first
    assert text[:2] == [f"{REPO}: 3 open issues, 4 pull requests", "  open items: 7"]
    labels = [line.strip() for line in text if not line.startswith("    ")][2:]
    assert labels == [
        "needs attention: none",
        "waits on you: none",
        "agent takes it",
        "waits on people: none",
        "waits elsewhere: none",
        "postponed: none",
        "waits on nobody: none",  # S-149-11: #30 sits under its placed holder, the agent's, via #7
    ]
    agent = text[text.index("  agent takes it") + 1 :]
    assert agent[0] == "    #7 issue due: due: after #6 [1 waits behind it: #30]"  # the item waited on first
    assert "    #3 pull handed: " in "\n".join(agent)
    at = next(i for i, line in enumerate(text) if line.startswith("    #3 pull"))
    assert text[at + 1 : at + 3] == ["      merge gate: BLOCKED at aaaaaaa", "        behind: origin/main moved"]
    tiered = lines(found, "tier")
    heads = [line for line in tiered if line.startswith("  tier") or line == "  no tier"]
    assert heads == ["  tier 3 PRS_OPEN", "  tier 6 ISSUES NEW", "  tier 6 ISSUES UNBLOCKED", "  no tier"]
    assert tiered[-1] == "    #30 issue waiting: BLOCKED: waits on romamo/demo#7:open via #7"  # S-149-11
    with pytest.raises(ValueError, match="view"):
        lines(found, "fleet")


def test_s141_6_json_is_the_same_under_both_views_and_view_needs_dry_run_walk(checkout: Git) -> None:
    source = Source({3: [PRS]}, pulls={3: pull()})
    decision = tick(checkout, source, dry_run=True, walk_now=True, verdicts=lambda n, c, b: Verdicts({}))
    holder = tick_lines(decision, None, (), (), True, "holder")
    tier = tick_lines(decision, None, (), (), True, "tier")
    assert holder != tier and holder[0] == tier[0]  # the decision's lines, then the listing by view
    assert decision.listing is not None and json.dumps(decision.listing.record())  # one record for both views
    from shipmill.cli import main

    with pytest.raises(ReleaseError, match="--view"):
        argv = ["--repo", str(checkout.root), "gate", REPO, "--view", "tier"]
        main(argv, claude=SwitchHost(plugin=None), execute=execute)  # never the machine's plugin (#3677)


def test_s141_listing_waits_on_and_blocks_come_from_the_readings(tmp_path: Path) -> None:
    triage = issues(reading(7, "BLOCKED", f"waits on {REPO}#9:open"), reading(9, "POSTPONED", "later"))
    found = by_number(listed(walked(tmp_path, Source({})), triage))
    assert found[7]["waits_on"] == [f"{REPO}#9"]
    assert [b["ref"] for b in found[9]["blocks"]] == [f"{REPO}#7"]
    assert found[9]["blocks"][0]["bucket"] == found[7]["holder"]  # the waiting issue's holder


def test_s141_listing_reads_no_snapshot_it_can_t_parse(checkout: Git) -> None:
    state = state_dir(checkout)
    state.mkdir(parents=True, exist_ok=True)
    (state / SNAPSHOT).write_text("{", encoding="utf-8")
    with pytest.raises(ReleaseError, match="snapshot"):
        tick(checkout, Source({}), dry_run=True, walk_now=True, verdicts=lambda n, c, b: Verdicts({}))
    shutil.rmtree(state)


# -- review of #2853: a whole item, a subject two rows name, a claimed build subject, and the list read


def test_s141_2_a_whole_item_named_by_its_subject_reads_hand_due_and_handed(checkout: Git) -> None:
    state = state_dir(checkout)
    state.mkdir(parents=True, exist_ok=True)
    incident = Finding("INCIDENT_OPEN", "#50", "staging is down", True, (), "resolve #50")
    land = Finding("LAND_DUE", "#42", "queued", True, (), "land #42")
    found = by_number(
        listed(walked(state, Source({1: [incident], 3: [land]}, pulls={42: pull()})), issues(reading(50, "NEW")))
    )
    assert (found[50]["walk"], found[50]["tier"], found[50]["holder"]) == ("hand", 1, "agent")
    assert found[50]["reason"] == "would hand: tier 1 INCIDENT_OPEN"
    assert (found[42]["walk"], found[42]["reason"], found[42]["holder"]) == ("due", "due: after #50", "agent")


def test_s141_2_a_whole_item_handed_within_retry_reads_handed(tmp_path: Path) -> None:
    incident = Finding("INCIDENT_OPEN", "#50", "staging is down", True, (), "resolve #50")
    hands = {item_key(incident): Hand(GateSession("s1"), AT, ended=End.OK)}
    found = by_number(listed(walked(tmp_path, Source({1: [incident]}), hands), issues(reading(50, "NEW"))))
    assert (found[50]["walk"], found[50]["session"], found[50]["holder"]) == ("handed", "s1", "agent")


def test_s141_2_a_subject_the_tick_hands_from_a_later_row_reads_hand(tmp_path: Path) -> None:
    prs = Finding("PRS_OPEN", REPO, "#5", True, ((5, SHA),), None)
    vetoed = Finding("VETOED", REPO, "#5", True, (), "revert")
    ticked = walked(
        tmp_path, Source({3: [prs], 4: [vetoed]}, pulls={5: pull()}), {"PRS_OPEN #5": Hand(GateSession("s1"), AT)}
    )
    assert ticked.decision.action is Action.LAUNCH
    found = by_number(listed(ticked, {}))
    assert (found[5]["walk"], found[5]["row"], found[5]["tier"]) == ("hand", "VETOED", 4)


def test_s141_2_a_claimed_build_subject_reads_claimed_until_the_claim_lapses(tmp_path: Path) -> None:
    claim = Claim(ClaimNumber(12), OTHER, Until.at(NOW + dt.timedelta(minutes=30)))
    found = by_number(
        listed(walked(tmp_path, Source({6: [BUILD]}), claimed=lambda: {12: claim}), issues(reading(12, "NEEDS_PR")))
    )
    assert (found[12]["walk"], found[12]["holder"]) == ("claimed", "agent")
    assert found[12]["until"] == (NOW + dt.timedelta(minutes=30)).isoformat()


def test_s141_3_the_listing_walk_holds_what_the_list_read_holds(tmp_path: Path) -> None:
    build = Finding("ISSUES", REPO, "NEEDS_PR #12 #14", True, (), "triage")
    blocked = Blocker(REPO, 40, False, None)
    read = Listing(
        {
            12: ListedItem(12, Kind.ISSUE, "t", NOW, Labels(), (blocked,)),
            14: ListedItem(14, Kind.ISSUE, "t", NOW, Labels()),
        }
    )
    reads: list[str] = []

    def lister() -> Listing:
        reads.append("list")
        return read

    triage = issues(reading(12, "NEEDS_PR"), reading(14, "NEEDS_PR"))
    found = by_number(listed(walked(tmp_path, Source({6: [build]}), listing=lister), triage))
    assert (found[12]["walk"], found[14]["walk"]) == ("held", "hand")
    assert found[12]["reason"].startswith("blocker")
    assert reads == ["list"]  # the tick's list read, made once for both walks
