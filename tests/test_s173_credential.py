"""S-173-7: Claude's credential is read and checked in `host.claude`, its pause kept in
`store.credential_pauses`, and the rules of both are `domain.gate`'s. `tests/fixtures/credential_pauses`
holds pauses shipmill 0.416.1 wrote and read back (its `write.py` says how). Every credential here is made
up. The whole-tick cases stay in `tests/test_gate_*.py`"""

import datetime as dt
import hashlib
import json
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import (
    AUTH_FIX,
    KEY_PREFIX,
    MISSING_FIX,
    OAUTH,
    TOKEN_PREFIX,
    ApiKey,
    ClaudeAuth,
    KeySource,
    Token,
    TokenSource,
    key_rejected_fix,
    rejected_fix,
)
from shipmill.domain.gate.credential_pause import (
    LOGIN,
    AuthProbe,
    CredentialPause,
    holding,
    limit_resets,
    newest_reset,
    writes,
)
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.usage_windows import usage_room
from shipmill.host import claude
from shipmill.store import credential_pauses as pauses

from .gate_wiring import credential as credential_of

NOW = dt.datetime(2026, 12, 25, 9, 15, tzinfo=dt.UTC)
HOUR = dt.timedelta(hours=1)
DAY = dt.timedelta(hours=24)
FILES = Path(__file__).parent / "fixtures" / "credential_pauses"
TOKEN = TOKEN_PREFIX + "01-made-up"  # built, so no line holds a credential's shape (D-94)
KEY = KEY_PREFIX + "03-made-up"
LOGGED_OUT = ClaudeAuth("claude auth status says not logged in")
ROOM = """You are currently using your subscription to power your Claude Code usage

Current session: 24% used · resets Nov 25 at 2:59am (Asia/Nicosia)
Current week (all models): 62% used · resets Nov 25 at 7:59am (Asia/Nicosia)

What's contributing to your usage?
  58%  Review the plugin
"""
Done = subprocess.CompletedProcess[str]


def file_at(path: Path, text: str, mode: int = 0o600) -> Path:
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def done(code: int, stdout: str, stderr: str = "") -> Done:
    return subprocess.CompletedProcess(["claude"], code, stdout, stderr)


# -- the file


@pytest.mark.parametrize("mode", [0o600, 0o400])
def test_s173_7_a_token_and_a_key_read_without_their_newline(tmp_path: Path, mode: int) -> None:
    token = claude.read_token(TokenSource(file_at(tmp_path / "token", TOKEN + "\n", mode)))
    key = claude.read_key(KeySource(file_at(tmp_path / "key", KEY + "\n", mode)))
    assert token is not None and token.value == TOKEN
    assert key.value == KEY and TOKEN not in repr(token) and KEY not in repr(key)


def test_s173_7_each_kind_of_file_is_refused_in_its_own_words(tmp_path: Path) -> None:
    """#2104: the key's reader shares the token's checks, not its words"""
    path = file_at(tmp_path / "credential", f"{TOKEN} x\n")
    token, key = claude.inspect(TokenSource(path)).refused, claude.inspect(KeySource(path)).refused
    assert str(token) == (
        f"{path} has whitespace in the token; fix: run claude setup-token and save the token to {path}"
    )
    assert str(key) == f"{path} has whitespace in the key; fix: create a Console API key and save it to {path}"


def test_s173_7_a_missing_default_is_the_login_and_a_named_file_never_falls_back(tmp_path: Path) -> None:
    gone = tmp_path / "gone"
    assert claude.read_token(TokenSource(gone)) is None
    for source in (TokenSource(gone, named=True), KeySource(gone)):
        refused = claude.inspect(source).refused
        assert refused is not None and f"; fix: create {gone}, or drop --" in str(refused)


def test_s173_7_a_credential_is_named_by_its_files_hash_or_login(tmp_path: Path) -> None:
    path = file_at(tmp_path / "token", TOKEN + "\n")
    assert (
        claude.credential_id(claude.read_token(TokenSource(path)))
        == hashlib.sha256(f"{TOKEN}\n".encode()).hexdigest()[:16]
    )
    assert claude.credential_id(None) == LOGIN


