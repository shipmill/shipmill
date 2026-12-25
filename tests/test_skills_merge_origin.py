"""Spec 119 in the skills (#2206): the skills that open a pull request name its origin lines (with
`pr open --session` where spec 156 moved the opening to `shipmill pr open`), and github-ship-watch
names Merges by origin among script metrics' measures"""

import re
import shlex
from pathlib import Path

import pytest

from shipmill.domain.items.credit import Actor, Pull
from shipmill.domain.items.origin import merge_origin
from shipmill.domain.measures.weekly import single, trailers

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
RESOLVE = SKILLS / "github-issue-resolve" / "SKILL.md"
BRIEF = SKILLS / "github-issue-triage" / "references" / "implementer-brief.md"
WATCH = SKILLS / "github-ship-watch" / "SKILL.md"


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def step(text: str, start: str) -> str:
    """The line of the bullet or numbered step that starts with `start`; each step is one line"""
    lines = text.splitlines()
    begin = next(i for i, line in enumerate(lines) if line.lstrip().startswith(start))
    return lines[begin]


def assert_pr_open_session(where: str) -> None:
    """Spec 156 amends S-119-14: where a skill told a session to write the origin lines into a
    `shipmill gh pr create` body, it names `pr open --session` (S-156-5)"""
    assert "`Shipmill-Session:`" in where and "`Shipmill-Origin:`" in where
    assert "spec 119" in where
    assert "`--session ${CLAUDE_SESSION_ID}`" in where
    assert "outside a gate session" in where
    assert "Shipmill-Origin: steered" in where
    assert "in a gate session" in where
    assert "leave `--session` out" in where
    assert "refuses the flag" in where
    assert "in a person's session write" not in where


def test_s119_14_resolve_names_the_origin_lines_where_it_opens_the_pull_request() -> None:
    text = RESOLVE.read_text(encoding="utf-8")
    phase6 = text[text.index("## Phase 6:") : text.index("## Phase 7:")]
    create = step(phase6, "3. Open the pull request with `shipmill pr open`")
    assert_pr_open_session(create)
    assert "refuses with `ORIGIN_SESSION` without it" in create


def test_s119_14_implementer_brief_names_the_origin_lines_in_the_pr_body() -> None:
    text = BRIEF.read_text(encoding="utf-8")
    body = step(text, "- PR body:")
    assert_pr_open_session(body)
    assert "`pr open` writes the gate's session" in body


def test_s119_14_ship_watch_names_merges_by_origin_among_the_measures() -> None:
    text = folded(WATCH)
    metrics = text[text.index("## Metrics") : text.index("The weekly metrics post")]
    summary = metrics[: metrics.index("What each measure counts")]
    assert summary.index("decided work written as the decider") < summary.index("merges by origin")
    assert summary.index("merges by origin") < summary.index("four measures of how")
    bullet = metrics[metrics.index("- **Merges by origin**") : metrics.index("- Four measures follow")]
    assert "`Shipmill-Origin` trailer in its merge commit message's last paragraph" in bullet
    assert "`gate`, `steered`, `hand`, and `unknown`" in bullet
    assert metrics.index("**Decided work written as the decider**") < metrics.index("- **Merges by origin**")


SPEC_GATE = SKILLS / "github-issue-triage" / "references" / "spec-gate.md"
CI_FAILURES = SKILLS / "github-pr-triage" / "references" / "ci-failures.md"
INTAKE = SKILLS / "product-intake" / "SKILL.md"


def assert_session_flag(where: str) -> None:
    assert "`--session ${CLAUDE_SESSION_ID}`" in where
    assert "outside a gate session" in where
    assert "Shipmill-Origin: steered" in where
    assert "leave `--session` out" in where
    assert "refuses the flag" in where


def test_s119_14_spec_gate_opens_the_spec_pr_with_the_session_flag() -> None:
    # spec open refuses outside a gate session without --session (S-119-5, #2205)
    text = SPEC_GATE.read_text(encoding="utf-8")
    assert_session_flag(step(text, "4. **Open the spec PR with `shipmill spec open`.**"))


def test_s119_14_ci_failures_opens_the_revert_with_the_session_flag() -> None:
    text = CI_FAILURES.read_text(encoding="utf-8")
    assert_session_flag(step(text, "3. **CULPRIT, or CANDIDATES"))


def test_s119_14_product_intake_reverts_on_stop_with_the_session_flag() -> None:
    stop = step(INTAKE.read_text(encoding="utf-8"), "**PROJECT_STOP_DUE: stop the project.**")
    assert "`shipmill revert open` (spec 079), with `--session ${CLAUDE_SESSION_ID}` outside a gate session" in stop
    assert "no `--session` in one" in stop


# #2744: the remaining steps that open a pull request, or a spec pull request, name the lines too
LANDING = SKILLS / "github-pr-triage" / "references" / "landing.md"
TRIAGE = SKILLS / "github-issue-triage" / "SKILL.md"


def test_s119_14_ship_watch_opens_the_upgrade_pull_request_with_the_origin_lines() -> None:
    upgrade = step(WATCH.read_text(encoding="utf-8"), "6. **The pull request.** In a new worktree")
    assert_pr_open_session(upgrade)


