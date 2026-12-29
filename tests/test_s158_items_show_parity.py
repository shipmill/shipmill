"""#2947, spec 158: `items show` on this version's rules (`item_rules.TriageRules`) gives the holder, chain and
clears `status --item` gave for an issue held through a comment's hold sentence: one blocked on an
open pull request, one blocked on an issue in progress through its pull request, and an umbrella
whose holds and sub-issues all closed and whose check waits on the maintainer. `status --item`, dropped in
#3048, chained a BLOCKED issue through the targets its note names; since #3760 (S-094-18, D-245) `items
show` chains it through the marks its facts record, as the read records a trusted waits-on comment
(S-160-23), and a BLOCKED note adds nothing, once the drill reads the items the holds name"""

import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill.domain.gate import item_status
from shipmill.domain.gate.triage_line import note_waits, waits_on
from shipmill.domain.items import item, item_rules, kind
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.walk import GateRecord
from shipmill.domain.reference import ItemRef
from shipmill.ops import item_answer
from shipmill.store.cache import Cache

from . import answer_shown, threads, triage_rules, verdicts
from .test_s158_item_cache import LOCAL, REPO, T0, Clock, Forge, ref
from .test_s158_pull_rows import NOW, OWNER, RETRY, GitHub, issue, no_process, pull

DAY = dt.timedelta(days=1)
OTHER = "acme/other"


def hold(*on: ItemRef, minute: int = 0) -> tuple[item.Remark, ...]:
    """A trusted author's waits-on comments, one holding the item on each of ``on`` (S-160-23)"""
    at = T0 - dt.timedelta(days=1, minutes=-minute)
    return tuple(threads.remark(threads.waits_on(str(r), repo=REPO), OWNER, at, repo=REPO) for r in on)


def rules() -> item_rules.TriageRules:
    """The production rules as `status --item` sets the triage read up: amy fills the maintainer role"""
    return triage_rules.rules(
        Path("."), RETRY, GitHub(), no_process, item_rules.Setup(roles={"maintainer": (("amy",), ())})
    )


def shown(tmp_path: Path, forge: Forge, number: int) -> dict[str, object]:
    cache = Cache(tmp_path / "shipmill", forge, Clock(), listed_mounts=LOCAL)
    try:
        answer = answer_shown.show(cache, ref(number), GateRecord(), rules(), NOW, DAY)
    finally:
        cache.close()
    reading, placed = answer.reading, answer.placement
    assert reading is not None and placed is not None
    return {
        "state": reading.item.state,
        "note": reading.item.note,
        "holder": placed.holder.value,
        "own": reading.own.value,
        "chain": list(placed.chain),
        "root": f"#{placed.root}",
        "clears": placed.clears,
    }


def test_s158_14_an_issue_held_on_an_open_pull_request_chains_through_its_row(tmp_path: Path) -> None:
    forge = Forge()
    forge.put(issue(105, comments=hold(ref(107)), waits_on=(ref(107),)))  # the mark its read records
    forge.put(pull(107, ["needs-decision"]))
    found = shown(tmp_path, forge, 105)
    assert ref(107) in forge.item_reads  # the drill reads what a hold names
    assert found["state"] == "BLOCKED" and "unknown" not in str(found["note"])
    assert (found["holder"], found["own"], found["chain"], found["root"]) == ("maintainer", "nobody", [107], "#107")
    assert found["clears"] == "NEEDS_DECISION"  # status --item: `NEEDS_DECISION: #107`


def test_s158_14_an_issue_held_on_an_issue_in_progress_chains_through_its_pull_request(tmp_path: Path) -> None:
    forge = Forge()
    linked = item.LinkedPull(97, item.PullState.OPEN, item.PullLink.WHOLE, author=OWNER)
    forge.put(issue(77, comments=hold(ref(96)), waits_on=(ref(96),)))  # the mark its read records
    forge.put(issue(96, closes=(ref(97),), pulls=(linked,)))
    forge.put(pull(97, ["needs-decision"]))
    found = shown(tmp_path, forge, 77)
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
    forge.put(ItemFacts(ref(54), kind.Kind.ISSUE, open=False, closed_at="2026-12-01T00:00:00Z", parent=ref(4)))
    forge.put(ItemFacts(done, kind.Kind.ISSUE, open=False, closed_at="2026-12-01T00:00:00Z"))
    forge.put(ItemFacts(ref(6), kind.Kind.ISSUE, open=False, closed_at="2026-12-01T00:00:00Z"))
    forge.put(
        ItemFacts(
            ref(53),
            kind.Kind.PULL,
            open=False,
            closed_at="2026-12-01T00:00:00Z",
            closed_as=item.Closed.MERGED,
        )
    )
    found = shown(tmp_path, forge, 4)
    assert {ref(6), ref(53)} <= set(forge.item_reads)
    assert found["state"] == "WITH_PERSON" and "unknown" not in str(found["note"])
    assert (found["holder"], found["own"], found["chain"]) == ("maintainer", "maintainer", [])


def test_the_drill_reaches_the_items_a_comments_hold_names() -> None:
    facts = issue(5, waits_on=(ref(8),), comments=hold(ref(7), ref(8), ref(5)))
    assert item_answer.reached(facts, None) == (ref(8), ref(7))  # each once, never the item itself


@pytest.mark.parametrize(
    ("state", "note", "expected"),
    [
        ("BLOCKED", f"{REPO}#7:open {OTHER}#3:unknown {REPO}#8:closed", ()),  # S-094-18: its facts' own
        ("IN_PROGRESS", "#97:open #98:merged", (ref(97),)),
        ("TRIAGED", f"{REPO}#7:open", ()),
    ],
)
def test_a_notes_waits_are_the_ones_status_item_reads(state: str, note: str, expected: tuple[ItemRef, ...]) -> None:
    line = json.dumps({"number": 5, "state": state, "note": note})
    assert note_waits(REPO, state, note) == expected == waits_on(REPO, item_status.parse_issues(line)[0])
