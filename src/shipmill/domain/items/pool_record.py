"""The pool review's record on the forge (spec 145, S-145-11, S-145-12): the text of its body and of its
run comments, and what a later run reads back from them"""

import datetime as dt
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TypedDict

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.pool_held import Held
from shipmill.domain.items.pool_proposal import (
    Evidence,
    Fingerprint,
    Proposal,
    ProposalId,
    ProposalKind,
    ref_of,
    refused,
    stamp,
)
from shipmill.domain.items.pool_text import quoted
from shipmill.domain.marks import pool_marks
from shipmill.domain.reference import ItemRef

TITLE = "Pool review"
OPEN_CAP = 30  # open proposals the body lists
NEW_CAP = 10  # new proposals one run adds (G-22)
_HIDDEN = re.compile(r"<!-- pool:(\{.*\}) -->\s*$")
_EVENT = re.compile(
    r"^- (proposed|taken|declined \(undone\)|declined|lapsed) (P-[0-9a-f]{8}) \(fingerprint ([0-9a-f]{8})\)(.*)$"
)
_DECLINE = re.compile(r"^decline (P-[0-9a-f]{8})\b")
_UNTIL = re.compile(r"^the evidence of (P-[0-9a-f]{8}) changes from ([0-9a-f]{8})$")
BY_APP = " by the App"
BY_HAND = " by hand"


class Event(StrEnum):
    """What became of a proposal in a run, as its run comment lists it"""

    PROPOSED = "proposed"
    TAKEN = "taken"
    DECLINED = "declined"
    UNDONE = "declined (undone)"
    LAPSED = "lapsed"


def parse_ref(text: str) -> ItemRef:
    try:
        found = ItemRef.parse(text)
    except ShipmillError:
        raise ShipmillError(f"the pool review's record names {text!r}, which is no owner/name#N") from None
    return ref_of(found.repo, found.number)


class ProposalData(TypedDict):
    """An open proposal, as its line of the record's body hides it"""

    id: str
    kind: str
    items: list[str]
    evidence: Evidence
    fingerprint: str
    score: float


class EventData(TypedDict):
    """A proposal's kind and items, as its event line hides them"""

    kind: str
    items: list[str]


class HeldData(TypedDict):
    """Each held issue's creation and last update by number, as the `Held:` line hides them"""

    held: dict[str, list[str]]


def hidden(data: ProposalData | EventData | HeldData) -> str:
    """Data a later run reads back, in an HTML comment no `-->` inside it can end"""
    text = json.dumps(data, sort_keys=True, separators=(",", ":")).replace(">", "\\u003e")
    return f"<!-- pool:{text} -->"


def read_hidden(line: str) -> object:
    """The JSON object a line hides, for its reader to check; None without one"""
    found = _HIDDEN.search(line)
    if found is None:
        return None
    try:
        data = json.loads(found.group(1))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def summary(p: Proposal) -> str:
    """A proposal in words, on one line"""
    e = p.evidence
    match p.kind:
        case ProposalKind.DUPLICATE:
            shared = f'{e["shared"]} shared phrases, such as "{e["phrase"]}"'
            return f"close {e['close']} as a duplicate of {e['keep']}: {shared}"
        case ProposalKind.CLUSTER:
            return f"{', '.join(e['members'])} wait on {e['root']} as their root cause: {quoted(e['case'])}"
        case ProposalKind.FOCUS:
            slot = e["slot"]
            took = (
                "a free slot"
                if slot.get("free")
                else "its slot"
                if slot.get("active")
                else f"{slot.get('hold')}'s slot"
            )
            instead = f" in place of {e['unfocus']}" if e["unfocus"] else ""
            return f"focus {e['focus']}{instead}, in {took}: it holds {e['holds'][e['focus']]} open items outside it"
        case ProposalKind.NO_GOAL:
            return f"{e['pull']} serves {', '.join(e['serves'])}, none of them an open goal"
        case ProposalKind.IDLE_GOAL:
            return f"{e['goal']}: no open verdict or plan serves it"
        case ProposalKind.HELD_STALE:
            return f"close {e['issue']} as not planned: self-found, held, and not updated for {e['days']} days"


