"""Spec 035: gate sessions authenticate with a long-lived Claude token from a file. Never the
real claude and never a real token: the files hold a sentinel, the runners and spawners are
fakes, and every output the gate writes is scanned for any 8 characters of it"""

import datetime as dt
import hashlib
import json
import os
import plistlib
import subprocess
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.commands._doctor.session_rows import auth_row
from shipmill.domain.gate.app_identity import Identity
from shipmill.domain.gate.credential import (
    OAUTH,
    ClaudeAuth,
    Credential,
    TokenSource,
)
from shipmill.domain.gate.credential import TOKEN_DEFAULT as DEFAULT
from shipmill.domain.gate.credential import CredentialKind as Kind
from shipmill.domain.gate.credential_pause import CredentialPause as Pause
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.launch import Launch
from shipmill.host.claude import inspect, key_source, read_token, token_auth, token_source
from shipmill.host.claude_session import ClaudeCli
from shipmill.host.git import Git, state_dir
from shipmill.host.launchd import build
from shipmill.store.credential_pauses import save_pause
from shipmill.store.launchd_jobs import cli_fix
from shipmill.store.launches import RECORD, save_launch
from tests.conftest import Repo
from tests.status_said import lines
from tests.test_agent_as_person import add_agents
from tests.test_status_picture import checked, facts, gate_at
from tests.test_status_picture import gate as status_gate

from .connecting import printed_job
from .doctoring import doctor, token_check
from .test_app import REPO
from .test_gate import NOW
from .test_gate_auth import FakeAuth
from .test_gate_headless import GATE_ENV, SESSION

SENTINEL = "sk-ant-oat01-Q7zX9wKp3Lm5Nr8Tv2Yb6Hd4Jf1Gc0Ue"
LOGGED_IN = '{"loggedIn": true, "authMethod": "oauth_token"}'


def pieces(secret: str) -> set[str]:
    """Every 8-character substring of secret: none may show anywhere the gate writes"""
    return {secret[i : i + 8] for i in range(len(secret) - 7)}


def leaks(text: str, secret: str = SENTINEL) -> set[str]:
    return {piece for piece in pieces(secret) if piece in text}


def token_file(home: Path, text: str = SENTINEL + "\n", mode: int = 0o600) -> Path:
    """The token saved at the default path under home"""
    path = home / DEFAULT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def credential_of(home: Path, given: Path | None = None) -> Credential:
    return inspect(token_source(given, home))


@dataclass
class Unopened:
    """A file system whose stat is the host's and whose read fails the test (S-035-5)"""

    opened: list[Path] = field(default_factory=list)

    def stat(self, path: Path) -> os.stat_result:
        return os.stat(path)

    def read(self, path: Path) -> bytes:
        self.opened.append(path)
        raise AssertionError(f"{path} was opened for reading")


@dataclass
class Launcher:
    """ClaudeCli's runners: run is the gate's own env (claude agents, claude stop, a launch
    without a token), run_in the env an interactive launch with a token gets, spawn a headless
    start's. Each records what it ran"""

    listed: str = "[]"
    run_calls: list[list[str]] = field(default_factory=list)
    run_in_calls: list[tuple[list[str], dict[str, str]]] = field(default_factory=list)
    spawned: list[tuple[list[str], dict[str, str]]] = field(default_factory=list)

    def run(self, cmd: list[str], cwd: Path) -> str:
        self.run_calls.append(cmd)
        if cmd[:2] == ["claude", "agents"]:
            return self.listed
        if cmd[:2] == ["claude", "--bg"]:
            return "started; claude attach s9\n"
        if cmd[:2] == ["claude", "stop"]:
            return ""
        raise AssertionError(f"unexpected command {cmd}")

    def run_in(self, cmd: list[str], cwd: Path, env: Mapping[str, str]) -> str:
        self.run_in_calls.append((cmd, dict(env)))
        assert cmd[:2] == ["claude", "--bg"], cmd
        return "started; claude attach s9\n"

    def spawn(self, cmd: list[str], cwd: Path, log: Path, env: Mapping[str, str]) -> int:
        self.spawned.append((cmd, dict(env)))
        return 4242

    def claude(self, environ: Mapping[str, str] = GATE_ENV) -> ClaudeCli:
        return ClaudeCli([], run=self.run, spawn=self.spawn, environ=environ, run_in=self.run_in)


