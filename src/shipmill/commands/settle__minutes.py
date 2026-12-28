"""`shipmill settle-minutes`: how long `prepare.yml`'s settle job waits after a push"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.host import checkout

NAME = "settle-minutes"
HELP = "print the longest quiet_minutes in the policy, 0 when its mode is off"
ERRORS_AS_LINES = True  # the job reads stdout into a number


@dataclass(frozen=True, slots=True)
class SettleMinutes(ops.Result):
    minutes: int


def read(root: Path) -> SettleMinutes:
    return SettleMinutes(NAME, checkout.required(checkout.top(root)).settle_minutes)


def run(argv: Sequence[str]) -> SettleMinutes:
    parser = arguments(
        NAME, "Print the longest quiet_minutes in the policy, 0 when its mode is off. It writes nothing."
    )
    return read(parser.parse_args(argv).repo)
