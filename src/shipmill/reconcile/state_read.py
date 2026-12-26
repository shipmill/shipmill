"""The tick's read of the state (specs 046, 103 and 148), lifted from `gate.py` (spec 173, slice 11): the
change check, each tier and the sweep behind `domain`'s port `Source`, and the clock that times them. It
reads through the ports its caller builds, and starts nothing"""

import datetime as dt
import sys
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Protocol, runtime_checkable

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes, Marker, Source, queued
from shipmill.domain.gate.gate_records import WaitedItem
from shipmill.domain.gate.watch_row import GateRead, GateReadFailed, WatchRow
from shipmill.domain.grammar import PATCH_DRIFT
from shipmill.domain.items.listing import Listing
from shipmill.domain.reference import ItemRef
from shipmill.policy.land_window import LandWindow, window_change
from shipmill.policy.roles import ResolvedRole, arguments

PATCHED_TIER = 6  # spec 103, Part 3: the tier a walk reads patched by snapshot.json


@dataclass(frozen=True, slots=True)
class StateRead:
    """How the gate reads the state: a headless gate passes the trust filter (D-16), with an
    App its bot's login, so its questions tell from the maintainer's replies (spec 005), and
    the resolved roles, one --role flag each, maintainer first (spec 036)"""

    trusted_only: bool = False
    bot_login: str | None = None
    roles: tuple[ResolvedRole, ...] = ()
    # D-158: the landing branch the tick has current in origin/<branch>, which watch_state.py then
    # fetches no more; never one of flags(), which the snapshot and a session's prompt name
    fetched: str | None = None
    # #2502: the config the tick read at that branch, written to its state directory, which
    # watch_state.py then reads instead of the checkout's; never one of flags() either
    config: Path | None = None

    def flags(self) -> list[str]:
        trusted = ["--trusted-only"] if self.trusted_only else []
        bot = [] if self.bot_login is None else ["--bot-login", self.bot_login]
        return arguments(self.roles) + trusted + bot


def watch_words(
    repo: str, workspace: Path, read: StateRead, *, tier: int | None = None, patch: Path | None = None
) -> list[str]:
    """`state watch`'s words for one tier, tier 6 patched by snapshot.json (patch, spec 103), or for the
    sweep, with no tier (spec 046)"""
    return [
        repo,
        "--repo-dir",
        str(workspace),
        "--json",
        *(["--sweep"] if tier is None else ["--tier", str(tier)]),
        *(["--patch", str(patch)] if patch is not None else []),
        *read.flags(),
        *([] if read.fetched is None else ["--fetched", read.fetched]),
        *([] if read.config is None else ["--config", str(read.config)]),
    ]


@runtime_checkable
class Drifting(Protocol):
    """A state read whose tier 6 read keeps the issues its reconciliation found patched wrong
    (spec 103, S-103-21), as WatchState does"""

    drift: list[int]


@runtime_checkable
class Snapshotted(Protocol):
    """A state read that keeps tier 6's snapshot.json in a folder of its own, as WatchState does"""

    def snapshot_at(self) -> Path: ...


@runtime_checkable
class Lister(Protocol):
    """A state read that can list the open items (spec 123), as WatchState does"""

    def listing(self) -> Listing: ...


class Reads(Protocol):
    """What the tick asks of GitHub beside its tiers, which `forge.change_check.ChangeReads` reads"""

    def check(self, since: dt.datetime | None, label: str, workflows: Sequence[str]) -> Changes: ...
    def held_merge(self, labels: Sequence[str]) -> dt.datetime | None: ...
    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]: ...
    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]: ...
    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]: ...
    def listing(self) -> Listing: ...


class Checkout(Protocol):
    """What the change check reads of the gate's checkout, each when it is asked"""

    def incident_label(self) -> str: ...
    def workflows(self) -> tuple[str, ...]: ...
    def land_window(self) -> LandWindow | None: ...


class Folder(Protocol):
    """Where a tier's files go, which `store.tick_reads.ReadsFolder` keeps"""

    def at(self) -> Path: ...
    def keep_known(self, known: Mapping[str, object]) -> None: ...


class Timed(Protocol):
    """The tick's phase clock (#2484)"""

    def timed(self, name: str) -> AbstractContextManager[None]: ...


# (the words after `state watch`, env, what the change check read) -> the read's rows and stderr; env
# None: the gate's own
type Reader = Callable[[list[str], Mapping[str, str] | None, Mapping[str, object]], GateRead]


