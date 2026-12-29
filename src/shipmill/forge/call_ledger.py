"""Spec 155, The ledger: one JSON line per gh call shipmill's code makes, under the host's GitHub
ledger (`host/github/calls/<bucket>/<YYYY-MM-DD>.jsonl`, the UTC day of the call's start). Each
line names the call's bucket, priority, resource, kind, command, caller, GraphQL cost, result,
waits, and runs, so what spent a bucket is read from the host, not from transcripts (#1848,
#1882). A line goes in one O_APPEND write, so concurrent writers never interleave; a line that
can't be written prints one stderr line and never stops gh"""

import datetime as dt
import json
import os
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.forge.gh_kind import api_endpoint

CALLS_DAYS = 7  # a bucket's day files older than this are removed by the first line of a day
CALLER_ENV = "SHIPMILL_GH_CALLER"  # names the caller of a call gh_call.run spawns
_KEYS = (
    "at",
    "ms",
    "bucket",
    "priority",
    "resource",
    "kind",
    "command",
    "caller",
    "cost",
    "cost_from",
    "remaining",
    "reset",
    "result",
    "exit",
    "waits",
    "runs",
)


class Why(StrEnum):
    """Why a call waited"""

    RESERVE = "reserve"
    PRIMARY = "primary"
    PAST_RESET = "past_reset"
    SECONDARY = "secondary"
    AMBIGUOUS = "ambiguous"
    TRANSIENT = "transient"


class Result(StrEnum):
    """How a call ended"""

    OK = "ok"
    FAILED = "failed"
    SPENT = "spent"
    REFUSED = "refused"
    UNSURE = "unsure"
    LANDED = "landed"


class CostFrom(StrEnum):
    """Where a call's GraphQL cost came from"""

    RATE_LIMIT = "rateLimit"  # the answer's own rateLimit.cost
    REMAINING = "remaining"  # the drop in X-RateLimit-Remaining: an upper bound, others share the bucket


@dataclass(frozen=True, slots=True)
class Wait:
    seconds: float
    why: Why

    def record(self) -> dict[str, object]:
        return {"s": round(self.seconds, 3), "why": self.why.value}


@dataclass(frozen=True, slots=True)
class CallLine:
    """One call as the ledger keeps it"""

    at: dt.datetime
    ms: int
    bucket: str
    priority: str
    resource: str
    kind: str
    command: str
    caller: str
    result: Result
    exit: int
    runs: int
    cost: int | None = None
    cost_from: CostFrom | None = None
    remaining: int | None = None
    reset: dt.datetime | None = None
    waits: tuple[Wait, ...] = field(default=())

    def __post_init__(self) -> None:
        if self.at.tzinfo is None or (self.reset is not None and self.reset.tzinfo is None):
            raise ValueError("a call line's times carry their offset")
        if self.ms < 0 or self.runs < 0:
            raise ValueError("a call line's ms and runs are 0 or more")
        if (self.cost is None) != (self.cost_from is None) and self.resource == "graphql":
            raise ValueError("a GraphQL call's cost and its cost_from come together")

    def record(self) -> dict[str, object]:
        return {
            "at": self.at.astimezone(dt.UTC).isoformat(timespec="milliseconds"),
            "ms": self.ms,
            "bucket": self.bucket,
            "priority": self.priority,
            "resource": self.resource,
            "kind": self.kind,
            "command": self.command,
            "caller": self.caller,
            "cost": self.cost,
            "cost_from": None if self.cost_from is None else self.cost_from.value,
            "remaining": self.remaining,
            "reset": None if self.reset is None else self.reset.astimezone(dt.UTC).isoformat(timespec="seconds"),
            "result": self.result.value,
            "exit": self.exit,
            "waits": [wait.record() for wait in self.waits],
            "runs": self.runs,
        }

    @classmethod
    def of(cls, value: object) -> CallLine:
        """A ledger line read back; one shipmill didn't write is refused"""
        if not isinstance(value, dict) or tuple(value) != _KEYS:
            raise ValueError(f"a call line holds {', '.join(_KEYS)} in that order")
        waits = value["waits"]
        if not isinstance(waits, list):
            raise ValueError("waits must be a list")
        reset = value["reset"]
        return cls(
            at=_moment(value["at"], "at"),
            ms=_whole(value["ms"], "ms"),
            bucket=_text(value["bucket"], "bucket"),
            priority=_text(value["priority"], "priority"),
            resource=_text(value["resource"], "resource"),
            kind=_text(value["kind"], "kind"),
            command=_text(value["command"], "command"),
            caller=_text(value["caller"], "caller"),
            result=Result(value["result"]),
            exit=_number(value["exit"], "exit"),
            runs=_whole(value["runs"], "runs"),
            cost=None if value["cost"] is None else _whole(value["cost"], "cost"),
            cost_from=None if value["cost_from"] is None else CostFrom(value["cost_from"]),
            remaining=None if value["remaining"] is None else _whole(value["remaining"], "remaining"),
            reset=None if reset is None else _moment(reset, "reset"),
            waits=tuple(_wait(item) for item in waits),
        )


