"""What stops a launch right before its session starts (specs 004, 048 and #500): Claude Code can't
authenticate here, the identity the session writes with doesn't reach the repo, or the last session ended
dead. The tick asks each probe and hands its verdict in; the answer is a `LaunchStop`, or None and the launch
goes on. Which of those refusals is the host's, and so pauses it for every gate (#2492, D-167), and what
such a pause lifts on are here too; `preflight_pause` holds the pause. Lifted from `gate.py` (spec 173,
slice 8)"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.credential import HEADLESS_ONLY, HEADLESS_ONLY_FIX, ApiKey, ClaudeAuth
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.preflight_pause import Preflight, PreflightPause
from shipmill.domain.gate.session_state import Dead
from shipmill.domain.gate.watch_plugin import USER_INSTALL
from shipmill.domain.gate.watch_release import PLUGIN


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


def plugin_stops(none_for: str | None) -> LaunchStop | None:
    """#3739: a headless session with no install that applies would have neither the skill its prompt names nor a
    delivery hook, so none starts. It is this tick's alone: the next one reads the list again"""
    if none_for is None:
        return None
    reason = f"no {PLUGIN} install applies to {none_for}: no headless session starts; fix: {USER_INSTALL}"
    return LaunchStop(Action.PLUGIN_MISSING, reason)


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
class LaunchRefusal:
    """A decision as its launch's preflights left it: its action and what each probe found, None for one
    that wasn't asked"""

    action: Action
    auth: ClaudeAuth | None
    github: GitHubVerdict | None


@dataclass(frozen=True, slots=True)
class PausedBy:
    """The gate a pause of the host is written for: its repo, its credential's name (never its value) and
    its bucket, None without one"""

    repo: str
    credential: str
    bucket: Bucket | None


def host_wide_pause(refused: LaunchRefusal, by: PausedBy, now: dt.datetime) -> PreflightPause | None:
    """#2492 (D-167): the pause a launch refused for a cause of the host writes: CLAUDE_AUTH for the
    credential, named by its hash; GITHUB_AUTH from an outage for the gate's bucket. A
    refusal of the gate's own stays its own, None: a GITHUB_AUTH refusal (a 401, 403 or 404)"""
    auth, github = refused.auth, refused.github
    if refused.action is Action.CLAUDE_AUTH and auth is not None and auth.problem is not None:
        return PreflightPause(Preflight.CLAUDE, by.credential, now, by.repo, auth.problem, auth.fix)
    if refused.action is not Action.GITHUB_AUTH or github is None or not github.outage:
        return None
    if by.bucket is None or github.problem is None or github.fix is None:
        return None
    return PreflightPause(Preflight.GITHUB, by.bucket.name, now, by.repo, github.problem, github.fix)


def login_passes(ask: Callable[[], ProbeVerdict] | None) -> Callable[[], bool] | None:
    """#2492: whether `claude auth status` passes with the gate's credential, which lifts its
    claude_auth pause; None without a preflight, and the pause holds"""
    return None if ask is None else lambda: ask().ok


def github_answers(ask: Callable[[], GitHubVerdict] | None) -> Callable[[], bool] | None:
    """#2492: whether GitHub answers a github_auth pause's ask. An outage (a 5xx, a timeout, GitHub
    unreachable) is no answer; anything else, a refusal included, is, and the launch's own preflight then
    reads it. None without a check to ask with, and the pause holds"""
    return None if ask is None else lambda: not ask().outage
