"""The long-lived Claude token a gate's sessions authenticate with (spec 035).

`claude setup-token` prints a token for a Claude subscription. Saved to a file only the gate's
user can read, `~/.config/shipmill/claude-token` unless `--claude-token` names another, it goes
into the environment of each session the gate starts as CLAUDE_CODE_OAUTH_TOKEN, never into a
command line, a plist, a log, or the repo. Without the file the gate uses the interactive
login; a file that is there but wrong is refused (TokenRefused), never a fallback (D-14).

The checks run in order, the file's mode before its bytes are read, so a file others can read
is refused without its content ever entering the gate's memory. No message names a byte of
the file: each names the path and the rule that failed.

Spec 100 adds a third kind beside the token and the login: a Console API key in the file
`--anthropic-api-key` names (no default), read by read_key with the same order and rules. It
goes into a headless session's env as ANTHROPIC_API_KEY, with every subscription credential
and every switch that outranks the key dropped, and a refused key never falls back (D-14).
"""

import datetime as dt
import enum
import os
import re
import stat
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from shipmill.errors import ReleaseError

FLAG = "--claude-token"
DEFAULT = Path(".config") / "shipmill" / "claude-token"  # under the user's home, next to the App's key
SETUP = "claude setup-token"
PREFIX = "sk-ant-oat"  # what `claude setup-token` prints; an API key starts sk-ant-api
API_KEY = "sk-ant-api"
OAUTH = "CLAUDE_CODE_OAUTH_TOKEN"
SCRUB = "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"  # Claude Code strips its credentials from its tools' env
# Claude Code ranks both above CLAUDE_CODE_OAUTH_TOKEN, so a session with a token goes without them
OUTRANKING = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
LIFETIME = dt.timedelta(days=365)  # what a setup-token token lasts; doctor fails a file older than it
MAX_AGE = dt.timedelta(days=330)  # doctor warns this long after the file was written, before LIFETIME ends
# the fixes the gate writes after "; fix: " for a token, which status and the watch pass on:
# REJECTED_SHAPE a token's authentication failure (the preflight's, a dead session's), and
# FIX_SHAPE every CLAUDE_AUTH fix a token file brings
REJECTED_SHAPE = r"the token in (?P<path>.+) was not accepted; run claude setup-token and save it to (?P=path)"
REJECTED = re.compile(REJECTED_SHAPE)
FIX_SHAPE = re.compile(
    rf"(?:{REJECTED_SHAPE}|run claude setup-token and save the token to .+|chmod 600 .+"
    r"|chown \d+ .+, or save a new token there with claude setup-token|create .+, or drop --claude-token)"
)


KEY_FLAG = "--anthropic-api-key"
KEY_ENV = "ANTHROPIC_API_KEY"
# spec 100: a session on the key keeps no subscription credential, and nothing Claude Code ranks
# above ANTHROPIC_API_KEY: the auth token and the cloud-provider switches
KEY_DROPPED = (
    OAUTH,
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
)


class Kind(enum.StrEnum):
    TOKEN_FILE = "token-file"
    LOGIN = "login"
    API_KEY = "api-key"  # spec 100


def absolute(given: Path) -> Path:
    """A credential path a flag gave, made absolute for a launchd job, which expands no `~`:
    a symlink kept, so repointing the link switches the file the gate reads (#2560), and `..`
    kept too, since collapsing it as text after a linked folder names another file"""
    return given.expanduser().absolute()


def setup_fix(path: Path) -> str:
    """The fix for a file that holds no usable token"""
    return f"run claude setup-token and save the token to {path}"


def rejected_fix(path: Path) -> str:
    """The fix for a token Claude Code didn't accept: the preflight's and a dead session's"""
    return f"the token in {path} was not accepted; run claude setup-token and save it to {path}"


def key_fix(path: Path) -> str:
    """Spec 100: the fix for a key file that holds no usable key"""
    return f"create a Console API key and save it to {path}"


def key_rejected_fix(path: Path) -> str:
    """Spec 100: the fix for a key Claude Code didn't accept"""
    return f"the key in {path} was not accepted; {key_fix(path)}"


@dataclass(frozen=True, slots=True)
class TokenSource:
    """Where the gate looks: named when --claude-token gave the path, so a missing file is an
    error rather than the login"""

    path: Path
    named: bool = False

    @classmethod
    def of(cls, given: Path | None, home: Path) -> TokenSource:
        """--claude-token's path, made absolute, else the default under home"""
        if given is None:
            return cls(home / DEFAULT)
        return cls(absolute(given), named=True)

    @classmethod
    def of_job(cls, args: Sequence[str] | None, home: Path) -> TokenSource:
        """The gate's source as its launchd job's arguments name it; the default without a job"""
        if args is not None and FLAG in args[:-1]:
            return cls(Path(args[args.index(FLAG) + 1]), named=True)
        return cls(home / DEFAULT)


@dataclass(frozen=True, slots=True)
class Token:
    """A token read from its file; value never shows in a repr, a message, or a record"""

    path: Path
    value: str = field(repr=False)
    written: dt.datetime  # the file's last write, for doctor's age warning

    def env(self, environ: Mapping[str, str]) -> dict[str, str]:
        """A session's process env: the gate's own without the keys that outrank the token,
        with the token and the scrub that keeps it from the session's tools"""
        kept = {k: v for k, v in environ.items() if k not in OUTRANKING}
        return {**kept, OAUTH: self.value, SCRUB: "1"}


@dataclass(frozen=True, slots=True)
class KeySource:
    """Spec 100: the key file --anthropic-api-key names, made absolute; it has no default, so a
    gate has one only when the flag gave it"""

    path: Path

    @property
    def named(self) -> bool:
        return True  # only the flag names a key file

    @classmethod
    def of(cls, given: Path) -> KeySource:
        return cls(absolute(given))


