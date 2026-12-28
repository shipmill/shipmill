"""S-116-19 and S-116-20: [agents] max_sessions in interactive mode, and the docs that describe it"""

from pathlib import Path

import pytest

from shipmill.agents import AgentsConfig, Mode
from shipmill.commands._doctor.agent_rows import SESSIONS, sessions_row
from shipmill.commands._doctor.row import Row
from shipmill.config import CONFIG_PATH
from shipmill.policy.agents import sessions_cap

from .conftest import Repo
from .doctoring import doctor

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "skills" / "shipmill-setup" / "SKILL.md"
INSTALL = ROOT / "docs" / "install.md"


def agents(mode: Mode, max_sessions: int) -> AgentsConfig:
    return AgentsConfig(prompt="/t", prs=None, retry_hours=24, mode=mode, max_sessions=max_sessions)


def rows(repo: Repo, line: str) -> list[Row]:
    repo.write(str(CONFIG_PATH), repo.read(str(CONFIG_PATH)) + f'\n[agents]\nprompt = "/t"\n{line}')
    return [c for c in doctor(repo.root, repo.github) if c.name == SESSIONS]


@pytest.mark.parametrize(("mode", "max_sessions", "cap"), [(Mode.INTERACTIVE, 3, 1), (Mode.HEADLESS, 3, 3)])
def test_s116_19_the_gate_reads_max_sessions_above_1_as_1_in_interactive_mode(
    mode: Mode, max_sessions: int, cap: int
) -> None:
    assert sessions_cap(agents(mode, max_sessions)) == cap


def test_s116_19_doctor_warns_naming_the_key_when_interactive_mode_sets_max_sessions_above_1(repo: Repo) -> None:
    (row,) = rows(repo, 'mode = "interactive"\nmax_sessions = 3\n')
    assert row.status == "WARN"
    assert row.detail.startswith('[agents] max_sessions = 3 reads as 1 with mode = "interactive"')
    assert 'set mode = "headless"' in row.detail


@pytest.mark.parametrize("line", ["", "max_sessions = 1\n", 'mode = "interactive"\nmax_sessions = 1\n'])
def test_s116_19_no_row_at_1_or_without_the_key(repo: Repo, line: str) -> None:
    assert rows(repo, line) == []


@pytest.mark.parametrize("max_sessions", [1, 3, 8])
def test_s116_19_no_row_in_headless_mode(max_sessions: int) -> None:
    assert sessions_row(agents(Mode.HEADLESS, max_sessions)) is None


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def section(text: str, start: str, end: str) -> str:
    return text[text.index(start) : text.index(end, text.index(start))]


def test_s116_20_setup_and_install_describe_max_sessions() -> None:
    gate = section(folded(SETUP), "## The gate", "1. **Autonomy.**")
    install = section(folded(INSTALL), "### The gate", "### Give the sessions their own identity")
    assert "# max_sessions = 1 # the most gate sessions at once, 1..8; headless mode only" in install
    assert "`[agents] max_sessions` sessions at once (spec 116; default 1, 1 to 8)" in gate
    assert "`max_sessions` (default 1, 1 to 8)" in install
    for text in (gate, install):
        assert 'It applies in headless mode only (`mode = "headless"`)' in text
        assert "in interactive mode the gate reads it as 1, and" in text
        assert "warns naming the key" in text
        assert "each in its own worktree, `.claude/worktrees/gate-<session id>`" in text
        assert "a usage limit then drains up to M times faster" in text