# S-035-4


def test_s035_4_no_launch_argument_holds_any_8_characters_of_the_token(tmp_path: Path) -> None:
    token = read_token(TokenSource(token_file(tmp_path)))
    assert token is not None
    runner = Launcher()
    claude = runner.claude()
    settings = {"PATH": "/state/bin:/usr/bin", "GIT_AUTHOR_NAME": "shipmill[bot]"}  # spec 004's --settings env
    claude.launch(tmp_path, "n", "the prompt", settings, token)
    claude.start(tmp_path, "n", "the prompt", uuid.UUID(int=1), tmp_path / "s.log", settings, token, maintainer="amy")
    [(bg, _)] = runner.run_in_calls
    [(p, _)] = runner.spawned
    assert "--settings" in bg and "--settings" in p
    assert leaks(json.dumps([bg, p])) == set()
    assert repr(token).count(SENTINEL[:8]) == 0  # nor its repr, which a traceback could show


# S-035-5


def test_s035_5_mode_400_is_accepted(tmp_path: Path) -> None:
    token = read_token(TokenSource(token_file(tmp_path, mode=0o400)))
    assert token is not None and token.value == SENTINEL


# S-035-10


def test_s035_10_launchd_writes_the_flag_and_path_never_the_token(tmp_path: Path) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in ("claude", "gh", "git", "uvx"):
        (folder / name).write_text("#!/bin/sh\n", encoding="utf-8")
        (folder / name).chmod(0o755)
    path = token_file(tmp_path / "home")
    given = path.parent / ".." / path.parent.name / path.name
    printed = printed_job(tmp_path / "printed", REPO, "--claude-token", str(given))["ProgramArguments"]
    resolved = Path(printed[printed.index("--claude-token") + 1])  # made absolute
    assert resolved == given and resolved.resolve() == path.resolve()
    made = build(REPO, tmp_path / "gate", "x", [], tmp_path, str(folder), lambda _: False, claude_token=resolved)
    plist = plistlib.loads(made.document)
    program = plist["ProgramArguments"]
    assert program[program.index("--claude-token") + 1] == str(resolved)
    assert OAUTH not in made.document.decode() and OAUTH not in plist["EnvironmentVariables"]
    assert leaks(made.document.decode()) == set()
    # a job rewritten by the latest shipmill keeps its token file's path (#570)
    assert f"--claude-token {resolved}" in cli_fix(plist, REPO)


def test_s035_10_s100_9_launchd_names_a_symlinked_token_and_keys_by_the_link_not_its_target(tmp_path: Path) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in ("claude", "gh", "git", "uvx"):
        (folder / name).write_text("#!/bin/sh\n", encoding="utf-8")
        (folder / name).chmod(0o755)
    account = token_file(tmp_path / "accounts" / "one").parent  # a maintainer switches accounts by repointing links
    home = tmp_path / "home"
    home.mkdir()
    links = {name: home / name for name in ("claude-token", "app.pem", "api-key")}
    for name, link in links.items():
        link.symlink_to(account / name)
    given = ["--app-key", str(links["app.pem"]), "--claude-token", str(links["claude-token"])]
    printed = printed_job(tmp_path / "printed", REPO, *given)["ProgramArguments"]
    key, token = (Path(printed[printed.index(flag) + 1]) for flag in ("--app-key", "--claude-token"))
    assert (key, token) == (links["app.pem"], links["claude-token"])
    assert key_source(links["api-key"]).path == links["api-key"]
    # `..` after a linked folder stays: collapsed as text it would name home's claude-token link
    current = home / "current"
    current.symlink_to(account)
    dotted = current / ".." / "claude-token"
    assert token_source(dotted, tmp_path).path == dotted != home / "claude-token"
    # still absolute, as launchd needs: a relative path is taken from the current directory
    assert key_source(Path("rel") / "key").path == Path.cwd() / "rel" / "key"
    made = build(
        REPO, tmp_path / "gate", "x", [], tmp_path, str(folder), lambda _: False, app_key=key, claude_token=token
    )
    program = plistlib.loads(made.document)["ProgramArguments"]
    assert program[program.index("--app-key") + 1] == str(links["app.pem"])
    assert program[program.index("--claude-token") + 1] == str(links["claude-token"])


# S-035-12


