"""#2947, spec 158: `items show` on this version's rules (`triage.rules_of`) gives the holder, chain and
clears `status --item` gives for an issue held through a comment's hold sentence: one blocked on an
open pull request, one blocked on an issue in progress through its pull request, and an umbrella
whose holds and sub-issues all closed and whose check waits on the maintainer. `status --item`
chains a BLOCKED issue through the targets its note names (`item_records.waits_on`); `items show`
reads the same note with the same parser, once the drill reads the items the holds name"""

import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill import items_show, model, status
from shipmill.item_cache import Cache
from shipmill.item_records import note_waits, waits_on
from shipmill.model import GateRecord, ItemFacts, ItemRef
from shipmill.state import triage

from . import threads, verdicts
from .test_s158_item_cache import LOCAL, REPO, T0, Clock, Forge, ref
from .test_s158_pull_rows import NOW, OWNER, RETRY, GitHub, issue, no_process, pull

DAY = dt.timedelta(days=1)
OTHER = "acme/other"


def hold(*on: ItemRef, minute: int = 0) -> tuple[model.Remark, ...]:
    """A trusted author's waits-on comments, one holding the item on each of ``on`` (S-160-23)"""
    at = T0 - dt.timedelta(days=1, minutes=-minute)
    return tuple(threads.remark(threads.waits_on(str(r), repo=REPO), OWNER, at, repo=REPO) for r in on)


def rules() -> triage.TriageRules:
    """The production rules as `status --item` sets the triage read up: amy fills the maintainer role"""
    return triage.rules_of(["--role", "maintainer=amy"], Path("."), RETRY, GitHub(), no_process)


def shown(tmp_path: Path, forge: Forge, number: int) -> dict[str, object]:
    cache = Cache(tmp_path / "shipmill", forge, Clock(), listed_mounts=LOCAL)
    try:
        found = items_show.show(cache, ref(number), GateRecord(), rules(), NOW, DAY).record()["item"]
    finally:
        cache.close()
    assert isinstance(found, dict)
    return found


def status_waits(number: int, found: dict[str, object]) -> tuple[ItemRef, ...]:
    """What `status --item` chains a reading through: its triage line's note, parsed as it parses it"""
    line = json.dumps({"number": number, "state": found["state"], "note": found["note"]})
    return waits_on(REPO, status.parse_issues(line)[0])


def test_s158_14_an_issue_held_on_an_open_pull_request_chains_through_its_row(tmp_path: Path) -> None:
    forge = Forge()
    forge.put(issue(105, comments=hold(ref(107))))
    forge.put(pull(107, ["needs-decision"]))
    found = shown(tmp_path, forge, 105)
    assert ref(107) in forge.item_reads  # the drill reads what a hold names
    assert found["state"] == "BLOCKED" and "unknown" not in str(found["note"])
    assert status_waits(105, found) == (ref(107),)
    assert (found["holder"], found["own"], found["chain"], found["root"]) == ("maintainer", "nobody", [107], "#107")
    assert found["clears"] == "NEEDS_DECISION"  # status --item: `NEEDS_DECISION: #107`
    assert items_show.same_clears(found["clears"], "NEEDS_DECISION: #107")


def test_s158_14_an_issue_held_on_an_issue_in_progress_chains_through_its_pull_request(tmp_path: Path) -> None:
    forge = Forge()
    linked = model.LinkedPull(97, model.PullState.OPEN, model.PullLink.WHOLE, author=OWNER)
    forge.put(issue(77, comments=hold(ref(96))))
    forge.put(issue(96, closes=(ref(97),), pulls=(linked,)))
    forge.put(pull(97, ["needs-decision"]))
    found = shown(tmp_path, forge, 77)
    assert status_waits(77, found) == (ref(96),)
    assert (found["holder"], found["own"], found["chain"], found["root"]) == ("maintainer", "nobody", [96, 97], "#97")


