"""#4005, S-009-43: `status --section` prints its part as the whole answer of the same facts has it. The review a goal
asks for once its date passed since the kept read is work of `next`, and a direction that can't be read is `unread`"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.commands import status
from shipmill.domain.gate.gate_records import InFlight, Landed, TickRecord
from shipmill.domain.gate.status_report import Section
from shipmill.domain.gate.watch_row import made
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.listing import Listing, RecordedWaits
from shipmill.domain.items.verdict import BaseHead
from shipmill.store.gate_records import TICK, save_tick
from shipmill.store.kept_report import save_report
from tests.test_3843_status_from_kept import EVERY, FULL, GATED, GOALS, ISSUES, REPORT_READ, gate_here, issue, no_live
from tests.test_3943_status_text import gate_session
from tests.test_s169_status import NOW, REPO, Reads, checkout, commit, git, host, shipmill

DAY = dt.timedelta(days=1)
PASSED = (NOW - 2 * DAY).date().isoformat()
WRITTEN = made("GOALS", REPO, "G-1 not met (3 d); G-2 no measure, written")
REVIEW = "G-2 is past its date: review it"
DIRECTION = f"""# web

## Mission

A site.

## Users

- U-1: a reader

## Goals

- G-1: Held: pages open fast. Threshold: p90 under 2 d. Source: the metrics
- G-2: A reader finds a page. Check: the search finds it. By: {PASSED}

## Non-goals

- N-1: an app

## Quality bar

- Q-1: it works
"""


def directed(tmp_path: Path, direction: str = DIRECTION) -> Path:
    """A checkout with that direction, whose gate landed #2 and keeps a full read from before G-2's date"""
    root = checkout(tmp_path / "repo", GATED)
    (root / "docs").mkdir()
    (root / "docs" / "product.md").write_text(direction, encoding="utf-8")
    commit(root, GATED, "direction")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    state = gate_here(root)
    save_tick(state / TICK, TickRecord(NOW, "QUIET", "nothing", None, None, in_flight=InFlight(landed=Landed(2, NOW))))
    rows = tuple(WRITTEN if row is GOALS else row for row in FULL)
    save_report(state, replace(REPORT_READ, at=NOW - 4 * DAY, rows=rows))
    return root


def listing(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
    return Listing({i.number: i for i in EVERY}, BaseHead("main", "a" * 40, Rollup.FAILURE))


def kept_host(tmp_path: Path) -> status.Host:
    given, reads = no_live(tmp_path, listing=listing)
    reads.sections = {"sessions": (gate_session("busy"),)}
    return given


def live_host(tmp_path: Path) -> status.Host:
    """The same facts with no record to answer from: each run reads them live"""
    reads = Reads(rows=(WRITTEN, *(row for row in FULL if row is not GOALS)), issues=(*ISSUES, issue(21, "BLOCKED")))
    reads.sections = {"sessions": (gate_session("busy"),)}
    return host(tmp_path, reads, listing=listing)


def answer(given: status.Host, root: Path, *argv: str) -> dict[str, object]:
    return shipmill(given, "--repo", str(root), "status", "--json", "--limit", "all", *argv).answer


def titles(found: dict[str, object]) -> list[object]:
    work = found["next"]
    assert isinstance(work, dict)
    return [one["title"] for one in work["items"]]


def test_s009_43_the_review_of_a_goal_past_its_date_is_in_next_alone_too(tmp_path: Path) -> None:
    root, given = directed(tmp_path), kept_host(tmp_path)
    whole, part = answer(given, root), answer(given, root, "--section", "next")
    assert REVIEW in titles(whole)
    assert part["next"] == whole["next"]


def test_s009_43_next_alone_says_that_the_direction_cant_be_read(tmp_path: Path) -> None:
    root, given = directed(tmp_path, DIRECTION.replace("- G-2: ", "- G-1: ")), kept_host(tmp_path)
    for argv in ((), ("--section", "next"), ("--section", "goals")):
        found = answer(given, root, *argv)
        assert ([gap["part"] for gap in found["unread"]], found["complete"]) == (["direction"], False), argv  # type: ignore[attr-defined]


@pytest.mark.parametrize("live", [False, True])
def test_s009_43_every_section_is_its_part_of_an_answer_that_fills_each(tmp_path: Path, live: bool) -> None:
    root = directed(tmp_path)
    given, flags = (live_host(tmp_path), ("--fresh",)) if live else (kept_host(tmp_path), ())
    whole = answer(given, root, *flags)
    assert whole["releases"] == "problem" and whole["default_branch"] == {"name": "main", "ci": "red"}
    parts = {section.value: whole[section.value] for section in Section}
    empty = [name for name, part in parts.items() if not part or (isinstance(part, dict) and part.get("total") == 0)]
    assert empty == []  # a part no fact fills would agree whatever it reads
    assert {name: answer(given, root, *flags, "--section", name)[name] for name in parts} == parts
