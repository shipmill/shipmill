"""A gate tick's change check and its walk of the work tiers (spec 046, D-58).

The change check asks GitHub, in one GraphQL query and one read of each watched workflow's
newest runs, whether anything changed since the cursor of the last walk (cursor.json in the gate's state
directory). Only on a change does the tick read the state, and then tier by tier, in order,
stopping at the first item no session was handed within retry_hours (handed.json); the timed
sections it reads from the last sweep (sweep.json), which runs once per [agents] sweep_hours,
at the repo's phase points, and backs off after a failure (spec 112).
"""

import datetime as dt
import enum
import functools
import hashlib
import json
import os
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Protocol

from shipmill import command_marks, item_rules, label_registry, model, triage_states
from shipmill.claims import Claim
from shipmill.errors import ReleaseError
from shipmill.findings import HELD_ISSUES, ISSUES, PRS_OPEN, Finding, fingerprint, in_progress, waiting_items
from shipmill.item_list import Listing
from shipmill.land_window import LandWindow
from shipmill.model import ItemRef
from shipmill.permission_notice import Notice
from shipmill.start import (
    Candidate,
    Clause,
    Facts,
    Held,
    OpenPull,
    Room,
    Start,
    blocker,
    clauses,
    gather,
    holds,
    stack_bases,
)
from shipmill.start import safe_branch as safe_branch  # spec 130's, which the gate's Stack on: lines read
from shipmill.state import triage
from shipmill.upgrades import Proposals

CURSOR = "cursor.json"  # the last walk's cursor and the change check's signature
SWEEP = "sweep.json"  # the last sweep's rows
SWEEP_FAILED = "sweep-failed.json"  # spec 112: the failed sweeps in a row since the last good one
HANDED = "handed.json"  # each handed item's fingerprint, its session, and when
KNOWN = "known.json"  # what the change check read, for watch_state.py --known
LISTED = "listed.json"  # spec 123: when the last walk that read tiers 4 and 6 started
CURSOR_OVERLAP = dt.timedelta(minutes=5)  # an update GitHub indexed late is seen next tick
PAGE = 100  # issue_updates' subjects per aliased query (S-061-7)
# #1458: the change check's page of open issues, pull requests, and incidents; GitHub charges a
# query by its worst-case requests (its nested connections times their pages), so a page of 100
# cost 6 points a tick and a page of 20 costs 1
CHANGE_PAGE = 20
RUNS = 10  # the newest runs of each watched workflow the change check reads
LANDED = 10  # the default branch's newest commits whose merged pull requests the change check reads (spec 048)
SEQUENTIAL = 2  # at most this many watched workflows are read one after the other
# #853: a person's item, as triage_state.py's HUMAN_LABEL and ROLE_PREFIX read it (spec 017, spec 036)
HUMAN_LABEL = label_registry.HUMAN
ROLE_PREFIX = label_registry.ROLE
# #914: a pull request's author as GraphQL prints it, an Enterprise Managed User's login with its
# _shortcode too (octocat_acme); never a "/", so only a Bot's reads as app/<slug>
AUTHOR = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_-]*[A-Za-z0-9])?")
# D-67 (#914): watch_state.py's row for the App's own draft with nothing open on it, a session's to resume
AGENT_DRAFT = "AGENT_DRAFT"
BASE_RED = "BASE_RED"  # spec 079: watch_state.py's row for a default branch base_red.py reads anything but GREEN
LAND_DUE = "LAND_DUE"  # spec 056: watch_state.py's head of the land window's queue, due to land
# land-stage items: a walk takes them only when land isn't observe
LANDING = frozenset({LAND_DUE, PRS_OPEN, AGENT_DRAFT})


def issue_kinds(states: Iterable[Any], tier: int) -> tuple[str, ...]:
    """S-127-4: the `ISSUES <state>` kinds of a tier, from triage_state.py's STATES: the rows
    the tier hands in the ISSUES row, in their place order. A row whose tier, place, or row isn't
    what the table allows, or two rows at one place, is refused"""
    placed: dict[int, str] = {}
    for r in states:
        if not isinstance(r.name, str) or not (r.tier is None or isinstance(r.tier, int)):
            raise ReleaseError(f"triage_state.py's STATES has a malformed row: {r!r}")
        if r.tier != tier or r.row != ISSUES:
            continue
        if not isinstance(r.place, int) or r.place < 1 or r.place in placed:
            raise ReleaseError(f"triage_state.py's STATES places {r.name} at {r.place!r} in tier {tier}")
        placed[r.place] = r.name
    return tuple(f"{ISSUES} {placed[p]}" for p in sorted(placed))


def tier_6(states: Iterable[Any]) -> tuple[str, ...]:
    """Tier 6's ISSUES kinds in place order, with SPEC_UNSPLIT (spec 053: watch_state.py's
    approved spec nobody split, triage's to split, a watch kind and no triage state) kept in its
    slot right after UNBLOCKED"""
    kinds = issue_kinds(states, 6)
    after = f"{ISSUES} UNBLOCKED"
    if after not in kinds:
        raise ReleaseError("triage_state.py's STATES places no UNBLOCKED in tier 6, SPEC_UNSPLIT's slot")
    cut = kinds.index(after) + 1
    return (*kinds[:cut], f"{ISSUES} SPEC_UNSPLIT", *kinds[cut:])


def tiers_from(states: Iterable[Any]) -> dict[int, tuple[str, ...]]:
    """The tiers a walk reads in order, each its kinds in the order a walk takes them: the
    state, or ISSUES and its triage state, tiers 4's and 6's from the state table's rows. A
    watch kind no tier names is read in tier 6 (S-046-12); every triage state a tier hands has
    its place (S-127-4)"""
    rows = list(states)
    return {
        1: ("INCIDENT_OPEN", "OPERATE_FAILED"),
        2: (BASE_RED, "BOT_FAILED", "NOT_PUBLISHED", "WORK_BRANCH_STALE", "BOT_STALLED"),  # BASE_RED first (spec 079)
        3: (LAND_DUE, PRS_OPEN, AGENT_DRAFT),
        4: ("VETOED", *issue_kinds(rows, 4)),
        5: ("UPGRADE_PENDING", "UPSTREAM_DUE"),
        6: tier_6(rows),
        # PLANS: the plan, project, and opportunity rows that read a reply, read without the
        # goal report (D-165); spec 074: an accepted opportunity for the spec gate, then the
        # requests handed to intake. DIRECTION_DUE is the weekly retro's, no gate's (D-165)
        7: ("DIRECTION_PENDING", "PLANS", "SPEC_DUE", "FEEDBACK_DUE"),
    }


class _Tiers(Mapping[int, tuple[str, ...]]):
    """TIERS, built from triage_state.py's STATES, the package's shipmill.state.triage (spec 127,
    S-148-5), on first read: it is read when a walk first asks, never at import"""

    @functools.cached_property
    def _built(self) -> dict[int, tuple[str, ...]]:
        return tiers_from(item_rules.STATES)

    def __getitem__(self, tier: int) -> tuple[str, ...]:
        return self._built[tier]

    def __iter__(self) -> Iterator[int]:
        return iter(self._built)

    def __len__(self) -> int:
        return len(self._built)


TIERS: Mapping[int, tuple[str, ...]] = _Tiers()
UNPLACED = 6  # the tier of a kind no tier names
READ = (1, 2, 3, 4, 6)  # the tiers a walk reads from GitHub; 5 and 7 come from the sweep
# the timed sections; D-69 (#921) retired UNANNOUNCED and D-165 (#2488) DIRECTION_DUE, so a
# sweep.json row of one of them, from an older sweep, is never an item
SWEPT = frozenset(
    {
        "BOT_STALLED",
        "UPGRADE_PENDING",
        "UPSTREAM_DUE",
        "DIRECTION_PENDING",
        "PLANS",  # read without the goal report since D-165
        "SPEC_DUE",
        "FEEDBACK_DUE",
    }
)
# S-149-8: the tier 7 read's rows of the goal plans waiting on the maintainer's accept, rows no tier
# hands: PLAN_OPEN names them, PLAN_STATE their answer dates; a walk reads them only in tier 7
PLAN_TIER = 7
PLAN_ROWS = frozenset({model.PLAN_ROW, "PLAN_STATE"})
DECISION_LABEL = label_registry.NEEDS_DECISION  # github-issue-triage's needs-decision.md
WAITING_TIER = 4  # the tier whose read holds the items waiting on a decision
# spec 120: the build work a gate at its [agents] questions limit starts none of (S-120-2)
BUILD = frozenset({f"{ISSUES} NEEDS_PR", f"{ISSUES} UNBLOCKED"})
QUESTIONS = "questions.json"  # spec 120: the last walk's questions limit, when it was reached
HELD = "held.json"  # S-130-14: the candidates the last walk that read tier 6 held, with their clauses
HELD_TIER = 6  # S-130-14: the tier whose read writes or removes held.json
LISTED_TIERS = (WAITING_TIER, 6)  # spec 123: the tiers a walk reads only when its list read shows an item due

# the release workflow's caller, as watch_state.py's bot_workflow finds it, and an operate caller
RELEASE_CALLER = re.compile(r"shipmill|release-lanes|\./\.github/workflows/prepare\.yml")
OPERATE_USES = re.compile(
    r"^\s*(?:-\s*)?uses:\s*[\"']?(?:[\w.-]+/[\w.-]+/\.github/workflows/operate\.ya?ml@|\./\.github/workflows/operate\.ya?ml)",
    re.MULTILINE,
)
GOOD = frozenset({"success", "skipped", "neutral"})


def tier_of(finding: Finding) -> int:
    kind = finding.kind
    return next((n for n, kinds in TIERS.items() if kind in kinds), UNPLACED)


EXPEDITED = frozenset({3, 6})  # spec 070: the tiers whose expedite rows come before the standard ones
WEIGHED = frozenset({4, 6})  # spec 086: the tiers whose rows go by their highest held first


def order(findings: Iterable[Finding]) -> list[Finding]:
    """A walk's fixed order (S-046-12): the tier, the kind's place in it, then the subject. In
    tiers 3 and 6 an expedite row comes before every standard row (S-070-4), and each group
    keeps that order; tiers 1 and 2 still come first. In tiers 4 and 6 a row whose issues hold
    more open issues comes first within its group (spec 086), a row without impact reading 0,
    so with no impact the order is S-046-12's"""

    def key(f: Finding) -> tuple[int, bool, int, int, int, str, str]:
        tier = tier_of(f)
        kinds = TIERS.get(tier, ())
        place = kinds.index(f.kind) if f.kind in kinds else len(kinds)
        number = int(f.subject[1:]) if re.fullmatch(r"#\d+", f.subject) else 0  # #9 before #10
        weight = -f.held if tier in WEIGHED else 0
        return tier, not (f.expedite and tier in EXPEDITED), weight, place, number, f.subject, f.detail

    return sorted(findings, key=key)


AGEING = frozenset({"INCIDENT_OPEN"})  # a detail that names how long it has been open, so changes every tick


def item_key(item: Finding) -> str:
    """The fingerprint handed.json and gate.json keep for an item (S-046-13): its own, less a
    detail that only ages, so an incident open 2 h is the item that was open 1 h"""
    return fingerprint([replace(item, detail="") if item.state in AGEING else item])


def span(tiers: Sequence[int]) -> str:
    """The tiers a walk read, ascending, as the decision line names them: each run of consecutive
    tiers as `1-3`, a lone tier as `5`, a gap as `, ` (#2665): `1-3, 5, 7` when the walk skipped
    tiers 4 and 6 by its list read (D-154)"""
    if not tiers:
        return "none"
    runs: list[list[int]] = []
    for tier in tiers:
        if runs and tier == runs[-1][-1] + 1:
            runs[-1].append(tier)
        else:
            runs.append([tier])
    return ", ".join(str(run[0]) if len(run) == 1 else f"{run[0]}-{run[-1]}" for run in runs)


def moment(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be a timestamp string")
    found = dt.datetime.fromisoformat(value)
    if found.tzinfo is None:
        raise ValueError(f"{what} has no time zone")
    return found


def write(path: Path, data: object) -> None:
    """Written to a temporary file and moved into place, so a tick never leaves half a file"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


def malformed(path: Path, exc: Exception) -> ReleaseError:
    """A state file the gate can't read; its fix, deleting it, goes in tick.json (spec 048)"""
    return ReleaseError(f"{path} is malformed ({exc}); delete it to start over", f"rm {path}")


# -- the records ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Cursor:
    """cursor.json: the last walk's start less CURSOR_OVERLAP, the change check's signature, and
    whether the last tier 2 read printed a BASE_RED row, so the default branch's last reading
    wasn't GREEN (spec 079); None when unknown, as in a file written before it, which a tick
    reads as not GREEN: one base_red.py read more, never one missed. claims_until, the earliest
    until among the claims the walk read as taken by another holder (S-102-7), None when it read
    none: a tick at or after it is a change, so a lapsed claim's subject is handed then"""

    at: dt.datetime
    signature: str
    base_red: bool | None = None
    claims_until: dt.datetime | None = None

    @classmethod
    def load(cls, path: Path) -> Cursor | None:
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or set(data) - {"base_red", "claims_until"} != {"at", "signature"}:
                raise ValueError("expected exactly at and signature, and base_red and claims_until or not")
            if not isinstance(data["signature"], str) or not data["signature"]:
                raise ValueError("signature must be a non-empty string")
            base_red = data.get("base_red")
            if base_red is not None and not isinstance(base_red, bool):
                raise ValueError("base_red must be true, false, or null")
            until = moment(data["claims_until"], "claims_until") if "claims_until" in data else None
            return cls(moment(data["at"], "at"), data["signature"], base_red, until)
        except ValueError as exc:  # json.JSONDecodeError is one
            raise malformed(path, exc) from None

    def save(self, path: Path) -> None:
        found: dict[str, object] = {"at": self.at.isoformat(), "signature": self.signature}
        found |= {} if self.base_red is None else {"base_red": self.base_red}
        write(path, found | ({} if self.claims_until is None else {"claims_until": self.claims_until.isoformat()}))

    def lapsed(self, now: dt.datetime) -> bool:
        """S-102-7: a claim the last walk read as taken has lapsed by now, a change"""
        return self.claims_until is not None and now >= self.claims_until


@dataclass(frozen=True, slots=True)
class Swept:
    """sweep.json: when the last sweep started, its rows, the newest release tag the change
    check read then (kept for the file's form; D-69 retired the UNANNOUNCED it once covered),
    and what its config-upgrade proposal did (spec 047), None when it ran none, and its
    permission notice (spec 060), None when it ran none; a file written before spec 047 has no
    upgrades, one before spec 060 no permissions. claims: the line of its delete of the lapsed
    claims of closed items (S-102-18), None when it deleted none and none failed"""

    at: dt.datetime
    rows: tuple[Finding, ...]
    tag: str | None
    upgrades: Proposals | None = None
    permissions: Notice | None = None
    claims: str | None = None

    @classmethod
    def load(cls, path: Path) -> Swept | None:
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or set(data) - {"upgrades", "permissions", "claims"} != {"at", "rows", "tag"}:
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
            return cls(moment(data["at"], "at"), rows, data["tag"], upgrades, permissions, claims)
        except (KeyError, TypeError, ValueError) as exc:
            raise malformed(path, exc) from None

    def save(self, path: Path) -> None:
        data: dict[str, object] = {
            "at": self.at.isoformat(),
            "rows": [record_of(f) for f in self.rows],
            "tag": self.tag,
        }
        if self.upgrades is not None:
            data["upgrades"] = self.upgrades.record()
        if self.permissions is not None:
            data["permissions"] = self.permissions.record()
        if self.claims is not None:
            data["claims"] = self.claims
        write(path, data)

    def due(self, now: dt.datetime, hours: int, repo: str) -> bool:
        """S-112-12: the repo's latest phase point at or before now is later than this sweep"""
        return phase_point(repo, now, hours) > self.at


EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.UTC)