class WatchState:
    """The gate's state read (spec 046): the change check through reads, and each tier and the
    sweep through reader, `state watch` in this process, a tier given what the change check read so
    it reads none of it again. The tick's first tier 6 read, the walk's, is patched by the file
    named snapshot in folder (spec 103, Part 3), and drift holds the issues its reconciliation
    found patched wrong (S-103-21); a later one, as spec 061's read before a hand-off, reads every
    open issue"""

    def __init__(
        self,
        repo: str,
        workspace: Path,
        read: StateRead,
        now: dt.datetime,
        reads: Reads,
        checkout: Checkout,
        folder: Folder,
        snapshot: str,
        reader: Reader,
        env: Callable[[], Mapping[str, str] | None],
        overlap: dt.timedelta,
    ) -> None:
        """overlap: what the cursor's time is less than the walk's start, which the land window's
        rule adds back (S-056-11)"""
        self._repo, self._workspace, self._read, self._now = repo, workspace, read, now
        self._reads, self._checkout, self._folder, self._snapshot = reads, checkout, folder, snapshot
        self._reader, self._env, self._overlap = reader, env, overlap
        self._patched = False
        self.drift: list[int] = []

    def snapshot_at(self) -> Path:
        """S-141-8: the folder whose snapshot.json the tier 6 read patched"""
        return self._folder.at()

    def changes(self, since: dt.datetime | None) -> Changes:
        found = self._reads.check(since, self._checkout.incident_label(), self._checkout.workflows())
        window = self._checkout.land_window()
        if window is None or since is None:
            return found
        held = queued(found, window.queued_label)
        last = partial(self._reads.held_merge, window.labels)
        return replace(found, window=window_change(window, held, since + self._overlap, self._now, last))

    def tier(self, number: int, changes: Changes) -> list[WatchRow]:
        """S-148-10: the tier read in this process, the change check's data passed as a value;
        known.json is still written, for the next tick's pre-check (known_queued). S-141-8: a dry
        run writes known.json and snapshot.json in its scratch"""
        self._folder.keep_known(changes.known)
        patch = None
        if number == PATCHED_TIER and not self._patched:
            self._patched = True
            patch = self._folder.at().absolute() / self._snapshot
        words = watch_words(self._repo, self._workspace, self._read, tier=number, patch=patch)
        read = self._gate_read(words, changes.known, f"--tier {number}")
        if patch is not None:
            self.drift += drifted(read.stderr)
        return read.rows

    def sweep(self, changes: Changes) -> list[WatchRow]:
        return self._gate_read(watch_words(self._repo, self._workspace, self._read), {}, "--sweep").rows

    def _gate_read(self, words: list[str], known: Mapping[str, object], what: str) -> GateRead:
        """S-148-11: a read that raised fails the tick as a failed child did, a ShipmillError naming
        the read, with its exit code and the tail of its stderr, which the tick record keeps"""
        try:
            return self._reader(words, self._env(), known)
        except GateReadFailed as failed:
            said = failed.stderr.strip()[-500:]
            raise ShipmillError(f"watch_state.py {what} failed (exit {failed.code}): {said}") from None

    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        return self._reads.issues(numbers)

    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]:
        return self._reads.waited(numbers)

    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]:
        return self._reads.waited_items(items)

    def listing(self) -> Listing:
        return self._reads.listing()


def drifted(stderr: str) -> list[int]:
    """S-103-21: the issues a tier 6 read's reconciliation found patched wrong, from its
    `tier 6 patch drift: #<N> <patched> != <read>` lines, each printed again on the tick's
    own stderr"""
    found = []
    for line in stderr.splitlines():
        matched = PATCH_DRIFT.match(line)
        if matched is not None:
            sys.stderr.write(f"{line}\n")
            found.append(int(matched.group(1)))
    return found


class TimedSource:
    """#2484: a state read whose change check (with the items idle hands and open pull
    requests wait on), each tier, and the sweep are timed on the tick's phase clock; the subjects' reads of
    a walk go untimed. The walk reads through it; what checks the source's kind (Lister,
    Drifting) reads the source itself"""

    def __init__(self, source: Source, clock: Timed) -> None:
        self._source, self._clock = source, clock

    def changes(self, since: dt.datetime | None) -> Changes:
        with self._clock.timed("change_check"):
            return self._source.changes(since)

    def tier(self, number: int, changes: Changes) -> list[WatchRow]:
        with self._clock.timed(f"tier{number}"):
            return self._source.tier(number, changes)

    def sweep(self, changes: Changes) -> list[WatchRow]:
        with self._clock.timed("sweep"):
            return self._source.sweep(changes)

    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        return self._source.issues(numbers)

    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]:
        return self._source.waited(numbers)

    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]:
        with self._clock.timed("change_check"):
            return self._source.waited_items(items)
