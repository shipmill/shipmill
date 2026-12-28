"""Spec 156 in the skills and the log (#2868): the skills open an agent's pull request with
`shipmill pr open`, its plan as the flags, and D-189 records the move as a refinement of D-187"""

import re
import tomllib
from pathlib import Path

from shipmill.domain.gate.command_rules import substitutions

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
RESOLVE = SKILLS / "github-issue-resolve" / "SKILL.md"
BRIEF = SKILLS / "github-issue-triage" / "references" / "implementer-brief.md"
LANDING = SKILLS / "github-pr-triage" / "references" / "landing.md"
CI_FAILURES = SKILLS / "github-pr-triage" / "references" / "ci-failures.md"
FORMS = SKILLS / "command-forms.toml"
PLAN_FLAGS = ("--serves", "--files", "--order", "--proof", "--kind", "--tests-changed")


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def between(text: str, start: str, end: str) -> str:
    return text[text.index(start) : text.index(end, text.index(start))]


def test_s156_12_resolve_writes_the_plan_as_flags_and_opens_with_pr_open() -> None:
    text = folded(RESOLVE)
    phase4 = between(text, "## Phase 4:", "## Phase 5:")
    assert "as the lines of `shipmill pr open`'s flags (D-189, spec 156)" in phase4
    assert all(f"`{flag}`" in phase4 for flag in PLAN_FLAGS)
    assert "never in the PR body file" in phase4 and "`RECORD_MARKER`" in phase4
    # a plan updated after the pull request opens is still an edit of its body (spec 156, Out of scope)
    assert "`shipmill gh pr edit <pr> --body-file <file>`" in phase4
    step3 = between(text, "## Phase 6:", "4. Before opening")
    assert "Open the pull request with `shipmill pr open` (D-189, spec 156)" in step3
    assert "`shipmill pr open --title '<title>' --body-file <file>`" in step3
    assert "the pinned CLI, as `shipmill gh` runs, in every session" in step3
    assert "--serves '<ids>' --files <path> <path> --order '<text>' --proof '<text>'" in step3
    for kept in ("`Fixes #<n>`", "`Part of #<n>`", "`Changes answers: <probe names>`", "never as a draft (D-67)"):
        assert kept in step3
    # the body file holds nothing pr open writes itself
    assert "no `## Plan` heading, no `Shipmill-Session:` or `Shipmill-Origin:` line" in step3
    # --session outside a gate session, none in one (S-156-5)
    assert "outside a gate session it takes `--session ${CLAUDE_SESSION_ID}`" in step3
    assert "in a gate session (its env has `SHIPMILL_GATE=1`) leave `--session` out" in step3
    assert "`shipmill spec open`" in step3 and "`shipmill revert open`" in step3


def test_s156_12_the_implementer_brief_puts_the_plan_in_pr_opens_flags() -> None:
    text = folded(BRIEF)
    assert "Open the PR with `uvx shipmill==<version> pr open --title '<title>' --body-file <file>`" in text
    assert "`<version>` the release the plugin pins, as github-issue-resolve's Phase 6 shows" in text
    assert all(f"`{flag}`" in text for flag in PLAN_FLAGS)
    assert "through those flags of `pr open`, which composes the section, never in the body file" in text
    assert "pass `--session ${CLAUDE_SESSION_ID}`" in text and "leave `--session` out" in text
    assert "Before a push that departs from it, update it in the PR body first" in text


def test_s156_12_landings_replacement_opens_with_pr_open_carrying_the_old_plan() -> None:
    text = folded(LANDING)
    step = between(text, "3. **You can't force-push:**", "Before pushing to a branch")
    assert "with `shipmill pr open` (D-189, spec 156)" in step
    assert "carrying the old plan's lines as its flags" in step
    assert all(f"`{flag}`" in step for flag in PLAN_FLAGS)
    assert "not the old body's" in step and "`--session ${CLAUDE_SESSION_ID}`" in step
    # an old pull request with no plan, a person's, still needs one where the direction exists:
    # pr open refuses PLAN_INCOMPLETE there (S-156-2), so "none" holds only without docs/product.md
    assert "none when it has no `## Plan`" not in step
    assert "`PLAN_INCOMPLETE`" in step and "where the default branch has no `docs/product.md`" in step


def test_s156_12_ci_failures_and_command_forms_name_pr_open_label() -> None:
    assert "`uvx shipmill==<version> pr open --label`" in folded(CI_FAILURES)
    forms = [e["form"] for e in tomllib.loads(FORMS.read_text(encoding="utf-8"))["exempt"]]
    assert "uvx shipmill==<version> pr open --label" in forms
    assert "gh pr create --label" not in forms


def test_s156_12_no_skill_file_opens_a_pull_request_with_gh_pr_create() -> None:
    found = [
        f"{path.relative_to(ROOT)}:{k}"
        for path in sorted(SKILLS.rglob("*"))
        if path.is_file() and path.suffix in {".md", ".toml", ".py", ".json", ".txt"}
        for k, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if "gh pr create" in line
    ]
    assert found == []


def test_s156_12_pr_opens_text_flags_are_shown_in_single_quotes() -> None:
    # a plan's lines and a title hold backticks (`Tests changed:` names each file in them), which
    # the shell runs as a command inside double quotes and the gate's allowlist reads as one
    resolve = folded(RESOLVE)
    steps = (
        between(resolve, "3. Open the pull request with `shipmill pr open`", "4. Before opening"),
        between(folded(BRIEF), "- PR body:", "- Open the PR ready"),
        between(folded(LANDING), "3. **You can't force-push:**", "Before pushing to a branch"),
    )
    spans = [span for step in steps for span in re.findall(r"`([^`]*--(?:title|serves)[^`]*)`", step)]
    assert len(spans) >= 4
    for span in spans:
        filled = re.sub(r"<(?:old title|title|ids|text)>", "`tests/test_a.py`: why", span)
        assert substitutions(filled) == [], span
    assert "single quotes" in between(resolve, "3. Open the pull request", "4. Before opening")


def test_s156_13_d189_refines_d187_with_the_opening_of_a_pull_request() -> None:
    text = (ROOT / "docs" / "decisions.md").read_text(encoding="utf-8")
    entry = text[text.index("## D-189:") :]
    entry = entry[: entry.index("\n## ", 1)]
    assert entry.startswith("## D-189: An agent's pull request is opened by shipmill pr open")
    rule = next(line for line in entry.splitlines() if line.startswith("- Rule:"))
    assert rule.startswith("- Rule: As D-187, for the opening of a pull request: shipmill pr open (spec 156)")
    assert "This refines D-187" in rule and "keeps D-34's rule that an agent's pull request carries its plan" in rule
    assert "PULL_REQUEST_BY_OPERATION" in rule
    assert "- Supersedes:" not in entry
    applies = next(line for line in entry.splitlines() if line.startswith("- Applies to:"))
    for path in (RESOLVE, BRIEF, LANDING, CI_FAILURES, FORMS):
        assert path.relative_to(ROOT).as_posix() in applies
