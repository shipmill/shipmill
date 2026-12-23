"""`shipmill budget spend` (S-155-13): what shipmill's own gh calls spent of GitHub's limits on this
host, summed from the call ledger. It reads the host's files alone, no config and no GitHub"""

import datetime as dt
import os
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.forge.budget import Bucket
from shipmill.forge.call_ledger import CALLS_DAYS, CallLedger, CallLine, Result, Why, host_ledger

NAME = "budget spend"
HELP = "what shipmill's own gh calls spent of GitHub's limits on this host, from its call ledger (spec 155)"

UNITS: Mapping[str, dt.timedelta] = {
    "m": dt.timedelta(minutes=1),
    "h": dt.timedelta(hours=1),
    "d": dt.timedelta(days=1),
}
KEPT = dt.timedelta(days=CALLS_DAYS)
"""How far back the ledger goes"""
BY_LIMIT = frozenset({Why.PRIMARY, Why.PAST_RESET, Why.SECONDARY})
"""The waits that follow a refusal by GitHub's limit"""
HELD = frozenset({Result.SPENT, Result.REFUSED})
"""The ends of a call a limit stopped: past its reset's bound, or at the budget's reserve"""


class By(StrEnum):
    """What the calls are summed by"""

    CALLER = "caller"
    COMMAND = "command"
    BUCKET = "bucket"

    def of(self, line: CallLine) -> str:
        match self:
            case By.CALLER:
                return line.caller
            case By.COMMAND:
                return line.command
            case By.BUCKET:
                return line.bucket


@dataclass(frozen=True, slots=True)
class Spent:
    """What the calls of one caller, command or bucket spent: `points`, GraphQL's; `unpriced`, the
    calls that may have spent points the ledger doesn't know, so `points` is at least the sum;
    `requests`, REST's; `refusals`, the times a limit refused a call; `waited_s`, seconds waited"""

    name: str
    calls: int
    points: int
    unpriced: int
    requests: int
    refusals: int
    waited_s: float

    @classmethod
    def of(cls, name: str, lines: Sequence[CallLine]) -> Spent:
        rest = [line for line in lines if line.resource == "core"]
        graphql = [line for line in lines if line.resource != "core"]
        return cls(
            name=name,
            calls=len(lines),
            points=sum(line.cost or 0 for line in graphql),
            unpriced=sum(line.cost is None and line.runs > 0 for line in graphql),
            requests=sum(line.runs if line.cost is None else line.cost for line in rest),
            refusals=sum((line.result in HELD) + sum(w.why in BY_LIMIT for w in line.waits) for line in lines),
            waited_s=round(sum((wait.seconds for line in lines for wait in line.waits), 0.0), 3),
        )


@dataclass(frozen=True, slots=True)
class BudgetSpend(ops.Result):
    """The buckets the calls ran on, the moment they are counted from, and a row per caller,
    command or bucket, the most points first"""

    buckets: tuple[str, ...]
    since: dt.datetime
    rows: tuple[Spent, ...]


def read(ledger: CallLedger, since: dt.datetime, by: By = By.CALLER, bucket: Bucket | None = None) -> BudgetSpend:
    """The ledger's calls at or after since, of bucket or of every bucket, summed by `by`"""
    named: defaultdict[str, list[CallLine]] = defaultdict(list)
    buckets: set[str] = set()
    try:
        for line in ledger.lines(since, None if bucket is None else bucket.name):
            named[by.of(line)].append(line)
            buckets.add(line.bucket)
    except ValueError as exc:
        raise ShipmillError(f"the call ledger can't be read: {exc}", "move the file it names away") from exc
    rows = sorted(
        (Spent.of(name, lines) for name, lines in named.items()),
        key=lambda row: (-row.points, -row.requests, -row.calls, row.name),
    )
    return BudgetSpend(NAME, tuple(sorted(buckets)), since, tuple(rows))


def age(text: str) -> dt.timedelta:
    """How far back `--since` goes, such as `30m`, `1h` or `7d`, within the days the ledger keeps"""
    count, unit = text[:-1], UNITS.get(text[-1:])
    # five digits hold the ledger's days in minutes, and no number of them overflows a timedelta
    if unit is not None and count.isascii() and count.isdigit() and len(count) <= 5:
        found = int(count) * unit
        if dt.timedelta(0) < found <= KEPT:
            return found
    raise ops.refuse(
        ops.Code.BAD_ARGUMENTS,
        f"--since is a time such as 30m, 1h or 2d, at most {CALLS_DAYS}d, the days the ledger keeps; got {text!r}",
    )


def bucket_named(text: str) -> Bucket:
    try:
        return Bucket(text)
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc


def run(argv: Sequence[str]) -> BudgetSpend:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("--bucket", metavar="B", help="one bucket: host, or app-<app id>-<owner> (default: every one)")
    parser.add_argument("--since", default="1h", metavar="AGE", help="how far back: <n>m, <n>h or <n>d (default: 1h)")
    parser.add_argument("--by", choices=[by.value for by in By], default=By.CALLER.value, help="default: caller")
    args = parser.parse_args(argv)
    return read(
        host_ledger(os.environ, Path.home()),
        dt.datetime.now(dt.UTC) - age(args.since),
        By(args.by),
        None if args.bucket is None else bucket_named(args.bucket),
    )
