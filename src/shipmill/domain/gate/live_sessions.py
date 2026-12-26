"""Which of the gate's sessions live, as a tick finds them (specs 048 and 116). Finding them is
`store.live_sessions`'"""

import datetime as dt
from dataclasses import dataclass

from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.session_state import StillRuns
from shipmill.domain.gate.walked import Live


@dataclass(frozen=True, slots=True)
class StallStop:
    """What came of stopping a stalled session: said, the words a STALLED tick's reason ends in; first, the
    launch to record with when it was first stopped, so `ended_dead` never reads it as dead (DEAD_STREAK),
    None when there is nothing to record"""

    said: str
    first: Launch | None = None


@dataclass(frozen=True, slots=True)
class LiveChecked:
    """Spec 116: gate.json's live launches, each checked on its own: live, those whose process
    still runs, a stalled one with when a tick first stopped it; held, the answer
    for the first of them, None when none runs; ended, each one whose process is gone
    with its end as read from its own log; working, the sessions of those whose check read
    RUNNING, whose claims S-102-9 renews (S-116-15)"""

    live: tuple[Launch, ...]
    held: StillRuns | None
    ended: tuple[tuple[Launch, End], ...]
    working: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class LiveSessions:
    """Spec 116 (S-116-6): the sessions that count toward [agents] max_sessions on a tick: own,
    the gate's launches whose process runs, the newest first; others, the sessions `claude
    agents` lists running for the repo that the gate didn't launch; cap, max_sessions as the
    tick reads it"""

    own: tuple[Launch, ...]
    others: tuple[str, ...]
    cap: int

    @property
    def count(self) -> int:
        return len(self.own) + len(self.others)

    @property
    def room(self) -> int:
        """How many more sessions the tick may start"""
        return max(0, self.cap - self.count)

    def line(self, now: dt.datetime) -> str:
        """`<n> of <M> sessions running: session <id8> on <item>, running <m> min; ...`"""
        named = [f"session {o.session[:8]} on {o.named}, running {o.minutes(now)} min" for o in self.own]
        named += [f"session {s[:8]}, not started by the gate" for s in self.others]
        return f"{self.count} of {self.cap} sessions running: {'; '.join(named)}"

    def left(self, now: dt.datetime) -> str:
        """The live sessions a paused tick leaves running (S-116-14), each by its whole id"""
        named = [f"session {o.session} on {o.named}, running {o.minutes(now)} min" for o in self.own]
        named += [f"session {s}, not started by the gate" for s in self.others]
        return "; ".join(named)

    def live(self) -> Live:
        """The walk's view of the gate's own live sessions (S-116-7)"""
        return Live(
            {GateSession(o.session): o.at for o in self.own},
            {o.fingerprint: GateSession(o.session) for o in self.own},
            {n: GateSession(o.session) for o in self.own if o.claims is not None for n in o.claims.numbers},
        )
