"""Spec 100: what `status`, `factory`, and `doctor` say of a gate's Console API key file, and
the docs that describe the choice. Never a real key: the files hold the sentinel, and every
output is scanned for any 8 characters of it past its first 13"""

import os
import plistlib
import re
import subprocess
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest

from shipmill.domain.gate.app_identity import Identity
from shipmill.domain.gate.credential import (
    HEADLESS_ONLY,
    HEADLESS_ONLY_FIX,
    KEY_FLAG,
    ClaudeAuth,
    Credential,
    KeySource,
    TokenSource,
    job_source,
)
from shipmill.domain.gate.credential import CredentialKind as Kind
from shipmill.domain.gate.launchd_job import SANDBOX_FLAG, label
from shipmill.host.claude import inspect
from shipmill.ops.status_report import report
from shipmill.policy import gate_job as policy_gate_job
from shipmill.policy.table import CONFIG_PATH
from shipmill.store.gates import job_credential
from tests.conftest import Repo
from tests.status_said import lines, steps
from tests.test_agent_as_person import add_agents
from tests.test_status_picture import checked, facts, gate_at, job
from tests.test_status_picture import gate as status_gate

from .doctoring import doctor
from .test_app import REPO
from .test_gate import NOW
from .test_gate_api_key import KEY, Untouched, key_file, key_of, leaks
from .test_gate_auth import FakeAuth
from .test_gate_token import SENTINEL as TOKEN
from .test_gate_token import Unopened, token_file

ROOT = Path(__file__).resolve().parents[1]
DOCS = (ROOT / "docs" / "install.md", ROOT / "docs" / "design" / "agent-modes.md")
SETUP = ROOT / "skills" / "shipmill-setup" / "SKILL.md"


def gate_job(home: Path, args: list[str]) -> None:
    """The repo's launchd job as `shipmill launchd` leaves it, with the gate's arguments"""
    plist = home / "Library" / "LaunchAgents" / f"{label(REPO)}.plist"
    plist.parent.mkdir(parents=True, exist_ok=True)
    with plist.open("wb") as handle:
        plistlib.dump({"ProgramArguments": ["uvx", "shipmill", "gate", REPO, *args]}, handle)


def config(root: Path, mode: str) -> None:
    (root / ".github").mkdir(parents=True, exist_ok=True)
    text = f'name = "web"\nmode = "off"\n[agents]\nprompt = "/t"\nmode = "{mode}"\n'
    (root / ".github" / "shipmill.toml").write_text(text, encoding="utf-8")


