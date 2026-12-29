"""Spec 092 (#2244): the change check reads the items open pull requests depend on (S-160-23),
with the items idle hands wait on, so a pull request parked on another repo's item wakes when
that item changes (S-092-17, S-092-18)"""

import datetime as dt
import json
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.gate_records import Head
from shipmill.domain.reference import ItemRef
from shipmill.host.git import Git, state_dir
from shipmill.reconcile.state_read import StateRead

from .test_gate import checkout
from .test_gate_walk import NOW, REPO
from .test_shipmill_link import no_comments
from .test_shipmill_link import pr as listed_pr
from .test_status_comment_readers import BOT
from .test_watch_gate_idle import ws
from .tick_parts import held_items, watch_state

__all__ = ["checkout", "ws"]  # the fixtures, imported for the tests below

SHA = "a" * 40
HEAD = Head(SHA, "SUCCESS")
BEFORE = NOW - dt.timedelta(hours=25)  # a hand past retry_hours (24)


def pr(number: int, depends: tuple[str, ...] = (), draft: bool = False, fork: bool = False) -> dict[str, Any]:
    """An open pull request as the change check's known.json lists it, with what it depends on"""
    return {**listed_pr(number, depends, draft), "isCrossRepository": fork}


def known(*prs: dict[str, Any]) -> Changes:
    return Changes("sig", known={"prs": list(prs)}, pulls={int(p["number"]): Pull(HEAD, BEFORE) for p in prs})


# -- S-092-17: what the change check reads


def test_s092_17_the_change_check_reads_the_items_open_pull_requests_depends_on_lines_name() -> None:
    changes = known(
        pr(4, ("o/lib#12", f"{REPO}#40", "x/y#7")),
        pr(5, ("o/lib#12",)),  # named twice, read once
        pr(6, ("o/lib#13",), draft=True),
        pr(7, ("o/lib#14",), fork=True),  # an outsider's text (D-16)
        pr(10, (f"{REPO}#11", "ROMAMO/demo#4")),  # open pull requests the query lists
        pr(11, ("o_x/r#1",)),  # a name no GitHub repo can have
    )
    assert held_items(changes, REPO) == [ItemRef("o/lib", 12), ItemRef(REPO, 40), ItemRef("x/y", 7)]


def test_s092_17_a_source_reading_no_pull_requests_names_no_item() -> None:
    assert held_items(Changes("rows", forced=True), REPO) == []


def test_s092_17_the_gate_reads_100_items_in_one_query_and_101_in_two(checkout: Git) -> None:
    calls: list[list[str]] = []

    def gh(cmd: list[str], workspace: Path) -> str:
        calls.append(cmd)
        return json.dumps({"data": {}})

    read = watch_state(REPO, checkout.root, StateRead(), state_dir(checkout), NOW, gh)
    items = [ItemRef("o/r", n) for n in range(1, 61)] + [ItemRef("o/lib", n) for n in range(1, 41)]
    read.waited_items(items)
    assert len(calls) == 1
    read.waited_items([*items, ItemRef("o/lib", 41)])
    assert len(calls) == 3


# -- S-092-18: an item updated after the cursor wakes the parked pull request


def test_s092_18_tier_3_reads_a_pull_request_whose_only_hold_closed_as_prs_open(ws: ModuleType) -> None:
    def states(closed: str) -> Any:
        def read(refs: set[Any]) -> Mapping[Any, str]:
            return dict.fromkeys(refs, closed)

        return read

    prs = [listed_pr(4, ("o/lib#12",))]
    rows = {r.state: r.detail for r in ws.intake(REPO, 0, "", prs, no_comments, BOT, hold_states=states("OPEN"))}
    assert rows == {"PRS_PARKED": "WAITS_ON #4 (o/lib#12)"}
    rows = {r.state: r.detail for r in ws.intake(REPO, 0, "", prs, no_comments, BOT, hold_states=states("CLOSED"))}
    assert rows == {"PRS_OPEN": "#4"}
