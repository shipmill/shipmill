"""Spec 161 section 10 (D-217): the skills name no `items show --fresh`; each place a stale read
could do harm reads live at the write (`claim N --build`, `progress N --holds`), and the rest
read `items show N` as it is"""

import re
from pathlib import Path

from shipmill.domain.items.status_comment import STILL_OPEN

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
TRIAGE = SKILLS / "github-issue-triage"

# one command: a code span, or one line of a fenced block
SPAN = re.compile(r"`([^`\n]+)`")
FENCE = re.compile(r"^```.*?^```", re.DOTALL | re.MULTILINE)


def commands(text: str) -> list[str]:
    fenced = [line for block in FENCE.findall(text) for line in block.splitlines()]
    return SPAN.findall(FENCE.sub("", text)) + fenced


def fresh_reads(text: str) -> list[str]:
    return [cmd for cmd in commands(text) if "items show" in cmd and "--fresh" in cmd]


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


# proves: S-161-41
def test_s161_41_no_file_under_skills_names_items_show_with_fresh() -> None:
    files = [path for path in SKILLS.rglob("*") if path.is_file() and "__pycache__" not in path.parts]
    assert TRIAGE / "SKILL.md" in files
    found = {str(path.relative_to(ROOT)): fresh_reads(path.read_text(encoding="utf-8")) for path in files}
    assert {path: hits for path, hits in found.items() if hits} == {}


# proves: S-161-41
def test_s161_41_the_guard_finds_a_fresh_read_in_a_span_and_in_a_fence() -> None:
    assert fresh_reads("reads `shipmill items show N --fresh --json` first") == ["shipmill items show N --fresh --json"]
    assert fresh_reads("```bash\nuvx shipmill==1.0.0 items show 3 --fresh\n```\n") == [
        "uvx shipmill==1.0.0 items show 3 --fresh"
    ]
    assert fresh_reads("`items show N` as it is; `--fresh` is a debugging read") == []


# proves: S-161-42
def test_s161_42_a_session_outside_the_gate_claims_a_build_with_claim_build() -> None:
    for path in (TRIAGE / "SKILL.md", TRIAGE / "references" / "spec-gate.md"):
        text = folded(path)
        assert (
            "a session the gate didn't start claims a build with `shipmill claim N --build` and dispatches it only"
            " when that claim was taken" in text.replace("A session", "a session")
        ), path


# proves: S-161-42
def test_s161_42_resolve_claims_a_build_live_outside_the_gate_and_plainly_when_handed_one() -> None:
    """#3217"""
    text = folded(SKILLS / "github-issue-resolve" / "SKILL.md")
    assert (
        "A session the gate didn't start, handed no holder by a brief, claims with `shipmill claim <n> --build`" in text
    )
    assert "a gate session's claim, and one with a brief's holder, stays plain (D-186)" in text
    assert "Exit 1 with `not ready`, from `--build` alone, wrote no claim: stop too, and name in the report" in text


# proves: S-161-42
def test_s161_42_a_check_run_that_waits_writes_its_holds_with_progress_holds() -> None:
    comments = folded(TRIAGE / "references" / "comments.md")
    wait = comments[comments.index("**A check run that waits**") : comments.index("## Follow-ups")]
    assert "`shipmill progress <n> --body-file <file> --holds`" in wait
    assert "names no hold's state in its own words" in wait
    assert "only when a hold is still open or unread" in wait  # #3217
    assert STILL_OPEN in wait  # the line `--holds` appends, as the comment shows it
    rubric = folded(TRIAGE / "references" / "triage-rubric.md")
    verify = next(row for row in rubric.split("| VERIFY_DUE |")[1:] if "A check run that waits" in row)
    assert "`shipmill progress <n> --body-file <file> --holds`" in verify
    assert "names no hold's state in its own words" in verify


# proves: S-161-42
def test_s161_42_a_moves_result_and_a_stored_verdict_are_the_default_read() -> None:
    assert "read `shipmill items show <n>` when the item's state is needed" in folded(
        TRIAGE / "references" / "needs-decision.md"
    )
    assert "(D-192; `shipmill items show <n>` reads it" in folded(SKILLS / "product-intake" / "SKILL.md")
    landing = folded(SKILLS / "github-pr-triage" / "references" / "landing.md")
    assert "Read it through `uvx shipmill==<version> items show <n> --json`, never with SQL" in landing
