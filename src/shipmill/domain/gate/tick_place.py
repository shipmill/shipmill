"""#4028: what a gate's last tick says of the gate itself: whether it stands until somebody acts, goes on by itself, or
neither. Each action a tick records has its place in PLACES and each cause of a PAUSED one in PAUSED, so `status` and
`factory` decide by the recorded action and never by the words of a log line. A test fails on an action or
a cause with no place"""

from collections.abc import Mapping
from enum import StrEnum

from shipmill.domain.gate.gate_records import ERROR, Action, End
from shipmill.domain.gate.preflight_pause import Preflight


class TickPlace(StrEnum):
    STUCK = "stuck"  # a tick or a session failed: the gate does no work until somebody acts
    YOURS = "yours"  # the same, when one known step of the maintainer's clears it
    WAITS = "waits"  # the gate is fine and its work waits, for a time or an event, so it is no problem
    NEITHER = "neither"  # the tick did its work, or another part of the answer says it


PLACES: Mapping[str, TickPlace] = {
    ERROR: TickPlace.STUCK,
    Action.STALLED.value: TickPlace.STUCK,
    Action.SESSION_DEAD.value: TickPlace.STUCK,
    Action.CLAUDE_AUTH.value: TickPlace.YOURS,
    Action.GITHUB_AUTH.value: TickPlace.YOURS,
    Action.PLUGIN_MISSING.value: TickPlace.YOURS,
    Action.WAITING.value: TickPlace.YOURS,
    Action.UNCHANGED.value: TickPlace.WAITS,  # all it found was handed out: `taken_again` says when it takes each again
    Action.QUIET.value: TickPlace.NEITHER,
    Action.RUNNING.value: TickPlace.NEITHER,
    Action.LAUNCH.value: TickPlace.NEITHER,
    Action.HELD.value: TickPlace.NEITHER,  # the HOLD row brings it
    "PYPI_WAIT": TickPlace.NEITHER,  # no tick decides these two now; the next one writes its own record
    "HOOKS_FAILED": TickPlace.NEITHER,
}
PAUSED: Mapping[str, TickPlace] = {  # by the cause a PAUSED tick's recorded reason starts with
    End.LIMIT.value: TickPlace.WAITS,
    End.GITHUB_LIMIT.value: TickPlace.WAITS,
    End.AUTH.value: TickPlace.YOURS,
    End.DISK.value: TickPlace.YOURS,
    Preflight.CLAUDE.value: TickPlace.YOURS,
    Preflight.GITHUB.value: TickPlace.YOURS,
    Preflight.NETWORK.value: TickPlace.YOURS,
    Preflight.REFUSED.value: TickPlace.YOURS,
}


def pause_cause(reason: str) -> str | None:
    """The cause a PAUSED tick's reason starts with, as each pause writes it; None for one this release doesn't know"""
    cause = reason.partition(":")[0]
    return cause if cause in PAUSED else None


def place_of(action: str, reason: str) -> TickPlace:
    """A PAUSED tick of an unknown cause has no place: nothing here says who ends it"""
    if action != Action.PAUSED.value:
        return PLACES[action]
    cause = pause_cause(reason)
    return TickPlace.NEITHER if cause is None else PAUSED[cause]
