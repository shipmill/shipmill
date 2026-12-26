"""Spec 173, slice 9 (S-173-12): the codec of the files a gate's walk leaves for the next tick, whose types are
`domain.gate.walk_records`: `cursor.json`, `sweep.json`, `sweep-failed.json`, `listed.json`,
`questions.json` and `held.json`, their names, the keys each holds, and reading and writing them. `Swept`,
`sweep.json`'s type, sits here with its codec, since what the sweep's two proposals did is their old
modules' type still. Lifted from `walk.py`.

Each file keeps the form it had, byte for byte: another release's gate may read it next (D-164), and it
refuses a key it doesn't know. A malformed file fails, naming its path and the fix, and stays as it is.
"""

import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.gate.walk_records import (
    HELD_TIER,
    WAITING_TIER,
    Cursor,
    ListedMark,
    Questions,
    StartHeld,
    SweepFailed,
    phase_point,
)
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.grammar import zoned as moment
from shipmill.domain.items.clause import Clause
from shipmill.permission_notice import Notice
from shipmill.store.gate_records import read, write
from shipmill.upgrades import Proposals

CURSOR = "cursor.json"  # the last walk's cursor and the change check's signature
SWEEP = "sweep.json"  # the last sweep's rows
SWEEP_FAILED = "sweep-failed.json"  # spec 112: the failed sweeps in a row since the last good one
LISTED = "listed.json"  # spec 123: when the last walk that read tiers 4 and 6 started
QUESTIONS = "questions.json"  # spec 120: the last walk's questions limit, when it was reached
HELD = "held.json"  # S-130-14: the candidates the last walk that read tier 6 held, with their clauses


# -- cursor.json ------------------------------------------------------------------------------------


def cursor_of(data: object) -> Cursor:
    if not isinstance(data, dict) or set(data) - {"base_red", "claims_until"} != {"at", "signature"}:
        raise ValueError("expected exactly at and signature, and base_red and claims_until or not")
    if not isinstance(data["signature"], str) or not data["signature"]:
        raise ValueError("signature must be a non-empty string")
    base_red = data.get("base_red")
    if base_red is not None and not isinstance(base_red, bool):
        raise ValueError("base_red must be true, false, or null")
    until = moment(data["claims_until"], "claims_until") if "claims_until" in data else None
    return Cursor(moment(data["at"], "at"), data["signature"], base_red, until)


def load_cursor(path: Path) -> Cursor | None:
    """cursor.json; None before a walk wrote one"""
    return read(path, cursor_of)


def save_cursor(path: Path, cursor: Cursor) -> None:
    found: dict[str, object] = {"at": cursor.at.isoformat(), "signature": cursor.signature}
    found |= {} if cursor.base_red is None else {"base_red": cursor.base_red}
    until = cursor.claims_until
    write(path, found | ({} if until is None else {"claims_until": until.isoformat()}))


# -- sweep.json -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Swept:
    """sweep.json: when the last sweep started, its rows, the newest release tag the change
    check read then (kept for the file's form; D-69 retired the UNANNOUNCED it once covered),
    and what its config-upgrade proposal did (spec 047), None when it ran none, and its
    permission notice (spec 060), None when it ran none; a file written before spec 047 has no
    upgrades, one before spec 060 no permissions. claims: the line of its delete of the lapsed
    claims of closed items (S-102-18), None when it deleted none and none failed"""

    at: dt.datetime
    rows: tuple[WatchRow, ...]
    tag: str | None
    upgrades: Proposals | None = None
    permissions: Notice | None = None
    claims: str | None = None

    def due(self, now: dt.datetime, hours: int, repo: str) -> bool:
        """S-112-12: the repo's latest phase point at or before now is later than this sweep"""
        return phase_point(repo, now, hours) > self.at


def record_of(f: WatchRow) -> dict[str, object]:
    """A row as sweep.json keeps it"""
    return {"state": f.state, "subject": f.subject, "detail": f.detail, "agent": f.agent, "fix": f.fix}