def _moment(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be an ISO 8601 time")
    found = dt.datetime.fromisoformat(value)
    if found.tzinfo is None:
        raise ValueError(f"{what} must carry its offset")
    return found


def _number(value: object, what: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{what} must be a whole number")
    return value


def _whole(value: object, what: str) -> int:
    found = _number(value, what)
    if found < 0:
        raise ValueError(f"{what} must be 0 or more")
    return found


def _text(value: object, what: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{what} must be a non-empty string")
    return value


def _wait(value: object) -> Wait:
    if not isinstance(value, dict) or set(value) != {"s", "why"}:
        raise ValueError("a wait holds s and why")
    seconds = value["s"]
    if not isinstance(seconds, int | float) or isinstance(seconds, bool) or seconds < 0:
        raise ValueError("a wait's s must be 0 or more seconds")
    return Wait(float(seconds), Why(value["why"]))


def command_words(args: Sequence[str]) -> str:
    """S-155-10: what a call's line names it by: gh's words up to the first flag, and for
    `gh api` its endpoint without a query string, and for `gh search` its kind alone, since its
    other words are the query; never a field value, a body, a query's text, or a token"""
    words = list(args)
    if words[:1] == ["api"]:
        endpoint = api_endpoint(words[1:]).partition("?")[0]
        return f"gh api {endpoint}".rstrip()
    kept = []
    for word in words[:2] if words[:1] == ["search"] else words:
        if word.startswith("-"):
            break
        kept.append(word)
    return " ".join(["gh", *kept])


def caller_of(environ: Mapping[str, str], argv: Sequence[str]) -> str:
    """S-155-10: CALLER_ENV when set, else the running script's file name, or `shipmill
    <subcommand>` for the CLI"""
    named = environ.get(CALLER_ENV, "").strip()
    if named:
        return named
    program = Path(argv[0]).name if argv else ""
    if program in ("shipmill", "__main__.py") or program.startswith("shipmill"):
        words = [word for word in argv[1:] if not word.startswith("-")]
        return " ".join(["shipmill", *words[:1]])
    return program or "unknown"


@dataclass(frozen=True, slots=True)
class CallLedger:
    """S-155-10: the host's call lines, one folder per bucket, one file per UTC day"""

    folder: Path

    def path(self, bucket: str, day: dt.date) -> Path:
        return self.folder / bucket / f"{day.isoformat()}.jsonl"

    def append(self, line: CallLine) -> None:
        """line in one O_APPEND write to its day's file; the day's first line removes the
        bucket's files older than CALLS_DAYS. A file that can't be written prints one stderr line"""
        day = line.at.astimezone(dt.UTC).date()
        path = self.path(line.bucket, day)
        data = (json.dumps(line.record(), separators=(",", ":")) + "\n").encode("utf-8")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            first = not path.exists()
            handle = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(handle, data)
            finally:
                os.close(handle)
            if first:
                self._prune(path.parent, day)
        except OSError as exc:
            print(
                f"shipmill: the GitHub call ledger's {path} can't be written ({exc.strerror or exc}); gh ran anyway",
                file=sys.stderr,
            )

    def _prune(self, folder: Path, today: dt.date) -> None:
        oldest = today - dt.timedelta(days=CALLS_DAYS)
        for found in folder.glob("*.jsonl"):
            try:
                day = dt.date.fromisoformat(found.stem)
            except ValueError:
                continue  # not a day file of this ledger: left as it is
            if day < oldest:
                found.unlink(missing_ok=True)

    def lines(self, since: dt.datetime, bucket: str | None = None) -> Iterator[CallLine]:
        """Every line at or after since, of bucket or of every bucket; a malformed line is refused"""
        if not self.folder.is_dir():
            return
        buckets = [self.folder / bucket] if bucket is not None else sorted(self.folder.iterdir())
        first = since.astimezone(dt.UTC).date()
        for folder in buckets:
            if not folder.is_dir():
                continue
            for path in sorted(folder.glob("*.jsonl")):
                try:
                    day = dt.date.fromisoformat(path.stem)
                except ValueError:
                    continue
                if day < first:
                    continue
                for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                    try:
                        found = CallLine.of(json.loads(text))
                    except (ValueError, json.JSONDecodeError) as exc:
                        raise ValueError(f"{path}:{number}: {exc}") from None
                    if found.at >= since:
                        yield found


def host_records(environ: Mapping[str, str], home: Path) -> Path:
    """The host's gh budget folder, `$XDG_STATE_HOME/shipmill/host/github`, `~/.local/state` when
    the variable is unset or empty; a relative one is refused, as the XDG spec says. The old
    tree's `github_budget.ledger_dir` names the same folder until its callers move"""
    base = environ.get("XDG_STATE_HOME", "")
    folder = Path(base) if base else home / ".local" / "state"
    if not folder.is_absolute():
        raise ShipmillError(
            f"XDG_STATE_HOME must be an absolute path, got {base!r}", "unset XDG_STATE_HOME, or make it absolute"
        )
    return folder / "shipmill" / "host" / "github"


def host_ledger(environ: Mapping[str, str], home: Path) -> CallLedger:
    """The host's call ledger, `calls` in its budget folder (`host_records`)"""
    return CallLedger(host_records(environ, home) / "calls")
