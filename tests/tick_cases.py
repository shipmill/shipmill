"""The gate's whole-tick cases (spec 173 section 2): `gate`, `tick_walk` and `walk` as the tests call
them, each call's results compared with the golden files in tests/golden/gate/.

A test imports the three from here, never from shipmill, and calls them with the old signatures. A
call runs the tick with its effects watched, writes down what it did and compares that with the record
kept under the test's id and the call's number. A field that differs fails the test, naming the case
and the field; so does a test that makes fewer or more calls than its record holds.

What a record holds, a key left out when there was nothing:

- decision: the tick's `--json` answer, or what `tick_walk` and `walk` returned
- lines, listing_by: the text `shipmill gate` prints, and each view of a dry run's listing
- printed: what the call wrote to stdout and stderr itself
- exit, or refused with the error's kind, message and fix
- files: each file of the state folders the call changed, as it left it; None for one it deleted
- effects, in order: sessions started and stopped, claims, git's writes, helpers, comments, issues

What varies between runs is fixed where the test gives none (the clock, the timer, session ids and the
version) or written as a placeholder: a temporary path, the checkout of shipmill, Python, the home
folder, the running version, a commit, a credential's id and a token's value.

To record again, on purpose only (a slice records the cases it names, spec 173 section 2):

    SHIPMILL_TICK_RECORD=1 uv run pytest -q tests/test_gate_tick.py

A test with a call that starts no session has a second item, `<test>@v2` (tests/conftest.py makes it): the
same body, each such call decided by v2's tick (tests/tick_v2.py, S-173-21) and any other by the old gate, on
the same state files, all held to the same record. `runs_v2` picks the calls.

A test recorded replaces its own record alone, and `uv run python -m tests.tick_cases` then drops the
records of tests that are gone. Slice 22 of spec 173 deletes this file and the golden files."""

import ast
import contextlib
import dataclasses
import datetime as dt
import enum
import fcntl
import functools
import hashlib
import inspect
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence, Set
from pathlib import Path
from typing import Any, TextIO

import pytest

from shipmill import gate as old_gate
from shipmill import refused
from shipmill.cli import _gate_exit
from shipmill.domain.gate.change_check import Changes, Source
from shipmill.domain.gate.claim import Claim
from shipmill.domain.gate.credential import ApiKey, Token
from shipmill.domain.gate.gate_records import Handed, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.start import Held
from shipmill.domain.gate.walked import Live, Met, Pick, Sweep, Walked
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import Holder
from shipmill.domain.reference import ItemRef
from shipmill.errors import ReleaseError
from shipmill.host.claude import credential_id
from shipmill.host.claude_session import Claude, ClaudeCli
from shipmill.host.git import Git
from shipmill.policy.sandbox import MACOS
from shipmill.reconcile import walk as v2_walk
from shipmill.reconcile.walk import WalkInput
from shipmill.requires import running as running_version
from shipmill.version import Version
from shipmill.views.gate import LISTING_VIEWS

from . import tick_reads, tick_v2

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden" / "gate"
RECORD = "SHIPMILL_TICK_RECORD"  # set: write the golden files instead of comparing with them
VERSION = Version(9, 9, 9)  # the gate's version where a test gives none
SHOWN = 8  # the differences a failure names
# S-173-14 typed a hold's holder. For these clauses it was the text of the item when that item is of the same
# repo, which now reads nobody with the item in `on`. The golden files keep the text, so the comparison
# writes it the old way; any other holder is compared as it is. It goes with the golden files (slice 22)
ITEMS_OWN = (Clause.BLOCKER, Clause.SPEC, Clause.REVERT)

type Json = Any
type Effect = dict[str, Json]


# --- One test's calls ---------------------------------------------------------------------------


V2 = "@v2"  # ends the id of a test's second item
LEFT = frozenset(
    {
        "test_gate_claims::test_s102_3_of_two_gates_that_read_no_claim_only_the_first_to_create_the_ref_launches",
        "test_gate_claims::test_s102_8_a_land_due_launch_claims_its_pull_request_and_a_lost_race_starts_nothing",
        "test_gate_hands::test_s061_13_a_hand_off_no_longer_due_starts_nothing_and_writes_no_cursor",
        "test_gate_real_ticks::test_a_claim_that_fails_for_want_of_a_network_starts_nothing[commit]",
        "test_gate_headless::test_s005_22_an_entry_that_cant_go_fails_the_tick_with_its_fix",
        "test_gate_verify::test_s064_6_a_malformed_verify_json_fails_the_tick_before_any_session",
        "test_sandbox_grant_labels::test_a_labels_read_that_fails_fails_the_tick",
        "test_sandbox_preflight::test_s087_13_a_bypassing_default_mode_fails_the_tick_and_starts_no_session",
        "test_sandbox_preflight::test_s087_13_a_widening_settings_file_fails_the_tick_and_starts_no_session",
        "test_sandbox_preflight::test_s087_13_the_checkouts_sandbox_key_fails_the_tick",
        "test_sandbox_preflight::test_s087_17_a_host_that_cant_confine_fails_the_tick_and_starts_no_session",
    }
)
"""Tests whose calls start no session and yet reach a launch, which slice 17 of spec 173 writes (S-173-23)"""


