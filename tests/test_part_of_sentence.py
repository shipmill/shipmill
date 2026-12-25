"""#1678, spec 160 E1: a pull request covers part of issue N by the `item part_of=#N` pair opening
shipmill's own body, never a "Part of #N" line or sentence, so #1631's build links by its pair and
#1675's "its build #1631 saying Part of #1620" does not, wherever such a sentence stands"""

from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.items import item_text
from shipmill.state import triage as triage_state

from . import items
from .test_parent_check import WAITED, classify, parted, waiting

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("Stacked on #11 (spec 094). Part of #12: it closes on its check", id="after a period"),
        pytest.param("Serves the parser! Part of: #12", id="after an exclamation mark"),
        pytest.param("Is it done? Part of #12 and #13", id="first of several after a question mark"),
        pytest.param("- Kind: fix. Part of #12", id="after a bullet's sentence"),
        pytest.param("Its build #31 saying Part of #12 reads VERIFY_DUE", id="mid-sentence"),
    ],
)
def test_1678_a_part_of_sentence_links_nothing_and_the_pair_does(body: str) -> None:
    # spec 160 E1: shipmill's own body by its pair alone; a person's counts by its reading's part_of=
    assert item_text.covers_part({"title": "x", "body": items.body(body)}, 12, None) is False
    assert item_text.covers_part({"title": "x", "body": body}, 12, None) is False
    assert item_text.covers_part({"title": "x", "body": items.part("#12", body)}, 12, None) is True


def merged(number: int, body: str, at: str) -> dict[str, Any]:
    pr = {"number": number, "state": "MERGED", "title": "x", "body": body, "mergedAt": at}
    return {"willCloseTarget": False, "isCrossRepository": False, "source": pr}


def test_1678_1620_s_build_links_and_the_pr_quoting_it_does_not() -> None:
    # #1631 builds part of #1620 by its pair; #1675, merged after the check-waiting comment, only
    # quotes it in prose: #1620 stays with the person its comment names (spec 160 E1)
    build = merged(
        31, items.part("#1", "Stacked on #25 (spec 094). The issue has a `## Check`"), "2026-09-03T10:00:00Z"
    )
    quote = merged(35, "## Plan\n- Proof: its build #31 saying Part of #1 reads it", "2026-09-07T10:00:00Z")
    assert classify(parted([build, quote], [waiting()])) == (
        "WITH_PERSON",
        f"check waiting on @maria since {WAITED} #31:merged(part)",
    )
    assert classify(parted([build]))[0] == "VERIFY_DUE"
