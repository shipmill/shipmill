"""What a hand of `handed.json` says of the items a walk meets (specs 061, 089, 092, 137 and 168): which it
takes, which read idle, which it stops holding, and the hands a launch adds. `gate_records.Handed` holds the
hands; these are the rules that read them beside the watch's rows and the change check's answer. Lifted from
`walk.py` (spec 173, slice 14)"""

import datetime as dt
from collections.abc import Collection, Iterable, Mapping, Sequence

from shipmill.domain.gate.change_check import Changes, Marker, Pull
from shipmill.domain.gate.gate_records import End, Hand, Handed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import item_key, subject_key, subjects
from shipmill.domain.gate.walk_records import CURSOR_OVERLAP
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.grammar import SUBJECT_KEY
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.listing import Listed

FINISHED = frozenset({Rollup.SUCCESS, Rollup.FAILURE, Rollup.ERROR})  # spec 137: a head's rollup once its checks ended


def taken_by(handed: Handed, item: WatchRow, now: dt.datetime, retry: dt.timedelta) -> Hand | None:
    """The hand of an item handed within retry with the same fingerprint, or None"""
    hand = handed.hands.get(item_key(item))
    return hand if hand is not None and hand.within(now, retry) else None


def still_found(handed: Handed, rows: Iterable[WatchRow]) -> Handed:
    """The hands of items a walk that read every tier still found (#926): one gone, as a
    pull request whose needs-decision question waits, loses its hand, so when it returns
    with the same fingerprint, the answer in, it is handed on the next tick; a subject the
    walk no longer finds, closed or out of its triage state, loses its own (spec 061)"""
    keys = set()
    for row in rows:
        keys.add(item_key(row))
        keys.update(subject_key(row, n) for n in subjects(row) or ())
    return Handed({k: h for k, h in handed.hands.items() if k in keys})


def unasked(handed: Handed, session: GateSession, pulls: Mapping[int, Pull]) -> Handed:
    """#1447: an ended session's hands of pull request subjects the change check reads
    labelled needs-decision and updated since the hand come off: it asked there, so the next
    walk meets the pull request as waiting, or, the answer already in, hands it at once
    instead of after retry_hours. So does the hand of one whose label came off since the
    hand: the question was answered while the session ran, and the answer's relay took the
    label off; the hand that follows is later than that, so it drops once. Every other hand
    stays as it is (D-87): one whose pull request nobody wrote on since the hand (a labelled
    one the session left untouched would otherwise be handed after every session), an idle
    one, another session's, an issue subject's, and an item's fingerprint"""

    def asked(key: str, hand: Hand) -> bool:
        if hand.session != session or hand.idle or SUBJECT_KEY.fullmatch(key) is None:
            return False
        pull = pulls.get(int(key.rsplit("#", 1)[1]))
        if pull is None:
            return False
        if pull.answered is not None and pull.answered >= hand.at:
            return True
        return pull.asked and not untouched(hand, pull.updated)

    return Handed({k: h for k, h in handed.hands.items() if not asked(k, h)})


def handing(
    handed: Handed,
    item: WatchRow,
    session: GateSession,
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
        return Handed({**handed.hands, key: Hand(session, now, errors=handed.errors(key))})
    found = pulls or {}
    new = {}
    for n in numbers:
        pull = found.get(n)
        key = subject_key(item, n)
        head = None if pull is None else pull.head
        new[key] = Hand(session, now, head, errors=handed.errors(key), wake=n in woke)
    return Handed({**handed.hands, **new})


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


def freed_issue(hand: Hand, listed: Listed | None) -> bool:
    """Spec 168 (S-168-4): an ISSUES subject's hand stops holding it, within retry_hours or past
    them, when every item it depends on (S-160-23: its blocked-by relations and waits-on pairs, the
    list read's blockers of it) closed, with the latest close after the hand's at, as spec 137
    ends a pull request's (released). One the list read doesn't name, with no blocker, with one
    still open, or whose last blocker closed at or before the hand stays held (S-168-5, S-061-3)"""
    if listed is None or not listed.blockers:
        return False
    closes = [b.closed_at for b in listed.blockers if b.closed and b.closed_at is not None]
    return len(closes) == len(listed.blockers) and max(closes) > hand.at


def untouched(hand: Hand, updated: dt.datetime) -> bool:
    """A subject's updatedAt earlier than its hand's at less CURSOR_OVERLAP: nobody wrote on it
    since the hand"""
    return updated < hand.at - CURSOR_OVERLAP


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


def past_subjects(items: Sequence[WatchRow], handed: Handed, now: dt.datetime, retry: dt.timedelta) -> list[int]:
    """The subjects, issues and pull requests, of a tier's items whose hands are past retry and
    could read idle (their session ended ok, or has no end), not taken whole: the ones whose
    waits-on marker the walk reads (spec 089)"""
    found = set()
    for item in items:
        if taken_by(handed, item, now, retry) is not None:
            continue
        for n in subjects(item) or ():
            hand = handed.hands.get(subject_key(item, n))
            if hand is not None and not hand.within(now, retry) and hand.ended in (None, End.OK):
                found.add(n)
    return sorted(found)


def past_issues(
    items: Sequence[WatchRow], changes: Changes, handed: Handed, now: dt.datetime, retry: dt.timedelta
) -> list[int]:
    """The issue subjects of a tier's items whose hands are past retry, not taken whole: the
    ones whose updatedAt the walk reads; a pull request's comes from the change check"""
    found = set()
    for item in items:
        if taken_by(handed, item, now, retry) is not None:
            continue
        for n in subjects(item) or ():
            hand = handed.hands.get(subject_key(item, n))
            if hand is not None and not hand.within(now, retry) and n not in changes.pulls:
                found.add(n)
    return sorted(found)
