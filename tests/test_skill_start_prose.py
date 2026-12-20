"""Spec 130 in the skills (S-130-19): github-issue-triage's prose leaves the start of build work to
the gate's start predicate, stacks only on a base the prompt names, and points a session the gate
didn't start at `status --item`'s `start`"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRIAGE = ROOT / "skills" / "github-issue-triage" / "SKILL.md"
SPEC_GATE = ROOT / "skills" / "github-issue-triage" / "references" / "spec-gate.md"


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def prose(path: Path) -> str:
    """The file without its script table's rows, which document what each script prints"""
    lines = path.read_text(encoding="utf-8").splitlines()
    return " ".join(" ".join(line for line in lines if not line.startswith("| `scripts/")).split())


# proves: S-130-19
def test_s130_19_neither_file_tells_a_session_to_run_triage_state_wip_to_decide() -> None:
    for path in (TRIAGE, SPEC_GATE):
        text = prose(path)
        assert re.search(r"run `?triage_state\.py --wip", text) is None, path
        assert "triage_state.py --wip N` reports the room" not in text, path
        assert "start no more than the room it reports" not in text, path


# proves: S-130-19
def test_s130_19_a_stack_is_only_on_a_base_the_prompt_names() -> None:
    triage, gate = folded(TRIAGE), folded(SPEC_GATE)
    assert "stack a dependent on its dependency's open PR when that saves a wait" not in triage
    assert "stacks a dependent only on a base its prompt's `Stack on:` lines name" in triage
    stack = gate[gate.index("**Ready to stack:**") : gate.index("**WIP limit:**")]
    assert "`Stack on: #PR (branch <name>)`" in stack
    assert "Stack only on a base a `Stack on:` line names, never on one the session found itself" in stack


# proves: S-130-19
def test_s130_19_both_name_the_start_predicate_and_status_item_start() -> None:
    for path in (TRIAGE, SPEC_GATE):
        text = folded(path)
        assert "start predicate" in text, path
        assert (  # spec 161 section 10 (D-217): the take is read live at the claim
            "claims a build with `shipmill claim N --build` and dispatches it only when that claim was taken" in text
        ), path
        assert "the root's `take` is `yes` with the action `build`" in text, path
    triage = folded(TRIAGE)
    assert "`Questions limit:` (spec 120) or `WIP limit:` line: then dispatch no implementer" in triage