@dataclasses.dataclass
class Case:
    """One test: its id, the folder pytest gives its temporary paths under, and its calls so far"""

    id: str
    base: Path
    golden: Path = GOLDEN
    record: bool = False
    calls: list[Json] = dataclasses.field(default_factory=list)
    commits: dict[str, str] = dataclasses.field(default_factory=dict)  # a commit -> its placeholder
    sessions: int = 0  # the session ids given out
    reads: list[tick_reads.Record | None] = dataclasses.field(default_factory=list)  # of GitHub, by call
    decided_by_v2: bool = False  # the call that runs, or ran last

    @property
    def v2(self) -> bool:
        return self.id.endswith(V2)

    @property
    def file(self) -> Path:
        """tests/test_x.py::test_y[z] -> <golden>/test_x.json"""
        return self.golden / f"{Path(self.id.partition('::')[0]).stem}.json"

    @property
    def name(self) -> str:
        return record_name(self.id)

    @property
    def test(self) -> str:
        """The test's key in the counts of reads, which are of the repo's own records alone"""
        return f"{self.file.stem}::{self.name}"

    def read(self, counts: Mapping[str, int]) -> None:
        """What the last call read of GitHub, held to its record"""
        self.reads[-1] = dict(sorted(counts.items()))
        if self.record or self.golden != GOLDEN:
            return
        kept = tick_reads.load().get(self.test, [])
        number = len(self.reads)
        if self.decided_by_v2 and number <= len(kept):
            if above := list(tick_reads.more(kept[number - 1] or {}, counts)):
                raise AssertionError(f"{self.id}, tick {number} read more of GitHub: {'; '.join(above)}")
            return
        if number > len(kept) or kept[number - 1] != self.reads[-1]:
            said = kept[number - 1] if number <= len(kept) else "no record"
            raise AssertionError(f"{self.id}, tick {number} read {self.reads[-1]} of GitHub, not {said}")

    def session(self) -> uuid.UUID:
        """The next session id: the test's calls count on, as two ticks never share one"""
        self.sessions += 1
        return uuid.UUID(int=(0x5E55 << 112) | (4 << 76) | (8 << 60) | self.sessions)

    def made(self, call: Json) -> None:
        """Compare one more call with its record, or keep it to be written"""
        self.calls.append(call)
        self.reads.append(None)
        if self.record:
            return
        kept = [hosted(call) for call in load(self.file).get(self.name, [])]
        number = len(self.calls)
        if number > len(kept):
            raise AssertionError(f"{self.id}, tick {number}: no such record in {self.file}; {again(self.id)}")
        found = list(differences(kept[number - 1], call))
        if found:
            more = f"\n  and {len(found) - SHOWN} more" if len(found) > SHOWN else ""
            told = "".join(f"\n  {line}" for line in found[:SHOWN])
            raise AssertionError(f"{self.id}, tick {number} differs from {self.file}:{told}{more}")

    def ended(self) -> None:
        """The test passed: write its record, or hold it to as many calls as its record has"""
        if self.record:
            save(self.file, self.name, self.calls)
            if self.golden == GOLDEN:
                tick_reads.save(self.test, self.reads)
            return
        kept = len(load(self.file).get(self.name, []))
        if kept != len(self.calls):
            raise AssertionError(f"{self.id}: {len(self.calls)} tick(s) where {self.file} holds {kept}")


def hosted(kept: Json, platform: str = sys.platform) -> Json:
    """A record as this platform's tick gives it: `allowLocalBinding`, which a launch opens on macOS
    alone (S-087-26), is left out off it, so a tick there that opens it still differs. Record on macOS"""
    if platform == MACOS:
        return kept
    if isinstance(kept, dict):
        return {k: hosted(v, platform) for k, v in kept.items() if k != "allowLocalBinding"}
    return [hosted(v, platform) for v in kept] if isinstance(kept, list) else kept


def unversioned(text: str) -> str:
    """The running version as a placeholder, since each release changes it"""
    return _version().sub("<version>", text)


@functools.cache
def _version() -> re.Pattern[str]:
    """Read from the package's metadata once a process, since every text of a record is searched"""
    return re.compile(rf"(?<![\w.]){re.escape(str(running_version()))}(?![\w.])")


def record_name(test: str) -> str:
    """A test's name in its golden file; a parameter may hold the running version"""
    return unversioned(test.partition("::")[2].removesuffix(V2))