def row_of(data: object) -> WatchRow:
    if not isinstance(data, dict) or set(data) != {"state", "subject", "detail", "agent", "fix"}:
        raise ValueError(f"a row needs exactly state, subject, detail, agent, and fix, got {data!r}")
    texts = [data[key] for key in ("state", "subject", "detail")]
    if not all(isinstance(t, str) for t in texts) or not isinstance(data["agent"], bool):
        raise ValueError(f"a row needs string state, subject, and detail, and a boolean agent: {data!r}")
    if data["fix"] is not None and not isinstance(data["fix"], str):
        raise ValueError(f"a row's fix must be a string or null: {data!r}")
    return WatchRow(data["state"], data["subject"], data["detail"], data["agent"], (), data["fix"])


SWEEP_LATER = {"upgrades", "permissions", "claims"}  # a sweep.json may lack each


def swept_of(data: object) -> Swept:
    if not isinstance(data, dict) or set(data) - SWEEP_LATER != {"at", "rows", "tag"}:
        raise ValueError("expected exactly at, rows, and tag, and upgrades, permissions, and claims or not")
    if data["tag"] is not None and not isinstance(data["tag"], str):
        raise ValueError("tag must be a string or null")
    if not isinstance(data["rows"], list):
        raise ValueError("rows must be a list")
    rows = tuple(row_of(r) for r in data["rows"])
    upgrades = Proposals.of(data["upgrades"]) if "upgrades" in data else None
    permissions = Notice.of(data["permissions"]) if "permissions" in data else None
    claims = data.get("claims")
    if claims is not None and (not isinstance(claims, str) or not claims):
        raise ValueError("claims must be a line")
    return Swept(moment(data["at"], "at"), rows, data["tag"], upgrades, permissions, claims)


def load_swept(path: Path) -> Swept | None:
    """sweep.json; None before a sweep wrote one"""
    return read(path, swept_of)


def save_swept(path: Path, swept: Swept) -> None:
    data: dict[str, object] = {
        "at": swept.at.isoformat(),
        "rows": [record_of(f) for f in swept.rows],
        "tag": swept.tag,
    }
    if swept.upgrades is not None:
        data["upgrades"] = swept.upgrades.record()
    if swept.permissions is not None:
        data["permissions"] = swept.permissions.record()
    if swept.claims is not None:
        data["claims"] = swept.claims
    write(path, data)


# -- sweep-failed.json ------------------------------------------------------------------------------


def sweep_failed_of(data: object) -> SweepFailed:
    if not isinstance(data, dict) or set(data) != {"at", "count", "error"}:
        raise ValueError("expected exactly at, count, and error")
    count = data["count"]
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise ValueError("count must be an integer of at least 1")
    if not isinstance(data["error"], str):
        raise ValueError("error must be a string")
    return SweepFailed(moment(data["at"], "at"), count, data["error"])


def load_sweep_failed(path: Path) -> SweepFailed | None:
    """sweep-failed.json; None while the last sweep was good"""
    return read(path, sweep_failed_of)


def save_sweep_failed(path: Path, failed: SweepFailed) -> None:
    write(path, {"at": failed.at.isoformat(), "count": failed.count, "error": failed.error})


# -- listed.json ------------------------------------------------------------------------------------


def listed_of(data: object) -> ListedMark:
    if not isinstance(data, dict) or set(data) != {"at", "open"}:
        raise ValueError("expected exactly at and open")
    numbers = data["open"]
    if not isinstance(numbers, list) or not all(
        isinstance(n, int) and not isinstance(n, bool) and n >= 1 for n in numbers
    ):
        raise ValueError("open must be a list of issue and pull request numbers")
    return ListedMark(moment(data["at"], "at"), frozenset(numbers))


def load_listed(path: Path) -> ListedMark | None:
    """listed.json; None before a walk wrote one, or after one handed an item of tier 4 or 6.
    A malformed file fails, naming its path (S-123-6)"""
    return read(path, listed_of)


def save_listed(path: Path, mark: ListedMark) -> None:
    write(path, {"at": mark.at.isoformat(), "open": sorted(mark.open)})


