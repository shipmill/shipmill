"""The patched triage read's rules (spec 103, Part 3): what the gate's snapshot.json keeps of each
open issue's reading, which readings a later read makes again, and what each depends on.

Lifted from `state/triage.py` (spec 169, slice 7), which reads and writes the file.
"""

import datetime as dt
import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import CHECK_WAITS_UNTIL, HELD_HEAD, NAMED_NUMBER, WINDOW_UNTIL
from shipmill.domain.items.item_rules import (
    DECIDED_LABEL,
    SELF_FOUND_NOTE,
    STATE_ROWS,
    Started,
    hold_refs,
    linked_prs,
    native_holds,
    reverts,
    timestamp,
)
from shipmill.domain.items.item_text import UTC, Ref, fold, issue_labels, item_depends
from shipmill.domain.items.triage_context import latest_stable

Context = Callable[[list[dict[str, Any]]], Sequence[int]]  # issues read by number -> more to read beside them


TRIAGE_KEY = "triage"  # snapshot.json's tier 6 reading of each open issue, by number


INPUTS_KEY = "inputs"  # a digest of the repo-wide inputs those readings read


RECONCILED_KEY = "reconciled"  # when tier 6 was last read in full


READ_KEY = "read"  # when tier 6 was last read, in full or patched: the patched read's since


FLAGS_KEY = "flags"  # the flags the snapshot's rows and readings were read with (D-16)


PATCH_KEYS = (TRIAGE_KEY, INPUTS_KEY, RECONCILED_KEY, READ_KEY)


# what triage keeps of an issue beside its row; base, an IN_PROGRESS issue's stack_base (S-130-11);
# flight, true on an issue --wip counts in progress (S-130-9)
KEPT = ("links", "due", "updated", "base", "flight")


# S-130-11, S-130-9: the inputs name it, so readings kept before start records, or before flight, are read again
START_READ = 2


RECONCILE = dt.timedelta(hours=24)  # a reading this old or older is read in full again


# the patched read asks for what changed since a little before the last read, so a clock that
# runs behind GitHub's misses nothing; an issue unchanged since its reading is told by updatedAt
PATCH_OVERLAP = dt.timedelta(minutes=5)


DRIFT = "tier 6 patch drift"


class Stored:
    """What snapshot.json keeps of the last tier 6 read: the flags it was read with, each open
    issue's reading by number (its row, links, due, and updated), the inputs digest, and when
    it was last read in full (reconciled) and at all (read)"""

    def __init__(
        self,
        flags: list[str],
        triage: dict[int, dict[str, Any]],
        inputs: str,
        reconciled: dt.datetime,
        read: dt.datetime,
    ) -> None:
        self.flags, self.triage, self.inputs, self.reconciled, self.read = flags, triage, inputs, reconciled, read


