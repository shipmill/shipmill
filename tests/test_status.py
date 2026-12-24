"""Spec 008: `shipmill status`, github-ship-watch's report from the CLI"""

import datetime as dt
import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.app import INSTEAD_OF, SSH_REMOTES
from shipmill.commands import status as commands_status
from shipmill.commands.state_watch import Asked as WatchAsked
from shipmill.commands.state_watch import Config as WatchConfig
from shipmill.commands.state_watch import GateRead, GateReadFailed, Watched
from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_row import made
from shipmill.errors import ReleaseError
from shipmill.gate import StateRead, WatchState, skills_dir, state_failed, watch_command
from shipmill.walk import Changes

from . import watch_out
from .test_s169_status import Ran, Reads, shipmill
from .test_s169_status import checkout as released
from .test_s169_status import host as new_host

NOW = dt.datetime(2026, 10, 27, 12, 0, tzinfo=dt.UTC)
CHANGES = Changes("x", known={"default_branch": "main", "held": False, "prs": [], "incidents": [], "runs": []})

REPO = "acme/web"
SCRIPT = skills_dir() / "github-ship-watch" / "scripts" / "watch_state.py"
TABLE = "BOT_FAILED     acme/web  release.yml failed\nPUBLISHED      v1.2.0    on PyPI\n"
ROW = '{"agent": true, "detail": "release.yml failed", "state": "BOT_FAILED", "subject": "acme/web"}\n'


class Script:
    """watch_state.py as the fake answers it; seen holds each command it was given"""

    def __init__(self, code: int = 0, stdout: str = TABLE, stderr: str = "") -> None:
        self.code, self.stdout, self.stderr = code, stdout, stderr
        self.seen: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.seen.append(cmd)
        ran = subprocess.CompletedProcess(cmd, self.code, self.stdout, self.stderr)
        return watch_out.answering(ran) if "--json" in cmd and self.stdout != TABLE else ran

    def read(self, words: list[str], env: Mapping[str, str] | None, known: Mapping[str, object]) -> GateRead:
        """The gate's in-process read of the same answer (S-148-10): its rows, or the failure a
        process that exited this way stands for (S-148-11)"""
        self.seen.append(words)
        if self.code not in (0, 1) or (self.code == 1 and not self.stdout.strip()):
            raise GateReadFailed(self.code, self.stderr)
        rows = [json.loads(line) for line in self.stdout.splitlines()]
        # a FIXED row needs a fix to be a row at all; ROW, the gate's line, names none
        return GateRead(
            [made(r["state"], r["subject"], r["detail"], r.get("fix") or "rerun") for r in rows], self.stderr
        )