# -- the preflight


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (done(0, '{"loggedIn": true, "authMethod": "claude.ai"}'), None),
        (done(0, '{"loggedIn": false}'), LOGGED_OUT.problem),
        (done(1, '{"loggedIn": false}'), LOGGED_OUT.problem),
        # never the command's output: its exit code and the first line of its stderr
        (done(1, '{"token": "made-up"}', "Error: locked\nmore"), "claude auth status exited 1: Error: locked"),
        *(
            (done(0, said), "claude auth status --json printed no loggedIn true or false")
            for said in ("", "not json", "[]", '{"loggedIn": "yes"}', '{"email": "a@b"}')
        ),
    ],
)
def test_s173_7_the_login_is_read_from_claude_auth_status(answer: Done, problem: str | None) -> None:
    asked: list[list[str]] = []

    def run(cmd: list[str]) -> Done:
        asked.append(cmd)
        return answer

    assert claude.claude_auth(run, "/bin/claude").problem == problem
    assert asked == [["/bin/claude", "auth", "status", "--json"]]


def test_s173_7_claude_missing_names_the_install() -> None:
    def missing(cmd: list[str]) -> Done:
        raise FileNotFoundError(cmd[0])

    for found in (claude.claude_auth(missing), claude.claude_auth(missing, None)):
        assert found.missing and found.fix == MISSING_FIX


# -- /usage


# proves: S-089-7
def test_s173_7_usage_shows_room_only_when_every_window_is_under_100() -> None:
    assert usage_room(ROOM) is True
    for full in ("100%", "101%"):
        assert usage_room(ROOM.replace("62%", full)) is False
    for unread in ("", "Unknown command: /usage", "Current session: n/a"):
        assert usage_room(unread) is None


def test_s173_7_the_usage_probe_runs_in_the_sessions_env() -> None:
    calls: list[tuple[list[str], Mapping[str, str]]] = []

    def run(cmd: list[str], env: Mapping[str, str]) -> Done:
        calls.append((cmd, env))
        return done(0, ROOM)

    probe = claude.usage_probe({"PATH": "/bin", "ANTHROPIC_API_KEY": "outranks"}, "/opt/claude", run)
    assert probe(Token(Path("/t"), TOKEN, NOW)) is True
    ((cmd, env),) = calls
    assert cmd == ["/opt/claude", "-p", "/usage"]
    assert env[OAUTH] == TOKEN and "ANTHROPIC_API_KEY" not in env


@pytest.mark.parametrize(
    "answer",
    [
        done(1, ROOM, "error"),
        done(0, "nothing it can read"),
        subprocess.TimeoutExpired(["claude"], 60),
        FileNotFoundError("claude"),
    ],
    ids=["non-zero", "unread", "timeout", "missing"],
)
def test_s173_7_a_usage_probe_that_fails_answers_none(answer: Done | Exception) -> None:
    def run(cmd: list[str], env: Mapping[str, str]) -> Done:
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert claude.usage_probe({}, "/opt/claude", run)(None) is None
    assert claude.usage_probe({}, None, run)(None) is None  # claude isn't on PATH


# -- the pause's record


def test_s173_7_a_pause_the_last_release_wrote_reads_the_same_and_is_written_back_the_same(tmp_path: Path) -> None:
    read = []
    for path in sorted(FILES.glob("*.json")):
        found = pauses.load_pause(FILES, path.stem)
        assert found is not None
        read.append(f"{path.stem}: {found.record()} holds={found.holds} until={found.until(path.stem, DAY)}")
        pauses.save_pause(tmp_path, path.stem, found)
        assert (tmp_path / path.name).read_bytes() == path.read_bytes()
    assert len(read) == 5 and read == (FILES / "read.txt").read_text(encoding="utf-8").splitlines()


