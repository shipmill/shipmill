"""S-173-37: what the old gate's whole-tick tests held of a refused credential file, a session's env and
the preflight's verdict, straight on `host.claude`, `domain.gate.credential` and the store. Every
credential here is made up and built, so no line holds a credential's shape (D-94)"""

import datetime as dt
import json
import os
import subprocess
from collections.abc import Mapping
from pathlib import Path

import pytest

from shipmill.domain.gate.credential import (
    KEY_ENV,
    KEY_PREFIX,
    OAUTH,
    SCRUB,
    TOKEN_PREFIX,
    ApiKey,
    ClaudeAuth,
    KeySource,
    Token,
    TokenRefused,
    TokenSource,
    key_fix,
    key_rejected_fix,
    rejected_fix,
    setup_fix,
)
from shipmill.domain.gate.credential_pause import LOGIN, CredentialPause
from shipmill.domain.gate.gate_records import End
from shipmill.host import claude
from shipmill.store import credential_pauses as pauses
from shipmill.store.session_waits import load_waiting, note_login

NOW = dt.datetime(2026, 12, 28, 9, 0, tzinfo=dt.UTC)
TOKEN = TOKEN_PREFIX + "01-Q7zX9wKp3Lm5Nr8Tv2"
KEY = KEY_PREFIX + "03-R4tY7uIo2Pa5Sd8Fg1"
INHERITED = {
    "PATH": "/bin",
    KEY_ENV: "an-inherited-key",
    OAUTH: "an-inherited-token",
    "ANTHROPIC_AUTH_TOKEN": "an-inherited-bearer",
    "CLAUDE_CODE_USE_BEDROCK": "1",
    "CLAUDE_CODE_USE_VERTEX": "1",
    "CLAUDE_CODE_USE_FOUNDRY": "1",
}
A_TOKEN = Token(Path("/keys/token"), TOKEN, NOW)
A_KEY = ApiKey(Path("/keys/key"), KEY, NOW)


def file_at(folder: Path, data: bytes, mode: int = 0o600) -> Path:
    path = folder / "credential"
    path.write_bytes(data)
    path.chmod(mode)
    return path


def refusal(source: TokenSource | KeySource, uid: int | None = None) -> TokenRefused:
    found = claude.inspect(source, uid=uid)
    assert found.token is None and found.refused is not None  # refused, never the login (D-14)
    return found.refused


def shows(text: str, secret: str, spared: int) -> set[str]:
    """The secret's 8-character pieces past its first `spared` characters that text shows"""
    return {p for i in range(max(spared - 7, 0), len(secret) - 7) if (p := secret[i : i + 8]) in text}


# -- the file's bytes


# proves: S-100-5
@pytest.mark.parametrize(
    ("data", "rule"),
    [
        (b"", "is empty"),
        (b"\n \n", "is empty"),
        (f"{KEY}\n{KEY_PREFIX}03-Bb8Cc7Dd6Ee5Ff4Gg\n".encode(), "holds more than one non-empty line"),
        (f"{KEY_PREFIX}03-Xx1Yy2 Zz3Ww4Vv5Uu6Tt\n".encode(), "has whitespace in the key"),
        (f"{KEY_PREFIX}03-Ää9Öö8Üü7Ss6Tt5Rr\n".encode(), "holds a non-ASCII or control byte"),
        (b"pk-test-1234567890-abcdefghijklmnop\n", f"doesn't start with {KEY_PREFIX}"),
        (f"{KEY}\n\n".encode(), "has whitespace in the key"),  # one trailing newline stripped, no more
    ],
    ids=["empty", "blank", "two lines", "whitespace", "non-ASCII", "another service's", "two trailing newlines"],
)
def test_s173_37_a_malformed_key_is_refused_by_its_rule_showing_none_of_it(
    tmp_path: Path, data: bytes, rule: str
) -> None:
    path = file_at(tmp_path, data)
    found = refusal(KeySource(path))
    assert (found.path, found.reason, found.fix) == (path, f"{path} {rule}", key_fix(path))
    secret = data.decode("utf-8").replace("\n", "")
    assert shows(f"{found}{found!r}", secret, spared=13) == set()


# proves: S-035-6, S-035-7
@pytest.mark.parametrize(
    ("data", "rule"),
    [
        (b"", "is empty"),
        (b"\n", "is empty"),
        (b"   \n\t\n", "is empty"),
        (f"{TOKEN}\n{TOKEN_PREFIX}01-Bb8Cc7Dd6Ee5Ff4\n".encode(), "holds more than one non-empty line"),
        (f"{TOKEN_PREFIX}01-Xx1Yy2 Zz3Ww4Vv5Uu6\n".encode(), "has whitespace in the token"),
        (f"{TOKEN_PREFIX}01-Ää9Öö8Üü7Ss6Tt5\n".encode(), "holds a non-ASCII or control byte"),
        (b"another-services-made-up-value", f"doesn't start with {TOKEN_PREFIX}"),
        (f"{KEY}\n".encode(), f"doesn't start with {TOKEN_PREFIX}"),
    ],
    ids=["empty", "newline", "blank", "two lines", "whitespace", "non-ASCII", "another service's", "an API key"],
)
def test_s173_37_a_malformed_token_is_refused_by_its_rule_showing_none_of_it(
    tmp_path: Path, data: bytes, rule: str
) -> None:
    path = file_at(tmp_path, data)
    found = refusal(TokenSource(path))
    assert (found.path, found.reason) == (path, f"{path} {rule}")
    assert found.fix is not None and found.fix.startswith(setup_fix(path))
    assert shows(str(found), data.decode("utf-8").replace("\n", ""), spared=0) == set()


# -- the file itself


