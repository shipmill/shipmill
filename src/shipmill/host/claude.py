"""Claude Code on this host: the file its credential is read from (specs 035 and 100), whether it can
authenticate (#500), and what `/usage` says (spec 089). The types and rules are `domain.gate.credential`'s
and `domain.gate.usage_windows`'s.

The file's checks run in order, its mode before its bytes are read, so a file others can read is refused
without its content ever entering the gate's memory.

`claude auth status --json` prints a JSON object whose boolean `loggedIn` says whether a login is stored.
The preflight fails when it is false, when the command exits non-zero, when its output has no boolean
`loggedIn`, and when claude isn't on PATH. It never prints the command's output: only its exit code and the
first line of its stderr, cut short. With a credential file the command runs in the env a session gets and
must also name that credential as its `authMethod` when it names one"""

import datetime as dt
import hashlib
import json
import os
import stat
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Protocol

from shipmill.domain.gate.credential import (
    KEY_RULES,
    TOKEN_DEFAULT,
    TOKEN_RULES,
    ApiKey,
    ClaudeAuth,
    Credential,
    FileRules,
    KeySource,
    Token,
    TokenRefused,
    TokenSource,
    checked,
    key_checked,
    key_rejected_fix,
    session_env,
)
from shipmill.domain.gate.credential_pause import LOGIN, LimitReset, UsageProbe
from shipmill.domain.gate.usage_windows import usage_room

COMMAND = ["claude", "auth", "status", "--json"]
MISSING = "claude isn't on PATH"
TOKEN_METHOD = "oauth_token"  # the authMethod `claude auth status --json` names for CLAUDE_CODE_OAUTH_TOKEN
KEY_METHOD = "api_key"  # the authMethod it names for ANTHROPIC_API_KEY (spec 100)
USAGE = ("-p", "/usage")

AuthRunner = Callable[[list[str]], subprocess.CompletedProcess[str]]  # the command -> its result
EnvAuthRunner = Callable[[list[str], Mapping[str, str]], subprocess.CompletedProcess[str]]  # with its env


def absolute(given: Path) -> Path:
    """A credential path a flag gave, made absolute for a launchd job, which expands no `~`:
    a symlink kept, so repointing the link switches the file the gate reads (#2560), and `..`
    kept too, since collapsing it as text after a linked folder names another file"""
    return given.expanduser().absolute()


def token_source(given: Path | None, home: Path) -> TokenSource:
    """--claude-token's path, made absolute, else the default under home"""
    return TokenSource(home / TOKEN_DEFAULT) if given is None else TokenSource(absolute(given), named=True)


def key_source(given: Path) -> KeySource:
    """--anthropic-api-key's path, made absolute"""
    return KeySource(absolute(given))


class TokenFs(Protocol):
    def stat(self, path: Path) -> os.stat_result: ...
    def read(self, path: Path) -> bytes: ...


class HostFs:
    def stat(self, path: Path) -> os.stat_result:
        return os.stat(path)

    def read(self, path: Path) -> bytes:
        return path.read_bytes()


HOST = HostFs()


class Missing(TokenRefused):
    """The file isn't there: a refusal when a flag named it, the login for the token's default"""


def opened(path: Path, rules: FileRules, fs: TokenFs, uid: int | None) -> tuple[bytes, dt.datetime]:
    """The file's bytes and last write, or TokenRefused (Missing when it isn't there). Its kind,
    owner, and mode are checked before it is opened (spec 035's order)"""
    try:
        found = fs.stat(path)
    except FileNotFoundError:
        raise Missing(
            path, f"{path}, named by {rules.flag}, doesn't exist", f"create {path}, or drop {rules.flag}"
        ) from None
    except OSError as exc:
        raise TokenRefused(path, f"{path} can't be read ({exc.strerror})", rules.fix(path)) from None
    if not stat.S_ISREG(found.st_mode):
        raise TokenRefused(path, f"{path} is not a regular file", rules.fix(path))
    user = os.getuid() if uid is None else uid
    if found.st_uid != user:
        reason = f"{path} is owned by uid {found.st_uid}, not the gate's user (uid {user})"
        raise TokenRefused(path, reason, f"chown {user} {path}, or {rules.chown}")
    if found.st_mode & 0o077:
        mode = stat.S_IMODE(found.st_mode)
        raise TokenRefused(path, f"{path} has mode {mode:03o}, which group or others can read", f"chmod 600 {path}")
    written = dt.datetime.fromtimestamp(found.st_mtime, tz=dt.UTC)
    try:
        data = fs.read(path)
    except OSError as exc:  # mode 200 or 000 passes the mode check, yet the gate's user can't read it
        raise TokenRefused(path, f"{path} can't be read ({exc.strerror})", f"chmod 600 {path}") from None
    return data, written