def test_s173_7_the_pauses_live_under_xdg_state_home_or_local_state(tmp_path: Path) -> None:
    assert pauses.pauses_dir({"XDG_STATE_HOME": "/x/state"}, tmp_path) == Path("/x/state/shipmill/claude")
    for unset in ({}, {"XDG_STATE_HOME": ""}):
        assert pauses.pauses_dir(unset, tmp_path) == tmp_path / ".local" / "state" / "shipmill" / "claude"
    with pytest.raises(ShipmillError, match="absolute"):
        pauses.pauses_dir({"XDG_STATE_HOME": "state"}, tmp_path)


@pytest.mark.parametrize("changed", [{"cause": "dead"}, {"session": 7}, {"at": "2026-12-25T09:15:00"}, {"extra": 1}])
def test_s173_7_a_pause_file_shipmill_doesnt_write_is_refused(tmp_path: Path, changed: dict[str, object]) -> None:
    record = {"cause": "auth", "session": "s", "at": NOW.isoformat(), **changed}
    pauses.pause_path(tmp_path, LOGIN).write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ShipmillError, match="malformed"):
        pauses.load_pause(tmp_path, LOGIN)


# proves: S-089-5
def test_s173_7_a_credentials_name_never_leaves_the_folder(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="16 hex digits"):
        pauses.pause_path(tmp_path, "../../escaped")


# -- when an end writes one


def test_s173_7_resets_at_is_the_rejected_limits_not_a_later_windows_warning() -> None:
    def event(status: str, at: dt.datetime) -> dict[str, object]:
        return {"type": "rate_limit_event", "rate_limit_info": {"status": status, "resetsAt": at.timestamp()}}

    assert newest_reset(limit_resets([event("allowed_warning", NOW + HOUR), event("rejected", NOW)])) == NOW
    assert newest_reset(limit_resets([event("allowed", NOW), event("allowed_warning", NOW + HOUR)])) == NOW + HOUR
    assert newest_reset(limit_resets([{"type": "result", "is_error": False}])) is None
    with pytest.raises(ValueError, match="resetsAt must be a number"):
        limit_resets([{"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": "soon"}}])


# proves: S-089-5
@pytest.mark.parametrize(
    ("held", "end", "written"),
    [
        (End.LIMIT, End.AUTH, True),  # the one end that replaces a pause that holds
        (End.LIMIT, End.LIMIT, False),
        (End.AUTH, End.LIMIT, False),
        (End.AUTH, End.AUTH, False),
    ],
)
def test_s173_7_an_end_replaces_only_a_limit_pause_with_an_auth_one(held: End, end: End, written: bool) -> None:
    found = CredentialPause(held, "other", NOW)
    assert writes(found, "mine", end) is written
    assert writes(None, "mine", end) and writes(found.lifting(NOW), "mine", end)
    assert not writes(found, "other", end) and not writes(found.lifting(NOW), "other", end)


# proves: S-089-5
def test_s173_7_an_end_is_noted_once_and_a_dry_run_writes_nothing(tmp_path: Path) -> None:
    def note(end: End, dry_run: bool) -> CredentialPause | None:
        return pauses.note_pause(tmp_path, LOGIN, "mine", end, lambda: NOW + HOUR, lambda: NOW, dry_run)

    wanted = CredentialPause(End.LIMIT, "mine", NOW, NOW + HOUR)
    assert note(End.LIMIT, True) == wanted and not list(tmp_path.iterdir())
    assert note(End.LIMIT, False) == wanted == pauses.load_pause(tmp_path, LOGIN)
    assert note(End.AUTH, False) is None  # the same session again
    pauses.pause_path(tmp_path, LOGIN).unlink()
    assert note(End.AUTH, False) == CredentialPause(End.AUTH, "mine", NOW)  # no reset for a refused credential


# -- when it lifts


def never(token: Token | None) -> bool | None:
    raise AssertionError("no probe is asked")


def answering(room: bool | None) -> Callable[[Token | None], bool | None]:
    return lambda token: room


def login(found: ClaudeAuth) -> AuthProbe:
    return lambda token: found


A_TOKEN = Token(Path("/t"), TOKEN, NOW)
A_KEY = ApiKey(Path("/k"), KEY, NOW)
LIMIT = CredentialPause(End.LIMIT, "s0", NOW, NOW + HOUR)
AUTH = CredentialPause(End.AUTH, "s0", NOW)
STOPPED = "stopped session s0; no session starts until"


