"""Spec 165 build 4: shipmill's own repo moves off the held project #2683 onto the setting
(S-165-11), and the docs, the triage skill and the decisions log record it (S-165-12). These read
the repo's own files; the GitHub half of S-165-11 (no open issue held by #2683, #2683 closed) is
the coordinating session's after the merge"""

import datetime as dt
import re
from pathlib import Path

from shipmill.host.checkout import gate_agents

from . import own_log
from .settings_files import settings_at

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".github" / "shipmill.toml"


def section(text: str, heading: str) -> str:
    """The body of the markdown section under heading, up to the next heading of its level or above"""
    level = len(heading) - len(heading.lstrip("#"))
    start = text.index(heading + "\n") + len(heading) + 1
    following = re.compile(rf"^#{{1,{level}}} ", re.MULTILINE).search(text, start)
    return text[start : len(text) if following is None else following.start()]


def test_s165_11_the_repo_sets_the_key_and_its_prompt_names_no_held_project() -> None:
    agents = gate_agents(ROOT, "acme/app")
    assert agents.refused == ()  # app_id is set, so the key isn't refused (S-165-1)
    assert agents.self_found_held_since == dt.date(2026, 12, 12)
    assert agents.prompt == "/shipmill:github-issue-triage {repo} triage the new issues; merge when green"
    assert "#2683" not in agents.prompt
    assert "sub-issue" not in agents.prompt
    settings_at(CONFIG)  # the whole config still loads (D-63)


def test_s165_11_no_line_of_the_config_sends_work_under_2683() -> None:
    text = CONFIG.read_text(encoding="utf-8")
    assert "2683" not in text
    assert "spec 165" in text  # the comment above the key names the spec


def test_s165_12_install_names_the_key_with_the_other_agents_keys() -> None:
    install = (ROOT / "docs" / "install.md").read_text(encoding="utf-8")
    block = install[install.index("   [agents]\n") : install.index("   # [agents.roles]")]
    assert "self_found_held_since" in block
    assert "[agents]\n   self_found_held_since" in install  # the paragraph that says what it does


def test_s165_12_review_the_pool_names_held_stale() -> None:
    skill = (ROOT / "skills" / "github-issue-triage" / "SKILL.md").read_text(encoding="utf-8")
    assert "`held-stale`" in section(skill, "## Review the pool")


def test_s165_12_the_decisions_log_holds_a_d_n_naming_spec_165() -> None:
    log = own_log.text()
    entries = re.split(r"^(?=## D-\d+: )", log, flags=re.MULTILINE)
    naming = [e for e in entries if e.startswith("## D-") and "spec 165" in e and "self_found_held_since" in e]
    naming = [e for e in naming if "\n- Superseded by:" not in e]
    assert len(naming) == 1, [e.splitlines()[0] for e in naming]
    assert "held-stale" in naming[0]
    assert "filed origin=" in naming[0]
