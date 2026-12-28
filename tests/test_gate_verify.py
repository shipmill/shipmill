"""Spec 064: the gate checks [agents] verify on a real headless LAUNCH (S-064-6, S-064-7). The
check itself is tests/test_verify.py's; here a planner stands in for it, so no worktree, hook,
or session starts. A failing result sends no notification (D-161)"""

import json
import subprocess
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.verified import Result, Verified, VerifyEntry
from shipmill.host.git import Git
from shipmill.host.verify import Headless, fingerprint, plan, plugin_root
from shipmill.store.verified import VERIFY, load_verified, save_verified

from .test_gate import NOW

COMMANDS = ("pnpm install --frozen-lockfile", "pnpm test")
PASS = [VerifyEntry(c, Result.OK, "") for c in COMMANDS]
FAIL = [PASS[0], VerifyEntry("pnpm test", Result.NOT_FOUND, "pnpm is not on the gate's PATH: /usr/bin")]


@pytest.fixture
def checkout(tmp_path: Path) -> Git:
    root = tmp_path / "demo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    repo = Git(root)
    repo.run("remote", "add", "origin", "https://github.com/romamo/demo.git")
    return repo


# --- S-064-6 ------------------------------------------------------------------------------------


@pytest.mark.parametrize("which", ["user", "project", "local"])
def test_s064_6_a_settings_file_that_isnt_utf8_is_a_check_error(tmp_path: Path, which: str) -> None:
    """The plan reads the settings files the check reads; one that isn't UTF-8 is a shipmill
    error, as the check's permissions read makes it, so the tick reads `couldn't check` and
    still starts the session instead of failing with a traceback"""
    home, checkout = tmp_path / "home", tmp_path / "demo"
    (home / ".claude").mkdir(parents=True)
    (checkout / ".claude").mkdir(parents=True)
    bad = b'{"permissions": {"allow": ["Bash(caf\xe9:*)"]}}'
    if which == "user":
        (home / ".claude" / "settings.json").write_bytes(bad)
    if which == "local":
        (checkout / ".claude" / "settings.local.json").write_bytes(bad)

    def show(rev: str, path: str) -> str | None:
        return bad.decode() if which == "project" else None

    session = Headless.of([], {"PATH": "/usr/bin"}, home)
    with pytest.raises(ShipmillError, match="UTF-8"):
        plan(COMMANDS, checkout, session, lambda: "main", show, lambda: (tmp_path, "0.128.4"), no_git)


# --- S-064-7 ------------------------------------------------------------------------------------


def test_s064_7_the_fingerprint_covers_each_input(tmp_path: Path) -> None:
    session = Headless.of([], {"PATH": "/usr/bin"}, tmp_path)
    base = fingerprint(COMMANDS, session, (None, None, None), "0.128.4")
    widened = Headless.of(["--allowedTools", "Bash(pnpm:*)"], {"PATH": "/usr/bin"}, tmp_path)
    denied = Headless.of(["--disallowedTools", "Bash(pnpm:*)"], {"PATH": "/usr/bin"}, tmp_path)
    moved = Headless.of([], {"PATH": "/opt/homebrew/bin:/usr/bin"}, tmp_path)
    changed = [
        fingerprint(COMMANDS[:1], session, (None, None, None), "0.128.4"),
        fingerprint(COMMANDS, widened, (None, None, None), "0.128.4"),
        fingerprint(COMMANDS, denied, (None, None, None), "0.128.4"),
        fingerprint(COMMANDS, session, ("{}", None, None), "0.128.4"),
        fingerprint(COMMANDS, session, (None, "{}", None), "0.128.4"),
        fingerprint(COMMANDS, session, (None, None, "{}"), "0.128.4"),
        fingerprint(COMMANDS, moved, (None, None, None), "0.128.4"),
        fingerprint(COMMANDS, session, (None, None, None), "0.129.0"),
    ]
    assert base == fingerprint(COMMANDS, session, (None, None, None), "0.128.4")
    assert len({base, *changed}) == len(changed) + 1


def test_s064_7_the_plan_reads_the_settings_files_a_session_reads(tmp_path: Path) -> None:
    home, checkout, plugin = tmp_path / "home", tmp_path / "demo", tmp_path / "plugin"
    (home / ".claude").mkdir(parents=True)
    (checkout / ".claude").mkdir(parents=True)
    session = Headless.of([], {"PATH": "/usr/bin"}, home)
    project: dict[str, str | None] = {"text": None}
    shown: list[tuple[str, str]] = []

    def show(rev: str, path: str) -> str | None:
        shown.append((rev, path))
        return project["text"]

    def fp() -> str:
        found = plan(COMMANDS, checkout, session, lambda: "main", show, lambda: (plugin, "0.128.4"), no_git)
        return found.fingerprint

    first = fp()
    assert shown == [("origin/main", ".claude/settings.json")]  # the project's, as the worktree holds it
    (home / ".claude" / "settings.json").write_text('{"permissions": {}}', encoding="utf-8")
    user = fp()
    (checkout / ".claude" / "settings.local.json").write_text('{"permissions": {}}', encoding="utf-8")
    local = fp()
    project["text"] = '{"permissions": {"allow": ["Bash(pnpm:*)"]}}'
    assert len({first, user, local, fp()}) == 4


def no_git(cmd: list[str], cwd: Path) -> str:
    raise AssertionError("a plan runs no git until its check runs")


def test_s064_7_the_plugin_version_is_the_install_a_session_loads(checkout: Git, tmp_path: Path) -> None:
    listing = [{"id": "shipmill@shipmill", "scope": "user", "version": "0.128.4", "installPath": str(tmp_path)}]

    def run(cmd: list[str], cwd: Path) -> str:
        if cmd[:3] == ["claude", "plugin", "list"]:
            return json.dumps(listing)
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=True).stdout

    assert plugin_root(checkout.root, run, tmp_path) == (tmp_path, "0.128.4")
    listing.clear()
    with pytest.raises(ShipmillError, match="no shipmill@shipmill install applies"):
        plugin_root(checkout.root, run, tmp_path)


# --- #2487, D-161: S-064-8 dropped -------------------------------------------------------------


def test_s064_6_verify_json_round_trips_and_a_malformed_one_fails(tmp_path: Path) -> None:
    path = tmp_path / VERIFY
    result = Verified("e" * 64, NOW, tuple(FAIL), None)
    save_verified(path, result)
    assert load_verified(path) == result
    saved = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(saved | {"at": "2026-10-04T12:00:00"}), encoding="utf-8")
    with pytest.raises(ShipmillError, match="at has no time zone"):
        load_verified(path)
    entry = {"command": "x", "result": "maybe", "detail": ""}
    path.write_text(json.dumps(saved | {"entries": [entry]}), encoding="utf-8")
    with pytest.raises(ShipmillError, match="malformed"):
        load_verified(path)