def phase_point(repo: str, now: dt.datetime, hours: int) -> dt.datetime:
    """Spec 112 (S-112-12): the repo's latest phase point at or before now: the Unix epoch plus
    the first 8 hex digits of the SHA-256 of owner/name, lowercased, modulo sweep_hours, plus a
    multiple of sweep_hours, so gates on one host sweep at times their repos' names set"""
    period = hours * 3600
    offset = int(hashlib.sha256(repo.lower().encode("utf-8")).hexdigest()[:8], 16) % period
    elapsed = (now - EPOCH) // dt.timedelta(seconds=1) - offset
    return EPOCH + dt.timedelta(seconds=offset + elapsed // period * period)


FIRST_WAIT = dt.timedelta(minutes=30)  # S-112-14: the wait after a second failed sweep in a row


@dataclass(frozen=True, slots=True)
class SweepFailed:
    """sweep-failed.json (spec 112): when the last failed sweep started, how many sweeps failed
    in a row, and its error's first line; sweep.json stays the last good sweep's"""

    at: dt.datetime
    count: int
    error: str

    @classmethod
    def load(cls, path: Path) -> SweepFailed | None:
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or set(data) != {"at", "count", "error"}:
                raise ValueError("expected exactly at, count, and error")
            count = data["count"]
            if not isinstance(count, int) or isinstance(count, bool) or count < 1:
                raise ValueError("count must be an integer of at least 1")
            if not isinstance(data["error"], str):
                raise ValueError("error must be a string")
            return cls(moment(data["at"], "at"), count, data["error"])
        except ValueError as exc:  # json.JSONDecodeError is one
            raise malformed(path, exc) from None

    def save(self, path: Path) -> None:
        write(path, {"at": self.at.isoformat(), "count": self.count, "error": self.error})

    def after(self, at: dt.datetime, error: str) -> SweepFailed:
        """The next failure in a row"""
        return SweepFailed(at, self.count + 1, error)

    def until(self, hours: int) -> dt.datetime:
        """S-112-14: at plus none after one failure, 30 minutes after two, then twice the last
        wait, at most sweep_hours"""
        wait = dt.timedelta(0) if self.count < 2 else FIRST_WAIT * 2 ** min(self.count - 2, 16)
        return self.at + min(wait, dt.timedelta(hours=hours))


@dataclass(frozen=True, slots=True)
class Backoff:
    """A due sweep a tick skipped for the back-off (S-112-16): until when, after how many failures"""

    until: dt.datetime
    count: int

    def record(self) -> dict[str, object]:
        return {"until": self.until.isoformat(), "count": self.count}

    def line(self) -> str:
        return f"sweep backs off until {self.until.astimezone(dt.UTC):%H:%M} UTC after {self.count} failures"


def sweep_due(
    known: Swept | None, failed: SweepFailed | None, now: dt.datetime, hours: int, repo: str
) -> tuple[bool, Backoff | None]:
    """Spec 112: whether a sweep is due by the phase rule (S-112-12) and the back-off of a failed
    one (S-112-14), and the back-off when the rule holds but the wait hasn't passed"""
    if known is not None and not known.due(now, hours, repo):
        return False, None
    if failed is None:
        return True, None
    until = failed.until(hours)
    return (True, None) if now >= until else (False, Backoff(until, failed.count))


def record_of(f: Finding) -> dict[str, object]:
    return {"state": f.state, "subject": f.subject, "detail": f.detail, "agent": f.agent, "fix": f.fix}


def row_of(data: object) -> Finding:
    if not isinstance(data, dict) or set(data) != {"state", "subject", "detail", "agent", "fix"}:
        raise ValueError(f"a row needs exactly state, subject, detail, agent, and fix, got {data!r}")
    texts = [data[key] for key in ("state", "subject", "detail")]
    if not all(isinstance(t, str) for t in texts) or not isinstance(data["agent"], bool):
        raise ValueError(f"a row needs string state, subject, and detail, and a boolean agent: {data!r}")
    if data["fix"] is not None and not isinstance(data["fix"], str):
        raise ValueError(f"a row's fix must be a string or null: {data!r}")
    return Finding(data["state"], data["subject"], data["detail"], data["agent"], (), data["fix"])


# -- subjects (spec 061) ----------------------------------------------------------------------

SUBJECTED = frozenset({PRS_OPEN, AGENT_DRAFT, "VETOED"})  # with each ISSUES row of a triage state
NUMBER = re.compile(r"#(\d+)")
SUBJECT_KEY = re.compile(r"[A-Z][A-Z_]*(?: [A-Z][A-Z_]*)? #\d+")  # a subject's hand, `<kind> #<N>`


def subjects(item: Finding) -> tuple[int, ...] | None:
    """The issues and pull requests an item of tier 3, 4, or 6 names (spec 061): the `#N` of
    a PRS_OPEN, AGENT_DRAFT, or VETOED row's detail, or of an ISSUES row's after its triage
    state, digits the gate parsed (D-16). None for every other item, and for a detail with any
    other word in it (SPEC_UNSPLIT names a spec, not an issue): it is handed by its fingerprint"""
    if item.state == ISSUES and item.kind != ISSUES:
        words = noted(item.detail.split(" ")[1:])[0]
    elif item.state in SUBJECTED:
        words = item.detail.split(" ")
    else:
        return None
    found = [NUMBER.fullmatch(w) for w in words]
    if not words or not all(found):
        return None
    return tuple(dict.fromkeys(int(m.group(1)) for m in found if m is not None))


STACK_NOTE = ["stack", "on"]  # spec 130: an ISSUES row's ` stack on #P` note, after its subjects


def noted(words: list[str]) -> tuple[list[str], tuple[int, ...]]:
    """The words of an ISSUES row's detail after its triage state less the ` stack on #P` notes
    they end in (spec 130), and those notes' pull request numbers, in order"""
    found: list[int] = []
    while len(words) >= 4 and words[-3:-1] == STACK_NOTE and (m := NUMBER.fullmatch(words[-1])) is not None:
        found.insert(0, int(m.group(1)))
        words = words[:-3]
    return words, tuple(found)


def stack_on(item: Finding) -> tuple[int, ...]:
    """Spec 130 (S-130-6): the pull requests a stack row's detail notes as `stack on #P`, digits
    the gate parsed (D-16); () for any other row"""
    if item.state != ISSUES or item.kind == ISSUES:
        return ()
    return noted(item.detail.split(" ")[1:])[1]


def subject_key(item: Finding, number: int) -> str:
    """A handed subject's key in handed.json: `ISSUES VERIFY_DUE #842`, `PRS_OPEN #12`"""
    return f"{item.kind} #{number}"


def cut(item: Finding, numbers: Sequence[int]) -> Finding:
    """The item cut to these of its subjects: its detail keeps only their `#N`, after an ISSUES
    row's triage state, a PRS_OPEN row only their heads, and its impact only theirs (spec 086)"""
    state = f"{item.detail.split(' ', 1)[0]} " if item.state == ISSUES else ""
    heads = tuple((n, sha) for n, sha in item.heads if n in numbers)
    impact = tuple((n, held) for n, held in item.impact if n in numbers)
    records = tuple((n, record) for n, record in item.start if n in numbers)
    return replace(item, detail=state + " ".join(f"#{n}" for n in numbers), heads=heads, impact=impact, start=records)


def candidate(item: Finding, number: int) -> Candidate:
    """Spec 130: one of a build row's issues, or of tier 6's BLOCKED candidates, as the start
    predicate reads it: its start record, or, on a build row without one, a record of no holds
    that reads unheld as the row's triage state"""
    record = item.started(number)
    if record is None:
        record = Start(item.kind.split(" ", 1)[1], ())
    return Candidate(number, record)


@dataclass(frozen=True, slots=True)
class Head:
    """A pull request's head SHA and its check rollup state (None: no checks), as the change
    check read it"""

    sha: str
    rollup: str | None


@dataclass(frozen=True, slots=True)
class Pull:
    """An open pull request as the change check read it: its head, when GitHub last updated it,
    whether it is labelled needs-decision (#1447), from the same query's labels, and whether it
    conflicts with its base, from the same query's mergeable state (#2131): one that does is
    never read idle (D-168). branch: its head branch, from the same query's headRefName (spec
    130), which a stack on it branches from; None from a source that reads none. fork: its head
    is in another repo (isCrossRepository), so no stack branches from it: its branch is neither
    on origin nor a name the gate trusts (D-16)"""

    head: Head
    updated: dt.datetime
    asked: bool = False
    conflicting: bool = False
    branch: str | None = None
    fork: bool = False


class End(enum.StrEnum):
    """How a handed session ended, read from its stream-json log once it is gone (spec 089,
    D-100): ok, its last `result` has is_error false; limit, a usage limit stopped it; auth, its
    credential was refused; error, anything else. Spec 095 (D-112) reads an ok one's failed tool
    calls first: github_limit, GitHub's rate limit stopped them; disk, the disk was full. A denied
    tool call is no end (D-113), save no_github: the log holds a GitHub call, each answered one
    failed and none reading GitHub's rate limit, read after github_limit and before disk
    (S-095-9, D-147). #2493: network, a session whose result is an error, or that has none,
    with a network failure in a failed git, gh, or shipmill call of its tail, or in Claude Code's
    own error (D-183); one whose result is ok retried it, and reads ok"""

    OK = "ok"
    LIMIT = "limit"
    AUTH = "auth"
    ERROR = "error"
    GITHUB_LIMIT = "github_limit"
    DISK = "disk"
    NO_GITHUB = "no_github"
    NETWORK = "network"


# spec 089 (S-089-11): an item whose session ended error is handed again after these delays, one
# per error end in a row on it; the end after the last holds it for retry_hours, as DEAD_STREAK
BACKOFF = (dt.timedelta(minutes=15), dt.timedelta(hours=1), dt.timedelta(hours=4))


WAITED_REPO = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/[A-Za-z0-9._-]+"  # owner/name, safe inside a query
# a waited item as handed.json's waits names it; S-153-8: the walk's boundary, stricter than
# model.REF, so it keeps refusing what it refused, and the item it names is a model.ItemRef
WAITED = re.compile(rf"({WAITED_REPO})#([1-9]\d*)")


@dataclass(frozen=True, slots=True)
class Hand:
    """One hand in handed.json: the session it went to, and when; for a pull request subject
    the head it had then (spec 061); idle once a walk past retry_hours found nothing changed on
    its subject since; ended, how its session ended, None while it runs (spec 089); errors, the
    error ends in a row on its key, carried to the hand that replaces it, and until, when an
    error end's backoff hands it again, in place of retry_hours (S-089-11); waits, on an idle
    hand alone, the item its subject's newest waits-on marker by the bot named when the walk
    marked it idle (spec 092); wake, the hand of a subject handed once more because its idle
    hand was due (S-092-5), which is never due again, idle or not (S-092-7)"""

    session: str
    at: dt.datetime
    head: Head | None = None
    idle: bool = False
    ended: End | None = None
    errors: int = 0
    until: dt.datetime | None = None
    waits: ItemRef | None = None
    wake: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.errors, bool) or not isinstance(self.errors, int) or self.errors < 0:
            raise ValueError(f"errors must be a count, got {self.errors!r}")
        if self.until is not None and (self.ended is not End.ERROR or self.errors < 1):
            raise ValueError("only a hand whose session ended error is held until a time")
        if self.waits is not None and not self.idle:
            raise ValueError("only an idle hand waits on an item")

    def due(self, now: dt.datetime, idle_days: int, read: Mapping[ItemRef, WaitedItem]) -> bool:
        """Spec 092 (S-092-6): an idle hand idle_days (not 0) or more old, save one whose waits
        names an item not read as closed (open, or unread), which waits on that item instead,
        whatever its age; one whose waits names a closed item is due as one without waits. A
        hand with wake is never due: a subject is handed on time once per idle stretch (S-092-7)"""
        if not self.idle or self.wake or idle_days == 0:
            return False
        if self.waits is not None and ((item := read.get(self.waits)) is None or not item.closed):
            return False
        return now - self.at >= dt.timedelta(days=idle_days)

    def record(self) -> dict[str, object]:
        found: dict[str, object] = {"session": self.session, "at": self.at.isoformat()}
        if self.head is not None:
            found |= {"head": self.head.sha, "rollup": self.head.rollup}
        found |= {"idle": True} if self.idle else {}
        found |= {} if self.waits is None else {"waits": str(self.waits)}
        found |= {"wake": WAKE} if self.wake else {}
        found |= {} if self.ended is None else {"ended": self.ended.value}
        found |= {"errors": self.errors} if self.errors else {}
        return found | ({} if self.until is None else {"until": self.until.isoformat()})

    def within(self, now: dt.datetime, retry: dt.timedelta) -> bool:
        """The hand still holds its key: until its backoff's until, else retry_hours after at"""
        return now < self.retried(retry)

    def retried(self, retry: dt.timedelta) -> dt.datetime:
        """When its key is handed again: its backoff's until, else retry_hours after at"""
        return self.until if self.until is not None else self.at + retry

    def backed_off(self, died: dt.datetime, retry: dt.timedelta) -> Hand:
        """Its session ended error at died (S-089-11): one more in the run, held for the next
        delay of BACKOFF after the death, or for retry_hours once the run is past it"""
        errors = self.errors + 1
        delay = BACKOFF[errors - 1] if errors <= len(BACKOFF) else retry
        return replace(self, errors=errors, until=died + delay, idle=False, waits=None)


HAND_KEYS = frozenset({"session", "at"})
HAND_EXTRA = frozenset({"idle", "waits", "wake", "ended", "errors", "until"})
WAKE = "idle"  # a hand's wake in handed.json: why the gate handed its subject on time (spec 092)
PULL_KEYS = frozenset({"head", "rollup"})
ENDS = ", ".join(e.value for e in End)
# ends that drop their hand and count no attempt: the wait is the credential's pause (S-089-4), the
# host's (S-095-4), or the host's network pause (#2493)
CAUSED = frozenset({End.LIMIT, End.AUTH, End.GITHUB_LIMIT, End.DISK, End.NETWORK})


def hand_of(key: str, entry: object) -> Hand:
    """One hand as handed.json holds it; one without ended, as written before spec 089 or
    while its session runs, loads with ended None (S-089-2)"""
    if not isinstance(entry, dict) or not HAND_KEYS <= set(entry) <= HAND_KEYS | PULL_KEYS | HAND_EXTRA:
        raise ValueError(
            f"{key}: expected session and at, head and rollup or neither,"
            " and idle, waits, wake, ended, errors, until or not"
        )
    if not isinstance(entry["session"], str) or not entry["session"]:
        raise ValueError(f"{key}: session must be a non-empty string")
    head = None
    if set(entry) & PULL_KEYS:
        sha, state = entry.get("head"), entry.get("rollup")
        if not set(entry) >= PULL_KEYS or not isinstance(sha, str) or not sha:
            raise ValueError(f"{key}: a pull request's hand needs a head SHA and its rollup")
        if state is not None and not isinstance(state, str):
            raise ValueError(f"{key}: rollup must be a string or null")
        head = Head(sha, state)
    idle = entry.get("idle", False)
    if not isinstance(idle, bool):
        raise ValueError(f"{key}: idle must be true or false")
    if idle and SUBJECT_KEY.fullmatch(key) is None:
        raise ValueError(f"{key}: only a subject's hand is idle")
    waits = None
    if "waits" in entry:  # spec 092 (S-092-2)
        named = entry["waits"]
        found = WAITED.fullmatch(named) if isinstance(named, str) else None
        if found is None:
            raise ValueError(f"{key}: waits must be <owner/repo>#<N>, got {named!r}")
        if not idle:
            raise ValueError(f"{key}: only an idle hand has waits")
        waits = ItemRef(found[1], int(found[2]))
    wake = "wake" in entry  # spec 092 (S-092-5)
    if wake and entry["wake"] != WAKE:
        raise ValueError(f"{key}: wake must be {WAKE!r}, got {entry['wake']!r}")
    if wake and SUBJECT_KEY.fullmatch(key) is None:
        raise ValueError(f"{key}: only a subject's hand has wake")
    ended = None
    if "ended" in entry:
        if not isinstance(entry["ended"], str) or entry["ended"] not in End:
            raise ValueError(f"{key}: ended must be one of {ENDS}, got {entry['ended']!r}")
        ended = End(entry["ended"])
    errors = entry.get("errors", 0)
    if isinstance(errors, bool) or not isinstance(errors, int) or errors < 1 and "errors" in entry:
        raise ValueError(f"{key}: errors must be a positive count, got {errors!r}")
    until = moment(entry["until"], f"{key}.until") if "until" in entry else None
    if until is not None and (ended is not End.ERROR or errors < 1):
        raise ValueError(f"{key}: only a hand whose session ended error, with errors, has until")
    return Hand(entry["session"], moment(entry["at"], f"{key}.at"), head, idle, ended, errors, until, waits, wake)


@dataclass(frozen=True, slots=True)
class Handed:
    """handed.json, in the gate's state directory beside cursor.json (D-58, N-2): a JSON object
    of hands, each a key and an object.

    The key is an item's fingerprint (S-046-13) for an item of tier 1, 2, 5, or 7, or one with
    no subjects; for an item of tier 3, 4, or 6 it is one subject, `<kind> #<N>`, such as
    `ISSUES VERIFY_DUE #842` or `PRS_OPEN #12` (spec 061). The object holds `session` (the id of
    the session handed it) and `at` (when, an ISO 8601 time with its offset); a pull request
    subject's also `head` (its head SHA) and `rollup` (its head's check rollup state, or null
    with no checks) from the change check; `"idle": true` once a walk past retry_hours found
    its subject unchanged since `at` (absent otherwise), with `waits`, `<owner/repo>#<N>`, when
    its subject's newest waits-on marker by the bot named an item then (spec 092; absent
    otherwise, and on every hand without idle); `"wake": "idle"` on a subject's hand when the
    gate handed it because its idle hand was due after [agents] idle_days (spec 092; absent
    otherwise, and kept when it turns idle); and `ended`, how its session ended (ok,
    limit, auth, error, github_limit, disk, no_github, or network), once a tick found the session gone
    (absent while it runs, spec 089, spec 095).
    It is a cache of the gate's own launches: deleted, every subject reads not taken and is
    handed once more"""

    hands: Mapping[str, Hand] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> Handed:
        if not path.is_file():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("expected a JSON object")
            return cls({key: hand_of(key, entry) for key, entry in data.items()})
        except ValueError as exc:
            raise malformed(path, exc) from None

    def save(self, path: Path) -> None:
        write(path, {k: h.record() for k, h in sorted(self.hands.items())})

    def taken(self, item: Finding, now: dt.datetime, retry: dt.timedelta) -> Hand | None:
        """The hand of an item handed within retry with the same fingerprint, or None"""
        hand = self.hands.get(item_key(item))
        return hand if hand is not None and hand.within(now, retry) else None

    def expired(self, now: dt.datetime, retry: dt.timedelta) -> bool:
        """An entry whose retry_hours ran out: a change on the gate's side (S-046-2); an idle
        hand is none, as a change to its subject shows in the change check itself (spec 061)"""
        return any(not h.within(now, retry) and not h.idle for h in self.hands.values())

    def kept(self, now: dt.datetime, retry: dt.timedelta) -> Handed:
        """After a walk that read every tier and handed nothing: the hands within retry, and the
        idle ones, which stay past it (spec 061). A hand whose session ended error drops past its
        hold too: the walk met its key and didn't hand it, so it is no item's now (a pull request
        under observe), and kept, its expiry would make every tick walk (S-089-11)"""
        return Handed({k: h for k, h in self.hands.items() if h.within(now, retry) or h.idle})

    def stopped(self, now: dt.datetime, retry: dt.timedelta) -> Handed:
        """After a walk that stopped at an item: as kept, and every subject's hand, since the
        walk didn't meet the items after it to find them idle or changed"""
        return Handed(
            {
                k: h
                for k, h in self.hands.items()
                if h.within(now, retry) or SUBJECT_KEY.fullmatch(k) is not None or h.ended is End.ERROR
            }
        )

    def found(self, rows: Iterable[Finding]) -> Handed:
        """The hands of items a walk that read every tier still found (#926): one gone, as a
        pull request whose needs-decision question waits, loses its hand, so when it returns
        with the same fingerprint, the answer in, it is handed on the next tick; a subject the
        walk no longer finds, closed or out of its triage state, loses its own (spec 061)"""
        keys = set()
        for row in rows:
            keys.add(item_key(row))
            keys.update(subject_key(row, n) for n in subjects(row) or ())
        return Handed({k: h for k, h in self.hands.items() if k in keys})

    def without(self, session: str) -> Handed:
        """A dead session's handing doesn't count (S-046-15)"""
        return Handed({k: h for k, h in self.hands.items() if h.session != session})

    def unasked(self, session: str, pulls: Mapping[int, Pull]) -> Handed:
        """#1447: an ended session's hands of pull request subjects the change check reads
        labelled needs-decision and updated since the hand come off: it asked there, so the next
        walk meets the pull request as waiting, or, the answer already in, hands it at once
        instead of after retry_hours. Every other hand stays as it is (D-87): one whose pull
        request nobody wrote on since the hand (a labelled one the session left untouched would
        otherwise be handed after every session), an idle one, another session's, an issue
        subject's, and an item's fingerprint"""

        def asked(key: str, hand: Hand) -> bool:
            if hand.session != session or hand.idle or SUBJECT_KEY.fullmatch(key) is None:
                return False
            pull = pulls.get(int(key.rsplit("#", 1)[1]))
            return pull is not None and pull.asked and not untouched(hand, pull.updated)

        return Handed({k: h for k, h in self.hands.items() if not asked(k, h)})

    def handing(
        self,
        item: Finding,
        session: str,
        now: dt.datetime,
        pulls: Mapping[int, Pull] | None = None,
        woke: Collection[int] = (),
    ) -> Handed:
        """A launch's hands: one per subject of the (cut) item, a pull request's with its head
        from the change check (S-061-1), else the item's fingerprint; each carries the run of
        error ends of the hand it replaces (S-089-11). A subject in woke, handed because its idle
        hand was due, gets a hand with wake (S-092-5); every other one a hand without (S-092-7)"""
        numbers = subjects(item)
        if numbers is None:
            key = item_key(item)
            return Handed({**self.hands, key: Hand(session, now, errors=self.errors(key))})
        found = pulls or {}
        new = {}
        for n in numbers:
            pull = found.get(n)
            key = subject_key(item, n)
            head = None if pull is None else pull.head
            new[key] = Hand(session, now, head, errors=self.errors(key), wake=n in woke)
        return Handed({**self.hands, **new})

    def due(self, now: dt.datetime, idle_days: int, read: Mapping[ItemRef, WaitedItem]) -> bool:
        """Spec 092 (S-092-5): an idle hand due after idle_days, a change on the gate's side"""
        return any(h.due(now, idle_days, read) for h in self.hands.values())

    def carrying(self, session: str, errors: int) -> Handed:
        """The hands of session whose end isn't recorded yet carry at least errors error ends
        before it: the run gate.json's launch held, as a launch recorded it before spec 089 kept
        the run on the hands (S-089-11)"""
        return Handed(
            {
                k: replace(h, errors=max(h.errors, errors)) if h.session == session and h.ended is None else h
                for k, h in self.hands.items()
            }
        )

    def errors(self, key: str) -> int:
        """The run of error ends a new hand of key carries from the one it replaces (S-089-11)"""
        hand = self.hands.get(key)
        return 0 if hand is None else hand.errors

    def ending(self, end: Callable[[str], End | None]) -> Handed:
        """Spec 089 (S-089-2): once no session of the gate runs, each hand without an end
        records its session's, read once per session by end; a hand with one keeps it, and one
        whose session end can't read (None, an interactive one's) stays without"""
        ends: dict[str, End | None] = {}
        for hand in self.hands.values():
            if hand.ended is None and hand.session not in ends:
                ends[hand.session] = end(hand.session)
        return Handed(
            {k: h if h.ended is not None else replace(h, ended=ends[h.session]) for k, h in self.hands.items()}
        )

    def settled(self, recorded: Iterable[str], died: Callable[[Hand], dt.datetime], retry: dt.timedelta) -> Handed:
        """Spec 089: a hand whose session ended limit or auth drops, as one that ended github_limit
        or disk does (S-095-2), whichever session gate.json
        names by then (S-089-4), and whichever tick recorded its end: one saved with it, as
        0.167.0's capped run of limit ends did, drops on the next (#1602). On the tick that
        records the ends of these keys, one that ended error is held for its backoff, the next
        delay of its run after its session's end (died, S-089-11), and one that ended ok ends its
        run; an error or ok hand whose end an earlier tick recorded stays as that tick left it"""
        fresh = set(recorded)
        found: dict[str, Hand] = {}
        for k, h in self.hands.items():
            if h.ended in CAUSED:
                continue
            if k not in fresh or h.ended is None:
                found[k] = h
            elif h.ended is End.ERROR:
                found[k] = h.backed_off(died(h), retry)
            else:
                found[k] = replace(h, errors=0)
        return Handed(found)

    def marked(self, found: Mapping[str, ItemRef | None]) -> Handed:
        """These hands marked idle, each with the item its subject waits on, if any (spec 092)"""
        return Handed({k: replace(h, idle=True, waits=found[k]) if k in found else h for k, h in self.hands.items()})

    def unmarked(self, keys: Iterable[str]) -> Handed:
        """These hands no longer marked idle, nor waiting on an item"""
        busy = set(keys)
        return Handed({k: replace(h, idle=False, waits=None) if k in busy else h for k, h in self.hands.items()})

    def waiting(self) -> list[ItemRef]:
        """Spec 092: the items the idle hands' waits name, each once, for the change check"""
        return sorted({h.waits for h in self.hands.values() if h.waits is not None}, key=lambda w: (w.repo, w.number))

    def stirred(self, read: Mapping[ItemRef, WaitedItem]) -> list[str]:
        """Spec 092 (S-092-3): the idle hands whose waits names an item updated after the hand's
        at, as the change check read it; an item it read no answer for (null) stirs none"""
        return [
            k
            for k, h in self.hands.items()
            if h.waits is not None and (item := read.get(h.waits)) is not None and item.updated > h.at
        ]