# -- questions.json ---------------------------------------------------------------------------------


def questions_of(data: object) -> Questions:
    if not isinstance(data, dict) or set(data) != {"limit", "waiting", "held", "free"}:
        raise ValueError("expected exactly limit, waiting, held, and free")
    found = [data["limit"], *data["waiting"], *data["held"]]
    if not all(isinstance(n, int) and not isinstance(n, bool) and n >= 1 for n in found):
        raise ValueError("limit, waiting, and held hold positive whole numbers")
    return Questions(data["limit"], tuple(data["waiting"]), tuple(data["held"]))


def load_questions(path: Path) -> Questions | None:
    """questions.json; None while the last walk found the limit unreached"""
    return read(path, questions_of)


def save_questions(path: Path, questions: Questions) -> None:
    write(path, questions.record())


def questions_kept(state: Path, limit: int | None) -> Questions | None:
    """Spec 120 (S-120-7): the questions limit the last walk found reached, from questions.json,
    while the config still sets that limit; None otherwise"""
    stored = load_questions(state / QUESTIONS)
    return stored if stored is not None and stored.limit == limit else None


def keep_questions(
    state: Path, limit: int | None, walked: Collection[int], found: Questions | None, dry_run: bool
) -> None:
    """Spec 120 (S-120-7): questions.json after a tick's walk of the tiers in walked, which found the limit
    reached as found says. A walk that read the waiting tier
    writes the limit it found reached, or removes the file when it found none; one that stopped
    before the waiting tier counted nothing, and a change brought it, so it removes the file
    instead of leaving a count that may no longer hold; a tick that walked nothing keeps it,
    save a file whose limit the config no longer sets. A dry run writes nothing"""
    if dry_run:
        return
    path = state / QUESTIONS
    if WAITING_TIER in walked and found is not None:
        save_questions(path, found)
    elif walked or questions_kept(state, limit) is None:
        path.unlink(missing_ok=True)


# -- held.json --------------------------------------------------------------------------------------

HELD_KEYS = frozenset({"at", "held"})


def held_of(data: object) -> tuple[dt.datetime, StartHeld]:
    if not isinstance(data, dict) or set(data) != HELD_KEYS:
        raise ValueError("expected exactly at and held")
    at = moment(data["at"], "at")
    held = data["held"]
    if not isinstance(held, dict):
        raise ValueError("held must be an object of issue numbers to clause lists")
    values = {c.value: c for c in Clause}
    pairs = []
    for key, found in held.items():
        if not key.isascii() or not key.isdigit() or str(int(key)) != key:
            raise ValueError(f"held's key {key!r} is no issue number")
        if not isinstance(found, list) or not all(isinstance(c, str) and c in values for c in found):
            raise ValueError(f"#{key}'s clauses must be a list of {', '.join(values)}")
        pairs.append((int(key), tuple(values[c] for c in found)))
    return at, StartHeld(tuple(pairs))


def load_held(path: Path) -> tuple[dt.datetime, StartHeld] | None:
    """held.json with its time; None without the file"""
    return read(path, held_of)


def save_held(path: Path, held: StartHeld, at: dt.datetime) -> None:
    """held.json, its keys unsorted, so the candidates keep their walk order"""
    write(path, {"at": at.isoformat(), "held": held.record()}, ordered=False)


def keep_held(state: Path, walked: Collection[int], found: StartHeld | None, now: dt.datetime, dry_run: bool) -> None:
    """S-130-14: held.json after a tick's walk of the tiers in walked, a cache for people that decides
    no hand (D-87). The file is read first, so a malformed one fails the tick naming its path,
    as questions.json does. A walk that read tier 6 writes the candidates it held, at now, or
    removes the file when it held none; one that skipped tier 6 (spec 123), or a tick that
    walked nothing, keeps it as it is. A dry run writes and removes nothing"""
    path = state / HELD
    load_held(path)
    if dry_run or HELD_TIER not in walked:
        return
    if found is not None:
        save_held(path, found, now)
    else:
        path.unlink(missing_ok=True)