def unloaded(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """A Mac whose gate job isn't loaded and that never slept: the job's arguments are read"""
    if cmd[0] == "sysctl":
        return subprocess.CompletedProcess(cmd, 0, "{ sec = 0, usec = 0 } Thu Jan  1 00:00:00 1970\n", "")
    return subprocess.CompletedProcess(cmd, 113, "", "Could not find service")


def no_app(app_id: int, key: Path) -> Identity:
    raise AssertionError("no app_id: no App check")


def read_gate(root: Path, home: Path) -> policy_gate_job.Gate:
    return gate_at(REPO, root, home, "darwin", unloaded, no_app, os.getuid())


# S-100-17


def test_s100_17_status_reads_the_key_file_the_launchd_job_names(tmp_path: Path) -> None:
    home, root = tmp_path / "home", tmp_path / "repo"
    token_file(home)  # a valid token at the default path, which the key gate never reads
    path = key_file(home / ".config" / "shipmill")
    gate_job(home, ["--refresh", SANDBOX_FLAG, KEY_FLAG, str(path)])
    config(root, "headless")
    read = read_gate(root, home)
    assert read.credential is not None and read.credential.kind is Kind.API_KEY
    assert read.credential.source == KeySource(path) and read.credential.refused is None
    assert job_source(["uvx", "gate", REPO, "--claude-token", str(path)], home) == TokenSource(path, named=True)
    shown = checked(facts(gate=read))
    assert "  claude auth    API key file ~/.config/shipmill/keys/console-key" in shown
    assert leaks("\n".join(shown + lines(facts(gate=read)))) == set()


def test_s100_17_status_prints_the_refusal_with_its_fix_on_the_next_line_never_the_key(tmp_path: Path) -> None:
    home = tmp_path / "home"
    path = key_file(home / ".config" / "shipmill", mode=0o644)
    found = facts(gate=status_gate(credential=inspect(KeySource(path), Unopened()), home=home))
    shown = checked(found)
    said = f"{path} has mode 644, which group or others can read"
    at = shown.index(f"  claude auth    API key file ~/.config/shipmill/keys/console-key: {said}")
    assert shown[at + 1] == f"                 fix: chmod 600 {path}"
    assert leaks("\n".join(shown + lines(found))) == set()


def test_s100_17_status_refuses_a_key_on_an_interactive_gate_as_the_tick_does(tmp_path: Path) -> None:
    home, root = tmp_path / "home", tmp_path / "repo"
    path = key_file(home / ".config" / "shipmill")
    gate_job(home, [SANDBOX_FLAG, KEY_FLAG, str(path)])
    config(root, "interactive")
    read = read_gate(root, home)
    assert read.credential is not None and read.credential.refused is not None
    shown = checked(facts(gate=read))
    at = shown.index(f"  claude auth    API key file ~/.config/shipmill/keys/console-key: {HEADLESS_ONLY}")
    assert shown[at + 1] == f"                 fix: {HEADLESS_ONLY_FIX}"
    assert leaks("\n".join(shown + lines(facts(gate=read)))) == set()


# S-100-18


def agents(repo: Repo, mode: str) -> None:
    add_agents(repo, None)
    repo.write(str(CONFIG_PATH), repo.read(str(CONFIG_PATH)) + f'mode = "{mode}"\n')


def auth_rows(repo: Repo, found: Callable[[], Credential], auth: FakeAuth) -> list[tuple[str, str]]:
    checks = doctor(
        repo.root,
        auth=auth,
        credential=found,
        launchd_job=True,
        now=NOW,
        pauses=repo.root.parent / "pauses",
        confines=lambda: None,
    )
    return [(c.status, c.detail) for c in checks if c.name == "claude auth"]


def test_s100_18_doctor_passes_a_valid_key_naming_the_file_and_the_flag(repo: Repo, tmp_path: Path) -> None:
    agents(repo, "headless")
    path = key_file(tmp_path)
    path_written = path.stat().st_mtime
    os.utime(path, (path_written - 400 * 86400, path_written - 400 * 86400))  # older than a token lasts
    auth = FakeAuth([ClaudeAuth(None, token=path)])
    rows = auth_rows(repo, lambda: key_of(path), auth)
    assert [state for state, _ in rows] == ["PASS", "PASS"]  # the key's row, then the preflight's
    assert rows[0][1].startswith(f"API key file {path} ({KEY_FLAG}): sessions billed to the Console API; fingerprint ")
    assert auth.tokens[0] is not None and auth.tokens[0].value == KEY  # the preflight got the key
    shown = " ".join(d for _, d in rows)
    assert "setup-token" not in shown and "interactive login" not in shown and "days ago" not in shown
    assert leaks(shown) == set()


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o604])
def test_s100_18_doctor_fails_a_file_the_gate_refuses_without_opening_it(repo: Repo, tmp_path: Path, mode: int) -> None:
    agents(repo, "headless")
    path = key_file(tmp_path, mode=mode)
    fs = Unopened()
    auth = FakeAuth([])
    rows = auth_rows(repo, lambda: inspect(KeySource(path), fs), auth)
    assert rows == [
        (
            "FAIL",
            f"API key file {path} ({KEY_FLAG}): {path} has mode {mode:03o}, which group or others"
            f" can read; fix: chmod 600 {path}",
        )
    ]
    assert fs.opened == [] and auth.asked == 0


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        (TOKEN + "\n", "holds a subscription token"),
        ("pk-test-1234567890-abcdefghij\n", "doesn't start with sk-ant-api"),
    ],
)
def test_s100_18_doctor_fails_a_key_the_gate_refuses_with_its_rule(
    repo: Repo, tmp_path: Path, text: str, rule: str
) -> None:
    agents(repo, "headless")
    path = key_file(tmp_path, text)
    auth = FakeAuth([])
    [(state, detail)] = auth_rows(repo, lambda: key_of(path), auth)
    assert state == "FAIL" and f"{path} {rule}" in detail and auth.asked == 0
    assert leaks(detail, text.strip()) == set()


def test_s100_18_doctor_fails_a_key_on_an_interactive_gate(repo: Repo, tmp_path: Path) -> None:
    agents(repo, "interactive")
    path = key_file(tmp_path)
    auth = FakeAuth([])
    rows = auth_rows(repo, lambda: key_of(path), auth)
    assert rows == [("FAIL", f"API key file {path} ({KEY_FLAG}): {HEADLESS_ONLY}; fix: {HEADLESS_ONLY_FIX}")]
    assert auth.asked == 0 and leaks(rows[0][1]) == set()