def test_s035_12_the_preflight_passes_on_the_environment_token(tmp_path: Path) -> None:
    token = read_token(TokenSource(token_file(tmp_path)))
    assert token is not None
    for reply in (LOGGED_IN, '{"loggedIn": true}'):  # an answer that names no method passes on loggedIn

        def run_in(cmd: list[str], env: Mapping[str, str], out: str = reply) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(cmd, 0, out, "")

        found = token_auth(token, run_in, "/bin/claude", GATE_ENV)
        assert found.ok and auth_row(found).status == "PASS" and leaks(found.line()) == set()


# S-035-15


def test_s035_15_status_names_the_kind_or_the_refusal_never_the_token(tmp_path: Path) -> None:
    home = tmp_path / "home"
    with_token = facts(gate=status_gate(credential=credential_of(home), home=home))
    assert "  claude auth    login" in checked(with_token)
    path = token_file(home)
    found = facts(gate=status_gate(credential=credential_of(home), home=home))
    assert "  claude auth    token file ~/.config/shipmill/claude-token" in checked(found)
    path.chmod(0o644)
    refused = checked(facts(gate=status_gate(credential=credential_of(home), home=home)))
    said = f"{path} has mode 644, which group or others can read"
    at = refused.index(f"  claude auth    token file ~/.config/shipmill/claude-token: {said}")
    assert refused[at + 1] == f"                 fix: chmod 600 {path}"
    assert leaks("\n".join(lines(found) + checked(found) + refused)) == set()


def test_s035_15_status_reads_the_token_file_the_launchd_job_names(tmp_path: Path) -> None:
    home = tmp_path / "home"
    other = token_file(tmp_path / "other")
    root = tmp_path / "repo"
    (root / ".github").mkdir(parents=True)
    (root / ".github" / "shipmill.toml").write_text(
        'name = "web"\nmode = "off"\n[agents]\nprompt = "/t"\n', encoding="utf-8"
    )

    def no_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise AssertionError("off a Mac status runs no launchctl")

    def no_app(app_id: int, key: Path) -> Identity:
        raise AssertionError("no app_id: no App check")

    read = gate_at(REPO, root, home, "linux", no_run, no_app, os.getuid())
    assert read.credential is not None and read.credential.kind is Kind.LOGIN
    found = TokenSource.of_job(["uvx", "gate", REPO, "--claude-token", str(other), "--refresh"], home)
    assert found == TokenSource(other, named=True)


# S-035-16


def test_s035_16_doctor_reports_the_kind_the_refusal_the_login_and_an_old_token(tmp_path: Path) -> None:
    home = tmp_path / "home"
    login = credential_of(home)
    assert token_check(login, False, NOW).status == "PASS"
    warned = token_check(login, True, NOW)
    assert (warned.status, warned.name) == ("WARN", "claude auth") and "claude setup-token" in warned.detail
    path = token_file(home)
    now = dt.datetime.fromtimestamp(path.stat().st_mtime, tz=dt.UTC)
    ok = token_check(credential_of(home), True, now + dt.timedelta(days=30))
    assert ok.status == "PASS" and ok.detail.startswith(f"token file {path}: fingerprint ")
    old = token_check(credential_of(home), True, now + dt.timedelta(days=331))
    assert old.status == "WARN" and "331 days ago" in old.detail and "claude setup-token" in old.detail
    path.chmod(0o640)
    failed = token_check(credential_of(home), True, now)
    assert failed.status == "FAIL" and failed.detail.endswith(f"fix: chmod 600 {path}")
    assert leaks(" ".join(c.detail for c in (ok, old, failed))) == set()


def test_s035_16_doctor_runs_the_token_check_with_agents_and_skips_the_preflight_on_a_refusal(
    repo: Repo, tmp_path: Path
) -> None:
    add_agents(repo, None)
    home = tmp_path / "home"
    path = token_file(home, mode=0o644)
    auth = FakeAuth([])
    checks = doctor(repo.root, auth=auth, credential=lambda: credential_of(home), launchd_job=True, now=NOW)
    [check] = [c for c in checks if c.name == "claude auth"]
    assert check.status == "FAIL" and str(path) in check.detail and auth.asked == 0
    path.chmod(0o600)
    auth = FakeAuth([ClaudeAuth(None, token=path)])
    checks = doctor(
        repo.root,
        auth=auth,
        credential=lambda: credential_of(home),
        launchd_job=True,
        now=NOW,
        pauses=tmp_path / "pauses",
    )
    assert [c.status for c in checks if c.name == "claude auth"] == ["PASS", "PASS"]
    assert auth.tokens[0] is not None and auth.tokens[0].value == SENTINEL  # the preflight got the token


