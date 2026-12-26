"""What a tick of the gate reads and writes through, and what it is given (spec 173, slice 16). On a dry run the
ports write nothing"""

import datetime as dt
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes, Source
from shipmill.domain.gate.checkout import Detached
from shipmill.domain.gate.credential import Credential
from shipmill.domain.gate.decision import TickDecision
from shipmill.domain.gate.depends import ListedPull
from shipmill.domain.gate.gate_records import End, LastResult
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.launch_preflight import GitHubVerdict
from shipmill.domain.gate.listing import ListingReads
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_state import Dead
from shipmill.domain.gate.session_waits import Asked as AskedItem
from shipmill.domain.gate.session_waits import Waiting
from shipmill.domain.gate.walk_records import Questions, Snapshot, StartHeld, SweepFailed, Swept
from shipmill.domain.items.item_rules import Roles
from shipmill.domain.items.listing import ListingRead
from shipmill.ops.limit_report import LimitReport
from shipmill.policy.agents import AgentsConfig, RolesConfig
from shipmill.policy.autonomy import Hold
from shipmill.policy.roles import ResolvedRole
from shipmill.reconcile.claims import TickClaims
from shipmill.reconcile.pausing import TickPauses
from shipmill.reconcile.precheck import Keep, Origin, Prechecked
from shipmill.reconcile.ready import Preflights
from shipmill.reconcile.running import (
    HandRecord,
    LaunchRecord,
    Machine,
)
from shipmill.reconcile.state_read import Lister, StateRead
from shipmill.reconcile.walking import (
    DueWrites,
    WalkedTick,
    WalkMet,
    WalkRecords,
)


class Identity(Protocol):
    """The App a gate's sessions write as"""

    @property
    def login(self) -> str: ...


class TickCheckout(Protocol):
    """The gate's checkout"""

    @property
    def root(self) -> Path: ...

    @property
    def origin(self) -> Origin: ...

    def check(self) -> None:
        """Refuses a checkout of another repo"""
        ...

    def refresh(self) -> Detached | None:
        """Moves it to the head of the branch releases land on; None when it isn't asked to"""
        ...

    def landing(self, current: bool) -> str | None:
        """The landing branch the tick has current, which the state read then fetches no more (D-158)"""
        ...

    def config_copy(self, branch: str | None) -> Path | None:
        """The config at that branch, for the state read (#2502)"""
        ...


class ListedSessions(Protocol):
    """The sessions `claude agents` lists for the repo"""

    def listed(self) -> Sequence[Session]: ...

    def attend(self, sessions: Sequence[Session]) -> tuple[Waiting, ...]:
        """Spec 003: each blocked session's wait recorded, and one that waited too long stopped"""
        ...

    def died(self, last: Launch, sessions: Sequence[Session]) -> Dead | None: ...

    def ended_with_result(self, last: Launch, sessions: Sequence[Session]) -> LastResult | None: ...

    def hand_end(self, last: Launch | None) -> Callable[[str], End | None]: ...


class TickFiles(WalkRecords, Protocol):
    """The state files a tick decides by and leaves. On a dry run nothing is written"""

    def last_result(self) -> LastResult | None: ...

    def keep_result(self, result: LastResult) -> None: ...

    def keep_cli(self) -> None: ...

    def check_held(self) -> None:
        """S-130-14: a malformed held.json fails the tick before it writes anything"""
        ...

    def decisions(self) -> Sequence[int]:
        """The items needs-decision.json holds"""
        ...

    def ask(self, items: Sequence[int]) -> tuple[AskedItem, ...]: ...

    def keep_sweep_failed(self, failed: SweepFailed | None) -> None: ...

    def keep_questions(self, limit: int | None, tiers: Sequence[int], found: Questions | None) -> None: ...

    def keep_held(self, tiers: Sequence[int], found: StartHeld | None) -> None: ...

    def keep_swept(self, swept: Swept) -> None: ...

    def keep_walk(self, walked: WalkedTick) -> None:
        """S-046-11: cursor.json, handed.json and listed.json as a walk that stands leaves them; without a
        cursor, the hands alone, when an end changed them (S-089-2)"""
        ...

    def snapshot(self, source: Source) -> tuple[Snapshot | None, Roles | None]:
        """What the walk's tier 6 read left (S-141-8), and the roles it was read with"""
        ...


class TickWrites(DueWrites, Protocol):
    """D-171's two writes, and proposed.json once what ran did"""

    def keep(self) -> None: ...


class GitHubSide(Protocol):
    """What the tick asks of GitHub outside its walk"""

    def hold(self) -> Hold: ...

    def login(self) -> str:
        """The host's gh login, read once"""
        ...

    def app(self, app_id: int) -> Identity: ...

    def app_failed(self, error: ShipmillError, app_id: int) -> GitHubVerdict | None:
        """Why the App's check failed; None where the caller gave no check, which is no failure of the App's"""
        ...

    def roles(self, roles: RolesConfig) -> tuple[ResolvedRole, ...]: ...

    def state(self, read: StateRead) -> Source: ...

    def pulls(self, changes: Changes) -> tuple[ListedPull, ...]:
        """The open pull requests that change check listed; no read of its own"""
        ...

    def listing(self, lister: Lister, read: StateRead) -> ListingRead:
        """The list read, through the item cache"""
        ...

    def writes(self, identity: Identity | None, maintainers: tuple[str, ...]) -> TickWrites: ...

    def listing_reads(self, source: Source, met: WalkMet, read: StateRead) -> ListingReads: ...


@dataclass(frozen=True, slots=True)
class Ports:
    """What a tick reads and writes through"""

    checkout: TickCheckout
    credential: Callable[[], Credential] | None
    settings: Callable[[], AgentsConfig]  # read at each call that finds none kept: none outlives the refresh
    sessions: ListedSessions
    machine: Machine
    launches: LaunchRecord
    hands: HandRecord
    files: TickFiles
    claims: TickClaims | None
    report: LimitReport | None
    pauses: TickPauses
    precheck: Callable[[Sequence[Session], bool, bool], Prechecked] | None
    keep_precheck: Keep
    github: GitHubSide
    preflights: Preflights[Identity]
    timed: Callable[[str], AbstractContextManager[None]]


@dataclass(frozen=True, slots=True)
class Given:
    """The tick's own facts and flags"""

    repo: str
    now: dt.datetime
    dry_run: bool = False
    walk: bool = False
    sweep: bool = False
    app_key_named: bool = False  # --app-key was given


@dataclass(frozen=True, slots=True)
class Ended:
    """The tick starts no session"""

    decision: TickDecision
    waiting: tuple[Waiting, ...] = ()
