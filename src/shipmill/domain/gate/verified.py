"""What the check of `[agents] verify` found of each command, its fix, and when the gate checks again (spec
064). `host.verify` runs the check, `store.verified` keeps its result"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill.domain.gate.command_rules import NO_ALLOW
from shipmill.domain.gate.sandbox_refusal import detail_fix

WORKTREES = Path(".claude") / "worktrees"  # where Claude Code's worktrees for implementers live
SRT_INSTALL = "npm install -g @anthropic-ai/sandbox-runtime"


class Result(StrEnum):
    """What the check found of one command (spec 064)"""

    OK = "ok"
    DENIED = "denied"  # step 1: no allow rule matches a part, or a deny rule does
    REFUSED = "refused by hook"  # step 2: the delivery hook exits 2 on a part
    NOT_FOUND = "not found"  # step 3: exit 127
    FAILED = "failed"  # step 3: another nonzero exit
    TIMED_OUT = "timed out"  # step 3: stopped past the limit
    SANDBOX_REFUSED = "refused by sandbox"  # step 3, sandboxed: the sandbox refused a host or path (S-087-16)
    NOT_CHECKED = "not checked"  # step 3, sandboxed: srt isn't on the gate's PATH, so step 3 didn't run


@dataclass(frozen=True, slots=True)
class VerifyEntry:
    """One command's result and its detail"""

    command: str
    result: Result
    detail: str


_INSTEAD = "; Instead: "  # where a refusal's detail carries the hook's Instead line


def fix(entry: VerifyEntry) -> str:
    """What to do about a failing entry, by its result (S-064-9): an allow rule on the gate's
    launchd job for a part no rule allows, or the deny rule to drop; the hook's own Instead line;
    for a program the PATH lacks, installing it there, never an allowlist change; else running
    the command where a session would, to see why"""
    match entry.result:
        case Result.DENIED if entry.detail.startswith(NO_ALLOW):
            part = entry.detail.removeprefix(NO_ALLOW).strip("`")
            return f'allow it on the gate: shipmill launchd --claude-arg=--allowedTools --claude-arg "Bash({part})"'
        case Result.DENIED:
            return "drop or narrow the deny rule that blocks it, or the command's substitution, so a rule can allow it"
        case Result.REFUSED if _INSTEAD in entry.detail:
            return "do as the hook's Instead line says; an allow rule doesn't pass the hook"
        case Result.REFUSED:
            return "change the command so the delivery hook's rule lets it run; an allow rule doesn't pass the hook"
        case Result.NOT_FOUND:
            return (
                "install its program into a folder of the gate's PATH (shipmill launchd builds it from where"
                " claude, gh, git, and uvx live); the allowlist already lets it run"
            )
        case Result.FAILED | Result.TIMED_OUT:
            return f"run it in a worktree under {WORKTREES.as_posix()} to see why"
        case Result.SANDBOX_REFUSED:  # S-087-16: never an allowlist change
            return detail_fix(entry.detail)
        case Result.NOT_CHECKED:
            return f"install the sandbox runtime into a folder of the gate's PATH: {SRT_INSTALL}"
        case Result.OK:
            raise ValueError(f"{entry.command} passed and needs no fix")


@dataclass(frozen=True, slots=True)
class Planned:
    """A check the gate may run: the fingerprint of its inputs, and the check itself"""

    fingerprint: str
    run: Callable[[], list[VerifyEntry]]


Planner = Callable[[tuple[str, ...]], Planned]  # the list -> its fingerprint and check


@dataclass(frozen=True, slots=True)
class Verified:
    """verify.json: the last check's fingerprint, its time, and its entries. notified is the
    fingerprint a failing result last sent its notification for before D-161 removed the
    notifier; it is kept for the file's shape, None on every result written since"""

    fingerprint: str
    at: dt.datetime
    entries: tuple[VerifyEntry, ...]
    notified: str | None = None

    @property
    def failing(self) -> tuple[VerifyEntry, ...]:
        return tuple(e for e in self.entries if e.result is not Result.OK)

    def due(self, current: str, now: dt.datetime, retry: dt.timedelta) -> bool:
        """Whether a tick checks again: another fingerprint, current, or a failing result retry
        old, since installing a program into a folder already on PATH changes no input"""
        return current != self.fingerprint or (bool(self.failing) and now - self.at >= retry)

    def line(self) -> str:
        """The tick's `; verify: ...` suffix, without its `; verify: `"""
        failing = self.failing
        if not failing:
            return f"{len(self.entries)} commands pass"
        first = failing[0]
        return f"{len(failing)} of {len(self.entries)} commands fail: {first.command} ({first.result})"
