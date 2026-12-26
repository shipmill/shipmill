"""How many reads a tick makes of GitHub, by what it reads (spec 173 section 2). The golden files hold
none, so tests/golden/gate-reads.json keeps each whole-tick call's counts, recorded once with the gate
of v0.417.0. v2's tick may read less, never more, and nothing where the old one read nothing.

A count is made where the read leaves the tick: a call of a port it was given, or a git command that
asks origin. Record with SHIPMILL_TICK_RECORD=1, as tests/tick_cases.py says. Slice 22 of spec 173
deletes this file with the golden files."""

import dataclasses
import fcntl
import functools
import hashlib
import json
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from shipmill.host.git import Git

READS = Path(__file__).parent / "golden" / "gate-reads.json"
SOURCE = ("changes", "tier", "sweep", "issues", "waited", "waited_items", "listing")
CLAIMS = ("matching_refs", "commit_messages", "ref_tip")
ORIGIN = ("fetch", "ls-remote")
CALLS = {  # a parameter of the gate that is one read of GitHub, by the name its count has
    "app": "app",
    "github": "reached",
    "login": "login",
    "hold": "hold",
    "roles": "roles",
    "verdicts": "verdicts",
}

type Counts = Counter[str]
type Record = dict[str, int]


def counted[**P, R](counts: Counts, name: str, read: Callable[P, R]) -> Callable[P, R]:
    @functools.wraps(read, updated=())
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        counts[name] += 1
        return read(*args, **kwargs)

    return run


def _same(real: Any, name: str, over: Mapping[str, Any]) -> Any:
    """real, of a class of its own class's name with over in place, sharing its state"""
    seen: Any = object.__new__(type(name, (type(real),), dict(over)))
    seen.__dict__ = real.__dict__
    return seen


def counting(counts: Counts, real: Any, names: Sequence[str]) -> Any:
    """real, each call of a method in names counted, a tier by its number"""
    kind = type(real)

    def method(name: str) -> Callable[..., Any]:
        def run(self: Any, *args: Any, **kwargs: Any) -> Any:
            counts[f"tier {args[0]}" if name == "tier" else name] += 1
            return getattr(kind, name)(self, *args, **kwargs)

        return run

    return _same(real, kind.__name__, {n: method(n) for n in names if hasattr(kind, n)})


def counting_git(counts: Counts, git: Git) -> Git:
    kind = type(git)

    def _proc(self: Any, args: tuple[str, ...], *rest: Any) -> Any:
        if args[0] in ORIGIN:
            counts[args[0]] += 1
        return kind._proc(self, args, *rest)

    seen: Git = _same(git, kind.__name__, {"_proc": _proc})
    return seen


def watched(given: dict[str, Any]) -> Counts:
    """given, a gate call's arguments, with each read of GitHub counted in what this returns"""
    counts: Counts = Counter()
    for name, called in CALLS.items():
        if given.get(name) is not None:
            given[name] = counted(counts, called, given[name])
    find = given["findings"]

    def findings(how: Any) -> Any:
        found = find(how)
        if isinstance(found, Sequence):
            counts["state"] += 1
            return found
        return counting(counts, found, SOURCE)

    given["findings"] = findings
    given["git"] = counting_git(counts, given["git"])
    if (make := given.get("claims")) is not None:

        def claims() -> Any:
            hub = make()
            return None if hub is None else counting(counts, hub, CLAIMS)

        given["claims"] = claims
    if (pre := given.get("precheck")) is not None:
        given["precheck"] = dataclasses.replace(pre, transport=counted(counts, "precheck", pre.transport))
    if (seams := given.get("host_seams")) is not None:
        given["host_seams"] = dataclasses.replace(seams, rate=counted(counts, "rate", seams.rate))
    return counts


def more(kept: Mapping[str, int], now: Mapping[str, int]) -> Iterator[str]:
    """Each read now makes above kept, and any at all where kept made none"""
    for name, count in sorted(now.items()):
        if count > kept.get(name, 0):
            yield f"{name}: {count}, where the old tick made {kept.get(name, 0)}"


@functools.lru_cache(maxsize=2)
def _parsed(text: str) -> dict[str, list[Record | None]]:
    found: dict[str, list[Record | None]] = json.loads(text)
    return found


def load(path: Path = READS) -> dict[str, list[Record | None]]:
    """Each test's counts, one for each of its calls, None for a call of the walk alone. Every load opens the
    file, as the test map links a file to each test that opens it; only a changed one is parsed again"""
    return _parsed(path.read_text(encoding="utf-8")) if path.is_file() else {}


def written(records: Mapping[str, Sequence[Record | None]]) -> str:
    return "{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(records.items())) + "\n}\n"


def save(test: str, calls: Sequence[Record | None], path: Path = READS) -> None:
    """Put one test's counts in the file; a lock keeps pytest's workers apart"""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = Path(tempfile.gettempdir()) / f"tick-reads-{hashlib.sha256(str(path).encode()).hexdigest()[:16]}.lock"
    with lock.open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        records = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        records.pop(test, None)
        if any(c is not None for c in calls):
            records[test] = list(calls)
        path.write_text(written(records), encoding="utf-8")