# proves: S-089-7, S-089-8
@pytest.mark.parametrize(
    ("room", "after", "said"),
    [
        (True, 0 * HOUR, None),
        (False, 2 * HOUR, f"limit: a usage limit {STOPPED} /usage shows room; /usage shows a window full"),
        (None, 0 * HOUR, f"limit: a usage limit {STOPPED} 2026-12-25T10:15+00:00; /usage can't be read"),
        (None, HOUR, None),
    ],
)
def test_s173_7_a_limit_lifts_on_room_or_by_the_clock_when_usage_is_unread(
    room: bool | None, after: dt.timedelta, said: str | None
) -> None:
    assert holding(LIMIT, "a" * 16, A_TOKEN, None, answering(room), DAY, NOW + after) == said


# proves: S-089-8
def test_s173_7_a_limit_without_a_reset_or_a_probe_lifts_after_retry_hours() -> None:
    found = CredentialPause(End.LIMIT, "s0", NOW)
    held = f"limit: a usage limit {STOPPED} 2026-12-26T09:15+00:00"
    assert holding(found, LOGIN, None, None, None, DAY, NOW + DAY - HOUR) == held
    assert holding(found, LOGIN, None, None, None, DAY, NOW + DAY) is None


def test_s173_7_a_keys_limit_runs_no_probe() -> None:
    held = f"limit: a usage limit or the API credit {STOPPED} 2026-12-25T10:15+00:00"
    assert holding(LIMIT, "a" * 16, A_KEY, None, never, DAY, NOW) == held
    assert holding(LIMIT, "a" * 16, A_KEY, None, never, DAY, NOW + HOUR) is None


# proves: S-089-7, S-089-9
@pytest.mark.parametrize(
    ("credential", "token", "until", "fix"),
    [
        (LOGIN, None, "claude auth status reports a login", AUTH_FIX),
        ("a" * 16, A_TOKEN, "the token changes", rejected_fix(A_TOKEN.path)),
        ("a" * 16, A_KEY, "the key changes", key_rejected_fix(A_KEY.path)),
    ],
    ids=["login", "token", "key"],
)
def test_s173_7_an_auth_pause_holds_until_its_credential_changes(
    credential: str, token: Token | None, until: str, fix: str
) -> None:
    said = f"auth: a refused credential {STOPPED} {until}; fix: {fix}"
    assert holding(AUTH, credential, token, login(LOGGED_OUT), never, DAY, NOW + 9 * DAY) == said
    lifted = holding(AUTH, credential, token, login(ClaudeAuth(None)), never, DAY, NOW)
    assert lifted == (None if token is None else said)  # only the login's pause asks claude auth status


def test_s173_7_a_lifted_pause_is_kept_marked_and_a_dry_run_marks_nothing(tmp_path: Path) -> None:
    def held(dry_run: bool, noted: CredentialPause | None = None) -> str | None:
        at = NOW + 2 * HOUR
        return pauses.held_pause(tmp_path, LOGIN, noted, None, None, None, DAY, at, dry_run)

    assert held(False) is None  # no pause on record
    pauses.save_pause(tmp_path, LOGIN, LIMIT)
    assert held(True) is None and pauses.load_pause(tmp_path, LOGIN) == LIMIT
    assert held(False) is None and pauses.load_pause(tmp_path, LOGIN) == LIMIT.lifting(NOW + 2 * HOUR)
    assert held(True, AUTH) is not None  # the pause a dry run would write holds it


# -- the gate command's own default


def test_s173_7_the_gate_command_reads_the_default_token_file_under_the_home_it_is_given(tmp_path: Path) -> None:
    home, elsewhere = tmp_path / "home", tmp_path / "elsewhere"
    default = home / ".config" / "shipmill" / "claude-token"
    default.parent.mkdir(parents=True)
    file_at(default, TOKEN)
    found = credential_of(None, home)
    assert found.source == TokenSource(default) and found.token is not None and found.token.value == TOKEN
    assert credential_of(None, elsewhere).token is None  # no file there: the host's login
