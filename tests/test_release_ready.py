"""`script release-ready` (S-174-2) on a scratch repo with an origin, GitHub's answers given"""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import script_release__ready
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release import ready
from shipmill.domain.release.ready import WorkflowRun

from .moved_commands import Ran, moved

LOG = """\
# Changelog

## [Unreleased]

## [1.2.0] - 2026-12-26

Two new flags.

### Added

- A flag

## [1.1.0] - 2026-12-01

### Breaking

- An old one

[1.2.0]: https://github.com/o/r/compare/v1.1.0...v1.2.0
"""
GREEN = {"name": "CI", "status": "completed", "conclusion": "success"}


class Answers:
    """GitHub's answers for o/r, by the endpoint's first words"""

    owner, name = "o", "r"

    def __init__(self, *runs: dict[str, Any]) -> None:
        self.runs = list(runs)
        self.asked: list[str] = []

    def json(self, args: list[str]) -> object:
        assert args == ["repos/{owner}/{repo}"]
        return {"default_branch": "main"}

    def lines(self, path: str, jq: str) -> list[dict[str, Any]]:
        self.asked.append(path)
        if "/actions/runs?" in path:
            return self.runs
        return [{"number": 7, "title": "Another", "updated_at": "2026-12-25T10:00:00Z"}]


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A release commit of 1.2.0 on origin's main"""
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "origin.git")
    git(tmp_path, "clone", "-q", "origin.git", "work")
    work = tmp_path / "work"
    git(work, "config", "user.email", "t@example.com")
    git(work, "config", "user.name", "t")
    git(work, "switch", "-q", "-C", "main")
    (work / "CHANGELOG.md").write_text(LOG)
    (work / "pyproject.toml").write_text('[project]\nname = "r"\nversion = "1.2.0"\n')
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "Release 1.2.0")
    git(work, "push", "-q", "origin", "main")
    return work


def run(root: Path, *more: str, gh: Answers | None = None, sha: str = "HEAD", version: str = "1.2.0") -> Ran:
    answers = gh or Answers(GREEN)

    def command(argv: Any) -> Any:
        return script_release__ready.run(argv, lambda repo: answers)

    words = ("script", "release-ready")
    argv = [*words, "o/r", sha, version, "--repo-dir", str(root), *more]
    return moved({words: command}, argv, as_lines=script_release__ready.ERRORS_AS_LINES)


def failed(done: Ran) -> list[str]:
    assert done.code == 1, done
    return [line.split()[1] for line in done.out.splitlines() if line.startswith("FAIL")]


def test_s174_2_a_ready_commit_passes_every_check_and_lists_the_open_pulls(root: Path) -> None:
    gh = Answers(GREEN, {"name": "Docs", "status": "completed", "conclusion": "skipped"})
    done = run(root, gh=gh)
    assert (done.code, done.err) == (0, "")
    assert done.out.splitlines() == [
        "PASS  ci         2 run(s) green",
        "PASS  on-branch  origin/main",
        "PASS  tag        v1.2.0 is free",
        "PASS  manifest   pyproject.toml: version = 1.2.0",
        "PASS  changelog  ## [1.2.0] - 2026-12-26",
        "PASS  breaking   no Breaking section",
        "PASS  links      [1.2.0]: https://github.com/o/r/compare/v1.1.0...v1.2.0",
        "",
        "Open PRs (1), judge which belong in v1.2.0:",
        "  #7     2026-12-25  Another",
    ]
    assert f"head_sha={git(root, 'rev-parse', 'HEAD')}&" in gh.asked[0]  # the whole sha, not `HEAD`
    report = json.loads(run(root, "--json").out)
    assert (report["tag"], report["open_pulls"][0]["number"]) == ("v1.2.0", 7)


def test_a_tag_on_origin_alone_a_commit_off_main_and_another_version_fail(root: Path) -> None:
    git(root, "tag", "v1.2.0")
    git(root, "push", "-q", "origin", "v1.2.0")
    git(root, "tag", "-d", "v1.2.0")
    assert failed(run(root)) == ["tag"]
    git(root, "commit", "-q", "--allow-empty", "-m", "not pushed")
    assert failed(run(root, version="1.3.0")) == ["on-branch", "manifest", "changelog", "links"]


def test_the_files_checks_are_skipped_or_fail_without_the_file(root: Path) -> None:
    git(root, "rm", "-q", "pyproject.toml", "CHANGELOG.md")
    git(root, "commit", "-q", "-m", "neither file")
    git(root, "push", "-q", "origin", "main")
    assert failed(run(root)) == ["manifest", "changelog"]
    assert run(root, "--no-manifest", "--no-changelog").code == 0


def test_a_commit_git_does_not_know_is_one_line_on_stderr(root: Path) -> None:
    done = run(root, sha="nope")
    assert (done.code, done.out) == (2, "")
    assert done.err.startswith("shipmill: git rev-parse") and done.err.count("shipmill:") == 1


@pytest.mark.parametrize(
    ("runs", "said"),
    [
        ([], "no runs on this commit yet"),
        ([WorkflowRun("CI", "in_progress", None)], "CI=in_progress"),
        ([WorkflowRun("CI", "completed", "success"), WorkflowRun("E2E", "completed", "failure")], "E2E=failure"),
    ],
)
def test_ci_passes_only_with_every_run_green(runs: list[WorkflowRun], said: str) -> None:
    found = ready.ci(runs)
    assert (found.passed, found.detail) == (False, said)


def test_a_breaking_release_says_not_additive_in_its_summary() -> None:
    assert ready.breaking("\nNot additive: a flag went.\n\n### Breaking\n\n- X\n").passed
    assert not ready.breaking("\nA flag went.\n\n### Breaking\n\n- not additive\n").passed


def test_a_manifest_gives_its_top_level_version() -> None:
    assert ready.manifest_version('{"version": "2.0.0"}', "package.json") == "2.0.0"
    assert ready.manifest_version('{"version": 2}', "package.json") is None
    with pytest.raises(ShipmillError, match=r"package\.json is not JSON"):
        ready.manifest_version("{", "package.json")
