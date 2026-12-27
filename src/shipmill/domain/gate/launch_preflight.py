"""What stops a launch right before its session starts (specs 004, 026, 048 and #500): Claude Code can't
authenticate here, the identity the session writes with doesn't reach the repo, the delivery hooks' self-test
fails, or the last session ended dead. The tick asks each probe and hands its verdict in; the answer is a
`LaunchStop`, or None and the launch goes on. Which of those refusals is the host's, and so pauses it for
every gate (#2492, D-167), and what such a pause lifts on are here too; `preflight_pause` holds the pause.
Lifted from `gate.py` (spec 173, slice 8)"""

import datetime as dt
from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.credential import HEADLESS_ONLY, HEADLESS_ONLY_FIX, ApiKey, ClaudeAuth
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.preflight_pause import Preflight, PreflightPause
from shipmill.domain.gate.session_state import Dead


class ProbeVerdict(Protocol):
    """What the Claude Code or the GitHub probe found"""

    @property
    def ok(self) -> bool: ...
    def reason(self) -> str: ...


class GitHubVerdict(ProbeVerdict, Protocol):
    """What the GitHub probe found: outage, when the failure is GitHub's own on every repo"""

    @property
    def problem(self) -> str | None: ...
    @property
    def fix(self) -> str | None: ...
    @property
    def outage(self) -> bool: ...
    @property
    def notices(self) -> tuple[str, ...]:
        """D-77: what the App's installation lacks and a session starts without"""
        ...


class HookVerdict(Protocol):
    """What the delivery hooks' self-test found: skipped, no claude on PATH; failed, one of S-026-15's;
    timed_out, a failure that is a hook past its timeout and no more"""

    @property
    def problem(self) -> str | None: ...
    @property
    def fix(self) -> str | None: ...
    @property
    def skipped(self) -> bool: ...
    @property
    def failed(self) -> bool: ...
    @property
    def ok(self) -> bool: ...
    @property
    def unread(self) -> bool: ...
    @property
    def timed_out(self) -> bool: ...
    def reason(self) -> str: ...
    def line(self) -> str: ...
    def record(self) -> dict[str, object]: ...


@dataclass(frozen=True, slots=True)
class LaunchStop:
    """A launch that doesn't start: the action the tick takes in its place, and why"""

    action: Action
    reason: str


def login_stops(found: ProbeVerdict) -> LaunchStop | None:
    """#500: a launch, in either mode, first asks whether Claude Code can authenticate here"""
    return None if found.ok else LaunchStop(Action.CLAUDE_AUTH, found.reason())


def github_stops(found: ProbeVerdict) -> LaunchStop | None:
    """Spec 048: a launch still standing after the Claude Code preflight, in either mode and dry run or not,
    asks whether the identity the session writes with reaches the repo"""
    return None if found.ok else LaunchStop(Action.GITHUB_AUTH, found.reason())


def hooks_stop(found: HookVerdict, headless: bool) -> LaunchStop | None:
    """S-026-16: a failure stops a headless launch (D-40): an unattended session is where a miss goes unseen.
    An interactive tick reports it and launches. A test that couldn't read what a session loads is reported
    and launches, as a failed plugin read does; no claude on PATH stops a headless one, naming it"""
    if not headless or not (found.failed or found.skipped):
        return None
    return LaunchStop(Action.HOOKS_FAILED, found.reason())


def dead_again(dead: Dead | None, findings: int) -> LaunchStop | None:
    """#500: a launch after a session that ended dead reads SESSION_DEAD, naming the dead one, so sessions that
    die one after another read as one failure, not LAUNCH after LAUNCH. Its session still starts"""
    if dead is None:
        return None
    again = f"starting another for {findings} finding(s)"
    return LaunchStop(Action.SESSION_DEAD, f"{dead.summary()}; {again}; fix: {dead.fix}")


def headless_only(key: ApiKey) -> ClaudeAuth:
    """Spec 100 (S-100-8): an interactive gate given a key file starts no session: the credit
    covers `claude -p` only, and `claude --bg` stops to ask whether to use the key"""
    return ClaudeAuth(HEADLESS_ONLY, token=key.path, remedy=HEADLESS_ONLY_FIX)


def as_app[Identity](app_id: int, app: Callable[[int], Identity] | None) -> Identity:
    """D-14: with app_id set a session starts as the App or not at all, so a missing check
    refuses rather than launch as the host's gh login. The check signs its JWT when it runs,
    not at the tick's start, which the waiting step may leave minutes behind (#694)"""
    if app is None:
        raise ShipmillError(f"app_id {app_id} is set, but no App check was given; no session starts")
    return app(app_id)