# proves: S-035-8, S-100-6
@pytest.mark.parametrize("kind", [TokenSource, KeySource])
def test_s173_37_a_folder_or_another_users_credential_is_refused_naming_it(
    tmp_path: Path, kind: type[TokenSource] | type[KeySource]
) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    assert refusal(kind(folder)).reason == f"{folder} is not a regular file"
    path, other = file_at(tmp_path, f"{TOKEN if kind is TokenSource else KEY}\n".encode()), os.getuid() + 1
    found = refusal(kind(path), uid=other)
    assert found.reason == f"{path} is owned by uid {os.getuid()}, not the gate's user (uid {other})"
    assert found.fix is not None and found.fix.startswith(f"chown {other} {path}, or ")


# proves: S-035-8
@pytest.mark.skipif(os.getuid() == 0, reason="root reads a file of any mode")
@pytest.mark.parametrize("mode", [0o200, 0o000])
def test_s173_37_a_credential_its_owner_cant_read_is_refused_rather_than_crashing(tmp_path: Path, mode: int) -> None:
    path = file_at(tmp_path, f"{TOKEN}\n".encode(), mode)
    found = refusal(TokenSource(path))
    assert found.reason.startswith(f"{path} can't be read (") and found.fix == f"chmod 600 {path}"


# -- a session's env


# proves: S-100-1
def test_s173_37_a_keys_env_keeps_no_inherited_credential_or_cloud_switch() -> None:
    assert A_KEY.env(INHERITED) == {"PATH": "/bin", KEY_ENV: KEY, SCRUB: "1"}


# proves: S-035-18
def test_s173_37_a_tokens_env_keeps_nothing_that_outranks_it() -> None:
    env = A_TOKEN.env(INHERITED)
    assert (env[OAUTH], env[SCRUB], env["PATH"]) == (TOKEN, "1", "/bin")
    assert KEY_ENV not in env and "ANTHROPIC_AUTH_TOKEN" not in env


# -- the preflight


def asked_with(credential: Token, reply: str) -> tuple[ClaudeAuth, list[str], dict[str, str]]:
    """The preflight's verdict on Claude's reply, the command it ran and the env it ran it in"""
    runs: list[tuple[list[str], dict[str, str]]] = []

    def run_in(cmd: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
        runs.append((cmd, dict(env)))
        return subprocess.CompletedProcess(cmd, 0, reply, "")

    def never(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise AssertionError("with a credential file the preflight never runs in the gate's own env")

    found = claude.preflight_auth(INHERITED, "/bin/claude", never, run_in)(credential)
    [(cmd, env)] = runs
    return found, cmd, env


# proves: S-035-12, S-100-11
@pytest.mark.parametrize(
    ("credential", "method", "fix", "holder"),
    [
        (A_TOKEN, "oauth_token", rejected_fix(A_TOKEN.path), "the token"),
        (A_KEY, "api_key", key_rejected_fix(A_KEY.path), "the API key"),
    ],
    ids=["token", "key"],
)
def test_s173_37_the_preflight_runs_on_the_credential_and_refuses_a_reply_not_on_it(
    credential: Token, method: str, fix: str, holder: str
) -> None:
    for reply in ({"loggedIn": True, "authMethod": method}, {"loggedIn": True}):
        found, cmd, env = asked_with(credential, json.dumps(reply))
        assert found.ok and found.token == credential.path
        assert cmd == ["/bin/claude", "auth", "status", "--json"] and env == credential.env(INHERITED)
    others = {"oauth_token", "api_key", "claude.ai"} - {method}
    for other in others:
        found, _, _ = asked_with(credential, json.dumps({"loggedIn": True, "authMethod": other}))
        assert found.problem == f"claude auth status names auth method {other!r}, not {holder}" and found.fix == fix
    found, _, _ = asked_with(credential, json.dumps({"loggedIn": False, "authMethod": "none"}))
    assert found.problem == "claude auth status says not logged in" and found.fix == fix


def test_s173_37_the_ticks_record_carries_the_preflights_problem_and_fix() -> None:
    assert ClaudeAuth(None).record() == {"ok": True, "problem": None, "fix": None}
    lost = ClaudeAuth("claude auth status says not logged in")
    assert lost.record() == {"ok": False, "problem": lost.problem, "fix": "claude auth login"}


def test_s173_37_a_lost_login_is_one_episode_until_a_tick_passes(tmp_path: Path) -> None:
    path, later = tmp_path / "claude-auth.json", NOW + dt.timedelta(minutes=5)
    note_login(path, False, NOW, True)
    assert not path.exists()  # a dry run writes nothing
    note_login(path, False, NOW, False)
    note_login(path, False, later, False)
    assert [wait.since for wait in load_waiting(path).values()] == [NOW]
    note_login(path, True, later, True)
    assert path.exists()
    note_login(path, True, later, False)
    assert not path.exists()


# -- its pause


# proves: S-100-14
def test_s173_37_a_pause_is_the_one_credentials_it_names(tmp_path: Path) -> None:
    mine, other = "a" * 16, "b" * 16
    pauses.save_pause(tmp_path, LOGIN, CredentialPause(End.AUTH, "s0", NOW))
    pauses.save_pause(tmp_path, other, CredentialPause(End.AUTH, "s1", NOW))
    assert pauses.load_pause(tmp_path, mine) is None
    pauses.save_pause(tmp_path, mine, CredentialPause(End.LIMIT, "s2", NOW))
    found = {name: pauses.load_pause(tmp_path, name) for name in (LOGIN, other, mine)}
    assert {name: pause.session for name, pause in found.items() if pause} == {LOGIN: "s0", other: "s1", mine: "s2"}
