"""What the pre-check asks of a gate's own files and sessions, `reconcile.precheck.Side`"""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.gate.gate_records import CAUSED
from shipmill.domain.gate.launch import Launch, Launches, StartTime
from shipmill.domain.gate.proposed import Proposes
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_state import DEAD_STREAK
from shipmill.domain.gate.walk_records import Cursor, sweep_due
from shipmill.domain.gate.walked import Live
from shipmill.policy.agents import AgentsConfig, sessions_cap
from shipmill.store.gate_records import HANDED, load_handed
from shipmill.store.launches import UNRELEASED, load_unreleased
from shipmill.store.live_sessions import live_sessions, sessions_held, still_running
from shipmill.store.proposed import PROPOSED
from shipmill.store.proposed import load as load_proposed
from shipmill.store.session_log import ended_dead, listed_dead
from shipmill.store.walk_records import CURSOR, SWEEP, SWEEP_FAILED, load_cursor, load_sweep_failed, load_swept


@dataclass(frozen=True, slots=True)
class GateSide:
    """`reconcile.precheck.Side` of this gate: its state directory's files, the sessions it lists, its
    config, read only when a question needs it, and proposes, the gate's version and what it proposes
    (D-171), None in a gate that proposes nothing. Above max_sessions 1 the live sessions' hands, and
    the newest launch while it runs, are none of what is due (spec 116)"""

    state: Path
    settings: Callable[[], AgentsConfig]
    launches: Launches | None
    sessions: Sequence[Session]
    now: dt.datetime
    queued: Callable[[dt.datetime], bool]
    repo: str
    started: StartTime
    proposes: Proposes | None = None

    @property
    def last(self) -> Launch | None:
        return None if self.launches is None else self.launches.newest

    def live(self) -> Live:
        found = self.launches
        if found is None or found.live is None or (cap := sessions_cap(self.settings())) == 1:
            return Live()
        return live_sessions(found, self.sessions, self.started, cap).live()

    def cursor(self) -> Cursor | None:
        return load_cursor(self.state / CURSOR)

    def retry_due(self) -> bool:
        retry = dt.timedelta(hours=self.settings().retry_hours)
        return bool(self.live().without(load_handed(self.state / HANDED)).expired(self.now, retry))

    def idle_due(self) -> bool:
        return bool(load_handed(self.state / HANDED).due(self.now, self.settings().idle_days, {}))

    def session_dead(self) -> bool:
        if load_unreleased(self.state / UNRELEASED):  # S-157-1: its claims go on the first tick let through
            return True
        last = None if self.last is not None and self.last.session in self.live().at else self.last
        dead = ended_dead(last, self.state) or listed_dead(last, self.sessions, self.now)
        if dead is None or (dead.end not in CAUSED and dead.deaths.count >= DEAD_STREAK):
            return False
        return any(h.session == dead.session for h in load_handed(self.state / HANDED).hands.values())

    def sweep_due(self) -> bool:
        swept, failed = load_swept(self.state / SWEEP), load_sweep_failed(self.state / SWEEP_FAILED)
        at = None if swept is None else swept.at
        due, _ = sweep_due(at, failed, self.now, self.settings().sweep_hours, self.repo)
        return due

    def version_new(self) -> bool:
        return self.proposes is not None and load_proposed(self.state / PROPOSED).behind(self.proposes)

    def window_open(self) -> bool:
        return self.queued(self.now)

    def working(self) -> bool:
        if any(one.blocked or one.running for one in self.sessions):
            return True
        return still_running(self.last, self.state, self.started, self.now) is not None

    def launched_alone(self) -> dt.datetime | None:
        alone = self.launches is not None and self.launches.live is None
        return self.last.at if alone and self.last is not None else None

    def held(self, working: bool) -> bool:
        if self.launches is None or self.launches.live is None:
            return working
        return sessions_held(self.launches, self.settings(), self.sessions, self.started, working)
