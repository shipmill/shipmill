"""The gate's check of the commands its sessions verify with (spec 064; spec 173, slice 17), run on this machine
before a session starts"""

import datetime as dt
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.ops.limit_report import first_line


class CheckMade(Protocol):
    """The result of a check of [agents] verify"""

    def line(self) -> str: ...

    def save(self) -> None: ...


class CheckPlanned(Protocol):
    """A check of [agents] verify, its inputs read and nothing run"""

    @property
    def fingerprint(self) -> str: ...

    def run(self) -> CheckMade: ...


class CheckPrior(Protocol):
    """verify.json"""

    def due(self, current: str, now: dt.datetime, retry: dt.timedelta) -> bool:
        """Whether the check runs again: other inputs, or a failing result that old (S-064-6, S-064-7)"""
        ...


class Verifier(Protocol):
    """The gate's check of the commands its sessions run (spec 064)"""

    def prior(self) -> CheckPrior | None: ...

    def plan(self, commands: tuple[str, ...]) -> CheckPlanned: ...


def verify_due(verifier: Verifier, commands: tuple[str, ...], now: dt.datetime, retry: dt.timedelta) -> str | None:
    """Run the check when it is due, and keep its result; None when it isn't. A session starts whatever it says
    (D-64). One that couldn't run is tried again by the next tick"""
    prior = verifier.prior()
    try:
        planned = verifier.plan(commands)
        if prior is not None and not prior.due(planned.fingerprint, now, retry):
            return None
        made = planned.run()
    except ShipmillError as exc:
        return f"couldn't check: {first_line(exc)}"
    made.save()
    return made.line()
