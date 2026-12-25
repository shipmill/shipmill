"""D-16, spec 160: a verdict marker counts by its author alone, in every rule that reads one, from
a comment's text and from its remark alike"""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill import item_rules
from shipmill.domain.items import triage_text
from shipmill.state import triage

from . import verdicts
from .test_s158_triage_checks import classify, facts_of
from .test_s158_triage_facts import BOT, REPO, issue, round_trip, said
from .test_s158_triage_holds import related
from .test_triage_state import forward

NOW = dt.datetime(2026, 12, 25, tzinfo=dt.UTC)
IMPLEMENT = verdicts.verdict("implement", ". A bug in the parser")
CLARIFY = verdicts.verdict("clarify", ". Which parser?")


def outsider(body: str, minute: int) -> dict[str, Any]:
    return said(body, "eve", "NONE", minute)


def owner(body: str, minute: int) -> dict[str, Any]:
    return said(body, "amy", "OWNER", minute)


@pytest.mark.parametrize("bot", [None, BOT])
def test_an_outsiders_verdict_triages_nothing(tmp_path: Path, bot: str | None) -> None:
    node = issue(outsider(IMPLEMENT, 1))
    facts = round_trip(tmp_path / "shipmill", facts_of(node, bot))
    assert classify(node, bot, None) == ("NEW", "")
    assert classify(node, bot, None, triage.checks_facts(facts, bot)) == ("NEW", "")


@pytest.mark.parametrize("bot", [None, BOT])
def test_an_outsiders_newer_verdict_changes_no_state(tmp_path: Path, bot: str | None) -> None:
    node = issue(owner(CLARIFY, 1), outsider(IMPLEMENT, 2))
    facts = round_trip(tmp_path / "shipmill", facts_of(node, bot))
    assert classify(node, bot, None) == ("TRIAGED", "")
    assert classify(node, bot, None, triage.checks_facts(facts, bot)) == ("TRIAGED", "")
    assert triage_text.triage_verdict(node, "Triage:", bot) == "clarify"


def test_an_outsiders_verdict_takes_up_no_closed_hold() -> None:
    """A hold that closed before the newest triage comment is taken up (#1493): a trusted one's alone"""
    late = [related(4, "CLOSED", "2026-12-15T09:30:00Z")]  # after the owner's verdict, before minute 50
    for newer, state in ((outsider(IMPLEMENT, 50), "UNBLOCKED"), (owner(IMPLEMENT, 50), "NEEDS_PR")):
        node = issue(owner(IMPLEMENT, 1), newer)
        node["blockedBy"] = forward(late)
        assert classify(node, BOT, None)[0] == state


def test_an_outsiders_verdict_links_no_cycle_and_parks_nothing(tmp_path: Path) -> None:
    node = issue(outsider(CLARIFY, 1))
    facts = round_trip(tmp_path / "shipmill", facts_of(node, BOT))
    assert triage_text.cycle_links(node, REPO, "Triage:", BOT) is None
    assert item_rules.cycle_facts(facts, BOT) is None
    found = ("TRIAGED", "")
    assert item_rules.parked_due(node, found, "Triage:", 7, NOW, BOT) == found
    assert item_rules.parked_rule(facts, found, 7, NOW, BOT) == found