def test_s158_14_an_umbrella_whose_holds_closed_waits_on_its_check(tmp_path: Path) -> None:
    """The umbrella links other repos' items as sub-issues and holds; with each read closed, its
    check waiting on the maintainer holds it, as `status --item` reads WITH_PERSON"""
    forge = Forge()
    done = ItemRef(OTHER, 135)
    check = threads.remark(threads.check_waiting(), OWNER, T0 - dt.timedelta(hours=1), repo=REPO)
    verdict = threads.remark(verdicts.verdict("implement", repo=REPO), OWNER, T0 - dt.timedelta(days=30), repo=REPO)
    remarks = (verdict, *hold(ref(6), ref(53)), check)
    forge.put(
        issue(
            4,
            children=(ref(54),),
            child_count=1,
            blocked_by=(done,),
            waits_on=(ref(54), done),
            body=threads.item_body(OWNER, T0 - dt.timedelta(days=31), repo=REPO, check=True),
            comments=remarks,
        )
    )
    forge.put(ItemFacts(ref(54), model.Kind.ISSUE, open=False, closed_at="2026-12-01T00:00:00Z", parent=ref(4)))
    forge.put(ItemFacts(done, model.Kind.ISSUE, open=False, closed_at="2026-12-01T00:00:00Z"))
    forge.put(ItemFacts(ref(6), model.Kind.ISSUE, open=False, closed_at="2026-12-01T00:00:00Z"))
    forge.put(
        ItemFacts(
            ref(53),
            model.Kind.PULL,
            open=False,
            closed_at="2026-12-01T00:00:00Z",
            closed_as=model.Closed.MERGED,
        )
    )
    found = shown(tmp_path, forge, 4)
    assert {ref(6), ref(53)} <= set(forge.item_reads)
    assert found["state"] == "WITH_PERSON" and "unknown" not in str(found["note"])
    assert (found["holder"], found["own"], found["chain"]) == ("maintainer", "maintainer", [])
    assert items_show.same_clears(found["clears"], f"WITH_PERSON: {found['note']}")


def test_the_drill_reaches_the_items_a_comments_hold_names() -> None:
    facts = issue(5, waits_on=(ref(8),), comments=hold(ref(7), ref(8), ref(5)))
    assert items_show.reached(facts) == (ref(8), ref(7))  # each once, never the item itself


@pytest.mark.parametrize(
    ("state", "note", "expected"),
    [
        ("BLOCKED", f"{REPO}#7:open {OTHER}#3:unknown {REPO}#8:closed", (ref(7), ItemRef(OTHER, 3))),
        ("IN_PROGRESS", "#97:open #98:merged", (ref(97),)),
        ("TRIAGED", f"{REPO}#7:open", ()),
    ],
)
def test_a_notes_waits_are_the_ones_status_item_reads(state: str, note: str, expected: tuple[ItemRef, ...]) -> None:
    line = json.dumps({"number": 5, "state": state, "note": note})
    assert note_waits(REPO, state, note) == expected == waits_on(REPO, status.parse_issues(line)[0])


# -- clears: status --item heads a waiting item's with its state or row


@pytest.mark.parametrize(
    ("mine", "theirs"),
    [
        ("with @amy since 2026-12-10", "WITH_PERSON: with @amy since 2026-12-10"),
        ("NEEDS_DECISION", "NEEDS_DECISION: #107"),
        ("WAITS_ON #3", "PRS_PARKED WAITS_ON: WAITS_ON #3"),
        ("", "TRIAGED"),
        ("x", "x"),
    ],
)
def test_clears_agree_on_status_items_head_or_text(mine: str, theirs: str) -> None:
    assert items_show.same_clears(mine, theirs)


@pytest.mark.parametrize(
    ("mine", "theirs"),
    [("with @bob", "WITH_PERSON: with @amy"), ("TRIAGED", "WITH_PERSON"), ("x", None), ("", "lower: case")],
)
def test_clears_differ_when_neither_head_nor_text_matches(mine: str, theirs: str | None) -> None:
    assert not items_show.same_clears(mine, theirs)


def test_s158_18_compare_reads_clears_past_status_items_head() -> None:
    mine: dict[str, object] = {
        "holder": "maintainer",
        "own": "maintainer",
        "chain": [],
        "root": "#4",
        "clears": "with @amy",
        "walk": None,
    }
    assert items_show.compared(mine, dict(mine, clears="WITH_PERSON: with @amy")) == ["compare: same"]
    assert items_show.compared(mine, dict(mine, clears="WITH_PERSON: with @bob")) == [
        'compare: clears: items show "with @amy", status --item "WITH_PERSON: with @bob"'
    ]