def job_source(args: Sequence[str] | None, home: Path) -> TokenSource | KeySource:
    """The source the gate's launchd job names, as status and doctor read it: its
    --anthropic-api-key, a path launchd install already made absolute (S-100-9), else spec
    035's token source"""
    if args is not None and KEY_FLAG in args[:-1]:
        return KeySource(Path(args[args.index(KEY_FLAG) + 1]))
    return TokenSource.of_job(args, home)


@dataclass(frozen=True, slots=True)
class ApiKey(Token):
    """Spec 100: a Console API key read from its file. A Token in every place one is carried
    (the preflight, the pause's credential, a session start), with its own env; value never
    shows in a repr, a message, or a record"""

    def env(self, environ: Mapping[str, str]) -> dict[str, str]:
        """A headless session's process env: the gate's own without any subscription credential
        or anything that outranks the key, with the key and the scrub that keeps it from the
        session's tools"""
        kept = {k: v for k, v in environ.items() if k not in KEY_DROPPED}
        return {**kept, KEY_ENV: self.value, SCRUB: "1"}


def session_env(environ: Mapping[str, str], token: Token | None) -> dict[str, str]:
    """The env a session start, or the preflight, runs in: the gate's own, unchanged without a
    token (S-035-1)"""
    return dict(environ) if token is None else token.env(environ)


class TokenRefused(ReleaseError):
    """A token file the gate refuses: the reason names the path and the rule, never its bytes"""

    def __init__(self, path: Path, reason: str, fix: str) -> None:
        super().__init__(f"{reason}; fix: {fix}")
        self.path = path
        self.reason = reason
        self.fix = fix


class TokenFs(Protocol):
    def stat(self, path: Path) -> os.stat_result: ...
    def read(self, path: Path) -> bytes: ...


class HostFs:
    def stat(self, path: Path) -> os.stat_result:
        return os.stat(path)

    def read(self, path: Path) -> bytes:
        return path.read_bytes()


HOST = HostFs()


@dataclass(frozen=True, slots=True)
class Rules:
    """What a refusal says for one kind of file: the flag that names it, what it holds, the fix
    for a file without a usable one, and the fix for a file of another user"""

    flag: str
    holds: str
    fix: Callable[[Path], str]
    chown: str


TOKEN_RULES = Rules(FLAG, "token", setup_fix, f"save a new token there with {SETUP}")
KEY_RULES = Rules(KEY_FLAG, "key", key_fix, "save a new Console API key there")


class Missing(TokenRefused):
    """The file isn't there: a refusal when a flag named it, the login for the token's default"""


def opened(path: Path, rules: Rules, fs: TokenFs, uid: int | None) -> tuple[bytes, dt.datetime]:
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
    value = line_of(source.path, data, KEY_RULES)
    if value.startswith(PREFIX):
        reason = f"{source.path} holds a subscription token ({PREFIX}), not a Console API key"
        raise TokenRefused(source.path, reason, f"pass that file with {FLAG} instead, or {key_fix(source.path)}")
    if not value.startswith(API_KEY):
        raise TokenRefused(source.path, f"{source.path} doesn't start with {API_KEY}", key_fix(source.path))
    return ApiKey(source.path, value, written)


def line_of(path: Path, data: bytes, rules: Rules) -> str:
    """The one line in data with one trailing newline stripped, or TokenRefused naming the rule"""
    if not data.strip():
        raise TokenRefused(path, f"{path} is empty", rules.fix(path))
    if any(b > 0x7E or (b < 0x20 and b not in b"\t\n\r") for b in data):
        raise TokenRefused(path, f"{path} holds a non-ASCII or control byte", rules.fix(path))
    text = data.decode("ascii")
    if len([line for line in text.splitlines() if line.strip()]) > 1:
        raise TokenRefused(path, f"{path} holds more than one non-empty line", rules.fix(path))
    value = text.removesuffix("\n")
    if any(c.isspace() for c in value):
        raise TokenRefused(path, f"{path} has whitespace in the {rules.holds}", rules.fix(path))
    return value


def checked(path: Path, data: bytes) -> str:
    """The token in data with one trailing newline stripped, or TokenRefused naming the rule"""
    value = line_of(path, data, TOKEN_RULES)
    if not value.startswith(PREFIX):
        # never the key's own prefix: the message holds no 8 bytes of the file (S-035-7)
        api = "; it holds an API key, which goes nowhere here" if value.startswith(API_KEY) else ""
        raise TokenRefused(path, f"{path} doesn't start with {PREFIX}", f"{setup_fix(path)}{api}")
    return value


@dataclass(frozen=True, slots=True)
class Credential:
    """What the gate authenticates its sessions with: a token, a Console API key (spec 100), the
    login, or a refused file"""

    source: TokenSource | KeySource
    token: Token | None
    refused: TokenRefused | None = None

    @property
    def kind(self) -> Kind:
        if isinstance(self.source, KeySource):
            return Kind.API_KEY
        return Kind.LOGIN if self.token is None and self.refused is None else Kind.TOKEN_FILE


def inspect(source: TokenSource | KeySource, fs: TokenFs = HOST, uid: int | None = None) -> Credential:
    """read_token's or read_key's answer, a refusal kept rather than raised, for the gate,
    status, and doctor"""
    try:
        found = read_key(source, fs, uid) if isinstance(source, KeySource) else read_token(source, fs, uid)
    except TokenRefused as refused:
        return Credential(source, None, refused)
    return Credential(source, found)


def shown(path: Path, home: Path) -> str:
    """A path as status prints it: ~/... under home"""
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)