def read_token(source: TokenSource, fs: TokenFs = HOST, uid: int | None = None) -> Token | None:
    """The token, None when the default file isn't there (the login), or TokenRefused. The
    checks run in spec 035's order; the file is opened only once its kind, owner, and mode
    passed. uid is the gate's user, os.getuid() when None"""
    try:
        data, written = opened(source.path, TOKEN_RULES, fs, uid)
    except Missing:
        if source.named:
            raise
        return None
    return Token(source.path, checked(source.path, data), written)


def read_key(source: KeySource, fs: TokenFs = HOST, uid: int | None = None) -> ApiKey:
    """Spec 100: the Console API key in the file, or TokenRefused naming the path and the rule.
    The same order and rules as read_token's; a missing file is refused, never the token file
    or the login (D-14). uid is the gate's user, os.getuid() when None"""
    data, written = opened(source.path, KEY_RULES, fs, uid)
    return ApiKey(source.path, key_checked(source.path, data), written)


def inspect(source: TokenSource | KeySource, fs: TokenFs = HOST, uid: int | None = None) -> Credential:
    """read_token's or read_key's answer, a refusal kept rather than raised, for the gate,
    status, and doctor"""
    try:
        found = read_key(source, fs, uid) if isinstance(source, KeySource) else read_token(source, fs, uid)
    except TokenRefused as refused:
        return Credential(source, None, refused)
    return Credential(source, found)


def credential_id(token: Token | None) -> str:
    """The credential a gate's sessions run with, as its pause is named: `login` without a
    token file, else the first 16 hex digits of the SHA-256 of the file's content, read again
    here, so replacing the file's content names another credential (S-089-5, S-089-9)"""
    if token is None:
        return LOGIN
    return hashlib.sha256(token.path.read_bytes()).hexdigest()[:16]


def parse_auth(proc: subprocess.CompletedProcess[str]) -> ClaudeAuth:
    """The verdict from `claude auth status --json`'s exit code and output"""
    try:
        found = json.loads(proc.stdout) if proc.stdout.strip() else None
    except json.JSONDecodeError:
        found = None
    logged_in = found.get("loggedIn") if isinstance(found, dict) else None
    if logged_in is False:
        return ClaudeAuth("claude auth status says not logged in")
    if proc.returncode != 0:
        lines = proc.stderr.strip().splitlines()
        said = f": {lines[0][:200]}" if lines else ""
        return ClaudeAuth(f"claude auth status exited {proc.returncode}{said}")
    if logged_in is not True:
        return ClaudeAuth("claude auth status --json printed no loggedIn true or false")
    return ClaudeAuth(None)


def parse_token_auth(proc: subprocess.CompletedProcess[str], token: Path) -> ClaudeAuth:
    """parse_auth's verdict for a run with the token in its env: a pass must also name the
    environment token when its JSON names an auth method, not the stored login"""
    found = parse_auth(proc)
    if not found.ok:
        return ClaudeAuth(found.problem, token=token)
    reply = json.loads(proc.stdout)
    method = reply.get("authMethod")
    if method is not None and method != TOKEN_METHOD:
        shown = method[:40] if isinstance(method, str) else type(method).__name__
        return ClaudeAuth(f"claude auth status names auth method {shown!r}, not the token", token=token)
    return ClaudeAuth(None, token=token)


def parse_key_auth(proc: subprocess.CompletedProcess[str], key: Path) -> ClaudeAuth:
    """Spec 100: parse_auth's verdict for a run with the key in its env: a pass must also name
    the API key when its JSON names an auth method; every failure's fix names the key file"""
    remedy = key_rejected_fix(key)
    found = parse_auth(proc)
    if not found.ok:
        return ClaudeAuth(found.problem, token=key, remedy=remedy)
    method = json.loads(proc.stdout).get("authMethod")
    if method is not None and method != KEY_METHOD:
        shown = method[:40] if isinstance(method, str) else type(method).__name__
        return ClaudeAuth(f"claude auth status names auth method {shown!r}, not the API key", token=key, remedy=remedy)
    return ClaudeAuth(None, token=key, remedy=remedy)


def run_auth(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=60)


def run_auth_in(cmd: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=60, env=dict(env))


