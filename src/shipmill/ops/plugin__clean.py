"""`plugin-clean` (spec 039): the project- and local-scope installs of the shipmill plugin that shadow the
user install, listed, deepest folder first, or removed one at a time. It never touches a user or managed
install or another plugin"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.plugin_clean import Identity, Listing, Step, after_line, without
from shipmill.domain.gate.watch_plugin import USER_INSTALL
from shipmill.domain.gate.watch_release import PLUGIN
from shipmill.domain.release.version import Version
from shipmill.ops.refusal import Code, refuse
from shipmill.ops.result import Result


class Installs(Protocol):
    """The host's installs: their listing, what becomes of each keyed one, and one's removal, which returns a
    folder created for it that holds more than the uninstall wrote"""

    def listed(self) -> Listing: ...
    def steps(self, listing: Listing) -> tuple[Step, ...]: ...
    def remove(self, step: Step, before: tuple[Identity, ...]) -> Path | None: ...


class Outcome(StrEnum):
    LISTED = "listed"  # a dry run
    CLEAN = "clean"  # no keyed install is left
    LEFT = "left"  # one is left to a person, or a folder made for an uninstall


class Action(StrEnum):
    REMOVE = "remove"
    MANUAL = "manual"  # keyed on a linked worktree, which no `claude plugin` command reaches


@dataclass(frozen=True, slots=True)
class CleanRow:
    """A keyed install, what becomes of it and how, and the folder its removal left behind"""

    action: Action
    scope: str
    version: str
    folder: str
    note: str
    left: str | None = None


@dataclass(frozen=True, slots=True)
class PluginClean(Result):
    """The keyed installs, and the step a person takes before (`first: `) or after (`then: `) their removal"""

    outcome: Outcome
    installs: tuple[CleanRow, ...]
    step: str | None


def clean(command: str, host: Installs, latest: Callable[[], Version], *, apply: bool, terminal: bool) -> PluginClean:
    """List the keyed installs, and with apply remove each but a linked worktree's. apply is refused off a
    terminal, before any read, and with no user-scope install to load in their place. The first removal that
    fails stops it, naming those made before it"""
    if apply and not terminal:
        raise refuse(
            Code.BAD_ARGUMENTS,
            "plugin-clean --apply runs only from a person's terminal, and standard input is not one",
            "run it without --apply to see what it would remove",
        )
    listing = host.listed()
    if apply and listing.keyed and listing.user is None:
        raise refuse(
            Code.BAD_ARGUMENTS,
            f"no user-scope install of {PLUGIN} on this host, so removing the project- and local-scope ones"
            " would leave their folders with none",
            f"install it first: {USER_INSTALL}",
        )
    step_after = after_line(listing, latest())
    steps = host.steps(listing)
    if not apply:
        return PluginClean(command, Outcome.LISTED, tuple(_row(step) for step in steps), step_after)
    rows: list[CleanRow] = []
    identities = listing.identities
    for step in steps:
        if step.manual:
            rows.append(_row(step))
            continue
        try:
            left = host.remove(step, identities)
        except ShipmillError as exc:
            gone = ", ".join(row.folder for row in rows if row.action is Action.REMOVE)
            raise ShipmillError(f"{exc}; removed before it: {gone}" if gone else str(exc)) from None
        identities = without(identities, step.install.identity)
        rows.append(_row(step, left))
    over = any(row.action is Action.MANUAL or row.left is not None for row in rows)
    return PluginClean(command, Outcome.LEFT if over else Outcome.CLEAN, tuple(rows), step_after)


def _row(step: Step, left: Path | None = None) -> CleanRow:
    install = step.install
    return CleanRow(
        Action.MANUAL if step.manual else Action.REMOVE,
        str(install.scope),
        install.version,
        str(install.folder),
        step.note(),
        None if left is None else str(left),
    )
