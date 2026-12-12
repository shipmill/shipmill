"""Spec 099: the spec gate's reader brief and its step between "Check it" and "Open the spec PR\""""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRIAGE = ROOT / "skills" / "github-issue-triage"
BRIEF = TRIAGE / "references" / "spec-reader-brief.md"
GATE = TRIAGE / "references" / "spec-gate.md"


def folded(path: Path) -> str:
    """A file with its line wrapping folded, so a statement reads as one line"""
    return " ".join(path.read_text(encoding="utf-8").split())


def test_s099_12_the_reader_brief_names_the_four_kinds_the_reads_and_the_report() -> None:
    brief = folded(BRIEF)
    # a fresh agent, never the spec's writer, given only the path and the base
    assert '`subagent_type: shipmill:worker`, `isolation: "worktree"`' in brief
    assert "never the spec's writer" in brief and "you did not write the spec" in brief
    assert "never the writer's reasoning" in brief
    # the reads
    assert "`{specs_script} contradictions --base {base} --decisions {decisions_path} {spec_path}`" in brief
    assert "`{decisions_script} find --file {decisions_path} " in brief
    assert "`{specs_script} find <the same paths and areas>`" in brief
    # the four kinds
    kinds = brief.split("Look for four kinds of contradiction", 1)[1].split("Final report", 1)[0]
    for kind, says in (
        ("criterion", "a criterion of the spec against another criterion"),
        ("decision", "against the Rule of a `D-n`"),
        ("spec", "against a criterion of another spec"),
        ("code", "against the code at {base}"),
    ):
        item = kinds.split(f"- `{kind}`: ", 1)[1].split(" - `", 1)[0]
        assert says in item, kind
    # the report: C-n with both sides' path:line quoted, or none
    report = brief.split("Final report", 1)[1]
    line = '`C-n: <kind>: <spec>:<line> "<quoted>" against <path>:<line> "<quoted>": <why, one sentence>`'
    assert line in report
    assert "both sides with their `path:line`" in report and "quoted word for word" in report
    assert "- `none` when you found no contradiction" in report


def test_s099_13_the_gate_reads_a_spec_for_contradictions_between_check_it_and_open_the_spec_pr() -> None:
    gate = folded(GATE)
    steps = gate.split("## The gate", 1)[1].split("## Status", 1)[0]
    check_it = steps.index("3. **Check it.**")
    read = steps.index("**Read it for contradictions**")
    open_pr = steps.index("4. **Open the spec PR with `shipmill spec open`.**")
    assert check_it < read < open_pr
    step = steps[read:open_pr]
    assert "`specs.py contradictions --base origin/<default> docs/specs/NNN-<slug>.md`" in step
    assert "[spec-reader-brief.md](spec-reader-brief.md)" in step and "never the spec's writer" in step
    assert "Fix each finding in the spec" in step
    assert re.search(r"only the maintainer can settle .*\"Decisions for you\".*quoting both lines", step)
    # spec open's own checks list the mechanical one
    assert "`specs.py contradictions` against origin's default branch" in steps
    # the skill points at the same step
    skill = folded(TRIAGE / "SKILL.md")
    assert (
        "`specs.py contradictions` and a fresh reader on the [spec reader brief](references/spec-reader-brief.md)"
        in skill
    )


def test_s099_16_an_amendment_runs_contradictions_new_only_and_fixes_only_what_it_prints() -> None:
    steps = folded(GATE).split("## The gate", 1)[1].split("## Status", 1)[0]
    step = steps[steps.index("**Read it for contradictions**") : steps.index("4. **Open the spec PR")]
    amendment = step[step.index("For an amendment to a spec already on the default branch") :]
    amendment = amendment[: amendment.index("Then send")]
    assert "`specs.py contradictions --new-only --base origin/<default> docs/specs/NNN-<slug>.md`" in amendment
    assert "you fix only the findings it prints" in amendment
