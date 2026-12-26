"""What a gate's sessions authenticate with (specs 035 and 100), as types and rules: the token a Claude
subscription's `claude setup-token` prints, a Console API key, or the host's login; which file holds it,
what a file's bytes must be, and the environment a session gets it in. `host.claude` reads the file and
asks Claude Code.

A token goes into a session's environment as CLAUDE_CODE_OAUTH_TOKEN and a key as ANTHROPIC_API_KEY,
never into a command line, a plist, a log, or the repo. A file that is there but wrong is refused
(TokenRefused), never a fallback (D-14). No message names a byte of the file: each names the path and
the rule that failed."""

import datetime as dt
import enum
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.domain.errors import ShipmillError

TOKEN_FLAG = "--claude-token"
TOKEN_DEFAULT = Path(".config") / "shipmill" / "claude-token"  # under the user's home, next to the App's key
SETUP = "claude setup-token"
TOKEN_PREFIX = "sk-ant-oat"  # what `claude setup-token` prints; an API key starts sk-ant-api
KEY_PREFIX = "sk-ant-api"
OAUTH = "CLAUDE_CODE_OAUTH_TOKEN"
SCRUB = "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"  # Claude Code strips its credentials from its tools' env
# Claude Code ranks both above CLAUDE_CODE_OAUTH_TOKEN, so a session with a token goes without them
OUTRANKING = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
LIFETIME = dt.timedelta(days=365)  # what a setup-token token lasts; doctor fails a file older than it
MAX_AGE = dt.timedelta(days=330)  # doctor warns this long after the file was written, before LIFETIME ends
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
AUTH_FIX = "claude auth login"
# with claude missing, logging in can't help: the gate's PATH needs it (launchd builds that PATH)
MISSING_FIX = "install claude, then rerun shipmill launchd"
HEADLESS_ONLY = "an API key file bills headless sessions only"
HEADLESS_ONLY_FIX = f'set [agents] mode = "headless", or drop {KEY_FLAG}'


class CredentialKind(enum.StrEnum):
    TOKEN_FILE = "token-file"
    LOGIN = "login"
    API_KEY = "api-key"  # spec 100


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
    def of_job(cls, args: Sequence[str] | None, home: Path) -> TokenSource:
        """The gate's source as its launchd job's arguments name it; the default without a job"""
        if args is not None and TOKEN_FLAG in args[:-1]:
            return cls(Path(args[args.index(TOKEN_FLAG) + 1]), named=True)
        return cls(home / TOKEN_DEFAULT)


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


class TokenRefused(ShipmillError):
    """A token file the gate refuses: the reason names the path and the rule, never its bytes"""

    def __init__(self, path: Path, reason: str, fix: str) -> None:
        super().__init__(f"{reason}; fix: {fix}")
        self.path = path
        self.reason = reason
        self.fix = fix


@dataclass(frozen=True, slots=True)
class FileRules:
    """What a refusal says for one kind of file: the flag that names it, what it holds, the fix
    for a file without a usable one, and the fix for a file of another user"""

    flag: str
    holds: str
    fix: Callable[[Path], str]
    chown: str


TOKEN_RULES = FileRules(TOKEN_FLAG, "token", setup_fix, f"save a new token there with {SETUP}")
KEY_RULES = FileRules(KEY_FLAG, "key", key_fix, "save a new Console API key there")


def line_of(path: Path, data: bytes, rules: FileRules) -> str:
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
    if not value.startswith(TOKEN_PREFIX):
        # never the key's own prefix: the message holds no 8 bytes of the file (S-035-7)
        api = "; it holds an API key, which goes nowhere here" if value.startswith(KEY_PREFIX) else ""
        raise TokenRefused(path, f"{path} doesn't start with {TOKEN_PREFIX}", f"{setup_fix(path)}{api}")
    return value


def key_checked(path: Path, data: bytes) -> str:
    """Spec 100: the key in data with one trailing newline stripped, or TokenRefused naming the rule"""
    value = line_of(path, data, KEY_RULES)
    if value.startswith(TOKEN_PREFIX):
        reason = f"{path} holds a subscription token ({TOKEN_PREFIX}), not a Console API key"
        raise TokenRefused(path, reason, f"pass that file with {TOKEN_FLAG} instead, or {key_fix(path)}")
    if not value.startswith(KEY_PREFIX):
        raise TokenRefused(path, f"{path} doesn't start with {KEY_PREFIX}", key_fix(path))
    return value


@dataclass(frozen=True, slots=True)
class Credential:
    """What the gate authenticates its sessions with: a token, a Console API key (spec 100), the
    login, or a refused file"""

    source: TokenSource | KeySource
    token: Token | None
    refused: TokenRefused | None = None

    @property
    def kind(self) -> CredentialKind:
        if isinstance(self.source, KeySource):
            return CredentialKind.API_KEY
        return CredentialKind.LOGIN if self.token is None and self.refused is None else CredentialKind.TOKEN_FILE


def shown(path: Path, home: Path) -> str:
    """A path as status prints it: ~/... under home"""
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


@dataclass(frozen=True, slots=True)
class ClaudeAuth:
    """The preflight's verdict: problem None when Claude Code is logged in, else what is
    wrong; missing when claude isn't on PATH, which doctor warns about and the gate refuses;
    token, the token file the verdict is about (spec 035), None for the login; remedy, a fix
    that replaces the computed one, as a refused token file's"""

    problem: str | None
    missing: bool = False
    token: Path | None = None
    remedy: str | None = None

    @property
    def ok(self) -> bool:
        return self.problem is None

    @property
    def fix(self) -> str:
        if self.remedy is not None:
            return self.remedy
        if self.missing:
            return MISSING_FIX
        return AUTH_FIX if self.token is None else rejected_fix(self.token)

    def line(self) -> str:
        """doctor's detail: the pass, or the problem and its fix"""
        if self.problem is None:
            if self.token is not None:
                return f"Claude Code accepts the token in {self.token} (claude auth status)"
            return "Claude Code is logged in on this host (claude auth status)"
        if self.missing:
            return f"{self.problem}, so no session can start here and its login can't be read"
        return f"{self.problem}: {self.fix}"

    def reason(self) -> str:
        """A CLAUDE_AUTH tick's reason, ending with the fix after "fix: " """
        return f"Claude Code can't authenticate on this host ({self.problem}): no session starts; fix: {self.fix}"

    def record(self) -> dict[str, bool | str | None]:
        return {"ok": self.ok, "problem": self.problem, "fix": None if self.ok else self.fix}
