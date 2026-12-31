"""`precheck.json` (spec 103): what the pre-check keeps between ticks, in the gate's state directory, and the
last change check's `known.json` as the pre-check reads it; and `landed.json`, the titles of the pull requests
the change check read as the last landed (#3948). Lifted from `gate.py` (spec 173, slice 12)"""

import json
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.precheck import Prechecks, kept_reads
from shipmill.domain.grammar import zoned as moment
from shipmill.store.gate_records import in_flight_of, malformed, number_of, read, text, write

PRECHECK = "precheck.json"  # the pre-check's reads, when the change check last ran, and what it kept (spec 103)
# #3948: a file of its own, since an older release refuses a new key in precheck.json or a tick's in_flight
LANDED_TITLES = "landed.json"
TITLES_KEPT = 10  # the newest, as the last tick to record a landing may be some landings old
PRECHECK_KEYS = {"reads", "checked", "hold", "flight", "default"}
# keys a precheck.json may lack: written before #2483 (outside)
PRECHECK_LATER = frozenset({"outside"})
# S-138-14: keys a precheck.json written before spec 138 may hold, ignored on load and dropped by the next save
PRECHECK_GONE = frozenset({"tried", "pending", "writer"})


def prechecks_of(data: object) -> Prechecks:
    keys = f"expected exactly {', '.join(sorted(PRECHECK_KEYS | PRECHECK_LATER))}"
    if not isinstance(data, dict):
        raise ValueError(keys)
    data = {k: v for k, v in data.items() if k not in PRECHECK_GONE}  # S-138-14: ignored
    if set(data) - PRECHECK_LATER != PRECHECK_KEYS:
        raise ValueError(keys)
    outside = data.get("outside", True)  # #2483: absent before it, read as a wait outside
    if not isinstance(outside, bool):
        raise ValueError("outside must be true or false")
    reads = kept_reads(data["reads"])
    hold, default = data["hold"], data["default"]
    if not isinstance(hold, list):
        raise ValueError("hold must be a list of issues")
    return Prechecks(
        reads,
        None if data["checked"] is None else moment(data["checked"], "checked"),
        tuple(text(issue, "hold") for issue in hold),
        in_flight_of(data["flight"]),
        None if default is None else text(default, "default"),
        outside,
    )


def load_prechecks(state: Path) -> Prechecks | None:
    """None without the file, as on the first tick"""
    return read(state / PRECHECK, prechecks_of)


def keep_prechecks(state: Path, dry_run: bool, kept: Prechecks) -> None:
    """S-103-8: a dry run writes no precheck.json, nor landed.json"""
    if dry_run:
        return
    data = {
        "reads": [r.record() for r in kept.reads],
        "checked": None if kept.checked is None else kept.checked.isoformat(),
        "hold": list(kept.hold),
        "flight": None if kept.flight is None else kept.flight.record(),
        "default": kept.default,
        "outside": kept.outside,
    }
    write(state / PRECHECK, data)
    landed = None if kept.flight is None else kept.flight.landed
    if landed is not None and landed.title is not None:  # only a change check just made gives one
        keep_title(state, landed.number, landed.title)


def titles_of(data: object) -> dict[int, str]:
    if not isinstance(data, list):
        raise ValueError("expected a list of landed pull requests")
    return {number_of(one["number"], "number"): text(one["title"], "title") for one in data}


def load_titles(state: Path) -> Mapping[int, str]:
    """#3948: the title of each pull request landed.json keeps, by number; none without the file"""
    return read(state / LANDED_TITLES, titles_of) or {}


def keep_title(state: Path, number: int, title: str) -> None:
    """#3948: the title of the pull request a change check read as the last landed, beside the TITLES_KEPT newest.
    A file that can't be read is written anew, and one that can't be written stays as it was: it holds shown text
    alone, so it never fails a tick, and `status` gives no title then"""
    try:
        before = load_titles(state)
    except ShipmillError, OSError:
        before = {}
    if before.get(number) == title:
        return
    kept = [*((n, t) for n, t in before.items() if n != number), (number, title)][-TITLES_KEPT:]
    with suppress(ShipmillError, OSError):
        write(state / LANDED_TITLES, [{"number": n, "title": t} for n, t in kept])


def known_changes(path: Path) -> Changes | None:
    """What the last change check read, as known.json keeps it; None without the file"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise malformed(path, exc) from None
    if not isinstance(data, dict):
        raise malformed(path, ValueError("expected a JSON object"))
    return Changes("known", known=data)