# S-100-23

NEEDS_SANDBOX = "an API key file needs the sandbox: an unsandboxed session's Bash can read it"


def reinstall(path: Path) -> str:
    return f"reinstall the job with shipmill launchd {REPO} {SANDBOX_FLAG} {KEY_FLAG} {path}"


def test_s100_23_status_prints_the_sandbox_refusal_for_a_job_naming_the_key_without_it(tmp_path: Path) -> None:
    home, root = tmp_path / "home", tmp_path / "repo"
    path = key_file(home / ".config" / "shipmill")
    gate_job(home, ["--refresh", KEY_FLAG, str(path)])
    config(root, "headless")
    read = gate_at(REPO, root, home, "darwin", unloaded, no_app, os.getuid(), Untouched())
    assert read.credential is not None and read.credential.kind is Kind.API_KEY
    assert read.credential.token is None and read.credential.refused is not None
    shown = checked(facts(gate=read))
    at = shown.index(f"  claude auth    API key file ~/.config/shipmill/keys/console-key: {NEEDS_SANDBOX}")
    assert shown[at + 1] == f"                 fix: {reinstall(path)}"
    assert leaks("\n".join(shown + lines(facts(gate=read)))) == set()


def test_s100_23_status_passes_the_ticks_sandbox_fix_on() -> None:
    fix = reinstall(Path("/u/keys/console-key"))
    line = f"CLAUDE_AUTH: Claude Code can't authenticate on this host ({NEEDS_SANDBOX}): no session starts; fix: {fix}"
    found = report(facts(gate=status_gate(job=job(last=line))))
    assert steps(found) == [("do", f"the gate: {line.removesuffix(f'; fix: {fix}')}", fix)]


def test_s100_23_doctor_fails_a_job_naming_the_key_without_the_sandbox_never_opening_it(
    repo: Repo, tmp_path: Path
) -> None:
    agents(repo, "headless")
    home = tmp_path / "home"
    path = key_file(tmp_path)
    unsandboxed = ["uvx", "shipmill", "gate", REPO, "--refresh", KEY_FLAG, str(path)]
    auth = FakeAuth([])
    rows = auth_rows(repo, lambda: job_credential(unsandboxed, home, REPO, partial(inspect, fs=Untouched())), auth)
    assert rows == [("FAIL", f"API key file {path} ({KEY_FLAG}): {NEEDS_SANDBOX}; fix: {reinstall(path)}")]
    assert auth.asked == 0 and leaks(rows[0][1]) == set()
    # the same job with --sandbox reads the key as the gate does
    sandboxed = ["uvx", "shipmill", "gate", REPO, "--refresh", SANDBOX_FLAG, KEY_FLAG, str(path)]
    found = job_credential(sandboxed, home, REPO, inspect)
    assert found.refused is None and found.token is not None and found.token.value == KEY


# S-100-19


def flat(path: Path) -> str:
    """The file's text with every run of whitespace one space, so a wrapped phrase still matches"""
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", [*DOCS, SETUP], ids=lambda p: p.name)
def test_s100_19_the_docs_and_the_setup_skill_describe_the_api_key_choice(path: Path) -> None:
    text = flat(path)
    for fact in (
        "--anthropic-api-key <path>",
        "with mode `600`",
        "~/.config/shipmill/anthropic-api-key",
        "headless gates only",
        "never falls back to the subscription",
        "the key never goes in the plist or the repo",
        "billing settings",
        "Claude Console",
    ):
        assert fact.lower() in text.lower(), f"{path.name} doesn't say {fact!r}"


def test_s100_19_the_setup_skill_has_the_person_create_and_save_the_key_themselves() -> None:
    text = flat(SETUP)
    assert "Tell the person to create the key in the Claude Console themselves and save it" in text
    assert "Never create the key, never read the file, and never ask for the key in the chat" in text


# S-100-24


@pytest.mark.parametrize("path", [*DOCS, SETUP], ids=lambda p: p.name)
def test_s100_24_the_docs_give_the_sandbox_beside_every_key_flag_they_show(path: Path) -> None:
    text = flat(path)
    shown = [found.start() for found in re.finditer(rf"{KEY_FLAG} [<~/]", text)]  # the flag with its path
    assert shown, f"{path.name} shows no {KEY_FLAG} <path>"
    assert [text[at - 40 : at + 60] for at in shown if not text[:at].endswith(f"{SANDBOX_FLAG} ")] == []
    assert "a gate without the sandbox refuses the key file" in text.lower()