def starts_none(record: Json) -> bool:
    """Whether a whole-tick call's record names no session, a start that failed included"""
    decision = record.get("decision")
    if decision is not None and decision["launched"] is not None:
        return False
    return not any("start" in effect for effect in record.get("effects", []))


def again_by_v2(test: str) -> bool:
    """Whether a test has a call for v2's tick to decide"""
    case = Case(test, Path())
    if case.test in LEFT:
        return False
    calls = load(case.file).get(case.name, [])
    whole = tick_reads.load().get(case.test, [])  # None for a call of the walk alone
    return any(reads is not None and starts_none(call) for call, reads in zip(calls, whole, strict=False))


def runs_v2(case: Case) -> bool:
    """Whether v2's tick decides the case's next call: one whose record names no session"""
    if not case.v2:
        return False
    kept, number = load(case.file).get(case.name, []), len(case.calls)
    return number < len(kept) and starts_none(kept[number])


def again(test: str) -> str:
    return f"record it with {RECORD}=1 uv run pytest '{test}'"


@functools.cache
def _read(path: Path, stamp: tuple[int, int]) -> dict[str, list[Json]]:
    """The file's records, parsed once a process for each stamp: its modification time and size"""
    found = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(found, dict):
        raise ValueError(f"{path} is no golden file")
    return found


def load(path: Path) -> dict[str, list[Json]]:
    """A golden file's records by test, {} without the file. Every call opens it, since the test map
    (tests/testmap.py) links a file to the tests that open it; it is parsed again only once it changed"""
    if not path.is_file():
        return {}
    with path.open("rb") as file:
        at = os.fstat(file.fileno())
    return _read(path, (at.st_mtime_ns, at.st_size))


def written(records: Mapping[str, list[Json]]) -> str:
    """The tests in order, one line for each field of a call, and for each file and effect; the keys in a
    record as the tick wrote them, whose order is kept"""

    def flat(value: Json) -> str:
        return json.dumps(value, ensure_ascii=False)

    def field(name: str, value: Json) -> str:
        if name == "files":
            rows = ",\n".join(f"   {flat(k)}: {flat(v)}" for k, v in value.items())
            return f"  {flat(name)}: {{\n{rows}\n  }}"
        if name == "effects":
            rows = ",\n".join(f"   {flat(v)}" for v in value)
            return f"  {flat(name)}: [\n{rows}\n  ]"
        return f"  {flat(name)}: {flat(value)}"

    def call(found: Json) -> str:
        return " {\n" + ",\n".join(field(k, v) for k, v in found.items()) + "\n }"

    tests = (f"{flat(name)}: [\n" + ",\n".join(map(call, calls)) + "\n]" for name, calls in sorted(records.items()))
    return "{\n" + ",\n".join(tests) + "\n}\n"


def save(path: Path, name: str, calls: list[Json]) -> None:
    """Put one test's record in its file; a lock keeps pytest's workers apart"""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = Path(tempfile.gettempdir()) / f"tick-cases-{hashlib.sha256(str(path).encode()).hexdigest()[:16]}.lock"
    with lock.open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        records = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        records.pop(name, None)
        if calls:
            records[name] = calls
        path.write_text(written(records), encoding="utf-8")


def differences(kept: Json, now: Json, at: str = "") -> Iterator[str]:
    """Each place two records differ, by its path: `effects[0].start.prompt[3]: 'a' is now 'b'`"""
    if isinstance(kept, dict) and isinstance(now, dict):
        for key in [*kept, *(k for k in now if k not in kept)]:
            here = f"{at}.{key}" if at else str(key)
            if key not in now:
                yield f"{here}: {short(kept[key])} is gone"
            elif key not in kept:
                yield f"{here}: {short(now[key])} is new"
            else:
                yield from differences(kept[key], now[key], here)
        if set(kept) == set(now) and list(kept) != list(now):
            yield f"{at}: the keys' order {list(kept)} is now {list(now)}"
    elif isinstance(kept, list) and isinstance(now, list):
        for i, (a, b) in enumerate(zip(kept, now, strict=False)):
            yield from differences(a, b, f"{at}[{i}]")
        for i, a in enumerate(kept[len(now) :], len(now)):
            yield f"{at}[{i}]: {short(a)} is gone"
        for i, b in enumerate(now[len(kept) :], len(kept)):
            yield f"{at}[{i}]: {short(b)} is new"
    elif type(kept) is not type(now) or kept != now:
        yield f"{at}: {short(kept)} is now {short(now)}"


def short(value: Json) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 300 else f"{text[:300]}..."


_CASE: list[Case] = []  # the test that runs, set by tests/conftest.py around its body