def claude_auth(run: AuthRunner = run_auth, program: str | None = "claude") -> ClaudeAuth:
    """The preflight: `claude auth status --json`, read by parse_auth; program is claude's path
    on the PATH a session gets, None when it isn't there"""
    if program is None:
        return ClaudeAuth(MISSING, missing=True)
    try:
        proc = run([program, *COMMAND[1:]])
    except FileNotFoundError:
        return ClaudeAuth(MISSING, missing=True)
    except subprocess.TimeoutExpired:
        return ClaudeAuth("claude auth status didn't answer in 60 s")
    return parse_auth(proc)


def token_auth(
    token: Token,
    run: EnvAuthRunner = run_auth_in,
    program: str | None = "claude",
    environ: Mapping[str, str] = os.environ,
) -> ClaudeAuth:
    """Spec 035's preflight with a token file: `claude auth status --json` in the env a session
    gets (the token in, ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN out), read by parse_token_auth"""
    if program is None:
        return ClaudeAuth(MISSING, missing=True, token=token.path)
    try:
        proc = run([program, *COMMAND[1:]], session_env(environ, token))
    except FileNotFoundError:
        return ClaudeAuth(MISSING, missing=True, token=token.path)
    except subprocess.TimeoutExpired:
        return ClaudeAuth("claude auth status didn't answer in 60 s", token=token.path)
    return parse_token_auth(proc, token.path)


def key_auth(
    key: ApiKey,
    run: EnvAuthRunner = run_auth_in,
    program: str | None = "claude",
    environ: Mapping[str, str] = os.environ,
) -> ClaudeAuth:
    """Spec 100's preflight with a key file: `claude auth status --json` in the env a headless
    session gets (the key in, every subscription credential out), read by parse_key_auth"""
    if program is None:
        return ClaudeAuth(MISSING, missing=True, token=key.path)
    try:
        proc = run([program, *COMMAND[1:]], session_env(environ, key))
    except FileNotFoundError:
        return ClaudeAuth(MISSING, missing=True, token=key.path)
    except subprocess.TimeoutExpired:
        return ClaudeAuth("claude auth status didn't answer in 60 s", token=key.path, remedy=key_rejected_fix(key.path))
    return parse_key_auth(proc, key.path)


def preflight_auth(
    environ: Mapping[str, str],
    program: str | None,
    run: AuthRunner = run_auth,
    run_in: EnvAuthRunner = run_auth_in,
) -> Callable[[Token | None], ClaudeAuth]:
    """The preflight the gate and doctor ask with the credential they read: #500's without a
    token, spec 035's with one, spec 100's with a key"""

    def ask(token: Token | None) -> ClaudeAuth:
        if token is None:
            return claude_auth(run, program)
        if isinstance(token, ApiKey):
            return key_auth(token, run_in, program, environ)
        return token_auth(token, run_in, program, environ)

    return ask


def usage_text(
    environ: Mapping[str, str], program: str, token: Token | None, run: EnvAuthRunner = run_auth_in
) -> str | None:
    """`claude -p "/usage"`'s output in the env a session gets; None when claude is gone by the
    time it runs, doesn't answer in 60 s, or exits non-zero"""
    try:
        proc = run([program, *USAGE], session_env(environ, token))
    except FileNotFoundError, subprocess.TimeoutExpired:
        return None
    return proc.stdout if proc.returncode == 0 else None


def usage_probe(environ: Mapping[str, str], program: str | None, run: EnvAuthRunner = run_auth_in) -> UsageProbe:
    """Spec 089 (S-089-7): `claude -p "/usage"` in the env a session gets, so with a token file
    its token as CLAUDE_CODE_OAUTH_TOKEN and never the host login; program is claude's path on
    the PATH a session gets. None, the probe failed or its output can't be read, when claude
    is missing, doesn't answer in 60 s, or exits non-zero (S-089-8). Its output is never shown"""

    def probe(token: Token | None) -> bool | None:
        if program is None:
            return None
        text = usage_text(environ, program, token, run)
        return None if text is None else usage_room(text)

    return probe


def limit_resets(events: Sequence[Mapping[str, object]]) -> tuple[LimitReset, ...]:
    """Each `resetsAt` the `rate_limit_event`s of a session's stream-json carry, epoch seconds in their
    rate_limit_info, as a time, in their order"""
    found: list[LimitReset] = []
    for event in events:
        info = event.get("rate_limit_info")
        if event.get("type") != "rate_limit_event" or not isinstance(info, dict) or "resetsAt" not in info:
            continue
        resets = info["resetsAt"]
        if isinstance(resets, bool) or not isinstance(resets, int | float):
            raise ValueError(f"a rate_limit_event's resetsAt must be a number, got {resets!r}")
        found.append(LimitReset(dt.datetime.fromtimestamp(resets, tz=dt.UTC), info.get("status") == "rejected"))
    return tuple(found)