# -- the change check --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Landed:
    """A pull request merged into the default branch, and when"""

    number: int
    at: dt.datetime

    def record(self) -> dict[str, object]:
        return {"number": self.number, "at": self.at.isoformat()}


@dataclass(frozen=True, slots=True)
class Flight:
    """What the change check read of the work in flight (spec 048): the open non-draft pull
    requests whose head is in the repo, by their head's check rollup (waiting on CI, waiting to
    land, failing CI), and the newest merged among the default branch's last LANDED commits.
    with_person: the ones that are a person's item with an assignee, each with its assignees'
    logins (#853): they wait on that person, not on CI or a session. drafts: the open drafts
    whose head is in the repo, whoever opened them (#914), so a tick never reads "no open pull
    request" while one is open. decision: the ones labelled needs-decision, and conflicting: the
    ones that conflict with default_branch, the default branch's name (#2131): they wait on an
    answer or a rebase, whatever their rollup says"""

    ci: tuple[int, ...] = ()
    landing: tuple[int, ...] = ()
    failing: tuple[int, ...] = ()
    landed: Landed | None = None
    with_person: tuple[tuple[int, tuple[str, ...]], ...] = ()
    drafts: tuple[int, ...] = ()
    decision: tuple[int, ...] = ()
    conflicting: tuple[int, ...] = ()
    default_branch: str | None = None


@dataclass(frozen=True, slots=True)
class Changes:
    """What the change check found: the signature (everything but the updated items), the open
    issues and pull requests updated at or after the cursor, whether one of them is labelled
    needs-decision, the newest release's tag, and what watch_state.py --known reads. forced: a
    source that can't tell, so every tick is a change. flight: the work in flight, from the
    same query (spec 048); None from a source that reads no pull requests, as rows a test hands.
    window: with a pull request queued for the land window, the window opened or its spacing
    let the next held merge through since the cursor (spec 056, window_change). pulls: every
    open pull request the query read, by number, with its head and updatedAt (spec 061). stamps:
    each updated item's updatedAt as the query read it, by number (spec 117); empty from a
    source that reads none, as rows a test hands. closed: the repo's issues closed, or touched
    while closed, at or after the cursor (S-092-19); empty without a cursor"""

    signature: str
    updated: tuple[int, ...] = ()
    asked: bool = False
    tag: str | None = None
    known: Mapping[str, object] = field(default_factory=dict)
    forced: bool = False
    flight: Flight | None = None
    window: bool = False
    pulls: Mapping[int, Pull] = field(default_factory=dict)
    stamps: Mapping[int, dt.datetime] = field(default_factory=dict)
    closed: tuple[int, ...] = ()


GraphQL = Callable[[str, Mapping[str, str]], dict[str, Any]]  # (query, variables) -> its data
RestRead = Callable[[str], Any]  # a gh api path -> its JSON


def watched(root: Path) -> tuple[str, ...]:
    """The workflows whose runs the change check reads, by file name: the release workflow, as
    watch_state.py's bot_workflow finds it, and each workflow that calls operate.yml"""
    workflows = root / ".github" / "workflows"
    if not workflows.is_dir():
        return ()
    found = []
    caller = workflows / "release.yml"
    if caller.is_file() and RELEASE_CALLER.search(caller.read_text(encoding="utf-8")):
        found.append(caller.name)
    elif (workflows / "release-bot.yml").is_file():
        found.append("release-bot.yml")
    for path in sorted([*workflows.glob("*.yml"), *workflows.glob("*.yaml")]):
        if OPERATE_USES.search(path.read_text(encoding="utf-8")):
            found.append(path.name)
    return tuple(found)


LABELS = "labels(first: 50) { nodes { name } }"
ASSIGNEES = "assignees(first: 10) { nodes { login } }"  # GitHub allows 10 per item
CONNECTIONS = {
    "updated": (
        "issues(states: OPEN, first: {page}{after}, filterBy: {{since: $since}})",
        f"number updatedAt {LABELS}",
    ),
    "pulls": (
        "pullRequests(states: OPEN, first: {page}{after}, orderBy: {{field: CREATED_AT, direction: DESC}})",
        f"number updatedAt isDraft isCrossRepository mergeable headRefOid headRefName {LABELS} {ASSIGNEES}"
        f" {triage.PULL_DEPENDS}"
        " commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }",
    ),
    "incidents": (
        "issues(states: OPEN, labels: [$label], first: {page}{after})",
        f"number title createdAt author {{ login }} {LABELS}"
        " closedByPullRequestsReferences(first: 20) { nodes { number } }",
    ),
    # S-092-19: the issues closed, or touched while closed, since the cursor, so a blocker's close
    # wakes an open issue whose kept tier 6 reading links it, though the open issue isn't updated
    "closed": ("issues(states: CLOSED, first: {page}{after}, filterBy: {{since: $since}})", "number"),
}


def connection(name: str, after: str | None) -> str:
    head, nodes = CONNECTIONS[name]
    cursor = "" if after is None else f", after: {json.dumps(after)}"
    page = head.format(page=CHANGE_PAGE, after=cursor)
    return f"{name}: {page} {{ pageInfo {{ hasNextPage endCursor }} nodes {{ {nodes} }} }}"


# the default branch's last LANDED commits, each with the pull request it came in by (spec 048)
HISTORY = (
    f"... on Commit {{ history(first: {LANDED}) {{ nodes {{ associatedPullRequests(first: 1)"
    " { nodes { number mergedAt } } } } }"
)
# spec 079: the default head's check rollup, so a check finishing there is a change the gate sees
BASE_ROLLUP = "... on Commit { statusCheckRollup { state } }"


def change_query(names: Sequence[str], after: Mapping[str, str] | None = None, first: bool = True) -> str:
    """The change check's one query (S-046-3): the default branch with its head's check rollup
    (S-079-7) and its last LANDED commits' merged pull requests (S-048-21), the newest release,
    and the connections; a later page asks only for the connections that have more"""
    pages = " ".join(connection(n, None if after is None else after.get(n)) for n in names)
    target = f"target {{ oid {BASE_ROLLUP} {HISTORY} }}"
    head = f"defaultBranchRef {{ name {target} }} latestRelease {{ tagName }} " if first else ""
    declared = ", ".join(f"${v}: {VARIABLES[v]}" for v in query_variables(names))
    return f"query({declared}) {{ repository(owner: $owner, name: $name) {{ {head}{pages} }} }}"


VARIABLES = {"owner": "String!", "name": "String!", "since": "DateTime!", "label": "String!"}


def query_variables(names: Sequence[str]) -> tuple[str, ...]:
    """The variables a query over these connections uses: GitHub refuses one declared and
    unused, so a later page with no updated issues or incidents declares neither"""
    used = {"since"} if {"updated", "closed"} & set(names) else set()
    used |= {"label"} if "incidents" in names else set()
    return ("owner", "name", *(v for v in ("since", "label") if v in used))


def check(
    repo: str,
    since: dt.datetime | None,
    label: str,
    workflows: Sequence[str],
    graphql: GraphQL,
    rest: RestRead,
    now: dt.datetime,
    bot_login: str | None = None,
    trusted_only: bool = False,
) -> Changes:
    """The change check: one GraphQL query, paged only past CHANGE_PAGE open issues, pull requests, or
    incidents, and one read of each watched workflow's newest runs. Without a cursor, every item is new
    and none is read as updated: the tick walks anyway. Each open pull request's dependencies are read
    from its body and comments as the --bot-login reads them, with trusted_only a trusted
    author's waits-on pair alone (triage.pull_depends, S-160-23)"""
    owner, _, name = repo.partition("/")
    stamp = (now if since is None else since).astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    variables = {"owner": owner, "name": name, "since": stamp, "label": label}
    names = tuple(CONNECTIONS)
    data = repository(graphql(change_query(names), variables), "the change check")
    nodes = {n: list(nodes_of(data, n)) for n in names}
    more = {n: data[n]["pageInfo"] for n in names}
    while pending := {n: str(p["endCursor"]) for n, p in more.items() if p["hasNextPage"]}:
        wanted = {k: variables[k] for k in query_variables(tuple(pending))}
        page = repository(graphql(change_query(tuple(pending), pending, first=False), wanted), "a page")
        for n in pending:
            nodes[n] += nodes_of(page, n)
        more = {n: page[n]["pageInfo"] for n in pending}
    for pull in nodes["pulls"]:  # #2960: a long thread's older comments, its readings comment among them
        triage.complete_thread(pull, (owner, name), graphql)
    runs = watched_runs(repo, workflows, rest)
    return changes_of(data, nodes, runs, since, (owner, name), bot_login, trusted_only)


def watched_runs(repo: str, workflows: Sequence[str], rest: RestRead) -> list[dict[str, Any]]:
    """Each watched workflow's newest RUNS runs, one read of its own runs each (S-046-3), so a
    burst of other workflows' runs never hides them; more than two are read concurrently. A
    failed read, such as a workflow file GitHub doesn't know, fails the check"""

    def read(workflow: str) -> list[dict[str, Any]]:
        return workflow_runs(rest(f"repos/{repo}/actions/workflows/{workflow}/runs?per_page={RUNS}"), (workflow,))

    if len(workflows) <= SEQUENTIAL:
        answers = [read(w) for w in workflows]
    else:
        with ThreadPoolExecutor(max_workers=len(workflows)) as pool:
            answers = list(pool.map(read, workflows))
    return [run for answer in answers for run in answer]


def repository(answer: dict[str, Any], what: str) -> dict[str, Any]:
    found = answer.get("data", {}).get("repository") if isinstance(answer, dict) else None
    if not isinstance(found, dict):
        raise ReleaseError(f"gh api graphql printed no repository for {what}: {str(answer)[:300]}")
    return found


def nodes_of(data: Mapping[str, Any], name: str) -> list[dict[str, Any]]:
    found = data.get(name)
    if not isinstance(found, dict) or not isinstance(found.get("nodes"), list):
        raise ReleaseError(f"gh api graphql printed no {name} connection: {str(found)[:300]}")
    return list(found["nodes"])


def label_names(node: Mapping[str, Any]) -> model.Labels:
    """A node's labels in the order GitHub listed them (spec 151); what the walk prints or signs
    takes their names sorted, as GitHub spells them"""
    return model.Labels.of(str(label["name"]) for label in node["labels"]["nodes"])


def assignee_logins(node: Mapping[str, Any]) -> list[str]:
    found = node["assignees"]["nodes"]
    if not all(
        isinstance(a, dict) and isinstance(a.get("login"), str) and model.LOGIN.fullmatch(a["login"]) for a in found
    ):
        raise ReleaseError(f"gh api graphql printed #{node['number']}'s assignees as something other than logins")
    return [str(a["login"]) for a in found]


def pr_author(node: Mapping[str, Any]) -> dict[str, object] | None:
    """A pull request's author as gh pr list prints it, which watch_state.py --known reads (D-67,
    #914): an App's login as app/<slug> with is_bot, a person's as their login; null for a
    deleted account. Every open pull request has an author, so its login is read as GitHub
    spells any (AUTHOR, an Enterprise Managed User's with its _shortcode): one the gate can't
    read would fail every tick"""
    author = node["author"]
    if author is None:
        return None
    login = author.get("login") if isinstance(author, dict) else None
    if not isinstance(login, str) or AUTHOR.fullmatch(login) is None:
        raise ReleaseError(f"gh api graphql printed #{node['number']}'s author as something other than a login")
    bot = author.get("__typename") == "Bot"
    return {"login": f"app/{login}" if bot else login, "is_bot": bot}


def person_item(node: Mapping[str, Any]) -> bool:
    """#853: a pull request that is a person's item, as triage_state.py reads an issue: labelled
    human or role:<name>, compared case-insensitively"""
    labels = label_names(node)
    return HUMAN_LABEL in labels or bool(labels.prefixed(ROLE_PREFIX))


def rollup(node: Mapping[str, Any]) -> str | None:
    commits = node["commits"]["nodes"]
    status = commits[0]["commit"]["statusCheckRollup"] if commits else None
    return None if status is None else str(status["state"])


BASE_READ = "base_read"  # known.json's key: whether tier 2 runs base_red.py (spec 079)
BASE_GREEN = frozenset({None, "SUCCESS"})  # a default head's rollups the signature leaves out (spec 079)


def base_rollup(default: Mapping[str, Any]) -> str | None:
    """The default head's check rollup state (S-079-7), None for a head with no checks; an
    answer without the field is one the gate can't read, never a green head"""
    target = default["target"]
    if not isinstance(target, dict) or "statusCheckRollup" not in target:
        raise ReleaseError(f"gh api graphql printed no check rollup for the default head: {str(default)[:300]}")
    status = target["statusCheckRollup"]
    if status is None:
        return None
    if not isinstance(status, dict) or not isinstance(status.get("state"), str):
        raise ReleaseError(f"gh api graphql printed the default head's check rollup as {str(status)[:200]}")
    return str(status["state"])


def base_read(changes: Changes, cursor: Cursor | None) -> Changes:
    """The change check's answer with tier 2's base_red.py read asked for also when the last
    reading wasn't GREEN, or isn't known (no cursor, or one written before spec 079), so a
    branch going green again reads once more and its question's `green again` row shows. A
    source without the key (rows a test hands) is left as it is"""
    if BASE_READ not in changes.known or (cursor is not None and cursor.base_red is False):
        return changes
    return replace(changes, known={**changes.known, BASE_READ: True})


def base_reading(tiers: Sequence[int], rows: Iterable[Finding], cursor: Cursor | None) -> bool | None:
    """The last reading for the next cursor: whether a walk that read tier 2 found a BASE_RED
    row; one that didn't read tier 2 keeps the cursor's"""
    if 2 not in tiers:
        return None if cursor is None else cursor.base_red
    return any(r.state == BASE_RED for r in rows)


def workflow_runs(answer: Any, workflows: Sequence[str]) -> list[dict[str, Any]]:
    """The newest runs of the watched workflows, as watch_state.py --known reads them"""
    if not isinstance(answer, dict) or not isinstance(answer.get("workflow_runs"), list):
        raise ReleaseError(f"gh api .../runs printed no workflow_runs: {str(answer)[:300]}")
    runs = []
    for run in answer["workflow_runs"]:
        workflow = Path(str(run["path"]).split("@", 1)[0]).name
        if workflow in workflows:
            runs.append(
                {
                    "workflow": workflow,
                    "id": int(run["id"]),
                    "status": str(run["status"]),
                    "conclusion": run["conclusion"],
                    "createdAt": str(run["created_at"]),
                    "url": str(run["html_url"]),
                }
            )
    return runs


def run_state(runs: Sequence[Mapping[str, Any]], workflow: str) -> list[object]:
    """What of a workflow's runs makes a change (S-046-2): the newest finished run that isn't
    cancelled, by its id when it failed. A run still going is none, and a success after a
    success is none, so a scheduled operate run every 10 minutes is quiet"""
    mine = sorted((r for r in runs if r["workflow"] == workflow), key=lambda r: r["id"], reverse=True)
    done = [r for r in mine if r["status"] == "completed" and r["conclusion"] != "cancelled"]
    if not done:
        return [workflow, None]
    newest = done[0]
    return [workflow, "ok" if newest["conclusion"] in GOOD else f"{newest['conclusion']} {newest['id']}"]