# 1725: the token row names the fingerprint a pause record is named by, the file's date and
# expiry, and the pause records for it, read and never written

WRITTEN = dt.datetime(2025, 1, 10, 12, tzinfo=dt.UTC)
OTHER = SENTINEL[:-6] + "Mb3Vx8"  # another token: the same shape, another fingerprint


def written_at(path: Path, at: dt.datetime) -> None:
    os.utime(path, (at.timestamp(), at.timestamp()))


def fingerprint_of(path: Path) -> str:
    """Spec 089's name for the credential, worked out here rather than by the code under test"""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


@pytest.mark.parametrize(("days", "status"), [(329, "PASS"), (335, "WARN"), (366, "FAIL")])
def test_1725_the_token_row_names_its_fingerprint_date_and_expiry_and_fails_past_a_year(
    tmp_path: Path, days: int, status: str
) -> None:
    home = tmp_path / "home"
    path = token_file(home)
    written_at(path, WRITTEN)
    found = token_check(credential_of(home), True, WRITTEN + dt.timedelta(days=days), tmp_path / "pauses")
    facts = f"fingerprint {fingerprint_of(path)}, written 2025-01-10, expires 2026-01-10; no pause record"
    assert found.status == status and facts in found.detail
    if status == "PASS":
        assert found.detail == f"token file {path}: {facts}"
    else:
        assert found.detail.endswith(f"; fix: run claude setup-token and save the token to {path}")
    assert (status == "WARN") == (f"was written {days} days ago" in found.detail)
    assert (status == "FAIL") == ("expired on 2026-01-10" in found.detail)
    assert leaks(found.detail) == set()
    assert not (tmp_path / "pauses").exists()  # read, never written


def test_1725_a_new_token_names_another_fingerprint_and_the_old_ones_pause_reads_stale(
    repo: Repo, tmp_path: Path
) -> None:
    add_agents(repo, None)
    home, pauses = tmp_path / "home", tmp_path / "pauses"
    path = token_file(home)
    old = fingerprint_of(path)
    save_launch(state_dir(Git(repo.root)) / RECORD, Launch("f", str(SESSION), NOW, credential=old))
    save_pause(pauses, old, Pause(End.AUTH, str(SESSION), NOW))
    record = (pauses / f"{old}.json").read_bytes()

    def row() -> str:
        checks = doctor(repo.root, credential=lambda: credential_of(home), now=NOW, pauses=pauses)
        [check] = [c for c in checks if c.name == "claude auth"]
        return check.detail

    held = row()
    assert f"fingerprint {old}," in held and f"paused: its pause record holds, auth since {NOW:%Y-%m-%dT%H:%M}" in held
    assert "stale" not in held
    token_file(home, OTHER + "\n")
    new = fingerprint_of(path)
    assert new != old
    replaced = row()
    assert f"fingerprint {new}," in replaced and "; no pause record;" in replaced
    assert f"the pause record of {old}, the fingerprint the gate's last launch ran with, is stale" in replaced
    assert leaks(held + replaced) == set() and leaks(replaced, OTHER) == set()
    kept = sorted(p for p in pauses.iterdir() if p.suffix != ".lock")  # but #3871's flock
    assert (pauses / f"{old}.json").read_bytes() == record and kept == [pauses / f"{old}.json"]


# S-035-17


def test_s035_17_the_docs_and_the_setup_skill_name_the_token_steps() -> None:
    root = Path(__file__).resolve().parents[1]
    for name in ("docs/install.md", "docs/design/agent-modes.md", "skills/shipmill-setup/SKILL.md"):
        text = " ".join((root / name).read_text(encoding="utf-8").split())
        for needed in ("claude setup-token", "~/.config/shipmill/claude-token", "`600`", "--claude-token"):
            assert needed in text, (name, needed)
        assert "never goes in the plist or the repo" in text, name
    skill = " ".join((root / "skills/shipmill-setup/SKILL.md").read_text(encoding="utf-8").split())
    assert "Tell the person to run `claude setup-token` themselves" in skill
    assert "Never run `claude setup-token` yourself" in skill