def test_s119_14_ship_watch_opens_the_direction_pull_request_with_the_origin_lines() -> None:
    direction = step(WATCH.read_text(encoding="utf-8"), "4. **The pull request.** Write `docs/product.md`")
    assert_pr_open_session(direction)


def test_s119_14_product_intake_opens_the_goal_met_pull_request_with_the_origin_lines() -> None:
    goal = step(INTAKE.read_text(encoding="utf-8"), "3. For a goal of kind goal, give the outcome")
    assert_pr_open_session(goal)


def test_s119_14_landing_opens_the_replacement_pull_request_with_its_own_origin_lines() -> None:
    replaced = step(LANDING.read_text(encoding="utf-8"), "3. **You can't force-push:**")
    assert_pr_open_session(replaced)
    assert "not the old body's" in replaced


def test_s119_14_the_spec_gate_summary_opens_the_spec_pr_with_the_session_flag() -> None:
    text = folded(TRIAGE)
    summary = text[text.index("### 2b. Design gate and spec gate") : text.index("For each **implement** that changes")]
    assert "`--session ${CLAUDE_SESSION_ID}` outside a gate session and no `--session` in one (S-119-5)" in summary


NEEDS_DECISION = SKILLS / "github-issue-triage" / "references" / "needs-decision.md"
UUID = "8c1f0e2a-3b4d-4e5f-9a6b-7c8d9e0f1a2b"


def never_step() -> str:
    return step(NEEDS_DECISION.read_text(encoding="utf-8"), "- **`never`:**")


@pytest.mark.parametrize(
    ("body", "kind", "session", "origin"),
    [
        (f"Text\n\nShipmill-Session: {UUID}\nShipmill-Origin: steered", "Bot", UUID, "steered"),
        ("Text", "User", "none", "hand"),
        # a line out of form is not copied, whoever wrote it
        (f"Shipmill-Session: {UUID}' x '\nShipmill-Origin: steered", "User", "none", "hand"),
        (f"Shipmill-Session: {UUID}\nShipmill-Origin: steered' x '", "Bot", "none", "unknown"),
        (f"Shipmill-Session: {UUID.upper()}\nShipmill-Origin: gate", "Bot", "none", "unknown"),
    ],
)
def test_2631_the_never_zones_hand_merge_carries_its_origin(body: str, kind: str, session: str, origin: str) -> None:
    given = re.search(r"`(gh pr merge [^`]+)`", never_step())
    assert given is not None
    author = Actor("amy" if kind == "User" else "shipmill-demo[bot]", kind == "Bot")
    lines, _ = merge_origin(Pull(7, author, "Change a protected path", body, kind))  # the step's rule in code
    command = given[1].replace("<origin lines>", lines.text).replace("<n>", "7")
    argv = shlex.split(command.replace("<owner/repo>", "o/r").replace("<method>", "squash"))
    assert argv[:-1] == ["gh", "pr", "merge", "7", "-R", "o/r", "--squash", "--body"]
    message = trailers(f"Change a protected path (#7)\n\n{argv[-1]}")  # as GitHub writes the merge commit
    assert (single(message, "shipmill-session"), single(message, "shipmill-origin")) == (session, origin)


def test_2631_the_step_copies_only_well_formed_lines_and_says_what_it_writes_otherwise() -> None:
    never = never_step()
    assert "Copy them from the pull request's body only when both are well formed there, each given once" in never
    assert "the session a lowercase UUID or `none`, the origin `gate`, `steered` or `hand`" in never
    fallback = never[never.index("Otherwise copy nothing from the body") :]
    assert "`Shipmill-Session: none` with `Shipmill-Origin: hand` for a person's pull request" in fallback
    assert "with `Shipmill-Origin: unknown` for an agent's" in fallback


# proves: S-171-33
def test_s171_33_every_step_that_opens_a_pull_request_names_its_command() -> None:
    commands = re.compile(r"`(?:shipmill |uvx shipmill==\S+ |\$CR )?(?:pr|spec|revert) open\b")
    steps = (
        (WATCH, "6. **The pull request.** In a new worktree"),
        (WATCH, "4. **The pull request.** Write `docs/product.md`"),
        (INTAKE, "3. For a goal of kind goal, give the outcome"),
        (INTAKE, "**GOAL_OVERDUE:"),
        (INTAKE, "**PROJECT_STOP_DUE:"),
        (RESOLVE, "3. Open the pull request"),
        (LANDING, "3. **You can't force-push:**"),
        (SPEC_GATE, "4. **Open the spec PR"),
        (CI_FAILURES, "- **Caused by the code:**"),
        (CI_FAILURES, "3. **CULPRIT, or CANDIDATES"),
        (NEEDS_DECISION, "2. Undoes what it can."),
        (BRIEF, "- PR body:"),
        (SKILLS / "github-issue-triage" / "references" / "design-gate.md", "**One decisions PR per pass.**"),
    )
    for path, start in steps:
        found = step(path.read_text(encoding="utf-8"), start)
        assert commands.search(found), (path.name, start)
        assert "gh pr create" not in found and "open a pull request through `shipmill gh`" not in found
    setup = folded(SKILLS / "shipmill-setup" / "SKILL.md")
    assert "the prerequisite changes: `$CR pr open --title" in setup