def stored_time(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be a time")
    moment = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError(f"{what} must name its UTC offset")
    return moment


def stored_row(key: object, row: object) -> tuple[int, dict[str, Any]]:
    """One issue's kept reading: its --json row with links (numbers), due and updated (a time
    or null); ValueError on any other shape"""
    if not isinstance(key, str) or not key.isdigit() or not isinstance(row, dict):
        raise ValueError(f"triage holds {str(key)[:20]!r} as {str(row)[:100]}, not a reading by number")
    if row.get("number") != int(key) or not isinstance(row.get("state"), str) or row["state"] not in STATE_ROWS:
        raise ValueError(f"triage's #{key} has no number or state of its own")
    if not isinstance(row.get("title"), str) or not isinstance(row.get("note"), str):
        raise ValueError(f"triage's #{key} has no title or note")
    links = row.get("links")
    if not isinstance(links, list) or not all(type(n) is int for n in links):
        raise ValueError(f"triage's #{key} has no links as numbers")
    for field in ("due", "updated"):
        if field not in row:
            raise ValueError(f"triage's #{key} has no {field}")
        if row[field] is not None:
            stored_time(row[field], f"triage's #{key} {field}")
    base = row.get("base")
    if base is not None and (type(base) is not int or base < 1):
        raise ValueError(f"triage's #{key} has base {str(base)[:20]!r}, not a pull request's number")
    if "flight" in row and row["flight"] is not True:
        raise ValueError(f"triage's #{key} has flight {str(row['flight'])[:20]!r}, not true")
    return int(key), row


def stored_of(data: dict[str, Any]) -> Stored | None:
    """What a snapshot.json's object keeps of the last tier 6 read; None for one without it, or
    with any of it in another shape, which reads every open issue"""
    if any(key not in data for key in (FLAGS_KEY, *PATCH_KEYS)):
        return None
    try:
        flags = data[FLAGS_KEY]
        if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
            raise ValueError("flags must be a list of strings")
        if not isinstance(data[TRIAGE_KEY], dict) or not isinstance(data[INPUTS_KEY], str):
            raise ValueError("triage must be an object and inputs a digest")
        triage = dict(stored_row(k, v) for k, v in data[TRIAGE_KEY].items())
        reconciled = stored_time(data[RECONCILED_KEY], RECONCILED_KEY)
        read = stored_time(data[READ_KEY], READ_KEY)
    except ValueError:
        return None
    return Stored(flags, triage, data[INPUTS_KEY], reconciled, read)


class Changed:
    """What changed on the forge since a time: each issue updated since, open or closed, with
    its state and updatedAt, and the pull requests updated since"""

    def __init__(self, issues: dict[int, tuple[str, str]], pulls: set[int]) -> None:
        self.issues, self.pulls = issues, pulls


def changed_of(data: dict[str, Any], since: dt.datetime) -> Changed | None:
    """CHANGED_QUERY's issues and pull requests; None when more changed than one query reads,
    or a merged pull request labelled decided changed, which may open a veto window (spec 067)
    over build issues whose links don't name it yet: either reads every open issue instead"""
    issues = data["changed"]
    if issues["pageInfo"]["hasNextPage"]:
        return None
    found = {int(n["number"]): (str(n["state"]), str(n["updatedAt"])) for n in issues["nodes"]}
    pulls = [n for n in data["pulls"]["nodes"] if timestamp(n["updatedAt"]) >= since]
    if data["pulls"]["pageInfo"]["hasNextPage"] and len(pulls) == len(data["pulls"]["nodes"]):
        return None
    if any(n["merged"] and DECIDED_LABEL in issue_labels(n) for n in pulls):
        return None
    return Changed(found, {int(n["number"]) for n in pulls})


@dataclass(frozen=True)
class Given:
    """The flags of a run its readings depend on beside those run_flags names: the inputs' digest
    holds them, so a reading kept under others is read again"""

    roles: Sequence[str]
    home: str | None
    marker: str
    postponed: str
    stable_tags: str
    parked_days: int
    self_found_since: dt.date | None


def inputs_of(data: dict[str, Any], stable_tag: Callable[[str], bool], given: Given, direction: str | None) -> str:
    """The digest of the repo-wide inputs tier 6 reads (spec 103): the newest stable tag, the
    milestones, the roles, the --home and the markers and labels the readings name,
    --parked-days, and the newest direction commit of a checkout with the direction"""
    stable = latest_stable(data["tags"]["nodes"], stable_tag)
    milestones = data["milestones"]
    read = {
        "stable": None if stable is None else [stable[1], stable[0].isoformat()],
        "milestones": [[m["number"], m["title"]] for m in milestones["nodes"]],
        "more_milestones": bool(milestones["pageInfo"]["hasNextPage"]),
        "roles": sorted(given.roles),
        "home": given.home,
        "marker": given.marker,
        "postponed": given.postponed,
        "stable_tags": given.stable_tags,
        "parked_days": given.parked_days,  # spec 092: when a TRIAGED reading turns PARKED_DUE
        "direction": direction,
        "start": START_READ,
    }
    if given.self_found_since is not None:  # spec 165: only where set, so no other digest moves
        read["self_found"] = given.self_found_since.isoformat()
    return hashlib.sha256(json.dumps(read, sort_keys=True).encode()).hexdigest()[:16]


def plan_reread(stored: Stored, changed: Changed, now: dt.datetime) -> tuple[set[int], set[int]]:
    """S-103-17 to S-103-19: the open issues a patched read reads again, and the ones that
    closed since. Again: each issue updated since its reading (a new one too), each whose
    links name an issue or pull request updated since (the reverse index, so a blocker's close
    reads its dependents again), and each whose due has passed; an issue whose updatedAt is
    the one its reading kept is unchanged"""
    opened: set[int] = set()
    closed: set[int] = set()
    for number, (state, updated) in changed.issues.items():
        kept = stored.triage.get(number)
        if kept is not None and kept["updated"] == updated:
            continue
        (opened if state == "OPEN" else closed).add(number)
    touched = opened | closed | changed.pulls
    reread = set(opened)
    for number, row in stored.triage.items():
        if number in closed:
            continue
        if touched & set(row["links"]):
            reread.add(number)
        if row["due"] is not None and stored_time(row["due"], "due") <= now:
            reread.add(number)
    return reread, closed


def same_repo(ref: Ref, repo: tuple[str, str]) -> bool:
    return fold(ref)[:2] == fold((*repo, 0))[:2]


def direct_refs(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> set[int]:
    """The repo's numbers an issue's reading reads only the state of, never the issue itself:
    its `item depends=` pair or reading, hold comments, blockedBy, linked pull requests, and reverts"""
    refs = [*item_depends(issue, repo, bot_login), *hold_refs(issue, repo, bot_login)]
    refs += [r for r, (kind, _, _) in native_holds(issue).items() if kind == "native"]
    found = {r[2] for r in refs if same_repo(r, repo)}
    found |= {n for n, _, _ in linked_prs(issue, bot_login)}
    for merged, revert in reverts(issue, bot_login).items():
        found |= {merged, revert}
    return found


def in_repo(node: Mapping[str, Any], repo: tuple[str, str]) -> bool:
    """Whether a parent or sub-issue node is one of the repo's own"""
    return str(node["repository"]["nameWithOwner"]).lower() == "/".join(repo).lower()


def relatives(issue: Mapping[str, Any], repo: tuple[str, str], opened: bool) -> set[int]:
    """The repo's issues that are an issue's parent or sub-issues; with opened, the open ones"""
    nodes = [issue.get("parent"), *((issue.get("subIssues") or {}).get("nodes") or [])]
    return {int(n["number"]) for n in nodes if n and in_repo(n, repo) and (not opened or n.get("state") == "OPEN")}


def structural(issue: Mapping[str, Any], repo: tuple[str, str]) -> set[int]:
    """The repo's open issues an issue's reading reads whole: its parent and its sub-issues"""
    return relatives(issue, repo, opened=True)


def context_of(
    stored: Stored, reread: set[int], closed: set[int], repo: tuple[str, str], bot_login: str | None
) -> Context:
    """The open issues read beside the ones read again, whose own fields their readings need:
    the parent and sub-issues, and the other issues their links name that they don't read only
    the state of (a grandparent, an opportunity grouping it, its project's head)"""

    def more(nodes: list[dict[str, Any]]) -> list[int]:
        found: set[int] = set()
        for issue in nodes:
            number = int(issue["number"])
            found |= structural(issue, repo)
            kept = stored.triage.get(number)
            if kept is not None:
                found |= {n for n in kept["links"] if n in stored.triage} - direct_refs(issue, repo, bot_login)
        return sorted(found - reread - closed)

    return more


def issue_links(
    issue: dict[str, Any],
    repo: tuple[str, str],
    bot_login: str | None,
    by_number: Mapping[int, dict[str, Any]],
    loop: Sequence[Ref],
    grouped: Sequence[int],
    window: str | None,
    started: Started | None,
    held: str | None,
) -> list[int]:
    """The repo's numbers an open issue's reading depends on (spec 103): its `item depends=` pair,
    hold comments, blockedBy, parent (and the parent's own) and sub-issues, the members of a
    cycle through it, the pull requests that name it or revert one that did, the opportunities
    grouping it, the pull requests whose veto window holds it, and its project's head and check"""
    number = int(issue["number"])
    found = direct_refs(issue, repo, bot_login) | relatives(issue, repo, opened=False)
    parent = issue.get("parent")
    if parent and in_repo(parent, repo):
        above = (by_number.get(int(parent["number"])) or {}).get("parent")
        if above and in_repo(above, repo):
            found.add(int(above["number"]))
    found |= {ref[2] for ref in loop if same_repo(ref, repo)}
    found |= set(grouped)
    found |= {int(n) for n in NAMED_NUMBER.findall(window or "")}
    if started is not None:
        found |= {started.head, started.check}
    head = HELD_HEAD.match(held or "")
    if head is not None:
        found.add(int(head.group(1)))
    found.discard(number)
    return sorted(found)


def window_due(window: str | None) -> str | None:
    """When a veto window that holds an issue ends, its reading's change by the clock alone;
    the earliest of several"""
    ends = sorted(WINDOW_UNTIL.findall(window or ""))
    return ends[0] if ends else None


def parked_at(state: str, days: int, updated: str | None, waits: bool) -> str | None:
    """Spec 092: when a TRIAGED reading turns PARKED_DUE by the clock alone (parked_due), its
    ``updated`` (updatedAt) plus --parked-days; None for any reading that never does, and for one
    that ``waits`` on the maintainer's answer, a proposal or a request handed to product intake"""
    if state != "TRIAGED" or days == 0 or waits:
        return None
    if updated is None:
        raise ShipmillError("a TRIAGED issue carries no updatedAt to park it by")
    moment = timestamp(updated) + dt.timedelta(days=days)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_after_due(state: str, note: str) -> str | None:
    """Spec 133: when a BLOCKED `check waits until <time>` reading (parent_check's) turns
    VERIFY_DUE by the clock alone, that time; None for any other reading"""
    found = CHECK_WAITS_UNTIL.match(note) if state == "BLOCKED" else None
    return None if found is None else found.group(1)


def kept_due(dues: Sequence[str | None]) -> str | None:
    """A kept reading's due (spec 103): the earliest of the times the clock alone changes it at"""
    return min((d for d in dues if d is not None), default=None)


def printed_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """A kept reading as --json prints it, without what triage keeps beside it"""
    return {k: v for k, v in row.items() if k not in KEPT}


class Patch:
    """One --patch read (spec 103, Part 3): what writes its file, what the file kept, this run's flags and inputs,
    and the issues read again with the ones that closed (reread None: every open issue is read).
    bases: each reading's base after rows, the kept ones' too, for stacked (S-130-11).
    patched: the read is by number; compare: a full read with a patched one to compare against"""

    def __init__(
        self,
        write: Callable[[dict[str, Any]], None],
        data: dict[str, Any],
        stored: Stored | None,
        flags: list[str],
        inputs: str,
        reread: set[int] | None,
        closed: set[int],
        now: dt.datetime,
        accepted: Mapping[int, Mapping[str, Any]] | None = None,
    ) -> None:
        self.write, self.data, self.stored, self.flags, self.inputs = write, data, stored, flags, inputs
        self.reread, self.closed, self.now = reread, closed, now
        # S-165-14: the kept held self-found readings' `+1` reactions, as the changed query gave them
        self.accepted: Mapping[int, Mapping[str, Any]] = accepted or {}
        self.bases: dict[int, int] = {}  # rows' readings' stack_base by number (S-130-11), once rows ran
        self.flight: set[int] = set()  # the readings --wip counts in progress (S-130-9), once rows ran
        self.patched = stored is not None and reread is not None and now - stored.reconciled < RECONCILE
        self.compare = stored is not None and reread is not None and not self.patched

    def numbers(self) -> list[int] | None:
        return None if not self.patched or self.reread is None else sorted(self.reread)

    def rows(self, fresh: dict[int, dict[str, Any]], drift: Callable[[str], object]) -> list[dict[str, Any]]:
        """Every open issue's reading after this read: the fresh ones, with each other kept from
        triage when the read was patched; a full read compares each kept one it would have
        kept with its own (S-103-21), drift taking one line for each that differs. snapshot.json
        then keeps them, with the inputs, reconciled, and read"""
        stored = self.stored
        if self.patched and stored is not None:
            reread = self.reread or set()
            readings = {n: r for n, r in stored.triage.items() if n not in reread and n not in self.closed}
            readings.update(fresh)
            reconciled = stored.reconciled
        else:
            if self.compare and stored is not None:
                self.drifted(stored, fresh, drift)
            readings, reconciled = dict(fresh), self.now
        self.save(readings, reconciled)
        self.bases = {n: int(r["base"]) for n, r in readings.items() if r.get("base") is not None}
        self.flight = {n for n, r in readings.items() if r.get("flight") is True}
        return [printed_row(r) for r in readings.values()]

    def drifted(self, stored: Stored, fresh: dict[int, dict[str, Any]], drift: Callable[[str], object]) -> None:
        skip = (self.reread or set()) | self.closed
        for number in sorted(set(stored.triage) | set(fresh)):
            kept, read = stored.triage.get(number), fresh.get(number)
            if number in skip or (kept is not None and read is not None and printed_row(kept) == printed_row(read)):
                continue
            patched = "none" if kept is None else kept["state"]
            found = "none" if read is None else read["state"]
            drift(f"{DRIFT}: #{number} {patched} != {found}\n")

    def save(self, readings: dict[int, dict[str, Any]], reconciled: dt.datetime) -> None:
        """snapshot.json with the readings; the rest of the file stays when it was read with the
        same flags, and goes otherwise, so nothing in it was read with other flags (D-16)"""
        same = self.data.get(FLAGS_KEY) == self.flags
        data = {k: v for k, v in self.data.items() if same and k not in PATCH_KEYS}
        data[FLAGS_KEY] = list(self.flags)
        data[TRIAGE_KEY] = {str(n): readings[n] for n in sorted(readings)}
        data[INPUTS_KEY] = self.inputs
        data[RECONCILED_KEY] = reconciled.isoformat()
        data[READ_KEY] = self.now.isoformat()
        self.write(data)


def held_self_found(stored: Stored, since: dt.date | None) -> list[int]:
    """S-165-14: the kept readings the self-found hold holds, by number; none without
    --self-found-since"""
    if since is None:
        return []
    return sorted(n for n, row in stored.triage.items() if SELF_FOUND_NOTE in str(row.get("note") or ""))