def changes_of(
    data: Mapping[str, Any],
    nodes: Mapping[str, list[dict[str, Any]]],
    runs: list[dict[str, Any]],
    since: dt.datetime | None,
    repo: tuple[str, str],
    bot_login: str | None = None,
    trusted_only: bool = False,
) -> Changes:
    default = data["defaultBranchRef"]
    release = data["latestRelease"]
    tag = None if release is None else str(release["tagName"])
    pulls = sorted(nodes["pulls"], key=lambda p: int(p["number"]))
    incidents = sorted(nodes["incidents"], key=lambda i: int(i["number"]))
    workflows = sorted({str(r["workflow"]) for r in runs})
    base = base_rollup(default)
    signed: dict[str, object] = {
        "head": default["target"]["oid"],
        "tag": tag,
        "pulls": [
            [
                p["number"],
                p["headRefOid"],
                p["isDraft"],
                rollup(p),
                sorted(label_names(p).names),
                p["isCrossRepository"],
            ]
            for p in pulls
        ],
        "incidents": [i["number"] for i in incidents],
        "runs": [run_state(runs, w) for w in workflows],
    }
    # S-079-7: the default head's rollup, so a check failing on an unchanged head is a change; a
    # green head, or one with no checks, signs nothing, so a cursor written before still matches it
    if base not in BASE_GREEN:
        signed["base"] = base
    signature = hashlib.sha256(json.dumps(signed, sort_keys=True).encode()).hexdigest()[:16]
    updated = list(nodes["updated"])
    if since is not None:
        updated += [p for p in pulls if dt.datetime.fromisoformat(p["updatedAt"]) >= since]
    else:
        updated = []
    asked = any(DECISION_LABEL in label_names(n) for n in updated)
    known = {
        "default_branch": str(default["name"]),
        "held": False,  # the gate walks only without a hold (D-15)
        "prs": [
            {
                "number": p["number"],
                "isDraft": p["isDraft"],
                "isCrossRepository": p["isCrossRepository"],
                "labels": [{"name": n} for n in sorted(label_names(p).names)],
                "headRefOid": p["headRefOid"],
                "assignees": [{"login": login} for login in assignee_logins(p)],
                "author": pr_author(p),
                # S-160-23: what it depends on, its reading's depends= and its waits-on pairs
                "depends": [
                    str(model.ItemRef(f"{o}/{n}", k))
                    for o, n, k in triage.pull_depends(p, repo, bot_login, trusted_only)
                ],
            }
            for p in pulls
        ],
        "incidents": [
            {
                "number": i["number"],
                "title": i["title"],
                "createdAt": i["createdAt"],
                "author": (i["author"] or {}).get("login", "ghost"),
                "labels": sorted(label_names(i).names),
                "closing_prs": [c["number"] for c in i["closedByPullRequestsReferences"]["nodes"]],
            }
            for i in incidents
        ],
        "runs": [{k: r[k] for k in ("workflow", "status", "conclusion", "createdAt", "url")} for r in runs],
        # spec 079: tier 2 reads base_red.py when the head's rollup fails; the tick adds the last reading
        BASE_READ: base in FAILS_CI,
    }
    numbers = tuple(sorted({int(n["number"]) for n in updated}))
    # S-117-16: each updated item's updatedAt, an issue's read beside its number and labels
    stamps = {int(n["number"]): moment(n.get("updatedAt"), f"#{n['number']}'s updatedAt") for n in updated}
    opened = {
        int(p["number"]): Pull(
            Head(str(p["headRefOid"]), rollup(p)),
            moment(p["updatedAt"], "updatedAt"),
            DECISION_LABEL in label_names(p),
            conflicts(p),  # D-168: a conflicting pull request is never read idle
            head_branch(p),  # spec 130: the branch a stack on it branches from
            p["isCrossRepository"] is True,  # spec 130: a fork's head is never a stack's base
        )
        for p in pulls
    }
    flight = flight_of(pulls, default)
    closed = () if since is None else tuple(sorted({int(n["number"]) for n in nodes["closed"]}))
    return Changes(signature, numbers, asked, tag, known, flight=flight, pulls=opened, stamps=stamps, closed=closed)


def issue_query(numbers: Sequence[int]) -> str:
    """One query for these subjects' updatedAt (spec 061), aliased once per number; a pull
    request no longer open (a vetoed one) answers as one"""
    aliases = " ".join(
        f"i{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ updatedAt }} ... on PullRequest {{ updatedAt }} }}"
        for n in numbers
    )
    return f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {aliases} }} }}"


def issue_updates(repo: str, numbers: Iterable[int], graphql: GraphQL) -> dict[int, dt.datetime]:
    """Each subject's updatedAt on GitHub, in one GraphQL query per PAGE of them (S-061-7); none
    for no number. One GitHub answers null for (gone) is left out: it reads as changed"""
    owner, _, name = repo.partition("/")
    wanted = sorted(set(numbers))
    found: dict[int, dt.datetime] = {}
    for start in range(0, len(wanted), PAGE):
        chunk = wanted[start : start + PAGE]
        data = repository(graphql(issue_query(chunk), {"owner": owner, "name": name}), "the subjects' updatedAt")
        for n in chunk:
            node = data.get(f"i{n}")
            if node is None:
                continue
            if not isinstance(node, dict) or "updatedAt" not in node:
                raise ReleaseError(f"gh api graphql printed {str(node)[:200]} for #{n}, not its updatedAt")
            found[n] = moment(node["updatedAt"], f"#{n}'s updatedAt")
    return found


# spec 089: a session that leaves a subject unchanged because it waits on another item names it
# in a comment on the subject the `waits-on` pair opens (spec 160, `command_marks`), posted as the
# --bot-login; a turn's wait (`turn=yes`) wakes the subject alike
WAIT_COMMENTS = 50  # the newest comments of a subject read for its marker


@dataclass(frozen=True, slots=True)
class WaitedItem:
    """What GitHub says of a waited item: when it was last updated, whether it is closed, and,
    for a closed one, when it closed (S-137-6; a merged pull request's closedAt is its merge),
    None for an open one"""

    updated: dt.datetime
    closed: bool
    closed_at: dt.datetime | None = None

    def __post_init__(self) -> None:
        if self.closed_at is not None and not self.closed:
            raise ValueError(f"an open waited item has no closedAt, got {self.closed_at.isoformat()}")


@dataclass(frozen=True, slots=True)
class Marker:
    """A subject's newest waits-on marker by the bot (spec 089): the item it names, and that item
    as GitHub answered it, None when it answered null (gone, or a repo the token can't read)"""

    item: ItemRef
    read: WaitedItem | None


def waits_query(numbers: Sequence[int]) -> str:
    """One query for these subjects' newest comments, with their authors (spec 089), and where
    older ones start, which waits_on pages back (#3041)"""
    comments = (
        f"comments(last: {WAIT_COMMENTS}) {{ {triage.WINDOW_INFO} nodes {{ author {{ __typename login }} body }} }}"
    )
    aliases = " ".join(
        f"i{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ {comments} }} ... on PullRequest {{ {comments} }} }}"
        for n in numbers
    )
    return f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {aliases} }} }}"


def by_bot(author: object, bot: str) -> bool:
    """A comment's GraphQL author is the --bot-login: an App's login as GraphQL spells it, without
    the [bot] its REST login carries, or the login itself"""
    if not isinstance(author, dict) or not isinstance(author.get("login"), str):
        return False
    login = author["login"]
    return login == bot or (author.get("__typename") == "Bot" and f"{login}[bot]" == bot)


def waits_on(repo: str, numbers: Iterable[int], bot: str, graphql: GraphQL) -> dict[int, ItemRef]:
    """Spec 089 (S-089-12): each subject's newest comment by the bot that a waits-on pair opens,
    and the item it names; a subject without one is left out, a pair by anyone else counts for
    nothing, and a legacy marker is unread (D-199). One query per PAGE of subjects"""
    owner, _, name = repo.partition("/")
    wanted = sorted(set(numbers))
    found: dict[int, ItemRef] = {}
    for start in range(0, len(wanted), PAGE):
        chunk = wanted[start : start + PAGE]
        data = repository(graphql(waits_query(chunk), {"owner": owner, "name": name}), "the subjects' comments")
        for n in chunk:
            node = data.get(f"i{n}")
            if node is None:
                continue
            newest = newest_wait(nodes_of(node, "comments"), n, repo, bot)
            if newest is None:
                # #3041: a long thread's older comments, where the newest waits-on pair may sit; the
                # comments come oldest first, so a pair in the newest window is the newest (#3110)
                triage.complete_thread({"number": n, "comments": node["comments"]}, (owner, name), graphql)
                newest = newest_wait(nodes_of(node, "comments"), n, repo, bot)
            if newest is not None:
                found[n] = newest
    return found


def newest_wait(comments: Sequence[object], number: int, repo: str, bot: str) -> ItemRef | None:
    """The item the newest of these comments (oldest first) by the bot that a waits-on pair opens
    names, None when none does"""
    for comment in reversed(comments):
        if not isinstance(comment, dict) or not isinstance(comment.get("body"), str):
            raise ReleaseError(f"gh api graphql printed a comment on #{number} without a body: {str(comment)[:200]}")
        wait = command_marks.waits_on(comment["body"], repo)
        # a repo outside WAITED_REPO is never spliced into waited_query
        if wait is None or re.fullmatch(WAITED_REPO, wait.item.repo) is None:
            continue
        if by_bot(comment.get("author"), bot):
            return wait.item
    return None


def waited_query(items: Sequence[ItemRef]) -> str:
    """One query for these items' updatedAt, each in its own repo, read by its URL: GitHub answers
    a resource() it can't resolve (gone, or a repo the token can't read) with null alone, where a
    repository() or issueOrPullRequest() it can't resolve adds a NOT_FOUND error, on which gh api
    graphql exits 1 and the tick would fail on every walk while the marker stands. A URL's owner
    reads only as GitHub spells it: a marker naming it in another case wakes nothing. Each item's
    closed too, which spec 092 reads, and its closedAt, which spec 137 reads (S-137-6): GitHub
    answers a pull request's /issues/ URL as the Issue, whose closedAt is the merge's or close's"""
    updated = "... on Issue { updatedAt closed closedAt } ... on PullRequest { updatedAt closed closedAt }"
    aliases = " ".join(
        f'w{i}: resource(url: "https://github.com/{w.repo}/issues/{w.number}") {{ {updated} }}'
        for i, w in enumerate(items)
    )
    return f"query {{ {aliases} }}"


def waited_items(items: Iterable[ItemRef], graphql: GraphQL) -> dict[ItemRef, WaitedItem]:
    """The updatedAt, closed and closedAt of the items markers and open pull requests' dependencies
    name (S-160-23), one query per PAGE of them; an item GitHub answers null for (gone, or a repo the
    token can't read) is left out: nothing woke. A closed one without its closedAt is refused"""
    wanted = sorted(set(items), key=lambda w: (w.repo, w.number))
    found: dict[ItemRef, WaitedItem] = {}
    for start in range(0, len(wanted), PAGE):
        chunk = wanted[start : start + PAGE]
        answer = graphql(waited_query(chunk), {})
        data = answer.get("data") if isinstance(answer, dict) else None
        if not isinstance(data, dict):
            raise ReleaseError(f"gh api graphql printed no data for the items subjects wait on: {str(answer)[:300]}")
        for i, w in enumerate(chunk):
            node = data.get(f"w{i}")
            if node is None:
                continue
            if not isinstance(node, dict) or "updatedAt" not in node or not isinstance(node.get("closed"), bool):
                raise ReleaseError(f"gh api graphql printed {str(node)[:200]} for {w}, not its updatedAt and closed")
            found[w] = waited_item(w, node)
    return found


def waited_item(w: ItemRef, node: Mapping[str, Any]) -> WaitedItem:
    """S-137-6: one item as waited_query answered it; an open one's closedAt counts for nothing
    (a reopened item may keep its last), a closed one must carry it"""
    updated = moment(node["updatedAt"], f"{w}'s updatedAt")
    if not node["closed"]:
        return WaitedItem(updated, False)
    at = node.get("closedAt")
    if at is None:
        raise ReleaseError(f"gh api graphql printed {w} closed with no closedAt: {str(node)[:200]}")
    return WaitedItem(updated, True, moment(at, f"{w}'s closedAt"))


def waits(repo: str, numbers: Iterable[int], bot: str, graphql: GraphQL) -> dict[int, Marker]:
    """Spec 089: for each subject whose newest bot marker names an item, that item and what
    GitHub says of it (None when it answered null)"""
    marked = waits_on(repo, numbers, bot, graphql)
    read = waited_items(marked.values(), graphql) if marked else {}
    return {n: Marker(w, read.get(w)) for n, w in marked.items()}


def queued(changes: Changes, label: str) -> bool:
    """Whether an open non-draft pull request the change check read carries the land window's
    queued_label (spec 056): its labels are in the same query, so this reads nothing more"""
    prs = changes.known.get("prs", [])
    if not isinstance(prs, list):
        raise ReleaseError(f"the change check's pull requests are {str(prs)[:200]}, not a list")
    return any(not p["isDraft"] and label in model.Labels.of(x["name"] for x in p["labels"]) for p in prs)


def window_change(
    window: LandWindow,
    queued: bool,
    since: dt.datetime | None,
    now: dt.datetime,
    last_held_merge: Callable[[], dt.datetime | None],
) -> bool:
    """S-056-11: with a pull request queued, a change when the window is open now and it opened
    after since, or its spacing let the next held merge through after since (last_held_merge plus
    spacing_minutes, read only then: the one GitHub read of `shipmill window`'s). since is the
    last walk's start: the window runs on the gate's clock, so no tick after that walk reads the
    same opening again, and an open window is no change by itself"""
    if not queued or since is None or since >= now or not window.is_open(now):
        return False
    before = window.state(since)
    if not before.open or (before.closes is not None and before.closes <= now):
        return True  # closed at since, or closed and opened again since
    if window.spacing_minutes == 0:
        return False
    last = last_held_merge()
    if last is None:
        return False
    return since < last + dt.timedelta(minutes=window.spacing_minutes) <= now


WAITS_ON_CI = frozenset({None, "PENDING", "EXPECTED"})  # a head with no checks yet waits on them too
LANDS = frozenset({"SUCCESS"})
FAILS_CI = frozenset({"FAILURE", "ERROR"})
CONFLICTING = "CONFLICTING"  # GitHub's MergeableState for a head that conflicts with its base (#2131)
MERGEABLE_STATES = frozenset({"MERGEABLE", CONFLICTING, "UNKNOWN"})  # UNKNOWN: not computed yet, no conflict


def conflicts(node: Mapping[str, Any]) -> bool:
    """#2131: whether a pull request conflicts with its base, by its mergeable state; one the
    gate can't read fails the check, as an unknown rollup does"""
    state = node.get("mergeable")
    if state not in MERGEABLE_STATES:
        raise ReleaseError(f"gh api graphql printed mergeable state {state!r} for #{node['number']}")
    return bool(state == CONFLICTING)


def head_branch(node: Mapping[str, Any]) -> str | None:
    """Spec 130: a pull request's head branch, its headRefName; None from an answer without the
    key (a source that asks for none), and a value that is no string fails the check"""
    if "headRefName" not in node:
        return None
    name = node["headRefName"]
    if not isinstance(name, str) or not name:
        raise ReleaseError(f"gh api graphql printed headRefName {str(name)[:100]!r} for #{node['number']}")
    return name


def flight_of(pulls: Sequence[Mapping[str, Any]], default: Mapping[str, Any]) -> Flight:
    """The work in flight, from what the change check read and nothing more (S-048-22, D-58):
    the open pull requests a session can land, by their head's rollup, a person's with whom it
    waits on (#853), the drafts (#914), those labelled needs-decision, then those that conflict
    with the default branch (#2131), and the last landed one. A pull request goes in the first
    group that applies. It is kept out of the signature: the commits move only with the default
    head, already in it, and a conflict moves with a head or the default head"""
    ci: list[int] = []
    landing: list[int] = []
    failing: list[int] = []
    people: list[tuple[int, tuple[str, ...]]] = []
    drafts: list[int] = []
    decision: list[int] = []
    conflicting: list[int] = []
    for p in pulls:
        if p["isCrossRepository"]:
            continue
        conflict = conflicts(p)
        if p["isDraft"]:
            drafts.append(int(p["number"]))
            continue
        if person_item(p) and (logins := assignee_logins(p)):
            people.append((int(p["number"]), tuple(logins)))  # #853: it waits on them, as watch_state.py reads it
            continue
        if DECISION_LABEL in label_names(p):
            decision.append(int(p["number"]))  # #2131: it waits on an answer, not to land
            continue
        if conflict:
            conflicting.append(int(p["number"]))  # #2131: GitHub runs no checks on its head until it is rebased
            continue
        state = rollup(p)
        if state in WAITS_ON_CI:
            ci.append(int(p["number"]))
        elif state in LANDS:
            landing.append(int(p["number"]))
        elif state in FAILS_CI:
            failing.append(int(p["number"]))
        else:
            raise ReleaseError(f"gh api graphql printed check rollup {state!r} for #{p['number']}")
    return Flight(
        tuple(ci),
        tuple(landing),
        tuple(failing),
        last_landed(default),
        tuple(people),
        tuple(drafts),
        tuple(decision),
        tuple(conflicting),
        str(default["name"]),
    )


def last_landed(default: Mapping[str, Any]) -> Landed | None:
    """The newest mergedAt among the merged pull requests of the default branch's last LANDED
    commits (S-048-21); None when none of them came in by one"""
    history = default["target"].get("history")
    if not isinstance(history, dict) or not isinstance(history.get("nodes"), list):
        raise ReleaseError(f"gh api graphql printed no history for the default branch: {str(default)[:300]}")
    merged = []
    for commit in history["nodes"]:
        try:
            for pr in commit["associatedPullRequests"]["nodes"]:
                if pr["mergedAt"] is not None:
                    merged.append(Landed(int(pr["number"]), moment(pr["mergedAt"], "mergedAt")))
        except (KeyError, TypeError, ValueError) as exc:
            raise ReleaseError(
                f"gh api graphql printed {str(commit)[:300]} for a commit of the default branch"
            ) from exc
    return max(merged, key=lambda found: found.at, default=None)


# -- the list read (spec 123) ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ListedMark:
    """listed.json (S-123-6): at, the start, less CURSOR_OVERLAP, of the last walk that read
    tiers 4 and 6 and handed nothing from either; open, the numbers its list read open"""

    at: dt.datetime
    open: frozenset[int]


def load_listed(path: Path) -> ListedMark | None:
    """listed.json; None before a walk wrote one, or after one handed an item of tier 4 or 6.
    A malformed file fails, naming its path (S-123-6)"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or set(data) != {"at", "open"}:
            raise ValueError("expected exactly at and open")
        numbers = data["open"]
        if not isinstance(numbers, list) or not all(
            isinstance(n, int) and not isinstance(n, bool) and n >= 1 for n in numbers
        ):
            raise ValueError("open must be a list of issue and pull request numbers")
        return ListedMark(moment(data["at"], "at"), frozenset(numbers))
    except ValueError as exc:  # json.JSONDecodeError is one
        raise malformed(path, exc) from None


def save_listed(path: Path, mark: ListedMark) -> None:
    write(path, {"at": mark.at.isoformat(), "open": sorted(mark.open)})


@dataclass(frozen=True, slots=True)
class Pick:
    """Spec 123, in every repo (S-131-1): what a walk decides tiers 4 and 6 by. read: the list
    read, made once when the walk reaches tier 4; listed: listed.json; always: a sweep tick, a
    forced change check, or a lapsed claim, on which the walk reads both tiers"""

    read: Callable[[], Listing]
    listed: ListedMark | None
    always: bool = False
    whole: bool = False  # S-141-3: a dry run's listing walk reads tiers 4 and 6 whatever the list shows


def hand_subject(key: str) -> tuple[str, int] | None:
    """A subject's hand key, `<kind> #<N>`, as its kind and number; None for an item's fingerprint"""
    if SUBJECT_KEY.fullmatch(key) is None:
        return None
    kind, _, number = key.rpartition(" #")
    return kind, int(number)


def listed_tier(kind: str) -> bool:
    """A kind of tier 4 or 6, or one no tier names, which tier 6 reads (S-046-12)"""
    tier = next((n for n, kinds in TIERS.items() if kind in kinds), UNPLACED)
    return tier in LISTED_TIERS


def listed_hands(listing: Listing, handed: Handed) -> dict[str, tuple[int, Hand]]:
    """The hands of tier 4 and 6 subjects whose item is open on the list, by key"""
    found = {}
    for key, hand in handed.hands.items():
        subject = hand_subject(key)
        if subject is not None and listed_tier(subject[0]) and subject[1] in listing.items:
            found[key] = (subject[1], hand)
    return found


def printed_hands(handed: Handed) -> frozenset[str]:
    """The hands keyed by an item's fingerprint: a skip can't tell a tier 4 or 6 item's (one
    with no subjects, as SPEC_UNSPLIT) from a gone item's of a tier it read, so it keeps them"""
    return frozenset(k for k in handed.hands if hand_subject(k) is None)


