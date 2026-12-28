"""Spec 174, slice 1: `ruleset`, the one reader of workflow files, and the landing skill's two scripts"""

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill import commands
from shipmill.domain.release import workflow_file

from . import source_tree
from .moved_commands import help_of, ran

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "shipmill"
SKILL = ROOT / "skills" / "github-pr-triage"
GUARD = {("script", "changelog-guard", name) for name in ("check", "move", "union")}
CALL = re.compile(r"(?:script changelog-guard|changelog_guard\.py) ([a-z\\|]+)")


def test_s174_1_ruleset_and_the_one_reader_of_workflow_files_live_in_v2() -> None:
    found = commands.find(["ruleset"])
    assert found is not None and found.module == "ruleset"
    for old in ("workflows", "ruleset"):
        assert importlib.util.find_spec(f"shipmill.{old}") is None
    reader = "shipmill.domain.release.workflow_file"
    importers = {p.relative_to(SRC).as_posix() for p in source_tree.files() if reader in source_tree.source(p)}
    assert importers == {
        *("commands/ruleset.py", "domain/release/branch_ruleset.py", "host/change_base.py", "host/pull_ci.py"),
        *(
            "ops/classify.py",
            "ops/deploy_step.py",
            "policy/change_base.py",
            *(f"commands/_doctor/{rows}_rows.py" for rows in ("ci", "environment", "release")),
            "domain/release/required_check.py",
            "domain/release/workflow_pin.py",
            "host/workflow_files.py",
        ),
    }
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "check" in {job.id for job in workflow_file.jobs(text)}


def test_s174_2_both_scripts_run_from_commands_and_the_skill_calls_them(tmp_path: Path) -> None:
    assert {words for words in commands.MOVED if words[:2] == ("script", "changelog-guard")} == GUARD
    assert ("script", "release-ready") in commands.MOVED
    for old in ("changelog_guard", "release_ready"):
        assert importlib.util.find_spec(f"shipmill.scripts.{old}") is None
    (tmp_path / "CHANGELOG.md").write_text("<<<<<<< a\n- A\n=======\n- B\n>>>>>>> b\n")
    script = [sys.executable, str(SKILL / "scripts" / "changelog_guard.py")]
    done = subprocess.run([*script, "union", "CHANGELOG.md"], cwd=tmp_path, capture_output=True, text=True)
    assert (done.returncode, done.stdout) == (0, "resolved 1 block(s) by keeping both sides\n"), done.stderr
    assert (tmp_path / "CHANGELOG.md").read_text() == "- A\n- B\n"
    texts = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "skills").rglob("*.md"))
    called = {name for names in CALL.findall(texts) for name in re.split(r"\\?\|", names)}
    assert called == {"check", "move", "union"}


def test_s174_2_release_ready_runs_from_its_script() -> None:
    script = [sys.executable, str(SKILL / "scripts" / "release_ready.py"), "--help"]
    done = subprocess.run(script, capture_output=True, text=True, cwd=ROOT)
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.startswith("usage: shipmill script release-ready ")
    assert "--no-manifest" in help_of("script", "release-ready")


@pytest.mark.parametrize("command", ["check", "move"])
def test_s174_2_a_refusal_is_a_line_on_stderr_and_nothing_on_stdout(command: str, tmp_path: Path) -> None:
    done = ran("script", "changelog-guard", command, "--base", "main", "--file", str(tmp_path / "none.md"))
    assert (done.code, done.out) == (2, "")
    assert done.err == f"shipmill: no such file: {(tmp_path / 'none.md').resolve()}\n"