@contextlib.contextmanager
def running(case: Case) -> Iterator[None]:
    """A test's body: its calls are the case's, and once it passed the case has ended"""
    _CASE.append(case)
    refused.begin()  # a refused key is told once a command: a test is a new one, whatever ran before it
    try:
        yield
        case.ended()
    finally:
        _CASE.pop()


def current() -> Case:
    if not _CASE:
        raise RuntimeError("a tick runs outside a test's body, so it has no case to be recorded under")
    return _CASE[-1]


# --- What a tick did, as JSON -------------------------------------------------------------------


def plain(value: object) -> Json:
    """A value as JSON: a dataclass as its fields, one that holds a single field as that field, and
    None, False and empty fields left out, so a type may gain a field or a new home. A token is its kind"""
    match value:
        case Token():
            return "<api key>" if isinstance(value, ApiKey) else "<token>"
        case enum.Enum():
            return plain(value.value)
        case None | bool() | int() | float() | str():
            return value
        case dt.datetime() | dt.date():
            return value.isoformat()
        case dt.timedelta():
            return value.total_seconds()
        case Path() | uuid.UUID() | Version():
            return str(value)
        case bytes():
            return value.decode(errors="replace")
        case Mapping():
            return {str(plain(k)): plain(v) for k, v in value.items()}
        case Set():
            return sorted((plain(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
        case Sequence():
            return [plain(v) for v in value]
    if dataclasses.is_dataclass(value):
        names = [f.name for f in dataclasses.fields(value)]
        if len(names) == 1:
            return plain(getattr(value, names[0]))
        held = {n: plain(getattr(value, n)) for n in names}
        if isinstance(value, Held) and value.clause in ITEMS_OWN and value.holder is Holder.NOBODY and value.on:
            held["holder"] = str(value.on)
        return {n: v for n, v in held.items() if v is not None and v is not False and v not in ("", [], {})}
    raise TypeError(f"a tick's record can't hold {type(value).__name__}: {value!r}")


def error(exc: BaseException) -> Json:
    """How a call failed, its fix beside its message"""
    found = {"kind": type(exc).__name__, "message": lines(str(exc))}
    fix = getattr(exc, "fix", None)
    return found if fix is None else found | {"fix": fix}


def lines(text: str) -> Json:
    """A text of one line as itself, any other as its lines, so a difference names one"""
    return text.split("\n") if "\n" in text else text


def content(data: bytes) -> Json:
    """A state file: as JSON, or JSON by line, when a form the gate writes gives the same bytes back, else its
    lines, so no byte of a file goes unrecorded"""
    if data.startswith(SQLITE):
        return {"sqlite": tables(data)}
    text = data.decode("utf-8")
    for form, (read, write) in FORMS.items():
        try:
            found = read(text)
        except json.JSONDecodeError:
            continue
        if write(found) == text:
            return {form: found}
    return {"lines": text.split("\n")}


SQLITE = b"SQLite format 3\0"


def tables(data: bytes) -> list[str]:
    """A database as the SQL that makes it: its pages differ from one SQLite to the next"""
    whole = bytearray(data)
    whole[18:20] = b"\1\1"  # a file in WAL mode can't be read from memory
    with contextlib.closing(sqlite3.connect(":memory:")) as held:
        held.deserialize(bytes(whole))
        return list(held.iterdump())


def rows_of(text: str) -> Json:
    return [json.loads(row) for row in text.splitlines()]


FORMS: dict[str, tuple[Callable[[str], Json], Callable[[Json], str]]] = {
    "json": (json.loads, lambda found: json.dumps(found, indent=2) + "\n"),
    "json line": (json.loads, lambda found: json.dumps(found) + "\n"),
    "jsonl": (rows_of, lambda rows: "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)),
    "jsonl spaced": (rows_of, lambda rows: "".join(json.dumps(r) + "\n" for r in rows)),
}


def files(folders: Mapping[str, Path | None]) -> dict[str, bytes]:
    """Every file of the state folders, by its folder's name and its path there"""
    found = {}
    for name, folder in folders.items():
        if folder is not None and folder.is_dir():
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    found[f"{name}/{path.relative_to(folder).as_posix()}"] = path.read_bytes()
    return found


def changed(before: Mapping[str, bytes], after: Mapping[str, bytes]) -> dict[str, Json]:
    """Each file a call wrote or deleted"""
    names = sorted({*before, *after})
    return {n: content(after[n]) if n in after else None for n in names if before.get(n) != after.get(n)}


@dataclasses.dataclass(frozen=True)
class Given:
    """What a call was given that varies: its checkout or state folder, its time, and what of a credential
    must not be kept, a token's value and its credential's id, each with its placeholder"""

    root: Path | None = None
    now: dt.datetime | None = None
    secrets: Callable[[], Mapping[str, str]] = dict


def owned(base: Path, root: Path | None) -> list[str]:
    """The test's own folder under pytest's, which root is in"""
    if root is None:
        return []
    return [
        path.relative_to(b).parts[0]
        for path, b in ((root, base), (root.resolve(), base.resolve()))
        if path.is_relative_to(b)
    ][:1]


SLUG = re.compile(r"[^A-Za-z0-9]")  # what Claude Code writes as - in a project folder's name
TIME = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?P<seconds>:\d\d(?:\.\d+)?)?(?:\+00:00|Z)?")
REAL = 30 * 24 * 60  # minutes: a time further from the real clock is one the test names
USER = re.compile(r"\b(uid|chown) (\d+)\b")
COMMIT = re.compile(r"(?<![0-9a-f])[0-9a-f]{40}(?![0-9a-f])")


class Scrub:
    """What differs from one run or machine to the next, as placeholders"""

    def __init__(self, case: Case, given: Given) -> None:
        self.case = case
        self.secrets = given.secrets()
        # a test that takes the real clock, whose microseconds tell it from a time a test names
        self.now = given.now if given.now is not None and given.now.microsecond else None
        bases = [str(case.base.resolve()), str(case.base)]  # the longer first: /private/var before /var
        under = "|".join(re.escape(b) for b in bases)
        self.slugs = [SLUG.sub("-", f"{b}/{own}") for b in bases for own in owned(case.base, given.root)]
        self.temporary = re.compile(rf"(?:{under})(?:/[\w.-]+)?")
        self.fixed = {
            str(ROOT): "<shipmill>",
            sys.executable: "<python>",
            str(Path(sys.executable).resolve()): "<python>",
            str(Path.home()): "<home>",
        }

    def text(self, text: str) -> str:
        for value, name in self.secrets.items():
            text = text.replace(value, name)
        text = self.temporary.sub("<tmp>", text)
        for slug in self.slugs:
            text = text.replace(slug, "<tmp>")
        for value, name in sorted(self.fixed.items(), key=lambda pair: -len(pair[0])):
            text = text.replace(value, name)
        text = USER.sub(self.user, text)
        text = COMMIT.sub(self.commit, text)
        if self.now is not None:
            text = TIME.sub(self.time, text)
        return unversioned(text)

    def time(self, found: re.Match[str]) -> str:
        """A time by its distance from the tick's, to the minute; one written without its seconds, to
        five, since cutting them off moves it by up to one"""
        assert self.now is not None
        at = dt.datetime.fromisoformat(found[0])
        step = 1 if found["seconds"] else 5
        away = round(((at if at.tzinfo else at.replace(tzinfo=dt.UTC)) - self.now).total_seconds() / 60 / step) * step
        return found[0] if abs(away) > REAL else f"<now {away:+} min>" if away else "<now>"

    def user(self, found: re.Match[str]) -> str:
        """This process's user, and the next one, which a test takes for another"""
        away = int(found[2]) - os.getuid()
        return f"{found[1]} <uid{'' if away == 0 else '+1'}>" if away in (0, 1) else found[0]

    def commit(self, found: re.Match[str]) -> str:
        sha = found[0]
        if len(set(sha)) <= 2:  # a test's own, such as "a" * 40, which is no commit of a checkout
            return sha
        return self.case.commits.setdefault(sha, f"<commit {len(self.case.commits) + 1}>")

    def __call__(self, value: Json) -> Json:
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {self.text(k): "<pid>" if k == "pid" and v == os.getpid() else self(v) for k, v in value.items()}
        return [self(v) for v in value] if isinstance(value, list) else value


# --- The effects, watched where they leave the tick ---------------------------------------------


OWN_FILES = frozenset({"helpers", "listing kept"})  # effects that write shipmill's own files alone (D-237)


def outside_ops() -> str | None:
    """The module of `reconcile` that asked for what runs now, when no operation stands between; None when one
    does, or when no tick of `reconcile` asked"""
    frame = inspect.currentframe()
    while frame is not None:
        name = str(frame.f_globals.get("__name__", ""))
        if name.startswith("shipmill.ops."):
            return None
        if name.startswith("shipmill.reconcile."):
            return f"{name}.{frame.f_code.co_name}"
        frame = frame.f_back
    return None


class Effects:
    """The tick's effects in their order"""

    def __init__(self) -> None:
        self.seen: list[Effect] = []
        self.v2 = False  # v2's tick decides, so each effect of it on GitHub or the machine is an operation's

    def did[T](self, kind: str, what: Json, act: Callable[[], T]) -> T:
        """act, written down before it runs, so one it starts comes after it, with how it failed"""
        if self.v2 and kind not in OWN_FILES and (caller := outside_ops()) is not None:
            raise AssertionError(f"{kind} {what} by {caller}, no operation's (S-173-22)")
        effect: Effect = {kind: what}
        self.seen.append(effect)
        try:
            return act()
        except Exception as exc:
            effect["failed"] = error(exc)
            raise


class Watched:
    """An object the tick was given, its writes noted: a call whose name reads doesn't hold"""

    def __init__(self, real: Any, effects: Effects, kind: str, reads: frozenset[str]) -> None:
        self._real, self._effects, self._kind, self._reads = real, effects, kind, reads

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._real, name)
        if not callable(found) or name in self._reads:
            return found

        def call(*args: Any, **kwargs: Any) -> Any:
            what = [plain(a) for a in args] + ([plain(kwargs)] if kwargs else [])
            told = [lines(w) if isinstance(w, str) else w for w in what]
            return self._effects.did(self._kind, [name, *told], lambda: found(*args, **kwargs))

        return call


def words(text: str) -> frozenset[str]:
    return frozenset(text.split())


CLAIM_READS = words("matching_refs commit_messages ref_tip")
GITHUB_READS = words(
    "open_issues milestone open_milestones milestone_issues issue_closes app_id merge_commit find_issue"
    " labelled_issues open_labelled_issues label_names described_labels open_labelled label_waits merge_methods"
    " pull_body deployments deployment_statuses workflow_runs run_state open_pull_requests merged_pull_requests"
    " active_runs shipped_pulls expedite_outcomes"
)


class WatchedClaude:
    """Claude Code, each session it starts or stops noted. A start holds the command line too, as
    ClaudeCli builds it from the same call, with the names of the variables it adds"""

    def __init__(self, real: Claude, effects: Effects) -> None:
        self._real, self._effects = real, effects

    @property
    def args(self) -> tuple[str, ...]:
        return self._real.args

    def sessions(self, workspace: Path, repo: str) -> list[Session]:
        return self._real.sessions(workspace, repo)

    def _command(self, text: str, start: Callable[[ClaudeCli], object]) -> Json:
        """The command and the names of its environment. Its prompt is kept beside it, once"""
        found: Json = {}

        def shown(cmd: list[str]) -> list[Json]:
            argv: list[Json] = ["<prompt>" if a == text else a for a in cmd]
            if "--settings" in cmd:
                at = cmd.index("--settings") + 1
                settings = json.loads(cmd[at])
                argv[at] = settings | {"env": sorted(settings.get("env", {}))}
            return argv

        def spawn(cmd: list[str], cwd: Path, log: Path, env: Mapping[str, str]) -> int:
            found.update(argv=shown(cmd), folder=str(cwd), log=str(log), env=sorted(env))
            return 0

        def run(cmd: list[str], cwd: Path, env: Mapping[str, str] | None = None) -> str:
            found.update(argv=shown(cmd), folder=str(cwd), env=sorted(env or {}))
            return "claude attach 00000000"

        start(ClaudeCli(self._real.args, run=run, spawn=spawn, environ={}, run_in=run))
        return found | {"prompt": text.split("\n")}

    def launch(
        self, workspace: Path, name: str, text: str, env: Mapping[str, str] | None = None, token: Token | None = None
    ) -> str:
        what = (
            {}
            if isinstance(token, ApiKey)
            else self._command(text, lambda cli: cli.launch(workspace, name, text, env, token))
        )
        return self._effects.did("start", what, lambda: self._real.launch(workspace, name, text, env, token))

    def start(
        self, workspace: Path, name: str, text: str, session: uuid.UUID, log: Path, *args: Any, **kwargs: Any
    ) -> int:
        what = self._command(text, lambda cli: cli.start(workspace, name, text, session, log, *args, **kwargs))
        return self._effects.did(
            "start", what, lambda: self._real.start(workspace, name, text, session, log, *args, **kwargs)
        )

    def stop(self, session: str) -> None:
        self._effects.did("stop", session, lambda: self._real.stop(session))


GIT_READS = words(
    "cat-file check-ignore config diff fetch for-each-ref log ls-files ls-remote ls-tree merge-base patch-id remote"
    " rev-list rev-parse show show-ref status symbolic-ref tag --version"
)


def watched_git(git: Git, effects: Effects) -> Git:
    """git itself, of its own class and with its own state, each command that writes noted"""
    kind = type(git)

    def _proc(self: Any, args: tuple[str, ...], *rest: Any) -> Any:
        if args[0] not in GIT_READS and args[:2] != ("worktree", "list"):
            return effects.did("git", list(args), lambda: kind._proc(self, args, *rest))
        return kind._proc(self, args, *rest)

    watched = type(kind.__name__, (kind,), {"_proc": _proc})
    seen: Git = object.__new__(watched)
    seen.__dict__ = git.__dict__  # one state, so what the tick reads once is read once, and a test sees it
    return seen


# --- The three calls ----------------------------------------------------------------------------


def call[R](
    case: Case,
    folders: Mapping[str, Path | None],
    given: Given,
    effects: Effects,
    run: Callable[[], R],
    told: Callable[[R], Json],
    counts: tick_reads.Counts | None = None,
) -> R:
    """Run one call and hold what it did to its record"""
    before = files(folders)
    out, err = Tee(sys.stdout), Tee(sys.stderr)

    def done(found: Json) -> None:
        printed = {name: lines(tee.kept.getvalue()) for name, tee in (("out", out), ("err", err)) if tee.kept.tell()}
        found |= {"printed": printed, "files": changed(before, files(folders)), "effects": effects.seen}
        case.made(Scrub(case, given)({k: v for k, v in found.items() if v not in ({}, [])}))
        if counts is not None:
            case.read(counts)

    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            result = run()
    except Exception as exc:
        done({"refused": error(exc)})
        raise
    done(told(result))
    return result


class Tee(io.TextIOBase):
    """A stream that keeps what it passes on"""

    def __init__(self, real: TextIO) -> None:
        super().__init__()
        self.real = real
        self.kept = io.StringIO()

    def write(self, text: str) -> int:
        self.kept.write(text)
        return self.real.write(text)

    def flush(self) -> None:
        self.real.flush()


def bound(old: Callable[..., object], args: Sequence[Any], kwargs: Mapping[str, Any]) -> dict[str, Any]:
    """A call's arguments by name, the ones it leaves to their defaults left out"""
    return dict(inspect.signature(old).bind(*args, **kwargs).arguments)


def recorded[**P, R](old: Callable[P, R], how: Callable[[Case, dict[str, Any]], R]) -> Callable[P, R]:
    """old's signature, run by how"""

    @functools.wraps(old)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        return how(current(), bound(old, args, kwargs))

    return run


def _gate(case: Case, given: dict[str, Any]) -> Any:
    effects = Effects()
    counts = tick_reads.watched(given)
    git: Git = given["git"]
    now: dt.datetime = given["now"]
    dry_run = bool(given.get("dry_run", False))
    tokens: list[Token] = []

    def when(name: str, wrap: Callable[[Any], Any]) -> None:
        if given.get(name) is not None:
            given[name] = wrap(given[name])

    def credential(read: Callable[[], Any]) -> Callable[[], Any]:
        def run() -> Any:
            found = read()
            if found.token is not None:
                tokens.append(found.token)
            return found

        return run

    def secrets() -> dict[str, str]:
        found = {}
        for token in tokens:
            found[token.value] = "<token>"
            found[credential_id(token)] = "<credential>"
        return found

    def claims(make: Callable[[], Any]) -> Callable[[], Any]:
        def run() -> Any:
            hub = make()
            return None if hub is None else Watched(hub, effects, "claim", CLAIM_READS)

        return run

    def github(kind: str) -> Callable[[Any], Any]:
        return lambda real: Watched(real, effects, kind, GITHUB_READS)

    def progress(make: Callable[[], Any]) -> Callable[[], Any]:
        def run() -> Any:
            write = make()
            if write is None:
                return None
            return lambda number, text: effects.did("comment", [number, lines(text)], lambda: write(number, text))

        return run

    def pruned(prune: Callable[[dt.datetime, bool], Any]) -> Callable[[dt.datetime, bool], Any]:
        def run(at: dt.datetime, dry: bool) -> Any:
            return effects.did("prune", {"dry_run": dry}, lambda: prune(at, dry))

        return run

    def listing(through: Callable[..., Any]) -> Callable[..., Any]:
        """The list read a tick makes through the item cache, which keeps what it gave"""

        def run(folder: Path, repo: str, login: str | None, read: Callable[[], Any], clock: Any) -> Any:
            def kept() -> Any:
                found = read()
                effects.did("listing kept", plain(found), lambda: None)
                return found

            return through(folder, repo, login, kept, clock)

        return run

    given["claude"] = WatchedClaude(given["claude"], effects)
    given["worktrees"] = pruned(given["worktrees"])
    when("stop", lambda real: lambda pid: effects.did("signal", pid, lambda: real(pid)))
    when("app_env", lambda real: lambda who: effects.did("helpers", who.login, lambda: real(who)))
    when("credential", credential)
    when("claims", claims)
    when("progress", progress)
    when("upgrades", lambda u: dataclasses.replace(u, as_app=lambda who: github("upgrade")(u.as_app(who))))
    when("permissions", lambda s: dataclasses.replace(s, writer=lambda who: github("permission")(s.writer(who))))
    when("cache", listing)
    given.setdefault("clock", lambda: now)
    given.setdefault("timer", lambda: 0.0)
    given.setdefault("new_session", case.session)
    given.setdefault("version", lambda: VERSION)
    given.setdefault("started", lambda pid: None)  # a fake's pid may be a real process here
    given["git"] = watched_git(git, effects)
    case.decided_by_v2 = runs_v2(case)
    if case.decided_by_v2:
        given["decide"], effects.v2 = tick_v2.decided, True
    seams = given.get("host_seams")
    folders = {
        "state": state_of(git),
        "pauses": given.get("pauses"),
        "host": None if seams is None else seams.folder,
    }

    def told(found: Any) -> Json:
        decision, launched, waiting, removed = found
        shown = functools.partial(old_gate.tick_lines, decision, launched, waiting, removed, dry_run)
        record: Json = {
            "decision": plain(old_gate.tick_record(decision, launched, waiting, removed, dry_run)),
            "lines": shown(),
            "exit": _gate_exit(decision),
        }
        if decision.listing is not None:
            record["listing_by"] = {v: shown(v) for v in LISTING_VIEWS[1:]}
        return record

    return call(case, folders, Given(git.root, now, secrets), effects, lambda: old_gate.gate(**given), told, counts)


def state_of(git: Git) -> Path | None:
    """The gate's state folder, None where the checkout is no repository, which the tick then refuses"""
    try:
        return old_gate.state_dir(git)
    except ReleaseError:
        return None


def _tick_walk(case: Case, given: dict[str, Any]) -> Any:
    def told(found: Any) -> Json:
        return {"decision": plain(found)}

    run = functools.partial(old_gate.tick_walk, **given)
    return call(case, {"state": given["state"]}, Given(given["state"]), Effects(), run, told)


def old_walk_call(
    source: Source,
    changes: Changes,
    swept: Sweep,
    handed: Handed,
    now: dt.datetime,
    retry: dt.timedelta,
    lands: bool,
    dead: str | None = None,
    idle_days: int = 0,
    waited_read: Mapping[ItemRef, WaitedItem] | None = None,
    claimed: Callable[[], Mapping[int, Claim]] | None = None,
    questions: int | None = None,
    pick: Pick | None = None,
    *,
    room: int = 1,
    one_each: bool = False,
    live: Live | None = None,
    cleared: Mapping[int, dt.datetime] | None = None,
    wip: int | None = None,
    trace: dict[int, Met] | None = None,
) -> Walked:
    """The walk by the arguments it took before it had a `WalkInput` (S-173-19), as the cases call it"""
    given = WalkInput(
        source,
        changes,
        swept,
        handed,
        now,
        retry,
        lands,
        None if dead is None else GateSession(dead),
        idle_days,
        waited_read or {},
        claimed,
        questions,
        pick,
        room=room,
        one_each=one_each,
        live=live or Live(),
        cleared=cleared or {},
        wip=wip,
    )
    return v2_walk.walk(given, trace)


def _walk(case: Case, given: dict[str, Any]) -> Any:
    def told(found: Any) -> Json:
        return {"decision": plain(found)}

    return call(case, {}, Given(), Effects(), functools.partial(old_walk_call, **given), told)


gate = recorded(old_gate.gate, _gate)
tick_walk = recorded(old_gate.tick_walk, _tick_walk)
walk = recorded(old_walk_call, _walk)


# --- The records on disk ------------------------------------------------------------------------


def gone(golden: Path, tests: Path) -> list[tuple[Path, str]]:
    """Each record whose test its file no longer declares"""
    found = []
    for path in sorted(golden.glob("*.json")):
        source = tests / f"{path.stem}.py"
        tree = ast.parse(source.read_text(encoding="utf-8")) if source.is_file() else ast.Module([], [])
        names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        found += [(path, name) for name in load(path) if name.partition("[")[0].rpartition("::")[2] not in names]
    return found


class Collected:
    """A pytest plugin that keeps the ids of the tests it collects"""

    def __init__(self) -> None:
        self.ids: set[str] = set()

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.ids = {item.nodeid for item in session.items}


def main() -> None:
    """Drop each record of a test that is gone, a renamed parameter's too, which pytest alone knows"""
    paths = sorted(GOLDEN.glob("*.json"))
    sources = {path: ROOT / "tests" / f"{path.stem}.py" for path in paths}
    found = Collected()
    present = [str(source) for source in sources.values() if source.is_file()]
    if present and pytest.main(["--collect-only", "-qq", "-p", "no:cacheprovider", *present], plugins=[found]) != 0:
        raise SystemExit("pytest can't collect the tests of the golden files; nothing was dropped")
    kept = {(Path(test.partition("::")[0]).name, record_name(test)) for test in found.ids}
    for path, source in sources.items():
        for name in list(load(path)):
            if (source.name, name) not in kept:
                save(path, name, [])
                tick_reads.save(f"{path.stem}::{name}", [])
                print(f"{path.name}: dropped {name}")


if __name__ == "__main__":
    main()
