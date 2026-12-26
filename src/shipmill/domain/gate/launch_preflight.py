"""What stops a launch right before its session starts (specs 004, 026, 048 and #500): Claude Code can't
authenticate here, the identity the session writes with doesn't reach the repo, the delivery hooks' self-test
fails, or the last session ended dead. The tick asks each probe and hands its verdict in; the answer is a
`LaunchStop`, or None and the launch goes on. Lifted from `gate.py` (spec 173, slice 8)"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import HEADLESS_ONLY, HEADLESS_ONLY_FIX, ApiKey, ClaudeAuth
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.session_state import Dead


class Verdict(Protocol):
    """What the Claude Code or the GitHub probe found"""

    @property
    def ok(self) -> bool: ...
    def reason(self) -> str: ...


class HookVerdict(Protocol):
    """What the delivery hooks' self-test found: skipped, no claude on PATH; failed, one of S-026-15's"""

    @property
    def skipped(self) -> bool: ...
    @property
    def failed(self) -> bool: ...
    def reason(self) -> str: ...


@dataclass(frozen=True, slots=True)
class LaunchStop:
    """A launch that doesn't start: the action the tick takes in its place, and why"""

    action: Action
    reason: str


def login_stops(found: Verdict) -> LaunchStop | None:
    """#500: a launch, in either mode, first asks whether Claude Code can authenticate here"""
    return None if found.ok else LaunchStop(Action.CLAUDE_AUTH, found.reason())


def github_stops(found: Verdict) -> LaunchStop | None:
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
