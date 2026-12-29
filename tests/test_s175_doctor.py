"""Spec 175, slice 8: `doctor` runs from `commands/` as a list of rows (S-175-23), names a removed key in one row
(S-175-24) and writes nothing (S-175-25). Each run is the command itself in a process of its own, whose `gh` and
`claude` are stand-ins, so nothing here reaches GitHub or this host's plugins"""

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from shipmill import cli_command, commands
from shipmill.domain.gate.watch_plugin import USER_INSTALL
from shipmill.policy.table import CONFIG_PATH

from .conftest import POLICY, Repo
from .test_hooks_selftest import AGENTS, install_copy, stub_hooks

REFUSES_ALL = """#!/bin/sh
printf '%s\\n' "$*" >> "$RECORD/gh"
echo 'gh: Not Found (HTTP 404)' >&2
exit 1
"""
LISTS_PLUGINS = """#!/bin/sh
case "$*" in
  "plugin list --json") cat "$RECORD/plugins" ;;
  *) echo "no $*" >&2; exit 1 ;;
esac
"""
WRITES = ("POST", "PUT", "PATCH", "DELETE", "mutation", " create ", " edit ", " close ", " comment ", " delete ")


@dataclass(frozen=True)
class Host:
    """A checkout with [agents] on a host whose gh knows nothing and whose claude lists `plugins`"""

    repo: Repo
    home: Path
    fakes: Path
    record: Path

    def plugins(self, *installs: Mapping[str, str]) -> None:
        (self.record / "plugins").write_text(json.dumps(installs), encoding="utf-8")

    def doctor(self, *options: str) -> subprocess.CompletedProcess[str]:
        env = {
            "PATH": os.pathsep.join([str(self.fakes), "/usr/bin", "/bin"]),
            "HOME": str(self.home),
            "RECORD": str(self.record),
        }
        argv = [sys.executable, "-c", "from shipmill.commands.entry import run; run()", "doctor", *options]
        return subprocess.run(
            [*argv, "--repo", str(self.repo.root)], env=env, capture_output=True, text=True, check=False
        )

    def rows(self) -> list[dict[str, str]]:
        done = self.doctor()
        assert done.stderr == ""
        found: dict[str, Any] = json.loads(done.stdout)
        assert found["failed"] is any(row["status"] == "FAIL" for row in found["rows"])
        assert done.returncode == int(found["failed"])
        rows: list[dict[str, str]] = found["rows"]
        return rows


@pytest.fixture
def host(repo: Repo, tmp_path: Path) -> Host:
    repo.write(repo.policy_file, POLICY + AGENTS)
    repo.git.run("remote", "set-head", "origin", "main")
    made = Host(repo, tmp_path / "home", tmp_path / "fakes", tmp_path / "record")
    for folder in (made.home, made.fakes, made.record):
        folder.mkdir()
    for name, text in (("gh", REFUSES_ALL), ("claude", LISTS_PLUGINS)):
        (made.fakes / name).write_text(text, encoding="utf-8")
        (made.fakes / name).chmod(0o755)
    uv = shutil.which("uv")
    assert uv is not None, "uv runs the hooks"
    (made.fakes / "uv").symlink_to(uv)
    made.plugins()
    return made


# --- S-175-23: a list of rows


def test_s175_23_doctor_runs_from_commands_and_the_old_modules_are_gone() -> None:
    found = commands.find(["doctor"])
    assert found is not None and found.module == "doctor"
    for old in ("doctor", "agent_as_person"):
        assert importlib.util.find_spec(f"shipmill.{old}") is None


def test_s175_23_each_row_has_a_status_a_name_and_a_detail_and_a_fail_exits_1(host: Host) -> None:
    found = host.rows()  # which holds the exit code to the rows
    assert all(set(row) == {"status", "name", "detail"} and all(row.values()) for row in found)
    assert {row["status"] for row in found} == {"PASS", "WARN", "FAIL"}
    text = host.doctor("--text")
    assert text.returncode == 1
    assert text.stdout.splitlines() == [f"{row['status']} {row['name']}: {row['detail']}" for row in found]


def hooks_that(host: Host, case: str) -> tuple[str, str]:
    """The host in one case of the hooks' self-test: what its row says is wrong, and what to do"""
    files = host.record / "install"
    install = {"id": "shipmill@shipmill", "scope": "user", "version": "0.52.0", "installPath": str(files)}
    if case == "switched off":
        host.repo.write(".claude/settings.json", '{"disableAllHooks": true}')
        return "disableAllHooks", "settings.json"
    if case == "no install":
        return "no shipmill@shipmill install applies to", USER_INSTALL
    host.plugins(install)
    update = "claude plugin update shipmill@shipmill --scope user"
    if case == "no hook files":
        (files / "skills").mkdir(parents=True)
        return "has no hooks/hooks.json in", update
    install_copy(files, stub_hooks("cat >/dev/null; exit 0"))
    return "exited 0 on", update


@pytest.mark.parametrize("case", ["switched off", "no install", "no hook files", "a hook that lets it pass"])
def test_s175_23_hooks_that_would_not_hold_are_a_fail_row_that_says_what_to_do(host: Host, case: str) -> None:
    """The one command that still runs the hooks' self-test names each way a session would run without them"""
    problem, fix = hooks_that(host, case)
    [failed] = [row for row in host.rows() if row["name"] == "hooks" and row["status"] == "FAIL"]
    assert problem in failed["detail"] and fix in failed["detail"], failed


# --- S-175-24: a removed key


def test_s175_24_a_removed_key_is_one_fail_row_that_names_its_upgrade_beside_every_other_row(host: Host) -> None:
    plain = host.rows()
    host.repo.write(str(CONFIG_PATH), POLICY + AGENTS + "notify = true\n")
    found = host.rows()
    assert [row for row in found if row["name"] == "refused"] == [
        {
            "status": "FAIL",
            "name": "refused",
            "detail": "[agents] notify is no key shipmill reads (spec 166); delete it;"
            f" `{cli_command()} upgrade --apply drop-agents-notify` takes it out",
        }
    ]
    assert [row for row in found if row["name"] not in ("refused", "upgrade")] == [
        row for row in plain if row["name"] != "upgrade"
    ]


# --- S-175-25: nothing written


def files(*folders: Path) -> dict[str, str]:
    """Each file under the folders with its content's hash, git's own and the gate's state among them"""
    found = (path for folder in folders for path in folder.rglob("*"))
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in found if p.is_file()}


def test_s175_25_doctor_writes_nothing_on_github_in_the_checkout_or_in_the_gates_state(host: Host) -> None:
    host.repo.git.run("remote", "set-url", "origin", "https://github.com/acme/api.git")
    before = files(host.repo.root, host.home)
    assert any(row["name"] == "plugin" for row in host.rows())  # the watch's rows, which its own command records
    after = files(host.repo.root, host.home)
    # the host's count of its own gh calls is the budget's, which every command that asks GitHub adds to (F-8)
    calls = str(host.home / ".local" / "state" / "shipmill" / "host" / "github" / "calls")
    assert {path: digest for path, digest in after.items() if not path.startswith(calls)} == before
    asked = (host.record / "gh").read_text(encoding="utf-8").splitlines()
    assert asked and not [call for call in asked if any(word in f" {call} " for word in WRITES)]