def prints_due(handed: Handed, now: dt.datetime, retry: dt.timedelta) -> bool:
    """S-123-4: a hand keyed by fingerprint past retry_hours, which the walk would hand again"""
    return any(not handed.hands[k].within(now, retry) for k in printed_hands(handed))


def due_items(
    listing: Listing,
    pick: Pick,
    handed: Handed,
    now: dt.datetime,
    retry: dt.timedelta,
    idle_days: int,
    waited: Mapping[ItemRef, WaitedItem],
) -> tuple[int, ...]:
    """S-131-2: the items that make a walk read tiers 4 and 6, ascending: every open one without
    listed.json or when pick.always; else each written on at or after listed.json's at,
    whatever a labels.json holds; each listed.json read open that the list no longer names, as
    it closed; each issue a blocker of which closed at or after at; and
    each whose tier 4 or 6 subject's hand the walk would hand again or re-mark:
    past retry and not idle, idle and due after idle_days, or idle and waiting on an item the
    change check didn't read or read as updated after the hand"""
    if pick.always or pick.listed is None:
        return tuple(sorted(listing.items))
    at = pick.listed.at
    found = set(pick.listed.open - listing.items.keys()) | {
        n for n, item in listing.items.items() if item.updated >= at or item.freed(at)
    }
    for number, hand in listed_hands(listing, handed).values():
        if not hand.idle:
            moving = not hand.within(now, retry)
        elif hand.waits is not None and ((seen := waited.get(hand.waits)) is None or seen.updated > hand.at):
            moving = True
        else:
            moving = hand.due(now, idle_days, waited)
        if moving:
            found.add(number)
    return tuple(sorted(found))


# -- the walk ----------------------------------------------------------------------------------


class Source(Protocol):
    """Where a walk reads the state: the change check, one tier, the sweep, the updatedAt of
    issue subjects past retry_hours (spec 061), for subjects past it the item each one's newest
    waits-on marker by the bot names and what GitHub says of it (waited, spec 089), and for the
    change check the items idle hands wait on (waited_items, spec 092)"""

    def changes(self, since: dt.datetime | None) -> Changes: ...
    def tier(self, number: int, changes: Changes) -> list[Finding]: ...
    def sweep(self, changes: Changes) -> list[Finding]: ...
    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]: ...
    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]: ...
    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]: ...


@dataclass(frozen=True, slots=True)
class Rows:
    """A source of rows read whole, as a test hands them: every tick is a change, a tier is its
    rows (with NEEDS_DECISION in the waiting tier), and the sweep the timed sections' rows; it
    knows no subject's updatedAt, so none reads idle, and no marker"""

    rows: tuple[Finding, ...]

    def changes(self, since: dt.datetime | None) -> Changes:
        return Changes("rows", forced=True)

    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        return {}

    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]:
        return {}

    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]:
        return {}

    def tier(self, number: int, changes: Changes) -> list[Finding]:
        found = [r for r in self.rows if r.state not in SWEPT and tier_of(r) == number]
        waiting = [r for r in self.rows if r.state == "NEEDS_DECISION"] if number == WAITING_TIER else []
        return found + waiting

    def sweep(self, changes: Changes) -> list[Finding]:
        return [r for r in self.rows if r.state in SWEPT]


def counted(count: int, one: str, many: str) -> str:
    return f"1 {one}" if count == 1 else f"{count} {many}"


@dataclass(frozen=True, slots=True)
class Questions:
    """Spec 120: the [agents] questions limit a walk found reached: the limit, the items that
    wait on the maintainer's answer (the numbers of the NEEDS_DECISION rows), and the issues
    of the build work the walk held back for it; every number is one the gate parsed (D-16)"""

    limit: int
    waiting: tuple[int, ...]
    held: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.limit < 1 or len(self.waiting) < self.limit:
            raise ValueError(f"a questions limit of {self.limit} is not reached by {len(self.waiting)} waiting item(s)")

    @property
    def free(self) -> int:
        """How many answers bring the waiting items under the limit (S-120-4)"""
        return len(self.waiting) - self.limit + 1

    def line(self) -> str:
        """The part a decision line carries at the limit (S-120-4)"""
        held = f" on {' '.join(f'#{n}' for n in self.held)}" if self.held else ""
        waits = counted(len(self.waiting), "waits", "wait")
        frees = counted(self.free, "answer frees", "answers free")
        return (
            f"the questions limit holds build work{held}: {waits} on your answer, the limit is {self.limit}"
            f" ([agents] questions), {frees} it"
        )

    def prompt_line(self) -> str:
        """The line a session's prompt carries when the gate starts it at the limit (S-120-8)"""
        return (
            f"Questions limit: {counted(len(self.waiting), 'item waits', 'items wait')} on the maintainer's answer,"
            f" at the limit of {self.limit} ([agents] questions). Start no new build work in this session: dispatch no"
            " implementer and open no pull request for an issue that reads NEEDS_PR or UNBLOCKED, or that this"
            " session's triage gives an implement verdict; triage, take up answers, review, and land as usual."
        )

    def record(self) -> dict[str, object]:
        """`shipmill gate --json`'s questions, and questions.json's (S-120-6)"""
        return {"limit": self.limit, "waiting": list(self.waiting), "held": list(self.held), "free": self.free}

    @classmethod
    def load(cls, path: Path) -> Questions | None:
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or set(data) != {"limit", "waiting", "held", "free"}:
                raise ValueError("expected exactly limit, waiting, held, and free")
            found = [data["limit"], *data["waiting"], *data["held"]]
            if not all(isinstance(n, int) and not isinstance(n, bool) and n >= 1 for n in found):
                raise ValueError("limit, waiting, and held hold positive whole numbers")
            return cls(data["limit"], tuple(data["waiting"]), tuple(data["held"]))
        except (TypeError, ValueError) as exc:  # json.JSONDecodeError is one
            raise malformed(path, exc) from None

    def save(self, path: Path) -> None:
        write(path, self.record())


# -- the candidates the start predicate held (spec 130) ------------------------------------------

HELD_KEYS = frozenset({"at", "held"})
CLAUSE_ORDER = tuple(Clause)


def in_clause_order(found: Iterable[Clause]) -> tuple[Clause, ...]:
    """Each clause once, in the order the enum declares them (S-130-1)"""
    return tuple(sorted(set(found), key=CLAUSE_ORDER.index))


