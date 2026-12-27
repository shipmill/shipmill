"""Spec 174, slice 3: the changelog, its fragments and stamping in v2's modules, with `notes` and `sync`"""

import datetime as dt
import importlib.util
import json

import pytest

from shipmill import commands
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.changelog import Changelog
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import Version
from shipmill.host.release_files import ReleaseFiles
from shipmill.ops import stamp
from shipmill.policy.release import Style

from .conftest import Repo
from .moved_commands import ran, text

DAY = dt.date(2026, 10, 5)
FOLDER = "changelog.d"
V = Version.parse


def files_of(repo: Repo) -> ReleaseFiles:
    return ReleaseFiles(repo.git, repo.policy)


def pending(repo: Repo) -> None:
    """One entry in a fragment, committed, so a stable release has something to hold"""
    config = repo.read(repo.policy_file)
    repo.write(repo.policy_file, config.replace("[changelog]\n", f'[changelog]\nfragments = "{FOLDER}"\n', 1))
    repo.write(f"{FOLDER}/1-a.md", "### Added\n\n- Feature A (#1)\n")
    repo.git.run("add", "-A")
    repo.git.run("commit", "-q", "-m", "Add feature A")


def refused(repo: Repo, version: str, match: str, lane: Lane = Lane.STABLE) -> None:
    """The stamp refused, and the checkout left as it was"""
    before = repo.git.run("status", "--porcelain")
    with pytest.raises(ShipmillError, match=match):
        stamp.stamp(files_of(repo), repo.policy, lane, V(version), DAY)
    assert repo.git.run("status", "--porcelain") == before


def released_off_main(repo: Repo) -> None:
    """v1.1.0 cut off main, which still holds its entry as pending: the release whose sync did not reach main"""
    pending(repo)
    main = repo.git.sha()
    repo.git.run("checkout", "-q", "--detach")
    stamp.stamp(files_of(repo), repo.policy, Lane.STABLE, V("1.1.0"), DAY)
    repo.git.run("add", "-A")
    repo.git.run("commit", "-q", "-m", "Release 1.1.0")
    repo.git.run("tag", "-a", "v1.1.0", "-m", "demo 1.1.0")
    repo.git.run("checkout", "-q", "--detach", main)


def test_s174_4_the_commands_run_from_v2_and_the_old_modules_are_gone() -> None:
    """The old `prepare` and `land` on v2's modules: tests/test_lanes.py and tests/test_fragments.py"""
    assert {("notes",), ("sync",)} <= set(commands.MOVED)
    for old in ("changelog", "fragments", "stamp"):
        assert importlib.util.find_spec(f"shipmill.{old}") is None


@pytest.mark.parametrize("tty", [True, False])
def test_s174_4_notes_prints_the_section_alone_from_a_subfolder_too(repo: Repo, tty: bool) -> None:
    repo.write("src/deep/x.py", "")
    for at in (repo.root, repo.root / "src" / "deep"):
        done = ran("--repo", str(at), "notes", "--version", "1.0.0", tty=tty)
        assert text(done) == "### Added\n\n- The first release\n"
    as_json = ran("--repo", str(repo.root), "notes", "--version", "1.0.0", "--json", tty=tty)
    assert json.loads(text(as_json)) == "### Added\n\n- The first release\n"


def test_s174_4_sync_brings_the_release_into_mains_checkout_and_commits_nothing(repo: Repo) -> None:
    released_off_main(repo)
    head = repo.git.sha()
    done = ran("--repo", str(repo.root), "sync", "--version", "1.1.0", "--date", "2026-10-05")
    changed = ["CHANGELOG.md", f"{FOLDER}/1-a.md", "pyproject.toml", "uv.lock", "README.md"]
    assert text(done) == "".join(f"synced {path}\n" for path in changed)
    assert repo.git.sha() == head
    log = Changelog(repo.read("CHANGELOG.md"), Style.KEEP_A_CHANGELOG)
    assert (log.section(V("1.1.0")), log.pending()) == ("### Added\n\n- Feature A (#1)\n", [])
    assert "## [1.1.0] - 2026-10-05" in repo.read("CHANGELOG.md")
    assert not (repo.root / FOLDER / "1-a.md").exists()
    assert 'version = "1.1.0"' in repo.read("pyproject.toml")


def test_s174_4_sync_leaves_the_version_of_a_newer_stable_release(repo: Repo) -> None:
    released_off_main(repo)
    repo.git.run("tag", "-a", "v2.0.0", "-m", "demo 2.0.0")
    done = ran("--repo", str(repo.root), "sync", "--version", "1.1.0")
    assert text(done) == f"synced CHANGELOG.md\nsynced {FOLDER}/1-a.md\n"
    assert 'version = "1.0.0"' in repo.read("pyproject.toml")


@pytest.mark.parametrize("command", ["notes", "sync"])
def test_s174_4_a_refusal_is_a_line_on_stderr_and_nothing_on_stdout(repo: Repo, command: str) -> None:
    done = ran("--repo", str(repo.root), command, "--version", "9.9.9")
    assert (done.code, done.out, done.err) == (2, "", "shipmill: no CHANGELOG.md at v9.9.9\n")
    done = ran("--repo", str(repo.root), command, "--version", "next")
    assert (done.code, done.out) == (2, "") and done.err.startswith("shipmill: not an X.Y.Z")


def test_s174_5_a_stamp_refuses_a_changelog_that_has_the_versions_section(repo: Repo) -> None:
    pending(repo)
    refused(repo, "1.0.0", "the CHANGELOG already has a section for 1.0.0")


def test_s174_5_a_stamp_refuses_a_release_with_no_entry(repo: Repo) -> None:
    refused(repo, "1.1.0", "no entries to release as 1.1.0")


@pytest.mark.parametrize("lane", [Lane.STABLE, Lane.RC])
@pytest.mark.parametrize("times", [0, 2])
@pytest.mark.parametrize("path", ["pyproject.toml", "README.md", "uv.lock"])
def test_s174_5_a_stamp_refuses_a_version_line_not_found_exactly_once(
    repo: Repo, path: str, times: int, lane: Lane
) -> None:
    """The fragment and the CHANGELOG stay as they were: no edit is written before every one is known"""
    pending(repo)
    held = repo.read(path)
    if path == "pyproject.toml":
        line = 'version = "1.0.0"\n'
        # single quotes parse to the same version, which the edit's pattern doesn't match
        new = "version = '1.0.0'\n" if times == 0 else line + "[tool.x]\n" + line
        broken = held.replace(line, new, 1)
    elif path == "README.md":
        broken = "" if times == 0 else held * 2
    else:
        broken = "" if times == 0 else held * 2
    assert broken != held
    repo.write(path, broken)
    repo.git.run("commit", "-qam", "Break the version line")
    refused(repo, "1.1.0" if lane is Lane.STABLE else "1.1.0rc1", f"^{path}: .* matches {times} times", lane)