@dataclass(frozen=True, slots=True)
class LoadedPlugin:
    """The plugin's install a session in the gate's checkout loads: its version, keyed when its scope is a
    folder's (project or local) and not the host's (user or managed), and the project it loads for"""

    version: str
    keyed: bool
    project: str


@dataclass(frozen=True, slots=True)
class LaunchRefusal:
    """A decision as its launch's preflights left it: its action and what each probe found, None for one
    that wasn't asked"""

    action: Action
    auth: ClaudeAuth | None
    github: GitHubVerdict | None
    hooks: HookVerdict | None
    loaded: LoadedPlugin | None


@dataclass(frozen=True, slots=True)
class PausedBy:
    """The gate a pause of the host is written for: its repo, its credential's name (never its value), its
    bucket, None without one, and each path of its own checkout"""

    repo: str
    credential: str
    bucket: Bucket | None
    checkout: Collection[str]


def hooks_version(found: LoadedPlugin | None, problem: str | None, checkout: Collection[str]) -> str | None:
    """#2492: the version of the install whose failed self-test is the host's, not the gate's:
    the install a session loads at user or managed scope, the failure naming neither the gate's
    checkout nor its project; None when the failure is the gate's own"""
    if found is None or found.keyed:
        return None
    return None if any(path in (problem or "") for path in (*checkout, found.project)) else found.version


def host_wide_pause(refused: LaunchRefusal, by: PausedBy, now: dt.datetime) -> PreflightPause | None:
    """#2492 (D-167): the pause a launch refused for a cause of the host writes: CLAUDE_AUTH for the
    credential, named by its hash; GITHUB_AUTH from an outage for the gate's bucket; HOOKS_FAILED with the
    version of the user- or managed-scope install whose self-test failed, as hooks_timeout when it only timed
    out (#3739). A refusal of the gate's own stays
    its own, None: a GITHUB_AUTH refusal (a 401, 403 or 404), a self-test failure that names the gate's
    checkout (its settings or config), a project- or local-scope install's, one with no install read, and a
    skipped or unread test"""
    auth, github, hooks = refused.auth, refused.github, refused.hooks
    if refused.action is Action.CLAUDE_AUTH and auth is not None and auth.problem is not None:
        return PreflightPause(Preflight.CLAUDE, by.credential, now, by.repo, auth.problem, auth.fix)
    if refused.action is Action.GITHUB_AUTH and github is not None and github.outage:
        if by.bucket is not None and github.problem is not None and github.fix is not None:
            return PreflightPause(Preflight.GITHUB, by.bucket.name, now, by.repo, github.problem, github.fix)
    elif refused.action is Action.HOOKS_FAILED and hooks is not None and hooks.failed:
        version = hooks_version(refused.loaded, hooks.problem, by.checkout)
        if version is not None and hooks.problem is not None and hooks.fix is not None:
            cause = Preflight.SLOW if hooks.timed_out else Preflight.HOOKS
            return PreflightPause(cause, None, now, by.repo, hooks.problem, hooks.fix, version)
    return None


def host_version(read: Callable[[], LoadedPlugin | None] | None) -> Callable[[], str | None]:
    """#2492: the version of the install a session in the checkout would load when it is at user
    or managed scope, the scopes a hooks_failed pause is written for (hooks_version); None without a
    plugin reader, with a project or local install or none applying, or when the read fails: such a gate is
    neither held by a hooks_failed pause nor lifts it, and its launch tests its own hooks"""

    def version() -> str | None:
        if read is None:
            return None
        try:
            found = read()
        except ShipmillError:
            return None
        return None if found is None or found.keyed else found.version

    return version


def login_passes(ask: Callable[[], ProbeVerdict] | None) -> Callable[[], bool] | None:
    """#2492: whether `claude auth status` passes with the gate's credential, which lifts its
    claude_auth pause; None without a preflight, and the pause holds"""
    return None if ask is None else lambda: ask().ok


def github_answers(ask: Callable[[], GitHubVerdict] | None) -> Callable[[], bool] | None:
    """#2492: whether GitHub answers a github_auth pause's ask. An outage (a 5xx, a timeout, GitHub
    unreachable) is no answer; anything else, a refusal included, is, and the launch's own preflight then
    reads it. None without a check to ask with, and the pause holds"""
    return None if ask is None else lambda: not ask().outage