@dataclass(frozen=True, slots=True)
class StartHeld:
    """S-130-14: the candidates a walk's start predicate held, each once, by number, in walk
    order, with the clauses that hold it, each once, in clause order; every number is one the
    gate parsed and every clause an enum value (D-16). A cache, held.json, that decides no hand
    (D-87)"""

    held: tuple[tuple[int, tuple[Clause, ...]], ...]

    def __post_init__(self) -> None:
        numbers = [n for n, _ in self.held]
        if not self.held:
            raise ValueError("held names at least one candidate")
        if len(set(numbers)) != len(numbers):
            raise ValueError("held names each candidate once")
        for n, found in self.held:
            if isinstance(n, bool) or not isinstance(n, int) or n < 1:
                raise ValueError(f"a held candidate's number must be a positive whole number, not {n!r}")
            if not found or in_clause_order(found) != found:
                raise ValueError(f"#{n}'s clauses must be at least one, each once, in clause order")

    @classmethod
    def of(cls, found: Sequence[tuple[int, tuple[Held, ...]]]) -> StartHeld | None:
        """Walked.held's pairs with their clauses alone; None when the walk held none"""
        pairs = tuple((n, in_clause_order(clauses(h))) for n, h in found)
        return cls(pairs) if pairs else None

    def line(self) -> str:
        """What a decision line ends with: `start held: #12 (blocker), #15 (spec, wip)`"""
        named = ", ".join(f"#{n} ({', '.join(c.value for c in found)})" for n, found in self.held)
        return f"start held: {named}"

    def record(self) -> dict[str, list[str]]:
        """`shipmill gate --json`'s held, and held.json's: number strings to clause lists"""
        return {str(n): [c.value for c in found] for n, found in self.held}

    def save(self, path: Path, at: dt.datetime) -> None:
        """held.json, as write writes a file but with its keys unsorted, so the candidates keep
        their walk order"""
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f".{path.name}.tmp")
        temp.write_text(json.dumps({"at": at.isoformat(), "held": self.record()}, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, path)

    @classmethod
    def load(cls, path: Path) -> tuple[dt.datetime, StartHeld] | None:
        """held.json as save writes it, with its time; None without the file. Any other shape
        fails naming its path, as questions.json does"""
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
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
            return at, cls(tuple(pairs))
        except (TypeError, ValueError) as exc:  # json.JSONDecodeError is one
            raise malformed(path, exc) from None


# -- the open issues a walk can't take (#2486) ---------------------------------------------------

NOT_TAKEN = "not_taken"  # tick.json's, `shipmill gate --json`'s, and a walk's ticks.jsonl line's key
NOT_TAKEN_NAMED = 5  # the issues on the maintainer a decision line names before it counts the rest
NOT_TAKEN_JOURNAL = 50  # the not-taken issues a ticks.jsonl line keeps, so a walk's line stays near 2 KB
NOT_TAKEN_ISSUE = frozenset({"number", "state", "holder", "step"})
NOT_TAKEN_KEYS = frozenset({"at", "count", "issues"})


@dataclass(frozen=True, slots=True)
class Waits:
    """#2486: one open issue a walk can't take: its number, its triage state, one the state
    table places in no tier, so no tier's read prints a row the walk may hand, the holder
    triage_state.py's one rule gives it (#2485, S-094-4), and its state's step"""

    number: int
    state: str
    holder: model.Holder
    step: model.Step | None

    def record(self) -> dict[str, object]:
        step = None if self.step is None else str(self.step)
        return {"number": self.number, "state": self.state, "holder": str(self.holder), "step": step}

    @classmethod
    def of(cls, data: object) -> Waits | None:
        """One issue as record writes it; ValueError on any other shape. None for one whose
        state, holder, or step this shipmill no longer reads as a not-taken issue's (a state
        renamed or given a tier since, a holder or step value changed): the list is a report no
        walk reads back, so a tick.json written before an upgrade never fails every later tick"""
        if not isinstance(data, dict) or set(data) != NOT_TAKEN_ISSUE:
            raise ValueError(f"each issue holds exactly {', '.join(sorted(NOT_TAKEN_ISSUE))}")
        number, state, holder, step = data["number"], data["state"], data["holder"], data["step"]
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise ValueError("an issue's number must be a positive whole number")
        if not all(isinstance(v, str) for v in (state, holder)) or (step is not None and not isinstance(step, str)):
            raise ValueError(f"#{number}'s state and holder must be strings and its step a string or null")
        holders = {h.value: h for h in model.Holder}
        steps = {s.value: s for s in model.Step}
        if not waiting_state(state) or holder not in holders or (step is not None and step not in steps):
            return None
        return cls(number, state, holders[holder], None if step is None else steps[step])


def waiting_state(state: str) -> bool:
    """A state of the table that places it in no tier: no tier's read prints a row of it"""
    found = triage_states.states().get(state)
    return found is not None and found.tier is None


def ago(span: dt.timedelta) -> str:
    """How long ago, as a decision line says it: `15 min`, `3 h`, `2 d`"""
    minutes = max(0, int(span.total_seconds() // 60))
    if minutes < 120:
        return f"{minutes} min"
    hours = minutes // 60
    return f"{hours} h" if hours < 48 else f"{hours // 24} d"


@dataclass(frozen=True, slots=True)
class NotTaken:
    """#2486: the open issues a walk can't take, from the newest tier 6 read's readings
    (snapshot.json, spec 103 Part 3), each with its state, holder, and step, by number, and at,
    when that read was made. A report: no walk reads it, so it never decides a hand (D-154)"""

    at: dt.datetime
    issues: tuple[Waits, ...]

    def record(self) -> dict[str, object]:
        """tick.json's and `--json`'s not_taken: every issue, count saying how many"""
        return {"at": self.at.isoformat(), "count": len(self.issues), "issues": [w.record() for w in self.issues]}

    def journal(self) -> dict[str, object]:
        """A walk's ticks.jsonl line's not_taken: record with the first NOT_TAKEN_JOURNAL issues
        alone, count saying how many there are, so a line stays bounded"""
        shown = self.issues[:NOT_TAKEN_JOURNAL]
        return {"at": self.at.isoformat(), "count": len(self.issues), "issues": [w.record() for w in shown]}

    def line(self, now: dt.datetime) -> str | None:
        """What a decision line ends with: `waiting: 2 on you (#12, #15), 1 blocked`, the issues
        the maintainer holds named, up to NOT_TAKEN_NAMED, and the rest counted by state; with
        `, read <age> ago` after `waiting` when the read is older than the tick (now). None
        when no issue waits"""
        if not self.issues:
            return None
        yours = [w.number for w in self.issues if w.holder is model.Holder.MAINTAINER]
        parts = []
        if yours:
            named = ", ".join(f"#{n}" for n in yours[:NOT_TAKEN_NAMED])
            more = f", and {len(yours) - NOT_TAKEN_NAMED} more" if len(yours) > NOT_TAKEN_NAMED else ""
            parts.append(f"{len(yours)} on you ({named}{more})")
        rest = Counter(w.state for w in self.issues if w.holder is not model.Holder.MAINTAINER)
        parts += [f"{count} {state.lower().replace('_', ' ')}" for state, count in sorted(rest.items())]
        read = "" if self.at >= now else f", read {ago(now - self.at)} ago"
        return f"waiting{read}: {', '.join(parts)}"

    @classmethod
    def of(cls, data: object) -> NotTaken:
        """tick.json's not_taken, as record writes it with every issue, less those Waits.of no
        longer reads; ValueError on any other shape"""
        if not isinstance(data, dict) or set(data) != NOT_TAKEN_KEYS:
            raise ValueError(f"{NOT_TAKEN}: expected exactly {', '.join(sorted(NOT_TAKEN_KEYS))}")
        issues = data["issues"]
        if not isinstance(issues, list) or data["count"] != len(issues):
            raise ValueError(f"{NOT_TAKEN}: issues must be a list of count issues")
        try:
            read = [Waits.of(w) for w in issues]
            return cls(moment(data["at"], f"{NOT_TAKEN}.at"), tuple(w for w in read if w is not None))
        except ValueError as exc:
            raise ValueError(f"{NOT_TAKEN}: {exc}") from None


def role_values(flags: Sequence[str]) -> list[str]:
    """The values of the --role flags in a state read's flags, in their order"""
    return [flags[i + 1] for i, flag in enumerate(flags[:-1]) if flag == "--role"]


def not_taken(path: Path) -> NotTaken | None:
    """#2486: the open issues a walk can't take, read from the tier 6 readings snapshot.json at
    path keeps (spec 103, Part 3) as of their read: each reading whose state has no tier, with
    the holder triage_state.py's held_by gives it under the --role flags the readings were read
    with (#2485), and its state's step. It reads the file alone, never GitHub, so a tick whose
    walk skipped tiers 4 and 6 (D-154) or ran none reports the list of the newest read. None
    when the file keeps no readings or not as triage_state.py writes them: like the rest of the
    snapshot it is a cache, which the next tier 6 read writes whole (N-2)"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:  # a missing file too; a JSON or UTF-8 error is a ValueError
        return None
    if not isinstance(data, dict):
        return None
    flags, readings = data.get("flags"), data.get("triage")
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags) or not isinstance(readings, dict):
        return None
    script = triage
    found = []
    try:
        at = moment(data.get("read"), "read")
        values = role_values(flags)
        roles = script.parse_roles(values) if values else None
        for key, row in readings.items():
            if not isinstance(row, dict) or not isinstance(row.get("state"), str) or str(row.get("number")) != key:
                return None
            number = row["number"]  # a whole number, as tick.json's Waits.of reads it back
            if isinstance(number, bool) or not isinstance(number, int) or number < 1:
                return None
            if any(not isinstance(row.get(k, []), list) for k in ("assignees", "teams")):
                return None
            state = triage_states.states().get(row["state"])
            if state is None:
                return None
            if state.tier is None:
                holder = model.Holder(script.held_by(row, roles))  # #2485's one rule
                found.append(Waits(row["number"], state.name, holder, state.step))
    except ValueError:
        return None
    return NotTaken(at, tuple(sorted(found, key=lambda w: w.number)))


@dataclass(frozen=True, slots=True)
class Live:
    """Spec 116 (S-116-7): the gate's live sessions, whose work a walk under [agents]
    max_sessions never hands again while they live, whatever retry_hours says: at, each
    session's launch by its id; items, the session each launch's fingerprint went to;
    numbers, the session whose claims (spec 102) hold each subject. Empty: no live session"""

    at: Mapping[str, dt.datetime] = field(default_factory=dict)
    items: Mapping[str, str] = field(default_factory=dict)
    numbers: Mapping[int, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not set(self.items.values()) <= set(self.at) or not set(self.numbers.values()) <= set(self.at):
            raise ValueError("live: every item and claimed number must name a live session")

    def hand(self, session: str) -> Hand:
        """The hand a live session holds its work by, as of its launch"""
        return Hand(session, self.at[session])

    def without(self, handed: Handed) -> Handed:
        """handed less the hands of the live sessions"""
        return Handed({k: h for k, h in handed.hands.items() if h.session not in self.at})

    def kept(self, handed: Handed, after: Handed) -> Handed:
        """after, with every hand of a live session handed holds put back: a walk's ending drops
        a hand past retry_hours, but a live session's hand is its subject's taken mark"""
        return Handed({**after.hands, **{k: h for k, h in handed.hands.items() if h.session in self.at}})


@dataclass(frozen=True, slots=True)
class Picked:
    """Spec 116 (S-116-8): an item a walk with room for more than one session holds after its
    first, in walk order: the item, cut to the subjects it hands, its tier, the subjects it was
    cut to (() for one handed whole), and those of them whose idle hand was due (spec 092)"""

    item: Finding
    tier: int
    cut: tuple[int, ...] = ()
    idle: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True, slots=True)
class Walked:
    """What a walk found (S-046-4): the item it hands, with its tier, or the first item it
    found handed; the tiers it read in order, every row they printed, and the sweep record as
    the walk left it. subject: the key of the first handed item's first subject when it has
    subjects (spec 061), hand being that subject's hand. cut: the subjects of an item cut to
    those not taken, () for an item handed whole. handed: handed.json with the hands this walk
    found idle marked so. idle: the item's subjects handed because their idle hand was due
    (spec 092), each with the whole days since that hand, digits the gate computed (D-16).
    claim: the claim that took the first taken item's first subject, when a claim took it (spec
    102), hand then None. claims_until: the earliest until of the claims that took a subject
    this walk met (S-102-7), None when none did. questions: the [agents] questions limit, when
    the walk read the waiting tier and found it reached (spec 120), with the build work it held.
    held: each candidate the start predicate held (spec 130), by number, with the clauses that
    hold it, in walk order. wip: the [agents] wip room when its clause held every candidate the
    walk met and it holds no build row to hand (S-130-13), None otherwise.
    kept: the hand keys of tier 4 and 6 subjects of open items, and those keyed by fingerprint,
    when the walk skipped those tiers (spec 123), which a tick keeps as they are. listed: the
    numbers the walk's list read open, None when it read no list. more: the items after the
    first a walk with room above one holds, in walk order (spec 116)"""

    item: Finding | None
    tier: int | None
    taken: Finding | None
    hand: Hand | None
    tiers: tuple[int, ...]
    rows: tuple[Finding, ...]
    swept: Swept
    subject: str | None = None
    cut: tuple[int, ...] = ()
    handed: Handed = Handed()
    idle: tuple[tuple[int, int], ...] = ()
    claim: Claim | None = None
    claims_until: dt.datetime | None = None
    questions: Questions | None = None
    kept: frozenset[str] = frozenset()  # spec 123: the hands of the tiers a walk skipped, kept as they are
    listed: frozenset[int] | None = None  # spec 123: the numbers its list read open, when it read one
    more: tuple[Picked, ...] = ()  # spec 116: the items after the first, when the walk had room for more
    checks: str | None = None  # S-137-11: the new head (sha7) whose checks the first taken subject waits on
    held: tuple[tuple[int, tuple[Held, ...]], ...] = ()  # spec 130: the held candidates, by number
    wip: Room | None = None  # S-130-13: the [agents] wip room, when the wip clause held every candidate met


@dataclass(frozen=True, slots=True)
class Met:
    """S-141-2: what a listing's walk did with one subject when it first met it: the row and tier
    it met it in, and its status, HAND for one it would hand (the listing tells hand from due),
    RUNNING, HANDED, BACKOFF, IDLE, CLAIMED, or HELD, with the hand or the claim that took it or
    the clauses that hold it. A real tick's own walk records it too, for tick.json's items (S-149-10)"""

    walk: model.Walk
    row: Finding
    tier: int
    hand: Hand | None = None
    claim: Claim | None = None
    held: tuple[Held, ...] = ()


def idle(
    hand: Hand,
    number: int,
    pulls: Mapping[int, Pull],
    issues: Mapping[int, dt.datetime],
) -> bool:
    """Nothing changed on a subject since its hand (spec 061): its raw updatedAt earlier than
    the hand's at less CURSOR_OVERLAP (S-131-2), and an open pull request's head and rollup the
    hand's. One whose updatedAt the gate couldn't read reads changed: one more session, never a
    missed one. A pull request that conflicts with its base reads changed too (D-168): it is
    handed again once retry_hours pass, whatever happened on it, never read idle"""
    pull = pulls.get(number)
    if pull is not None:
        return not pull.conflicting and hand.head == pull.head and untouched(hand, pull.updated)
    updated = issues.get(number)
    return updated is not None and untouched(hand, updated)


def woken(hand: Hand, marker: Marker | None) -> bool:
    """Spec 089 (S-089-12): the item the subject's newest waits-on marker by the bot names was
    updated after the hand, so the subject is no longer idle; False with no such marker, or one
    whose item GitHub answered null for"""
    return marker is not None and marker.read is not None and marker.read.updated > hand.at


FINISHED = frozenset({"SUCCESS", "FAILURE", "ERROR"})  # spec 137: a head's rollup once its checks ended


def pushed(hand: Hand, pull: Pull | None) -> bool:
    """S-137-10: the hand's session ended ok and the change check reads a head other than the
    hand's whose check rollup finished; a session still running, or one that ended any other
    way, never"""
    return (
        hand.ended is End.OK
        and pull is not None
        and hand.head is not None
        and pull.head.sha != hand.head.sha
        and pull.head.rollup in FINISHED
    )


def checking(hand: Hand, pull: Pull | None) -> str | None:
    """S-137-11: the first seven hex digits of the new head a hand whose session ended ok waits
    on while its checks run (a rollup of PENDING, EXPECTED, or none); None otherwise"""
    if hand.ended is not End.OK or pull is None or hand.head is None or pull.head.sha == hand.head.sha:
        return None
    return None if pull.head.rollup in FINISHED else pull.head.sha[:7]


def released(hand: Hand, number: int, pulls: Mapping[int, Pull], cleared: Mapping[int, dt.datetime]) -> bool:
    """Spec 137: a PRS_OPEN subject's hand stops holding it, within retry_hours or past them,
    when every item it depends on (S-160-23) closed with the latest close after the
    hand's at (cleared, S-137-7, S-137-8), or when a push to it finished its checks after its
    session ended ok (S-137-10)"""
    closed = cleared.get(number)
    return (closed is not None and closed > hand.at) or pushed(hand, pulls.get(number))


def untouched(hand: Hand, updated: dt.datetime) -> bool:
    """A subject's updatedAt earlier than its hand's at less CURSOR_OVERLAP: nobody wrote on it
    since the hand"""
    return updated < hand.at - CURSOR_OVERLAP


def walk(
    source: Source,
    changes: Changes,
    swept: Swept,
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
    """Read the tiers in order and stop at the first item not handed within retry: tiers 1, 3,
    4, and 6 from their own read, tier 2 from its read and the sweep's BOT_STALLED, 5 and 7
    from the sweep; a sweep row of a kind no longer swept (an UNANNOUNCED written before D-69)
    is never an item.
    An item is a row that needs an agent, but a land-stage one (LAND_DUE, the land window's queue
    head, spec 056; PRS_OPEN; and AGENT_DRAFT, whose session marks a draft ready, #914) only when
    land isn't observe.
    An item with subjects (spec 061) is taken whole when its fingerprint was handed within
    retry, as a handed.json from before spec 061 holds it; else it is the item cut to its
    subjects not taken, a subject taken when handed within retry or idle past it, and no item
    when every one is; a hand of the dead session (dead, a capped one whose hands handed keeps)
    is never idle (spec 061), nor is one whose session ended anything but ok (S-089-3), nor one
    whose newest waits-on marker by the bot names an item updated since the hand (S-089-12). The
    updatedAt of a tier's issue subjects past retry, and the markers of its subjects past retry,
    are each read once for the tier, in one query per PAGE, and not at all when it has none. A
    hand marked idle records the item its subject's marker names, if any, as waits (S-092-2).
    A subject whose hand reads idle and is due after idle_days (Hand.due, 0 never) is not taken:
    it is handed again as a changed one is, and named in Walked.idle (S-092-5); whether its
    waits names a closed item is read from waited_read, the change check's read, and the markers'.
    Spec 102: claimed gives the live claims of holders other than the gate's own sessions, by
    number, read once, when a subject would be handed and not before (S-102-10); a subject with
    one is taken as a handed subject is (S-102-4), its hand past retry dropped, since another
    holder works it now and only its claim's lapse, cursor.json's claims_until, is a change.
    Spec 120: questions, [agents] questions (None: no limit). Once the waiting tier is read, with
    that many items or more in the NEEDS_DECISION rows read so far, a row of a BUILD kind is no
    item: it is neither handed nor taken, an expedite one too, and Walked.questions names the
    limit, the waiting items, and the issues of the rows held back (S-120-2). A held subject's
    idle hand keeps its mark, save one due after idle_days, which drops: the subject is handed
    once the limit frees it, and until then its hand is no change.
    Spec 123: with pick, the walk reads the list once on reaching tier 4, and reads tiers 4 and
    6 only when due_items names an item; else it reads neither, names neither in its tiers, meets
    the hands of their subjects of open items, which keep their marks (Walked.kept), and with
    questions counts the open items labelled needs-decision as waiting (S-123-3, S-123-5).
    Spec 116: room, the sessions the gate may still start, is how many untaken items the walk
    holds before it stops (S-116-8): the first is Walked.item, the others Walked.more, in walk
    order, and a walk that holds fewer reads on until the tiers end; room 1 stops at the first,
    as D-58 says. one_each, with [agents] max_sessions above 1, cuts an item with subjects to
    its first untaken subject and hands each next one as its own item (S-116-9); without it
    the cut item keeps every untaken subject (spec 061). live, the gate's live sessions: a
    subject or an item one of them was handed, or a subject one of their claims holds, is
    taken in whichever tier names it, whatever retry_hours says, never idle, and no change
    (S-116-7). A subject an earlier item of the same walk holds is met and skipped.
    Spec 137: a PRS_OPEN subject's hand that released reads ends, by cleared (each open pull
    request's latest close of the items it depends on, when every one closed) or by a
    push whose checks finished after its session ended ok, holds it neither within retry nor
    as idle: it is handed as a changed subject is. One that waits on a new head's checks names
    that head in Walked.checks when it is the first taken.
    Spec 130: a build row's subject (a candidate) is handed only when start.holds holds nothing
    for it (S-130-12): the questions limit above, its open blockers on the list read and its
    start record's holds are read once its tier is, and a held subject is no item, never handed
    nor taken, its idle hand kept or dropped as a subject the questions limit holds. Its claim
    clause is read where a subject would be handed (S-102-10), and a claimed candidate is taken
    as spec 102 says. Walked.held names every held candidate, tier 6's BLOCKED ones too, with
    its clauses. A BLOCKED candidate whose only open blockers are stack bases (start.stack_bases:
    a base pull request the change check read with a ref-safe head branch) is the build row
    `ISSUES UNBLOCKED #N stack on #P`, read by the predicate as any build row (S-130-6). wip,
    [agents] wip (None: no limit): the tier 6 read's ISSUES_IN_PROGRESS row and the build
    subjects the walk already holds count in progress, so it hands at most the room left, the
    rest held by the wip clause (S-130-9); Walked.wip names the room when that clause held every
    candidate met and no build row is handed (S-130-13).
    Spec 141: trace, a listing's record (S-141-2), gets each subject's Met the first time the walk
    meets it in a tier's row, as it decides it; the walk decides as it would without it"""
    if room < 1:
        raise ValueError(f"room must be at least 1, got {room}")
    alive = Live() if live is None else live
    live_hands = {k: h for k, h in handed.hands.items() if h.session in alive.at}
    live_subjects: dict[int, Hand] = {}
    for key, live_hand in live_hands.items():
        if (named := hand_subject(key)) is not None:
            live_subjects.setdefault(named[1], live_hand)
    for n, session in alive.numbers.items():
        live_subjects.setdefault(n, alive.hand(session))

    def live_item(item: Finding) -> Hand | None:
        key = item_key(item)
        if key in live_hands:
            return live_hands[key]
        session = alive.items.get(key)
        return None if session is None else alive.hand(session)

    def meet(n: int, status: model.Walk, row: Finding, tier: int, **how: Any) -> None:
        """S-141-2: a listing's record of the subject, the first time the walk met it; a row that
        would hand it replaces what an earlier row read, since the tick hands it there"""
        if trace is not None and (n not in trace or (status is model.Walk.HAND and trace[n].walk is not status)):
            trace[n] = Met(status, row, tier, **how)

    def taken_as(given: Hand) -> model.Walk:
        """S-141-2: a hand that holds its subject: running while a live session holds it, backoff
        past an end other than ok, else handed (it ended ok, or its session is gone with no end)"""
        if given.session in alive.at:
            return model.Walk.RUNNING
        return model.Walk.HANDED if given.ended in (None, End.OK) else model.Walk.BACKOFF

    picks: list[Picked] = []  # spec 116: the untaken items held so far, in walk order
    picked: set[int] = set()  # and the subjects they hold
    read: list[int] = []
    skip = False  # spec 123: the list read shows no item due, so tiers 4 and 6 aren't read
    skipped: frozenset[str] = frozenset()
    opened: frozenset[int] | None = None  # the numbers the list read open, once read
    waited = dict(waited_read or {})
    rows: list[Finding] = []
    taken: tuple[Finding, Hand | None, str | None, Claim | None] | None = None
    marked: dict[str, ItemRef | None] = {}
    met: set[str] = set()  # the subjects this walk met
    found_claims: list[Mapping[int, Claim]] = []  # spec 102: the claims, once read
    holding: dict[str, Claim] = {}  # spec 102: the subjects a claim took, by key
    asked: tuple[int, ...] | None = None  # spec 120: the waiting items, once the limit is reached
    back: set[int] = set()  # and the issues of the build rows held back for it
    freed: set[str] = set()  # and the held subjects whose idle hand was due, by key: their hands drop
    ended_waits = dict(cleared or {})  # spec 137: each pull request's latest close of what it waited on
    checks: dict[str, str] = {}  # S-137-11: the held subjects waiting on a new head's checks, by key
    held: dict[int, tuple[Held, ...]] = {}  # spec 130: the candidates the start predicate held
    listing_read: Listing | None = None  # spec 123: the list read, once read: the blocker clause's waits
    flying: tuple[int, ...] | None = None  # S-130-9: the agents' issues in progress, once tier 6 is read
    # spec 130: the open pull requests as the clauses read them: a stack base's, and the items asked
    open_pulls = tuple(OpenPull(n, p.branch, p.fork, p.asked) for n, p in changes.pulls.items())

    def building() -> int:
        """S-130-9: the build subjects the walk already holds to hand, which count in progress"""
        return sum(len(subjects(p.item) or ()) for p in picks if p.item.kind in BUILD)

    def wip_room(more: int = 0) -> Room | None:
        if wip is None:
            return None
        if flying is None:
            raise ReleaseError(
                "watch_state.py's tier 6 read printed no ISSUES_IN_PROGRESS row while [agents] wip is set;"
                " the gate and its watch_state.py read the config differently"
            )
        return Room(wip, flying, building() + more)

    def facts(item: Finding, claim: Claim | None = None, more: int = 0) -> Facts:
        """Spec 130: what the predicate reads beside a candidate's record: the list read's waits,
        the questions limit once reached, a claim the walk read, the stack bases' pull requests,
        the items labelled needs-decision, and the wip room with more build subjects held"""
        listed = {} if listing_read is None else {n: i.blockers for n, i in listing_read.items.items()}
        # without a list read, the waiting tier's NEEDS_DECISION rows read so far name the items asked
        listed_asked = (
            frozenset(waiting_items(rows))
            if listing_read is None
            else {n for n, i in listing_read.items.items() if i.asked}
        )
        # asked is set once the limit is reached, so the limit reads reached exactly then
        return gather(
            item.subject,
            open_pulls,
            listed_asked,
            blockers=listed,
            claim=claim,
            questions=questions,
            waiting=asked or (),
            wip=wip_room(more),
        )

    def stacks(row: Finding) -> list[Finding]:
        """S-130-6: each of tier 6's BLOCKED candidates whose only open blockers are stack bases,
        as the build row `ISSUES UNBLOCKED #N stack on #P`"""
        found = []
        for n, record in row.start:
            asked_of = Candidate(n, record)
            base = stack_bases(asked_of, facts(row))
            if not base or blocker(asked_of, facts(row)):
                continue
            notes = "".join(f" stack on #{pr}" for pr in dict.fromkeys(h.pr for h in base))
            fix = f"/shipmill:github-issue-triage {row.subject}"  # watch_state.py's ISSUES row's fix
            found.append(Finding(ISSUES, row.subject, f"UNBLOCKED #{n}{notes}", True, (), fix, start=((n, record),)))
        return found

    def hold(item: Finding, n: int, found: tuple[Held, ...]) -> None:
        """A held build subject (S-130-12): named with its clauses; its idle hand keeps its mark,
        save one due after idle_days, whose hand drops (as S-120-2 says)"""
        held[n] = found
        meet(n, model.Walk.HELD, item, tier_of(item), held=found)
        if Clause.QUESTIONS in clauses(found):
            back.add(n)
        key = subject_key(item, n)
        given = handed.hands.get(key)
        # an idle hand due after idle_days would be handed (S-092-5): held, its hand drops, as
        # a claimed subject's does, or its being due would make every tick walk; any other
        # subject stays met, so an idle hand of one keeps its mark
        if given is not None and given.due(now, idle_days, waited):
            freed.add(key)
        else:
            met.add(key)

    def wip_held() -> Room | None:
        """S-130-13: the wip room when its clause held every candidate the walk met and the walk
        holds no build row to hand"""
        found = wip_room() if wip is not None and flying is not None else None
        if found is None or not held or any(p.item.kind in BUILD for p in picks):
            return None
        return found if all(Clause.WIP in clauses(h) for h in held.values()) else None

    def predicate(item: Finding) -> Finding | None:
        """Spec 130: a build row less the subjects the start predicate holds, None when it holds
        every one; each held subject's idle hand keeps its mark, save one due after idle_days,
        whose hand drops (S-130-12, as S-120-2 says)"""
        numbers = subjects(item)
        if not numbers:  # a build row naming no issue: none can be asked, so none starts
            return None
        free = []
        for n in numbers:
            found = holds(candidate(item, n), facts(item), now)
            if not found:
                free.append(n)
                continue
            hold(item, n, found)
        if len(free) == len(numbers):
            return item
        return cut(item, free) if free else None

    def limit() -> Questions | None:
        return None if questions is None or asked is None else Questions(questions, asked, tuple(sorted(back)))

    def claim_on(number: int) -> Claim | None:
        if claimed is None:
            return None
        if not found_claims:
            found_claims.append(claimed())
        return found_claims[0].get(number)

    def ending(handed_now: Handed) -> Handed:
        """The walk's hands less those of the subjects a claim took (spec 102), and of the held
        build subjects whose idle hand was due (spec 120)"""
        return Handed({k: h for k, h in handed_now.hands.items() if k not in holding and k not in freed})

    def lapse() -> dt.datetime | None:
        return min((c.until.value for c in holding.values()), default=None)

    def stop_here() -> Walked:
        """The walk stopped at the items it holds: the first is the item it hands (spec 116)"""
        first, *rest = picks
        return Walked(
            first.item,
            first.tier,
            None,
            None,
            tuple(read),
            tuple(rows),
            swept,
            cut=first.cut,
            handed=ending(handed.marked(marked).unmarked(unmet(handed, met, changes))),
            idle=first.idle,
            claims_until=lapse(),
            questions=limit(),
            kept=skipped,
            listed=opened,
            more=tuple(rest),
            held=tuple(held.items()),
            wip=wip_held(),
        )

    for number in TIERS:
        if pick is not None and number == WAITING_TIER:
            listing = pick.read()
            listing_read = listing
            opened = frozenset(listing.items)
            skip = (
                not pick.whole
                and not due_items(listing, pick, handed, now, retry, idle_days, waited)
                and not prints_due(handed, now, retry)
            )
            if skip:
                skipped = frozenset(listed_hands(listing, handed))
                met.update(skipped)
                skipped |= printed_hands(handed)  # S-123-5
                if (
                    questions is not None
                    and len(waiting := sorted(n for n, i in listing.items.items() if i.asked)) >= questions
                ):
                    asked = tuple(waiting)  # S-123-5: no build row is read, so none is held back
        if skip and number in LISTED_TIERS:
            continue
        found: list[Finding] = []
        own: list[Finding] = []  # this tier's own read, which may hold an earlier tier's kind
        if number in READ:
            own = source.tier(number, changes)
            found += own
            flying = in_progress(own) if flying is None else flying
        found += [r for r in swept.rows if r.state in SWEPT and tier_of(r) == number]
        if number == PLAN_TIER:  # S-149-8: the plans waiting on the maintainer, in no tier's kinds: no item
            found += [r for r in swept.rows if r.state in PLAN_ROWS]
        read.append(number)
        rows += found
        # A tier's read may name an earlier tier's kind (tier 6's DECIDED, relayed with the label
        # off, which tier 4 never reads): it is taken here; the sweep's rows only in their own tier
        mine = [f for f in found if tier_of(f) == number or (f in own and tier_of(f) < number)]
        if questions is not None and number == WAITING_TIER and len(waiting := waiting_items(rows)) >= questions:
            asked = tuple(waiting)
        # spec 130: a build row is an item only for the subjects the start predicate holds nothing
        # for (S-130-12), the questions limit's S-120-2 among its clauses
        mine += [s for f in own if f.state == HELD_ISSUES for s in stacks(f)]  # S-130-6: a stack is a build row
        mine = [kept for f in mine if (kept := predicate(f) if f.kind in BUILD else f) is not None]
        for f in own:  # tier 6's BLOCKED candidates, no item: named with what holds them
            if f.state == HELD_ISSUES:
                for n, record in f.start:
                    if by_record := holds(Candidate(n, record), facts(f), now):
                        held.setdefault(n, by_record)
                        meet(n, model.Walk.HELD, f, number, held=by_record)
        items = order(f for f in mine if (f.agent and f.state not in LANDING) or (lands and f.state in LANDING))
        issues = source.issues(past) if (past := past_issues(items, changes, handed, now, retry)) else {}
        woke = source.waited(late) if (late := past_subjects(items, handed, now, retry)) else {}
        waited |= {m.item: m.read for m in woke.values() if m.read is not None}
        for item in items:
            hand = handed.taken(item, now, retry) or live_item(item)
            numbers = subjects(item)
            if hand is not None:
                taken = taken or (item, hand, None, None)
                for n in numbers if numbers is not None else whole_number(item):
                    meet(n, taken_as(hand), item, number, hand=hand)
                continue
            if numbers is None:
                if any(p.item == item for p in picks):  # spec 116: a row two tiers print, held once
                    continue
                picks.append(Picked(item, number))
                for n in whole_number(item):  # S-141-2: a whole item named by its subject, as #N
                    meet(n, model.Walk.HAND, item, number)
                if len(picks) >= room:
                    return stop_here()
                continue
            left: list[int] = []
            due: list[tuple[int, int]] = []
            first: tuple[str, Hand | None, Claim | None] | None = None
            for n in numbers:
                key = subject_key(item, n)
                met.add(key)
                if n in picked:  # spec 116: an earlier item of this walk holds it
                    continue
                if (busy := live_subjects.get(n)) is not None:  # S-116-7: a live session holds it
                    first = first or (key, busy, None)
                    meet(n, model.Walk.RUNNING, item, number, hand=busy)
                    continue
                given = handed.hands.get(key)
                days: int | None = None  # spec 092: a due idle hand's whole days
                # spec 137: a pull request's hand ends when what it waited on closed, or a push finished its checks
                ends = given is not None and item.state == PRS_OPEN and released(given, n, changes.pulls, ended_waits)
                if given is None or ends:
                    pass
                elif given.within(now, retry):
                    first = first or (key, given, None)
                    meet(n, taken_as(given), item, number, hand=given)
                    if item.state == PRS_OPEN and (sha := checking(given, changes.pulls.get(n))) is not None:
                        checks[key] = sha
                    continue
                elif (
                    given.ended in (None, End.OK)
                    and given.session != dead
                    and idle(given, n, changes.pulls, issues)
                    and not woken(given, woke.get(n))
                ):
                    waits = None if (marker := woke.get(n)) is None else marker.item
                    parked = replace(given, idle=True, waits=waits)
                    if not parked.due(now, idle_days, waited):
                        marked[key] = waits
                        first = first or (key, parked, None)
                        meet(n, model.Walk.IDLE, item, number, hand=parked)
                        continue
                    days = (now - given.at).days  # spec 092: handed once more, on time
                # else changed since its hand: handed again, its hand replaced
                claimed_by = claim_on(n)
                if item.kind in BUILD and claimed_by is not None:
                    # S-130-8: the start predicate's claim clause, read where a subject would be handed
                    by_claim = holds(candidate(item, n), facts(item, claimed_by), now)
                    claimed_by = claimed_by if Clause.CLAIM in clauses(by_claim) else None
                    if claimed_by is not None:
                        held[n] = by_claim
                if claimed_by is not None:  # S-102-4: another holder works it
                    holding[key] = claimed_by
                    first = first or (key, None, claimed_by)
                    # S-141-2: claimed until the claim lapses, a build subject's claim clause too (S-130-8)
                    meet(n, model.Walk.CLAIMED, item, number, claim=claimed_by)
                    continue
                left.append(n)
                if days is not None:
                    due.append((n, days))
            if item.kind in BUILD and (space := wip_room()) is not None:
                # S-130-9: the build subjects past the room left under wip are held by its clause
                over = left[space.left :]
                left = left[: space.left]
                for n in over:
                    hold(item, n, holds(candidate(item, n), facts(item, more=len(left)), now))
            # S-116-9: one subject per session with max_sessions above 1, each next one its own item
            for chosen in [[n] for n in left] if one_each else [left] if left else []:
                whole = len(chosen) == len(numbers)
                shown = tuple((n, d) for n, d in due if n in chosen)
                handing = item if whole else cut(item, chosen)
                picks.append(Picked(handing, number, () if whole else tuple(chosen), shown))
                picked.update(chosen)
                for n in chosen:
                    meet(n, model.Walk.HAND, item, number)
                if len(picks) >= room:
                    return stop_here()
            if first is not None and not left:
                taken = taken or (item, first[1], first[0], first[2])
    if picks:  # spec 116: the tiers ended before the walk held room items
        return stop_here()
    first_item, hand, taken_key, claim = (None, None, None, None) if taken is None else taken
    # a walk that read every tier met every item: an idle hand it didn't meet is no item's now
    marks = handed.marked(marked)
    ending_hands = ending(Handed({k: h for k, h in marks.hands.items() if not h.idle or k in met}))
    return Walked(
        None,
        None,
        first_item,
        hand,
        tuple(read),
        tuple(rows),
        swept,
        taken_key,
        (),
        ending_hands,
        (),
        claim,
        lapse(),
        limit(),
        skipped,
        opened,
        checks=None if taken_key is None else checks.get(taken_key),
        held=tuple(held.items()),
        wip=wip_held(),
    )


def unmet(handed: Handed, met: set[str], changes: Changes) -> list[str]:
    """The idle hands a walk that stopped at an item didn't meet, whose subject the change check
    shows changed since the cursor (updated, or a pull request's head moved), or a pull request
    that conflicts with its base, never idle (D-168): their mark comes off, so they count as past
    retry_hours again and the next walk reads them, since the next change check, from the new
    cursor, no longer shows that change. With a source that can't tell (forced), every one"""
    found = []
    for key, hand in handed.hands.items():
        if not hand.idle or key in met:
            continue
        number = int(key.rsplit("#", 1)[1])
        pull = changes.pulls.get(number)
        moved = pull is not None and (pull.head != hand.head or pull.conflicting)
        if changes.forced or number in changes.updated or moved:
            found.append(key)
    return found


def past_subjects(items: Sequence[Finding], handed: Handed, now: dt.datetime, retry: dt.timedelta) -> list[int]:
    """The subjects, issues and pull requests, of a tier's items whose hands are past retry and
    could read idle (their session ended ok, or has no end), not taken whole: the ones whose
    waits-on marker the walk reads (spec 089)"""
    found = set()
    for item in items:
        if handed.taken(item, now, retry) is not None:
            continue
        for n in subjects(item) or ():
            hand = handed.hands.get(subject_key(item, n))
            if hand is not None and not hand.within(now, retry) and hand.ended in (None, End.OK):
                found.add(n)
    return sorted(found)


def past_issues(
    items: Sequence[Finding], changes: Changes, handed: Handed, now: dt.datetime, retry: dt.timedelta
) -> list[int]:
    """The issue subjects of a tier's items whose hands are past retry, not taken whole: the
    ones whose updatedAt the walk reads; a pull request's comes from the change check"""
    found = set()
    for item in items:
        if handed.taken(item, now, retry) is not None:
            continue
        for n in subjects(item) or ():
            hand = handed.hands.get(subject_key(item, n))
            if hand is not None and not hand.within(now, retry) and n not in changes.pulls:
                found.add(n)
    return sorted(found)


# -- the listing (spec 141) -------------------------------------------------------------------

LISTING_SCHEMA = 2  # S-141-1: `gate --dry-run --walk --json`'s listing keys, raised from queue's 1
LISTING_ROOM = 1_000_000  # S-141-3: a listing's walk holds every untaken item, so it reads every tier to its end
VIEWS = ("holder", "tier")  # S-141-6: the text's views, the first the default
ROW_PART = re.compile(r"#(\d+)(?: \(([^)]*)\))?")  # a report row's `#N` or `#N (...)` part
REF_IN = re.compile(rf"({WAITED_REPO})#[1-9]\d*")  # an owner/name#N a WAITS_ON part names
NUMBERED = re.compile(r"#(\d+)")
REPORT_ROWS = frozenset(
    {"NEEDS_DECISION", "UNTRUSTED", "AGENT_DRAFT_HELD", "VETOED", model.PLAN_ROW}
)  # S-149-8: a plan
ROLE_MAINTAINER = f"{ROLE_PREFIX}maintainer"  # D-153's label


@dataclass(frozen=True, slots=True)
class GateVerdict:
    """S-141-5: pr_gate.py's verdict of one pull request as the merge reads it: its word, the full
    head its line names (None without one), and its lines as printed, the verdict line first"""

    word: str
    head: str | None
    lines: tuple[str, ...]

    def record(self) -> dict[str, object]:
        return {"verdict": self.word, "head": self.head, "lines": list(self.lines)}


@dataclass(frozen=True, slots=True)
class Verdicts:
    """S-141-5: the listing's one pr_gate.py run: each pull request's verdict it printed, and the
    first line of what it said when it exited 2 or left a pull request out"""

    read: Mapping[int, GateVerdict]
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ListingReads:
    """S-141-1: what a listing reads beside its walks, each a read the tick already made: the
    checkout it ran in, tier 6's triage_state.py reading of every open issue (snapshot.json's,
    by number) and the flags it was read with, each open pull request's not-closed dependency
    targets, and the pr_gate.py run"""

    checkout: str
    triage: Mapping[int, Mapping[str, Any]]
    flags: tuple[str, ...]
    pull_waits: Mapping[int, tuple[model.ItemRef, ...]]
    verdicts: Verdicts


def row_names(row: Finding) -> dict[int, tuple[str, str]]:
    """S-141-1: the open items a watch row names, each with the row as the listing names it (an
    ISSUES row by its triage state, a PRS_PARKED row by its part) and its part of the detail"""
    numbers = subjects(row)
    if numbers is not None:
        return {n: (row.kind, row.detail) for n in numbers}
    if row.state == "PRS_PARKED":
        found: dict[int, tuple[str, str]] = {}
        for part in row.detail.split("; "):
            word, _, rest = part.partition(" ")
            for m in ROW_PART.finditer(rest):
                found.setdefault(int(m[1]), (f"PRS_PARKED {word}", f"{word} {m[0]}"))
        return found
    if row.state in REPORT_ROWS:
        return {int(m[1]): (row.state, m[0]) for m in ROW_PART.finditer(row.detail)}
    if (own := NUMBERED.fullmatch(row.subject)) is not None:
        return {int(own[1]): (row.kind, row.detail)}
    return {}


def whole_number(item: Finding) -> tuple[int, ...]:
    """S-141-2: the open item a whole item (one subjects() splits into none) names, when its
    subject is `#N`, such as LAND_DUE's or INCIDENT_OPEN's; none otherwise"""
    own = NUMBERED.fullmatch(item.subject)
    return () if own is None else (int(own[1]),)


def handed_subjects(found: Walked) -> tuple[int, ...]:
    """The subjects a walk's items hold, in walk order: its first item's, then its more's"""
    items = ([] if found.item is None else [found.item]) + [p.item for p in found.more]
    named = ((subjects(item), item) for item in items)
    return tuple(dict.fromkeys(n for found, item in named for n in (whole_number(item) if found is None else found)))


def utc(at: dt.datetime) -> str:
    """A time as a listing's reason names it: `2026-12-13 09:12`, before ` UTC`"""
    return at.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M")


def iso(at: dt.datetime | None) -> str | None:
    return None if at is None else at.astimezone(dt.UTC).isoformat()


@dataclass(frozen=True, slots=True)
class Status:
    """One item's walk status before its record: S-141-1's walk, reason, until, session, own
    holder, and a held one's clause; S-149-10: walk None for an item a tick didn't walk, its
    reason saying why"""

    walk: model.Walk | None
    reason: str
    own: model.Holder
    until: dt.datetime | None = None
    session: str | None = None
    clause: model.ClauseHold | None = None


def met_status(
    n: int, seen: Met, handing: Sequence[int], order: Sequence[int], repo: str, retry: dt.timedelta, idle_days: int
) -> Status | None:
    """S-141-2: the status of a subject a tier's row named, as the walk met it; None for a held
    one, whose holder the listing reads from the item"""
    hand = seen.hand
    if seen.walk is model.Walk.HAND:
        if n in handing:
            return Status(model.Walk.HAND, f"would hand: tier {seen.tier} {seen.row.kind}", model.Holder.AGENT)
        at = order.index(n)
        before = next((m for m in reversed(order[:at])), None)
        reason = "due" if before is None else f"due: after #{before}"
        return Status(model.Walk.DUE, reason, model.Holder.AGENT)
    if seen.walk is model.Walk.CLAIMED and seen.claim is not None:
        until = seen.claim.until.value
        reason = f"claimed by {seen.claim.holder} until {utc(until)} UTC"
        return Status(model.Walk.CLAIMED, reason, model.Holder.AGENT, until)
    if hand is None:
        return None
    given = f"handed to session {hand.session} at {utc(hand.at)} UTC"
    if seen.walk is model.Walk.RUNNING:
        return Status(
            model.Walk.RUNNING, f"running in session {hand.session}", model.Holder.AGENT, session=hand.session
        )
    if seen.walk is model.Walk.HANDED:
        retried = hand.retried(retry)
        ended = "" if hand.ended is None else f", ended {hand.ended.value}"
        reason = f"{given}{ended}; handed again after {utc(retried)} UTC, or when it changes"
        return Status(model.Walk.HANDED, reason, model.Holder.AGENT, retried, hand.session)
    if seen.walk is model.Walk.BACKOFF:
        retried = hand.retried(retry)
        end = "" if hand.ended is None else hand.ended.value
        reason = f"{given}, ended {end}; retried after {utc(retried)} UTC"
        return Status(model.Walk.BACKOFF, reason, model.Holder.ATTENTION, retried, hand.session)
    if seen.walk is model.Walk.IDLE:
        since = f"idle since {utc(hand.at)} UTC"
        if hand.waits is not None:
            other = hand.waits.repo.casefold() != repo.casefold()
            own = model.Holder.ELSEWHERE if other else model.Holder.NOBODY
            return Status(model.Walk.IDLE, f"{since}: waits on {hand.waits}", own, session=hand.session)
        due = None if idle_days == 0 or hand.wake else hand.at + dt.timedelta(days=idle_days)
        reason = f"{since}: handed again once it changes"
        return Status(model.Walk.IDLE, reason, model.Holder.NOBODY, due, hand.session)
    return None


def clause_of(held: Held, repo: str) -> model.ClauseHold:
    """S-149-1: a held reading's clause, with the open item of this repo its holder comes through
    when spec 130 names one: a start record's holder is a direct holder, or the item, `#N` or
    owner/name#N, another repo's waiting elsewhere"""
    if str(held.clause) in model.DIRECT_CLAUSES:
        return model.ClauseHold(held.clause)
    on = held.holder
    if (m := NUMBERED.fullmatch(on)) is not None:
        return model.ClauseHold(held.clause, int(m[1]))
    if (ref := model.REF.fullmatch(on)) is not None and ref["repo"].casefold() == repo.casefold():
        return model.ClauseHold(held.clause, int(ref["number"]))
    return model.ClauseHold(held.clause)


def held_status(held: tuple[Held, ...], waiting: model.Holder, questions: Questions | None, repo: str) -> Status:
    """S-141-2, S-149-1: a held candidate: its first clause, its reason (a questions limit as spec
    141 words it), and its own holder: a direct clause's, or the item's waiting one"""
    first = held[0]
    clause = clause_of(first, repo)
    if first.clause is Clause.QUESTIONS and questions is not None:
        reason = f"questions limit: {len(questions.waiting)} wait on you"
    else:
        reason = f"{first.clause}: {first.reason}"
    if str(first.clause) in model.DIRECT_CLAUSES:
        own = model.Holder(first.holder)
    elif clause.on is None and first.holder == model.Holder.ELSEWHERE.value:
        own = model.Holder.ELSEWHERE
    else:
        own = waiting
    return Status(model.Walk.HELD, reason, own, clause=clause)


@dataclass(frozen=True, slots=True)
class Listed:
    """S-141-1: the listing: the repo, the checkout it ran in, one reading per open item ascending
    by number, each reading's tier-and-row place in the walk's order (None for an item no tier's
    row names), and the open issue and pull request counts; S-149-5, S-149-6: each reading placed
    through its chain by model.chain, run once over the readings; S-149-9: what the walk takes and
    what an answer frees, by model.next_of"""

    repo: str
    checkout: str
    readings: tuple[model.Reading, ...]
    places: Mapping[int, tuple[int, int, int] | None]
    placed: Mapping[int, model.Placement]
    next: model.Next

    @property
    def issues(self) -> int:
        return sum(1 for r in self.readings if r.item.kind is model.Kind.ISSUE)

    @property
    def pulls(self) -> int:
        return sum(1 for r in self.readings if r.item.kind is model.Kind.PULL)

    def split(self) -> dict[str, dict[str, list[int]]]:
        """S-094-1's seven holders, each item on its record's holder, placed through its chain
        (spec 149, section 4)"""
        found: dict[str, dict[str, list[int]]] = {h.value: {"issues": [], "pulls": []} for h in model.Holder}
        for r in self.readings:
            holder = self.placed[r.number].holder
            found[holder.value]["issues" if r.item.kind is model.Kind.ISSUE else "pulls"].append(r.number)
        return found

    def record(self) -> dict[str, object]:
        """S-141-1: the keys `--json` prints beside the decision's, schema first"""
        return {
            "schema": LISTING_SCHEMA,
            "repo": self.repo,
            "checkout": self.checkout,
            "totals": {"issues": self.issues, "pulls": self.pulls},
            "split": self.split(),
            "items": [reading_record(r, self.placed[r.number]) for r in self.readings],
            "next": self.next.record(),  # S-149-9
        }

    def lines(self, view: str) -> list[str]:
        """S-141-6: the repo, its totals, and its open items, then the records by holder or by
        the walk's tier and row; S-149-9: what the walk takes and what an answer frees first,
        right after the decision's line; S-149-11: the holder view groups each record under its
        placed holder, and a line whose holder came through the chain ends ` via #<root>`"""
        if view not in VIEWS:
            raise ValueError(f"a listing's view is one of {', '.join(VIEWS)}, got {view!r}")
        found = [
            *self.next.lines(),
            f"{self.repo}: {counted(self.issues, 'open issue', 'open issues')},"
            f" {counted(self.pulls, 'pull request', 'pull requests')}",
            f"  open items: {len(self.readings)}",
        ]
        behind = {r.number: waiting_behind(r, self.repo) for r in self.readings}

        def shown(r: model.Reading) -> list[str]:
            return reading_lines(r, behind[r.number], self.placed[r.number])

        if view == "holder":
            for holder in model.PRECEDENCE:
                label = dict(model.LINES)[holder]
                held = [r for r in self.readings if self.placed[r.number].holder is holder]
                if not held:
                    found.append(f"  {label}: none")
                    continue
                found.append(f"  {label}")
                lead = sorted((r for r in held if behind[r.number]), key=lambda r: (-len(behind[r.number]), r.number))
                for r in [*lead, *(r for r in held if not behind[r.number])]:
                    found += shown(r)
            return found
        placed = sorted((r for r in self.readings if self.places[r.number] is not None), key=self.place)
        heading = None
        for r in placed:
            item = r.item
            if (item.tier, item.row) != heading:
                heading = (item.tier, item.row)
                found.append(f"  tier {item.tier} {item.row}")
            found += shown(r)
        rest = [r for r in self.readings if self.places[r.number] is None]
        if rest:
            found.append("  no tier")
            for r in rest:
                found += shown(r)
        return found

    def place(self, reading: model.Reading) -> tuple[int, int, int]:
        found = self.places[reading.number]
        if found is None:
            raise ValueError(f"#{reading.number} has no place in the walk's order")
        return found


def waiting_behind(reading: model.Reading, repo: str) -> tuple[str, ...]:
    """S-094-7: the issues that wait on an item, its blocks, this repo's as #N first"""
    refs = sorted((w.ref for w in reading.item.blocks), key=lambda r: (r.repo.casefold() != repo.casefold(), r.key))
    return tuple(r.shown(repo) for r in refs)


def reading_lines(reading: model.Reading, behind: Sequence[str], placement: model.Placement) -> list[str]:
    """S-141-6: `#N <kind> <walk>: <reason>` with S-094-7's waiters, ending ` via #<root>` when its
    holder came through its chain (S-149-11), and under a pull request whose verdict was read its
    merge gate line and the verdict's lines beneath"""
    waiting = f" [{len(behind)} wait{'s' if len(behind) == 1 else ''} behind it: {', '.join(behind)}]" if behind else ""
    walked = "" if reading.walk is None else f" {reading.walk.value}"
    via = f" via #{placement.root}" if placement.chain else ""
    found = [f"    #{reading.number} {reading.item.kind.value}{walked}: {reading.reason}{waiting}{via}"]
    verdict = reading.verdict
    if verdict is not None:
        head = verdict.get("head")
        sha = head[:7] if isinstance(head, str) else "an unnamed head"
        found.append(f"      merge gate: {verdict['verdict']} at {sha}")
        lines = verdict.get("lines")
        found += [f"        {line.strip()}" for line in (lines if isinstance(lines, list) else [])[1:]]
    return found


def reading_record(reading: model.Reading, placement: model.Placement) -> dict[str, object]:
    """S-141-1: one open item's record; S-149-5: its holder placed through its chain, beside its
    own, the chain, its root, and what clears the root; S-149-7: its last activity, its title, and
    a held reading's clause"""
    item = reading.item
    return {
        "number": item.number,
        "kind": item.kind.value,
        "row": item.row,
        "tier": item.tier,
        "state": item.state,
        "note": item.note if item.kind is model.Kind.ISSUE else None,
        "walk": None if reading.walk is None else reading.walk.value,
        "reason": reading.reason,
        "until": reading.until,
        "session": reading.session,
        "holder": placement.holder.value,
        "own": reading.own.value,
        "chain": list(placement.chain),
        "root": f"#{placement.root}",
        "clears": placement.clears,
        "verdict": None if reading.verdict is None else dict(reading.verdict),
        "verdict_error": reading.verdict_error,
        "waits_on": [str(r) for r in item.facts.waits_on],
        "accept": item.accept,
        "parent": None if item.facts.parent is None else str(item.facts.parent),
        "blocks": [w.record() for w in item.blocks],
        "answer_by": item.answer_by,
        "since": item.facts.since,
        "title": item.facts.title,
        "clause": None if reading.clause is None else str(reading.clause.clause),
    }


# S-149-10: the keys only the listing's record has: a tick runs no pr_gate.py for them
LISTING_ONLY = ("verdict", "verdict_error")


def tick_record_of(reading: model.Reading, placement: model.Placement, read_at: str | None) -> dict[str, object]:
    """S-149-10: one open item's record in a tick's `items`: the listing's record less the keys only
    the listing has, with when the readings it was built from were read"""
    found = reading_record(reading, placement)
    for key in LISTING_ONLY:
        del found[key]
    return found | {"read_at": read_at}


@dataclass(frozen=True, slots=True)
class RowsRead:
    """The walk's rows as item_status's row readers read them (S-141-1: accept, answer_by)"""

    rows: Sequence[Finding]


def listing(
    repo: str,
    decided: Walked,
    listed: Walked,
    trace: Mapping[int, Met],
    changes: Changes,
    reads: ListingReads,
    lands: bool,
    retry: dt.timedelta,
    idle_days: int,
    unreached: Callable[[model.Item], str | None] | None = None,
) -> Listed:
    """S-141-1 to S-141-5: one reading per open issue (tier 6's triage_state.py readings) and
    open pull request (the change check's), ascending: the status the listing's walk gave it as
    it met it (trace; the items the tick's own walk, decided, hands read hand, the rest it would
    hand due), observe for a land row under land observe, else waiting with the holder of
    model.WAITING; each pull request with pr_gate.py's verdict, or the run's error. Its facts that
    decide no holder come from the rows and readings the walks read, with no read of their own.
    S-149-8: a goal plan the walk's tier 7 read names on its PLAN_OPEN row is a reading too, an
    issue on that row. S-149-10: unreached, a tick's, gives an item its walk didn't meet the reason
    it didn't reach it, which reads walk None"""
    from shipmill import item_status, status  # they import modules that import this one
    from shipmill.item_links import local_holds, waiters
    from shipmill.item_records import waits_on

    script = triage
    values = role_values(list(reads.flags))
    roles = script.parse_roles(values) if values else None
    mine = set() if roles is None else {name.casefold() for name in (*roles["maintainer"][0], *roles["maintainer"][1])}
    readings = {int(n): dict(r) for n, r in reads.triage.items()}
    issues = {i.number: i for i in status.parse_issues("\n".join(json.dumps(r) for r in readings.values()))}
    held_by = {n: model.Holder(script.held_by(r, roles)) for n, r in readings.items()}
    known = changes.known.get("prs", [])
    prs = {int(p["number"]): p for p in (known if isinstance(known, list) else []) if isinstance(p, dict)}
    handing = handed_subjects(decided)
    order = handed_subjects(listed)
    rows = listed.rows
    named: dict[int, tuple[Finding, str, str]] = {}  # the first row naming each item, its row name and part
    for row in rows:
        for n, (name, part) in row_names(row).items():
            named.setdefault(n, (row, name, part))
    plans = {n for row in rows if row.state == model.PLAN_ROW for n in row_names(row)}  # S-149-8
    kinds = {n: model.Kind.ISSUE for n in (*issues, *plans)} | {n: model.Kind.PULL for n in changes.pulls}
    observed = {} if lands else {n: r for r in rows if r.state in LANDING for n in row_names(r)}
    walk_rows = {r.kind: at for at, r in reversed(list(enumerate(rows)))}  # each row name's first place
    answer_dates = item_status.answer_dates(RowsRead(rows))

    def pull_row(n: int) -> model.PullRow:
        found = named.get(n)
        name = None if found is None or found[1] not in model.WAITING else found[1]
        node = prs.get(n, {})
        labels = {str(label.get("name")) for label in node.get("labels", []) if isinstance(label, dict)}
        assigned = {str(a.get("login")).casefold() for a in node.get("assignees", []) if isinstance(a, dict)}
        refs = [] if found is None else REF_IN.findall(found[2])
        return model.PullRow(
            name,
            draft=node.get("isDraft") is True and name is None,
            maintainers=ROLE_MAINTAINER in labels and bool(assigned & mine),
            elsewhere=any(r.casefold() != repo.casefold() for r in refs),
        )

    def base(n: int) -> model.Item:
        kind = kinds[n]
        issue = issues.get(n)
        reading = readings.get(n, {})
        pull = changes.pulls.get(n)
        seen = trace.get(n)
        land = observed.get(n)
        row_name = None
        tier = None
        if seen is not None:
            row_name, tier = seen.row.kind, seen.tier
        elif land is not None:
            row_name, tier = land.kind, tier_of(land)
        elif n in named:
            row_name = named[n][1]
        if n in plans:  # S-149-8: a plan reads its PLAN_OPEN row, whatever row met or named it first
            row_name = model.PLAN_ROW
        waits = waits_on(repo, issue) if issue is not None else reads.pull_waits.get(n, ())
        since = reading.get("updated") if kind is model.Kind.ISSUE else None if pull is None else iso(pull.updated)
        facts = model.ItemFacts(
            model.ItemRef(repo, n),
            kind,
            title=None if issue is None else issue.title,
            updated_at=since if isinstance(since, str) else None,
            waits_on=tuple(dict.fromkeys(waits)),
            parent=None if issue is None else issue.parent,
        )
        return model.Item(
            facts,
            model.Holder.NOBODY,
            None,
            None if issue is None else item_status.accepts(RowsRead(rows), issue),
            "",
            "",
            None,
            (),
            answer_by=answer_dates.get(n) if kind is model.Kind.ISSUE else None,
            state=None if issue is None else issue.state,
            note=None if issue is None else issue.note,
            row=row_name,
            tier=tier,
        )

    def waiting(n: int, item: model.Item) -> Status:
        if item.kind is model.Kind.ISSUE:
            own = model.waiting_holder(item, held_by=held_by.get(n))
            if item.row == model.PLAN_ROW:  # S-149-8: a goal plan waits on the maintainer's accept
                return Status(model.Walk.WAITING, f"{model.PLAN_ROW}: {model.plan_waits(item.answer_by)}", own)
            note = f": {item.note}" if item.note else ""
            return Status(model.Walk.WAITING, f"{item.state}{note}", own)
        pull = pull_row(n)
        own = model.waiting_holder(item, pull=pull)
        found = named.get(n)
        if found is not None:
            reason = f"{found[1]}: {found[2]}"
        else:
            reason = "a person's draft, in no row" if pull.draft else "in no row"
        return Status(model.Walk.WAITING, reason, own)

    statuses: dict[int, Status] = {}
    items: dict[int, model.Item] = {}
    for n in sorted(kinds):
        item = base(n)
        items[n] = item
        seen = trace.get(n)
        found = None
        if seen is not None and seen.walk is model.Walk.HELD:
            found = held_status(seen.held, waiting(n, item).own, listed.questions, repo)
        elif seen is not None:
            found = met_status(n, seen, handing, order, repo, retry, idle_days)
        elif n in observed:
            found = Status(model.Walk.OBSERVE, "land is observe", model.Holder.MAINTAINER)
        elif unreached is not None and (why := unreached(item)) is not None:  # S-149-10: a tick's
            found = Status(None, why, waiting(n, item).own)
        statuses[n] = found if found is not None else waiting(n, item)
    holds = local_holds(
        repo, [(n, i.state or "", i.note or "", i.facts.title) for n, i in items.items() if i.kind is model.Kind.ISSUE]
    )
    # S-149-5, S-149-6: model.chain, run once, places every reading; a waiter's bucket is the
    # holder its record reads, its placed one (chain reads no reading's blocks)
    placed = model.chain([reading_of(n, items[n], statuses[n], reads) for n in items], repo)
    buckets = {n: p.holder.value for n, p in placed.items()}
    result = []
    places: dict[int, tuple[int, int, int] | None] = {}
    for n, item in items.items():
        blocks = waiters(model.ItemRef(repo, n), holds, buckets.get)
        result.append(reading_of(n, replace(item, blocks=blocks), statuses[n], reads))
        at = order.index(n) if n in order else len(order) + n
        places[n] = None if item.tier is None else (item.tier, walk_rows.get(item.row or "", len(rows)), at)
    return Listed(repo, reads.checkout, tuple(result), places, placed, model.next_of(result, placed, handing))


def reading_of(n: int, item: model.Item, state: Status, reads: ListingReads) -> model.Reading:
    """S-141-1, S-149-1: the listing's reading of one open item: its facts filled with its own
    holder and reason, its walk status, and a pull request's verdict or the run's error"""
    filled = replace(item, holder=state.own, why=state.reason, clears=state.reason)
    verdict = None
    error = None
    if item.kind is model.Kind.PULL:
        read = reads.verdicts.read.get(n)
        verdict = None if read is None else read.record()
        error = None if read is not None else reads.verdicts.error or "pr_gate.py printed no verdict for it"
    return model.Reading(
        filled, state.own, state.walk, state.reason, iso(state.until), state.session, state.clause, verdict, error
    )


# -- a tick's items (spec 149, section 4) ------------------------------------------------------

ITEMS = "items"  # tick.json's key beside not_taken (S-149-10)
NEXT = "next"  # the listing's --json and a walking tick's tick.json key (S-149-9)
NO_WALK = "no walk this tick"  # S-149-10: the reason of every record of a tick that didn't walk
PULL_TIER = 3  # S-149-10: the first tier whose read names an open pull request (PRS_OPEN)


@dataclass(frozen=True, slots=True)
class TickItems:
    """S-149-10: a tick's records of the open items, built from its own reads: each reading, its
    placing by model.chain over that set, when the readings it was built from were read, and, for
    a walking tick, what the walk takes and an answer frees (S-149-9)"""

    readings: tuple[model.Reading, ...]
    placed: Mapping[int, model.Placement]
    read_at: Mapping[int, str | None]
    next: model.Next | None

    def record(self) -> dict[str, object]:
        """tick.json's `items`, ascending by number, and a walking tick's `next`"""
        found: dict[str, object] = {
            ITEMS: [tick_record_of(r, self.placed[r.number], self.read_at[r.number]) for r in self.readings]
        }
        if self.next is not None:
            found[NEXT] = self.next.record()
        return found


@dataclass(frozen=True, slots=True)
class Snapshot:
    """S-149-10: what a tick reads from snapshot.json for its items: tier 6's triage_state.py
    readings of the open issues, by number, the flags they were read with, and when"""

    triage: Mapping[int, Mapping[str, Any]]
    flags: tuple[str, ...]
    at: str | None


def snapshot_of(path: Path) -> Snapshot | None:
    """S-149-10: snapshot.json's readings as a tick's items read them, None when the file keeps
    none or not as triage_state.py writes them, as not_taken reads it: a cache, which never fails a
    tick (N-2)"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:  # a missing file too; a JSON or UTF-8 error is a ValueError
        return None
    if not isinstance(data, dict):
        return None
    flags, readings = data.get("flags"), data.get("triage")
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags) or not isinstance(readings, dict):
        return None
    known = triage_states.states()
    found: dict[int, Mapping[str, Any]] = {}
    for key, row in readings.items():
        if not isinstance(row, dict) or str(row.get("number")) != key or row.get("state") not in known:
            return None
        number = row["number"]
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            return None
        found[number] = row
    from shipmill import status  # it imports modules that import this one

    try:  # a reading this release can't parse or place (a newer one's, say) leaves the items unread
        status.parse_issues("\n".join(json.dumps(r) for r in found.values()))
        values = role_values(list(flags))
        roles = triage.parse_roles(values) if values else None
        for row in found.values():
            model.Holder(item_rules.held_by(dict(row), roles))
    except ReleaseError, KeyError, TypeError, ValueError:
        return None
    try:
        at = iso(moment(data.get("read"), "read"))
    except ValueError:
        at = None
    return Snapshot(found, tuple(flags), at)


def natural_tier(item: model.Item) -> int | None:
    """S-149-10: the tier whose read would name an item the walk didn't meet: an issue's state's
    tier (None for a state no tier hands), a pull request's PRS_OPEN tier"""
    if item.kind is model.Kind.PULL:
        return PULL_TIER
    state = triage_states.states().get(item.state or "")
    return None if state is None else state.tier


def unreached_by(found: Walked) -> Callable[[model.Item], str | None]:
    """S-149-10: why a walking tick didn't reach an item its walk didn't meet: `not reached: the
    tick handed #N` behind the item it handed (D-58), for an agent's row it stopped before or a
    tier after the one it stopped in; `tier <n> skipped by the list read` for a tier the list
    read showed nothing due in (D-154). None for an item the tick's rows name otherwise, or whose
    state no tier hands: it reads waiting, as the listing reads it"""
    handed = handed_subjects(found)
    # stopped before its last tier: a walk that read every tier and held fewer picks than its room
    # (max_sessions above 1) reached every item; it stopped in the last tier it read
    stopped = found.item is not None and PLAN_TIER not in found.tiers
    last = found.tiers[-1] if found.tiers else None
    shown = f"#{handed[0]}" if handed else "" if found.item is None else found.item.kind
    passed = f"not reached: the tick handed {shown}"
    agents = {n for row in found.rows if row.agent for n in row_names(row)}
    named = {n for row in found.rows for n in row_names(row)}

    def why(item: model.Item) -> str | None:
        if stopped and item.number in agents:
            return passed
        if item.number in named:
            return None
        tier = natural_tier(item)
        if tier is None:
            return None
        if stopped and last is not None and tier > last:  # the tier it stopped in was read whole
            return passed
        if tier not in found.tiers and tier in LISTED_TIERS:
            return f"tier {tier} skipped by the list read"
        return None

    return why


def tick_items(
    repo: str,
    found: Walked,
    trace: Mapping[int, Met],
    changes: Changes,
    snapshot: Snapshot | None,
    pull_waits: Mapping[int, tuple[ItemRef, ...]],
    lands: bool,
    retry: dt.timedelta,
    idle_days: int,
    now: dt.datetime,
) -> TickItems:
    """S-149-10: a walking tick's items: the listing's readings built from the tick's own walk and
    reads alone (the open issues of snapshot.json, the open pull requests of its list read, and
    the plans of its tier 7 read when it reached tier 7), chained with model.chain over that set,
    each item it didn't reach read walk None with why; no pr_gate.py run and no read of its own.
    read_at is the tick's time for a pull request, the sweep's that printed a plan's rows, and
    snapshot.json's read time for an issue"""
    triage = {} if snapshot is None else snapshot.triage
    flags = () if snapshot is None else snapshot.flags
    reads = ListingReads("", triage, flags, pull_waits, Verdicts({}))
    walked = listing(repo, found, found, trace, changes, reads, lands, retry, idle_days, unreached_by(found))
    at, swept_at = iso(now), iso(found.swept.at)
    issue_at = None if snapshot is None else snapshot.at
    read_at = {
        r.number: at if r.item.kind is model.Kind.PULL else swept_at if r.item.row == model.PLAN_ROW else issue_at
        for r in walked.readings
    }
    readings = tuple(replace(r, verdict=None, verdict_error=None) for r in walked.readings)
    return TickItems(readings, walked.placed, read_at, walked.next)


def still_items(repo: str, snapshot: Snapshot | None) -> TickItems | None:
    """S-149-10: the items of a tick that didn't walk: the issues of snapshot.json alone, each walk
    None and reason `no walk this tick`, own its state's held_by, chained with model.chain over
    that set; None when snapshot.json keeps no readings"""
    from shipmill import status  # it imports modules that import this one
    from shipmill.item_records import waits_on

    if snapshot is None:
        return None
    values = role_values(list(snapshot.flags))
    roles = triage.parse_roles(values) if values else None
    issues = status.parse_issues("\n".join(json.dumps(dict(r)) for r in snapshot.triage.values()))
    readings = []
    for issue in sorted(issues, key=lambda i: i.number):
        held = model.Holder(item_rules.held_by(dict(snapshot.triage[issue.number]), roles))
        updated = snapshot.triage[issue.number].get("updated")
        facts = model.ItemFacts(
            model.ItemRef(repo, issue.number),
            model.Kind.ISSUE,
            title=issue.title,
            updated_at=updated if isinstance(updated, str) else None,
            waits_on=waits_on(repo, issue),
            parent=issue.parent,
        )
        item = model.Item(facts, held, None, None, NO_WALK, NO_WALK, None, (), state=issue.state, note=issue.note)
        readings.append(model.Reading(item, model.waiting_holder(item, held_by=held), None, NO_WALK))
    placed = model.chain(readings, repo)
    return TickItems(tuple(readings), placed, {r.number: snapshot.at for r in readings}, None)
