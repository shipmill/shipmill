"""Spec 119 in the skills (#2206): the skills that open a pull request with `shipmill gh pr create`
name its origin lines, and github-ship-watch names Merges by origin among metrics.py's measures"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
RESOLVE = SKILLS / "github-issue-resolve" / "SKILL.md"
BRIEF = SKILLS / "github-issue-triage" / "references" / "implementer-brief.md"
WATCH = SKILLS / "github-ship-watch" / "SKILL.md"


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def step(text: str, start: str) -> str:
    """The bullet or numbered step that starts with `start`, up to the next line's start"""
    lines = text.splitlines()
    begin = next(i for i, line in enumerate(lines) if line.lstrip().startswith(start))
    return lines[begin]


def assert_origin_lines(where: str) -> None:
    assert "Shipmill-Session:" in where
    assert "Shipmill-Origin:" in where
    assert "spec 119" in where
    # a person's session writes its own id with steered
    assert "in a person's session write `Shipmill-Session: ${CLAUDE_SESSION_ID}`" in where
    assert "`Shipmill-Origin: steered`" in where
    # a gate session leaves them to shipmill gh
    assert "in a gate session" in where
    assert "writes them" in where
    assert "so leave them out" in where


def test_s119_14_resolve_names_the_origin_lines_where_it_opens_the_pull_request() -> None:
    text = RESOLVE.read_text(encoding="utf-8")
    phase6 = text[text.index("## Phase 6:") : text.index("## Phase 7:")]
    create = step(phase6, "3. `shipmill gh pr create --body-file <file>`")
    assert_origin_lines(create)
    assert "shipmill gh writes them" in create
    assert "`shipmill gh pr create` refuses a body without them outside a gate session" in create


def test_s119_14_implementer_brief_names_the_origin_lines_in_the_pr_body() -> None:
    text = BRIEF.read_text(encoding="utf-8")
    body = step(text, "- PR body:")
    assert_origin_lines(body)
    assert "`shipmill gh pr create` writes them" in body
    assert "as github-issue-resolve's Phase 6 shows" in body


def test_s119_14_ship_watch_names_merges_by_origin_among_the_measures() -> None:
    text = folded(WATCH)
    metrics = text[text.index("## Metrics") : text.index("The weekly metrics post")]
    summary = metrics[: metrics.index("The script's docstring defines each measure")]
    assert summary.index("decided work written as the decider") < summary.index("merges by origin")
    assert summary.index("merges by origin") < summary.index("four measures of how")
    bullet = metrics[metrics.index("- **Merges by origin**") : metrics.index("- Four measures follow")]
    assert "`Shipmill-Origin` trailer in its merge commit message's last paragraph" in bullet
    assert "`gate`, `steered`, `hand`, and `unknown`" in bullet
    assert "the pull request's body is never read for it" in bullet
    assert metrics.index("**Decided work written as the decider**") < metrics.index("- **Merges by origin**")
