"""#2087: since #1944 (D-119) a pull request lands only with its base's tip in it, and only one can
land before the base moves again, so landing rebases only the next pull request in its merge order;
the others wait their turn behind, unrebased, and aren't reported as refused or blocked meanwhile"""

import re
from pathlib import Path

from shipmill.walk import WAITS_ON

ROOT = Path(__file__).resolve().parents[1]
TRIAGE = ROOT / "skills" / "github-pr-triage"


def folded(path: Path) -> str:
    """A doc with its line wrapping folded, so a statement reads as one line"""
    return " ".join(path.read_text(encoding="utf-8").split())


def section(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, start
    return text.split(start, 1)[1].split(end, 1)[0]


def test_2087_landing_rebases_only_the_next_pr_in_its_merge_order() -> None:
    step = section(folded(TRIAGE / "SKILL.md"), "### 4. Land", "### 5. Red CI")
    assert "A PR merely behind is rebased too" not in step
    assert "rebase only the next PR in the merge order" in step
    assert "The others stay behind, unrebased, until their turn" in step
    assert "never as refused or blocked" in step
    assert "(a conflict, red CI on its own head, a review fix) is worked on as before" in step
    assert "the oldest answered decision first" in step


def test_2087_the_report_lists_a_pr_only_behind_as_waiting_its_turn() -> None:
    report = section(folded(TRIAGE / "SKILL.md"), "## Report", "## Improve the skill")
    assert "held only by its `behind:` line" in report
    assert '"behind, waiting its turn"' in report
    assert "out of the handback" in report


def test_2087_landing_md_rebases_the_next_pr_and_orders_by_the_oldest_answered_decision() -> None:
    landing = folded(TRIAGE / "references" / "landing.md")
    before = section(landing, "## Before any outward action", "## Getting a fix onto a PR")
    assert "Rebase only the next PR in the merge order" in before
    assert "the others stay behind, unrebased, until their turn" in before
    order = section(landing, "- Order: ", "- Merge only on")
    assert order.index("the PR other PRs build on first") < order.index("the oldest answered decision first")
    assert "(D-96)" in order
    gate = section(landing, "- Merge only on", "- **A `files:` hold**")
    assert "rebase the PR when it is next in the merge order" in gate


MARKER = re.compile(r"`(<!-- shipmill:waits-on <owner/repo>#<M> -->)`")
HOLD_PHRASES = ("On hold", "Waits on", "Blocked by")  # comments.md: what triage_state.py reads as a hold


def test_2087_a_pr_left_waiting_names_the_pr_ahead_with_the_marker_the_gate_reads() -> None:
    """The gate reads a handed pull request nobody changed or wrote on as idle (S-061-5) and skips it
    for idle_days, so one left waiting its turn would sit behind until then; the waits-on marker
    (spec 089) hands it again once the pull request ahead of it changes"""
    step = section(folded(TRIAGE / "SKILL.md"), "### 4. Land", "### 5. Red CI")
    before = section(
        folded(TRIAGE / "references" / "landing.md"), "## Before any outward action", "## Getting a fix onto a PR"
    )
    for text in (step, before):
        assert "The pass goes on down the order until none waits" in text
        assert "is skipped" in text or "skipping one that waits on something else" in text
        found = MARKER.search(text)
        assert found is not None
        assert WAITS_ON.fullmatch(found.group(1).replace("<owner/repo>", "o/r").replace("<M>", "12"))
        line = "Behind, waiting its turn after <owner/repo>#<M>."
        assert f"`{line}` with no hold phrase" in text
        assert not line.startswith(HOLD_PHRASES)
