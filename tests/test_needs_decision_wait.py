"""#2065: needs-decision.md's "Taking up an answered item" says how to take up an answer that
holds the item until the maintainer says so: a `role:maintainer` step whose `## Check` states the
condition, the item linked `--blocked-by` it, never a build"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEEDS_DECISION = ROOT / "skills" / "github-issue-triage" / "references" / "needs-decision.md"


def taking_up_steps() -> dict[int, str]:
    body = NEEDS_DECISION.read_text(encoding="utf-8")
    found = re.search(r"^## Taking up an answered item\n(.*?)(?=^## |\Z)", body, re.MULTILINE | re.DOTALL)
    assert found is not None
    steps = re.finditer(r"^(\d+)\. (.*?)(?=^\d+\. |^\s*$)", found.group(1), re.MULTILINE | re.DOTALL)
    return {int(m.group(1)): " ".join(m.group(2).split()) for m in steps}


def test_an_answer_that_holds_until_the_maintainer_says_is_a_maintainer_step_the_item_waits_on() -> None:
    steps = taking_up_steps()
    step = next((s for s in steps.values() if "holds the item until the maintainer says so" in s), None)
    assert step is not None, steps
    assert "filing a `role:maintainer` step" in step
    assert "assigned to the maintainer's users (as `shipmill roles` resolves the maintainer role)" in step
    assert "whose steps and `## Check` state the condition" in step
    assert "`shipmill link <owner/repo#item> --blocked-by <owner/repo#step>`" in step
    assert 'before it posts the "On hold" line' in step
    assert "never a build" in step
    assert "never a bare `postponed` label with nothing that wakes it" in step
    assert "(#2065)" in step
    assert not step.endswith(".")


def test_a_wait_on_the_maintainers_word_and_a_plain_not_now_do_not_overlap() -> None:
    """A bare "not yet" is the postpone paragraph's wait with no date and no item: step 5 takes
    only a wait on a condition the maintainer calls, and the postpone paragraph names that split"""
    step = next(s for s in taking_up_steps().values() if "holds the item until the maintainer says so" in s)
    takes, _, boundary = step.partition("takes it up")
    assert '"not yet"' not in takes
    assert "a condition only they can judge" in takes
    assert 'a "not yet" with no condition to wait for stays a postpone' in boundary
    body = " ".join(NEEDS_DECISION.read_text(encoding="utf-8").split())
    postpone = body[body.index('**"Not now" is a postpone, not a label.**') :]
    assert "no condition the maintainer calls" in postpone.split(". ", 1)[0]
    assert "step 5" in postpone.split(". ", 1)[0]
