"""What a headless or interactive session came to, as the gate names it: one that still works, or whose
log fell silent (S-048-19), and one that ended dead, with its fix and the run it belongs to (#500)"""

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.gate.credential import AUTH_FIX, CredentialKind, key_rejected_fix, rejected_fix
from shipmill.domain.gate.gate_records import End, Running

# an interactive session `claude agents` lists done this soon after its launch ran no work
# (#500); a headless session's end is read from its log instead (spec 089, session_end)
DEAD_WITHIN = dt.timedelta(seconds=60)
# after this many dead sessions in a row, the same findings wait for retry_hours again (#500)
DEAD_STREAK = 3
# what a headless session's log shows, as SESSION_DEAD names it (spec 089, spec 095)
OUTSIDE_WHY = {
    End.LIMIT: ", its log shows a usage limit",
    End.GITHUB_LIMIT: ", its tool calls hit GitHub's rate limit",
    End.DISK: ", its tool calls found no space left on device",
    End.NO_GITHUB: ", it never reached GitHub: each of its gh calls was refused or failed",  # S-095-9
    End.NETWORK: ", the network failed it before it ended with an error or no result",  # #2493
}
AUTH_WHY = ", its log shows an authentication failure"
REFUSED_WHY = ", Claude's API refused its account (403)"  # #2493
LAST_LINE_SAID = "its log's last line: "


@dataclass(frozen=True, slots=True)
class Deaths:
    """A run of sessions in a row that ended dead (#500): how many, and the launch of
    the first"""

    count: int
    since: dt.datetime

    def __post_init__(self) -> None:
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 1:
            raise ValueError(f"dead count must be a positive integer, got {self.count!r}")


def no_github_fix(log: Path) -> str:
    """S-095-9 (D-147): a no_github end's fix, naming the gate's allowlist, its sandbox, and the
    GitHub token, and the log holding the calls; `ops.host_checks.NO_GITHUB_FIX` reads it back"""
    return (
        "allow gh and uvx shipmill gh in the gate's allowlist and [agents.sandbox], or fix the GitHub token"
        f" its sessions get; its calls are in {log}"
    )


@dataclass(frozen=True, slots=True)
class Dead:
    """A session that ended dead (#500); it doesn't count toward retry_hours. A headless one:
    its end, read from its log, is limit, auth, or error (spec 089), end holding it;
    last_line is the log's last line, cut short (a stream-json log's
    as a person reads it, stream_last_line), the only text of it ever shown. An interactive
    one leaves no log, so state is how `claude agents` lists it (listed_dead), log is None
    and last_line "", and seconds is None when it can't tell"""

    session: str
    log: Path | None  # None: an interactive session
    seconds: int | None  # from the launch to the log's last write, or to the tick that saw it done
    auth: bool
    last_line: str  # "" for an empty log
    deaths: Deaths  # this session and the dead ones right before it
    state: str | None = None  # an interactive session's state in `claude agents`: failed | done
    token: Path | None = None  # the token or key file the gate's sessions use (spec 035, 100); None: the login
    end: End | None = None  # a headless session's end, as session_end reads it (spec 089); None: interactive
    credential: CredentialKind = CredentialKind.TOKEN_FILE  # what token names: a token or API key file (spec 100)
    refused: bool = False  # #2493: an auth end that is Claude's API 403, not a refused credential

    @property
    def fix(self) -> str:
        if self.refused and self.log is not None:  # #2493: a new login or token can't help; its log says why
            return f"tail -n 20 {self.log}"
        if self.auth:  # S-035-13: with a token, logging in can't help; S-100-12: nor with a key
            if self.token is None:
                return AUTH_FIX
            rejected = key_rejected_fix if self.credential is CredentialKind.API_KEY else rejected_fix
            return rejected(self.token)
        if self.end is End.NO_GITHUB and self.log is not None:  # S-095-9: the gate's grants or token, not the item
            return no_github_fix(self.log)
        return f"claude logs {self.session}" if self.log is None else f"tail -n 20 {self.log}"

    def summary(self) -> str:
        run = f", {self.deaths.count} in a row since {self.deaths.since.isoformat(timespec='minutes')}"
        streak = run if self.deaths.count > 1 else ""
        if self.state is not None:
            within = "" if self.seconds is None else f", within {self.seconds} s of its launch"
            return f"session {self.session} ended {self.state} in claude agents{within}{streak}"
        why = (REFUSED_WHY if self.refused else AUTH_WHY) if self.auth else ""
        why = OUTSIDE_WHY.get(self.end, why) if self.end is not None else why
        said = f"{LAST_LINE_SAID}{self.last_line!r}" if self.last_line else "its log is empty"
        lead = f"session {self.session} ended {self.seconds} s after its launch{why}"
        return f"{lead}{streak}; {said}"

    def line(self) -> str:
        return f"{self.summary()}; fix: {self.fix}"

    def record(self) -> dict[str, str | int | bool | None]:
        return {
            "session": self.session,
            "log": None if self.log is None else str(self.log),
            "seconds": self.seconds,
            "auth": self.auth,
            "last_line": self.last_line,
            "count": self.deaths.count,
            "since": self.deaths.since.isoformat(),
            "state": self.state,
        }


def counted(before: Deaths | None, at: dt.datetime) -> Deaths:
    """The run of dead sessions the one launched at at ends: one, or one more than before it"""
    return Deaths(1, at) if before is None else Deaths(before.count + 1, before.since)


def listed_dead(session: str, at: dt.datetime, state: str | None, deaths: Deaths, now: dt.datetime) -> Dead | None:
    """#500: an interactive session launched at at, which `claude agents` lists finished in state,
    when it ended dead: failed, or done by a tick within DEAD_WITHIN of its launch. Claude Code shows
    no time a session became done, so a later tick can't tell a quick death from a long run, and reads
    it as one that ran"""
    if state == "failed":
        return Dead(session, None, None, False, "", deaths, state)
    seconds = max(0, int((now - at).total_seconds()))
    if seconds > DEAD_WITHIN.total_seconds():
        return None
    return Dead(session, None, seconds, False, "", deaths, state)


@dataclass(frozen=True, slots=True)
class Working:
    """A headless session whose process runs (D-17): its item, how long it ran and when its log last
    grew (S-048-15)"""

    running: Running
    named: str  # its item, as a RUNNING line names it
    log: Path

    def stalled(self, limit: int) -> bool:
        """S-048-19: its log silent for limit minutes, [agents] stall_minutes, or more; 0 never reads so"""
        return limit > 0 and self.running.log_grew is not None and self.running.log_grew >= limit

    def reason(self, limit: int) -> str:
        ran = f"session {self.running.session} on {self.named}, running {self.running.minutes} min"
        if self.stalled(limit):
            return f"{ran}, its log silent for {self.running.log_grew} min"
        return f"{ran}, log grew {self.running.log_grew} min ago: tail -f {self.log}"

    def answer(self, limit: int) -> StillRuns:
        """What a tick is told of it under limit, [agents] stall_minutes"""
        return StillRuns(self.running, self.stalled(limit), self.reason(limit))


@dataclass(frozen=True, slots=True)
class StillRuns:
    """The answer for a headless session whose process runs: stalled, its log silent for [agents]
    stall_minutes or more; reason, the words a RUNNING or STALLED tick gives"""

    running: Running
    stalled: bool
    reason: str