# git without the host's config: no GIT_CONFIG_* pairs, no global or system file. #833: the gate
# runs its agents with SSH remotes rewritten to https (app.session_env), and `git remote get-url`
# prints the rewrite, so the origins these tests assert on would follow the host's config; status
# and the tests' own git run with it over this process's environment (D-208: passed in, not patched)
PLAIN_GIT = {"GIT_CONFIG_COUNT": "0", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(*args: str, env: Mapping[str, str] = PLAIN_GIT) -> str:
    """git run with env over this process's environment; its stdout"""
    proc = subprocess.run(["git", *args], check=True, capture_output=True, text=True, env={**os.environ, **env})
    return proc.stdout


def checkout(root: Path, origin: str = f"git@github.com:{REPO}.git") -> Path:
    root.mkdir()
    git("init", "-q", str(root))
    git("-C", str(root), "remote", "add", "origin", origin)
    return root.resolve()


HOST = "octocat"  # the host's gh login, the maintainer of a config without [agents.roles] (spec 036)
FAILED_ROW = {"state": "BOT_FAILED", "subject": REPO, "detail": "release.yml failed", "agent": True, "fix": "rerun"}
PUBLISHED_ROW = {"state": "PUBLISHED", "subject": "v1.2.0", "detail": "on PyPI", "agent": False, "fix": None}


def status(root: Path, reads: Reads, *extra: str, **host: Any) -> Ran:
    """Spec 008's report: --rows for the watch's rows (spec 009's picture is the default now), its git run
    with PLAIN_GIT over this process's environment"""
    shown = extra if {"--json", "--text", "--rows"} & set(extra) else ("--rows", "--text", *extra)
    given = new_host(root.parent, reads, **{"login": lambda: HOST, "git_env": PLAIN_GIT, **host})
    return shipmill(given, "--repo", str(root), "status", *shown)


def test_s008_1_the_default_repo_is_origins_with_the_checkouts_top_level(tmp_path: Path) -> None:
    root = released(tmp_path / "repo")
    (root / "src").mkdir()
    reads = Reads()
    assert status(root / "src", reads).code == 1
    (asked,) = reads.asked
    assert (asked.repo, asked.role) == (REPO, (f"maintainer={HOST}",))


def test_1314_status_passes_the_gates_maintainer_without_reading_the_host_login(tmp_path: Path) -> None:
    root = released(tmp_path / "repo")
    reads = Reads()

    def unreadable() -> str:
        raise ReleaseError("gh api user -q .login exited 1: HTTP 403")

    assert status(root, reads, login=unreadable, maintainer="monalisa").code == 1
    assert reads.asked[0].role == ("maintainer=monalisa",)


def test_s008_2_an_origin_off_github_asks_for_the_repo(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", "https://gitlab.com/acme/web.git")
    reads = Reads()
    ran = status(root, reads)
    assert ran.code == 2 and "origin isn't a GitHub repo; name the repo" in ran.out
    assert reads.asked == []


def test_s008_3_a_named_repo_must_be_the_checkouts_origin(tmp_path: Path, env: Mapping[str, str] = PLAIN_GIT) -> None:
    root = released(tmp_path / "repo")
    reads = Reads()
    ran = status(root, reads, "acme/api", git_env=env)
    assert ran.code == 2 and "origin is git@github.com:acme/web.git, not acme/api" in ran.out
    assert reads.asked == []
    assert status(root, reads, REPO, git_env=env).code == 1
    assert reads.asked[0].repo == REPO


def gate_rewrite(tmp_path: Path) -> dict[str, str]:
    """The env the gate launches an agent with: SSH remotes go over https"""
    return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": INSTEAD_OF, "GIT_CONFIG_VALUE_0": SSH_REMOTES[0]}


def global_rewrite(tmp_path: Path) -> dict[str, str]:
    """A host whose ~/.gitconfig rewrites SSH remotes to https"""
    config = tmp_path / "gitconfig"
    config.write_text(f'[url "https://github.com/"]\n\tinsteadOf = {SSH_REMOTES[0]}\n')
    return {"GIT_CONFIG_GLOBAL": str(config)}


@pytest.mark.parametrize("host", [gate_rewrite, global_rewrite])
def test_s008_3_holds_under_the_hosts_url_rewrite(tmp_path: Path, host: Callable[[Path], dict[str, str]]) -> None:
    # #833: the host's rewrite really reaches git, and PLAIN_GIT over it keeps it from status
    root = released(tmp_path / "repo")
    hosts = host(tmp_path)
    rewritten = git("-C", str(root), "remote", "get-url", "origin", env=hosts)
    assert rewritten == f"https://github.com/{REPO}.git\n"
    # the git_env status is given is its git's: under the rewrite alone the message follows it
    ran = status(root, Reads(), "acme/api", git_env=hosts)
    assert ran.code == 2 and "origin is https://github.com/acme/web.git, not acme/api" in ran.out
    (tmp_path / "plain").mkdir()
    test_s008_3_a_named_repo_must_be_the_checkouts_origin(tmp_path / "plain", {**hosts, **PLAIN_GIT})


def test_s008_4_the_rows_print_as_the_watch_prints_them(tmp_path: Path) -> None:
    """--rows prints the watch's rows as `state watch` prints them, its text on a terminal or with --text
    and one object off one; the picture's JSON is one object too (spec 169, slice 20)"""
    root = released(tmp_path / "repo")
    rows = (FAILED_ROW, PUBLISHED_ROW)
    table = status(root, Reads(rows))
    states = [line.split()[0] for line in table.out.splitlines() if not line.startswith(" ")]
    assert states == ["BOT_FAILED", "PUBLISHED"]
    answer = status(root, Reads(rows), "--rows").answer
    assert answer["rows"] == list(rows) and answer["action"] is True
    picture = status(root, Reads(rows), "--json").answer
    assert picture["verdict"] == "STUCK" and picture["rows"][:2] == list(rows)


def test_s008_5_a_row_that_needs_action_is_the_exit_code(tmp_path: Path) -> None:
    root = released(tmp_path / "repo")
    assert status(root, Reads((FAILED_ROW,))).code == 1
    assert status(root, Reads((PUBLISHED_ROW,))).code == 0


def test_a_gate_without_an_app_makes_status_exit_1(tmp_path: Path) -> None:
    # #204, D-19: the watch's GATE_NO_APP is an action row, and status exits 1 on it
    ws = watch_out
    assert "GATE_NO_APP" in ws.ACTION
    (row,) = ws.gate_app_rows({"prompt": '"/github-issue-triage {repo}"'})
    root = released(tmp_path / "repo")
    assert status(root, Reads((row.json(),))).code == 1


@dataclass
class Failing(Reads):
    """The watch's read, failing as given"""

    error: Exception = field(default_factory=lambda: WatchRefused("gh repo view...: auth"))

    def watch(self, asked: WatchAsked, top: Path, now: dt.datetime, config: WatchConfig | None) -> Watched:
        if asked.host is None:
            raise self.error
        return super().watch(asked, top, now, config)


def test_s008_6_a_watch_that_fails_is_a_refusal_with_exit_2(tmp_path: Path) -> None:
    root = released(tmp_path / "repo")
    for extra in ((), ("--json",)):
        ran = status(root, Failing(), *extra)
        assert ran.code == 2 and ran.answer["ok"] is False
        assert "gh repo view...: auth" in ran.answer["refusals"][0]["message"]


def test_s169_30_a_moved_watchs_crash_is_a_failure_not_a_report(tmp_path: Path) -> None:
    # an unexpected failure exits 1, the code of a report with an action row, so a reader reads ok
    root = released(tmp_path / "repo")
    ran = status(root, Failing(error=KeyError("number")), "--json")
    assert ran.code == 1 and ran.answer["ok"] is False
    assert ran.answer["refusals"][0]["code"] == "INTERNAL" and "KeyError" in ran.err


def test_s008_8_the_help_names_status_and_its_exit_1(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        commands_status.run(["--help"])
    said = " ".join(capsys.readouterr().out.split())
    assert "say whether the factory works or is stuck" in said.lower() and "Exit 1 when a row needs action" in said


@pytest.mark.parametrize("extra", [(), (REPO,)])
def test_s008_9_outside_a_checkout_status_says_to_run_it_in_one(tmp_path: Path, extra: tuple[str, ...]) -> None:
    reads = Reads()
    ran = status(tmp_path, reads, *extra)
    assert ran.code == 2
    assert "is not a git checkout; run status in a checkout of the repo, or pass --repo PATH" in ran.out
    assert reads.asked == []


@dataclass
class Noted(Reads):
    """The watch's read, with a note beside its rows"""

    def watch(self, asked: WatchAsked, top: Path, now: dt.datetime, config: WatchConfig | None) -> Watched:
        found = super().watch(asked, top, now, config)
        return replace(found, notes=("warning: slow PyPI",)) if asked.host is None else found


def test_s008_10_the_watchs_notes_print_with_the_report_and_a_crash_its_traceback(tmp_path: Path) -> None:
    root = released(tmp_path / "repo")
    for rows, code in (((PUBLISHED_ROW,), 0), ((FAILED_ROW,), 1)):
        shown = status(root, Noted(rows), "--text")
        assert shown.code == code and shown.out.splitlines()[0] == "warning: slow PyPI"
        assert status(root, Noted(rows), "--json").answer["notes"] == ["warning: slow PyPI"]
    crashed = status(root, Failing(error=OSError("urlopen error timed out")), "--json")
    assert crashed.code == 1 and "urlopen error timed out" in crashed.err


@pytest.mark.parametrize(
    ("code", "stdout", "failed"),
    [
        (1, '{"ok": false, "command": "state watch", "refusals": []}\n', True),
        (1, '{"ok": true, "command": "state watch", "action": true, "rows": []}\n', False),
        (1, '{"state": "LAND_DUE", "subject": "#1", "detail": "ok", "agent": true}\n', False),  # today's line per row
        (1, TABLE, False),
        (0, "", False),
        (1, "", True),
        (2, '{"ok": true}\n', True),
    ],
)
def test_s169_30_state_failed_reads_ok(code: int, stdout: str, failed: bool) -> None:
    assert state_failed(subprocess.CompletedProcess(["watch"], code, stdout, "")) is failed


def test_s008_7_the_gate_reads_the_watch_by_watch_command(tmp_path: Path) -> None:
    """status reads the watch in its process since spec 169 slice 20; the gate's words are watch_command's"""
    root = checkout(tmp_path / "repo")
    base = [sys.executable, str(SCRIPT), REPO, "--repo-dir", str(root)]
    assert watch_command(REPO, root, StateRead()) == [*base, "--json"]
    assert watch_command(REPO, root, StateRead(), json=False) == [*base, "--text"]
    assert watch_command(REPO, root, StateRead(True, "x[bot]"), json=False) == [
        *base,
        "--text",
        "--trusted-only",
        "--bot-login",
        "x[bot]",
    ]
    script = Script(stdout=ROW)
    WatchState(REPO, root, StateRead(), tmp_path / "state", NOW, reader=script.read).sweep(Changes("x"))
    # spec 046: the gate's reads are a tier or the sweep, made in process on the words after the program
    assert script.seen == [[*base[2:], "--json", "--sweep"]]


def test_s008_11_the_gate_fails_on_a_crashed_script_with_the_end_of_stderr(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo")
    trace = (
        "Traceback (most recent call last):\n" + "  frame\n" * 200 + "urllib.error.URLError: <urlopen error timed out>"
    )

    def read(script: Script) -> list[str]:
        return [
            f.state
            for f in WatchState(REPO, root, StateRead(), tmp_path / "state", NOW, reader=script.read).tier(2, CHANGES)
        ]

    with pytest.raises(
        ReleaseError, match=r"(?s)watch_state\.py --tier 2 failed \(exit 1\): .*URLError: <urlopen error timed out>$"
    ):
        read(Script(code=1, stdout="", stderr=trace))
    with pytest.raises(ReleaseError, match=r"failed \(exit 2\)"):
        read(Script(code=2, stdout="", stderr="error"))
    assert read(Script(code=1, stdout=ROW)) == ["BOT_FAILED"]


def test_s008_12_the_docs_name_shipmill_status() -> None:
    root = Path(__file__).resolve().parents[1]
    for doc in ("README.md", "skills/github-ship-watch/SKILL.md"):
        assert "shipmill status" in (root / doc).read_text(encoding="utf-8"), doc