def serialized(p: Proposal) -> ProposalData:
    return {
        "id": p.id.value,
        "kind": p.kind.value,
        "items": [str(r) for r in p.items],
        "evidence": dict(p.evidence),
        "fingerprint": p.fingerprint.value,
        "score": p.score,
    }


def deserialized(data: object) -> Proposal:
    if not isinstance(data, dict):
        raise refused("the pool review's record holds a proposal as a JSON object", data)
    try:
        return Proposal(
            ProposalId(str(data["id"])),
            ProposalKind(str(data["kind"])),
            tuple(parse_ref(str(r)) for r in data["items"]),
            dict(data["evidence"]),
            Fingerprint(str(data["fingerprint"])),
            float(data["score"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ShipmillError(f"the pool review's record holds a proposal it can't read: {exc}") from None


def body(record: int | None, proposals: Sequence[Proposal], cli: str) -> str:
    """The record's body: the marker, how to take or decline, and the open proposals ranked; cli
    is the command's form in this repo"""
    number = "<this issue>" if record is None else str(record)
    lines = [
        pool_marks.record_pair(),
        f"The pool review's open proposals, ranked (spec 145). `{cli} pool take <P-id>` takes one the App may "
        f'take; decline one with `{cli} decision note {number} --by <login> --text "decline P-<id>: <why>" '
        '--until "the evidence of P-<id> changes from <fingerprint>"`.',
        "",
    ]
    lines += [
        f"- **{p.id}** {p.kind}: {summary(p)}; fingerprint {p.fingerprint} {hidden(serialized(p))}" for p in proposals
    ]
    if not proposals:
        lines.append("No open proposals.")
    return "\n".join(lines) + "\n"


def held_line(found: Sequence[Held]) -> str:
    """The run comment's line naming the held issues the run listed, with each one's creation and
    last update, which the next run's unchanged short-cut reads (S-165-13)"""
    data: HeldData = {"held": {str(h.ref.number): [stamp(h.created), stamp(h.updated)] for h in found}}
    return f"Held: {len(found)} self-found issues, held until the maintainer accepts them. {hidden(data)}"


def _moment(value: object) -> dt.datetime:
    try:
        found = dt.datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        found = None
    if found is None or found.tzinfo is None:
        raise refused("a run comment's held issue needs its times, each with its zone", value)
    return found


def held_of(text: str) -> dict[int, tuple[dt.datetime, dt.datetime]] | None:
    """The held issues a run comment's `Held:` line lists, by number; None without the line"""
    for line in text.splitlines():
        if not line.startswith("Held: "):
            continue
        data = read_hidden(line)
        listed = data.get("held") if isinstance(data, dict) else None
        if not isinstance(listed, dict):
            return None
        found: dict[int, tuple[dt.datetime, dt.datetime]] = {}
        for number, times in listed.items():
            if not str(number).isdigit() or not isinstance(times, list) or len(times) != 2:
                raise refused("a run comment's held issue needs its number, creation and update", listed)
            found[int(number)] = (_moment(times[0]), _moment(times[1]))
        return found
    return None


def event_line(event: Event, p: Proposal, suffix: str = "") -> str:
    data: EventData = {"kind": p.kind.value, "items": [str(r) for r in p.items]}
    return f"- {event} {p.id} (fingerprint {p.fingerprint}){suffix}: {summary(p)} {hidden(data)}"


def run_comment(
    at: dt.datetime,
    open_digest: str,
    direction: str | None,
    count: int,
    lines: Sequence[str],
    found: Sequence[Held] | None = None,
) -> str:
    """A run comment: its pairs, the run's minute and the digests it ran on (direction None for a
    repo with no direction), with the self-found hold the held issues it listed (spec 165), then
    what became of the proposals"""
    head = [
        pool_marks.run_pairs(pool_marks.Run(pool_marks.minute(at), open_digest, direction)),
        f"Pool review run: {count} open proposals.",
        *([] if found is None else [held_line(found)]),
        "",
    ]
    return "\n".join([*head, *(lines or ["Nothing proposed, taken, declined, or lapsed."])]) + "\n"


@dataclass(frozen=True, slots=True)
class PoolRun:
    """One run comment: its id (REST's, to edit it), when it was posted, the run's time, its
    body, and the open set and direction digests it ran on (`pool_marks.Run`): no open digest
    for a comment with no `pool-state` pair, no direction digest for a repo with no direction"""

    id: str
    created: dt.datetime
    time: dt.datetime
    body: str
    open_digest: str | None
    direction: str | None
    # spec 165: the held issues its run listed, by number, with each one's creation and last
    # update; None for a comment with no `Held:` line
    held: Mapping[int, tuple[dt.datetime, dt.datetime]] | None = None


@dataclass(frozen=True, slots=True)
class Happened:
    """One event line of a run comment"""

    event: Event
    id: ProposalId
    fingerprint: Fingerprint
    kind: ProposalKind | None
    items: tuple[ItemRef, ...]
    by_app: bool


@dataclass(frozen=True, slots=True)
class PoolRecord:
    """The record issue as read: its number (None before the first run that writes), the login
    the App writes as, the open proposals its body lists (none unless the App wrote it last,
    D-16), its runs and their events oldest first, the decline notes by proposal id with the
    fingerprint their `Until:` names (None: declined until the maintainer says otherwise), and
    its comments' times"""

    number: int | None
    bot: str
    proposals: tuple[Proposal, ...] = ()
    runs: tuple[PoolRun, ...] = ()
    events: tuple[Happened, ...] = ()
    declines: Mapping[ProposalId, Fingerprint | None] = field(default_factory=dict)
    comments: tuple[dt.datetime, ...] = ()

    def latest(self) -> dict[ProposalId, Happened]:
        found: dict[ProposalId, Happened] = {}
        for happened in self.events:
            found[happened.id] = happened
        return found

    def declined(self, p: Proposal, undone: Mapping[ProposalId, Fingerprint] | None = None) -> bool:
        """S-145-12: a decline note holds it while its fingerprint is the one the `Until:` names,
        or for good without one; an undone write while its fingerprint is the one recorded"""
        if p.id in self.declines:
            until = self.declines[p.id]
            if until is None or until == p.fingerprint:
                return True
        if undone is not None and undone.get(p.id) == p.fingerprint:
            return True
        last = self.latest().get(p.id)
        return last is not None and last.event is Event.UNDONE and last.fingerprint == p.fingerprint

    def opened(self, p: ProposalId) -> Proposal | None:
        return next((x for x in self.proposals if x.id == p), None)


def events_of(text: str) -> list[Happened]:
    """The event lines of a run comment, in order"""
    found = []
    for line in text.splitlines():
        m = _EVENT.match(line.strip())
        if m is None:
            continue
        read = read_hidden(line)
        data = read if isinstance(read, dict) else {}
        kind = data.get("kind")
        items = data.get("items") if isinstance(data.get("items"), list) else []
        found.append(
            Happened(
                Event(m.group(1)),
                ProposalId(m.group(2)),
                Fingerprint(m.group(3)),
                ProposalKind(kind) if kind in set(ProposalKind) else None,
                tuple(parse_ref(str(r)) for r in items or []),
                m.group(4).startswith(BY_APP),
            )
        )
    return found


def line_text(line: str) -> str:
    """An event line as the review's answer shows it"""
    return _HIDDEN.sub("", line).strip().removeprefix("- ")


def proposals_of(text: str) -> tuple[Proposal, ...]:
    """The open proposals the record's body lists"""
    return tuple(deserialized(d) for d in map(read_hidden, text.splitlines()) if d)


def decline_of(choice: str, until: str | None) -> tuple[ProposalId, Fingerprint | None] | None:
    """The proposal a decision note declines, with the fingerprint its `Until:` names (None: for good);
    None for a note that declines none"""
    declined = _DECLINE.match(choice)
    if declined is None:
        return None
    named = _UNTIL.fullmatch(until or "")
    same = named is not None and named.group(1) == declined.group(1)
    return ProposalId(declined.group(1)), Fingerprint(named.group(2)) if same and named else None
