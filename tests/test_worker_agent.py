"""Spec 140: shipmill's subagents run as the plugin's lean shipmill:worker agent"""

import re
from pathlib import Path

from shipmill.domain.gate.session_launch import HEADLESS_TOOLS

ROOT = Path(__file__).parents[1]
WORKER = ROOT / "agents" / "worker.md"
TOOLS = ["Bash", "Read", "Edit", "Write", "Grep", "Glob", "Skill"]


def frontmatter() -> dict[str, str]:
    text = WORKER.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    head = text.split("---\n", 2)[1]
    return dict(line.split(": ", 1) for line in head.splitlines())


def test_s140_1_the_worker_agent_is_lean() -> None:
    found = frontmatter()
    assert found["name"] == "worker"
    assert found["tools"].split(", ") == TOOLS
    assert "model" not in found


def test_s140_2_the_briefs_dispatch_the_worker() -> None:
    briefs = (
        ROOT / "skills" / "github-issue-triage" / "SKILL.md",
        ROOT / "skills" / "github-issue-triage" / "references" / "implementer-brief.md",
        ROOT / "skills" / "github-pr-triage" / "references" / "reviewer-brief.md",
        ROOT / "skills" / "github-issue-triage" / "references" / "spec-reader-brief.md",
    )
    for path in briefs:
        assert "`subagent_type: shipmill:worker`" in path.read_text(encoding="utf-8"), path
    for path in (ROOT / "skills").rglob("*.md"):
        assert "subagent_type: general-purpose" not in path.read_text(encoding="utf-8"), path


def test_s140_3_every_worker_tool_is_one_the_headless_allowlist_passes() -> None:
    # a bare name, or the tool of a rule such as Bash(gh *)
    allowed = set(re.findall(r"(\w+)(?:\([^)]*\))?", HEADLESS_TOOLS))
    assert set(TOOLS) <= allowed
