"""What an item of the gate's walk is known by (spec 046, spec 061): its fingerprint and key, the
issues and pull requests it names, each one's key in handed.json, the pull requests it stacks on,
the item cut to some of its subjects, and one of its issues as the start predicate reads it. Lifted
from `walk.py` and `findings.py`. Every number is one the gate parsed (D-16).
"""

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import replace

from shipmill.domain.gate.start import Candidate
from shipmill.domain.gate.start_record import Start
from shipmill.domain.gate.watch_row import AGENT_DRAFT, ISSUES, LAND_DUE, PRS_OPEN, WatchRow
from shipmill.domain.grammar import HOME_REF, NAMED_NUMBER, SUBJECT_KEY


def fingerprint(work: Iterable[WatchRow]) -> str:
    """A finding's heads join its line only when it has some (#546), so a row without them
    hashes as it did before"""
    lines = sorted(f"{f.state}\x00{f.subject}\x00{f.detail}{heads_part(f.heads)}" for f in work)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]


def heads_part(heads: tuple[tuple[int, str], ...]) -> str:
    return "".join(f"\x00#{number}={sha}" for number, sha in heads)


AGEING = frozenset({"INCIDENT_OPEN"})  # a detail that names how long it has been open, so changes every tick


def item_key(item: WatchRow) -> str:
    """The fingerprint handed.json and gate.json keep for an item (S-046-13): its own, less a
    detail that only ages, so an incident open 2 h is the item that was open 1 h"""
    return fingerprint([replace(item, detail="") if item.state in AGEING else item])


SUBJECTED = frozenset({PRS_OPEN, AGENT_DRAFT, "VETOED"})  # with each ISSUES row of a triage state


def subjects(item: WatchRow) -> tuple[int, ...] | None:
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
    found = [HOME_REF.fullmatch(w) for w in words]
    if not words or not all(found):
        return None
    return tuple(dict.fromkeys(int(m.group(1)) for m in found if m is not None))


def landing_number(item: WatchRow) -> int | None:
    """The pull request a LAND_DUE row names by its subject, `#N` (spec 056), None for any other
    row: a whole item, handed by its fingerprint so one queued again is handed again, but one a
    live session or another holder's claim holds as it holds a PRS_OPEN row's subject (#3383)"""
    own = NAMED_NUMBER.fullmatch(item.subject) if item.state == LAND_DUE else None
    return None if own is None else int(own[1])


def whole_number(item: WatchRow) -> tuple[int, ...]:
    """S-141-2: the open item a whole item (one subjects() splits into none) names, when its
    subject is `#N`, such as LAND_DUE's or INCIDENT_OPEN's; none otherwise"""
    own = NAMED_NUMBER.fullmatch(item.subject)
    return () if own is None else (int(own[1]),)


def claimable(item: WatchRow) -> tuple[int, ...]:
    """The issues and pull requests a launch of the item claims (S-102-8): its subjects, or the
    pull request a LAND_DUE row names; none for any other whole item"""
    numbers = subjects(item)
    if numbers is not None:
        return numbers
    landing = landing_number(item)
    return () if landing is None else (landing,)


STACK_NOTE = ["stack", "on"]  # spec 130: an ISSUES row's ` stack on #P` note, after its subjects


def noted(words: list[str]) -> tuple[list[str], tuple[int, ...]]:
    """The words of an ISSUES row's detail after its triage state less the ` stack on #P` notes
    they end in (spec 130), and those notes' pull request numbers, in order"""
    found: list[int] = []
    while len(words) >= 4 and words[-3:-1] == STACK_NOTE and (m := HOME_REF.fullmatch(words[-1])) is not None:
        found.insert(0, int(m.group(1)))
        words = words[:-3]
    return words, tuple(found)


def stack_on(item: WatchRow) -> tuple[int, ...]:
    """Spec 130 (S-130-6): the pull requests a stack row's detail notes as `stack on #P`, digits
    the gate parsed (D-16); () for any other row"""
    if item.state != ISSUES or item.kind == ISSUES:
        return ()
    return noted(item.detail.split(" ")[1:])[1]


def subject_key(item: WatchRow, number: int) -> str:
    """A handed subject's key in handed.json: `ISSUES VERIFY_DUE #842`, `PRS_OPEN #12`"""
    return f"{item.kind} #{number}"


def cut(item: WatchRow, numbers: Sequence[int]) -> WatchRow:
    """The item cut to these of its subjects: its detail keeps only their `#N`, after an ISSUES
    row's triage state, a PRS_OPEN row only their heads, and its impact only theirs (spec 086)"""
    state = f"{item.detail.split(' ', 1)[0]} " if item.state == ISSUES else ""
    heads = tuple((n, sha) for n, sha in item.heads if n in numbers)
    impact = tuple((n, held) for n, held in item.impact if n in numbers)
    records = tuple((n, record) for n, record in item.start if n in numbers)
    return replace(item, detail=state + " ".join(f"#{n}" for n in numbers), heads=heads, impact=impact, start=records)


def candidate(item: WatchRow, number: int) -> Candidate:
    """Spec 130: one of a build row's issues, or of tier 6's BLOCKED candidates, as the start
    predicate reads it: its start record, or, on a build row without one, a record of no holds
    that reads unheld as the row's triage state"""
    record = item.started(number)
    if record is None:
        record = Start(item.kind.split(" ", 1)[1], ())
    return Candidate(number, record)


def hand_subject(key: str) -> tuple[str, int] | None:
    """A subject's hand key, `<kind> #<N>`, as its kind and number; None for an item's fingerprint"""
    if SUBJECT_KEY.fullmatch(key) is None:
        return None
    kind, _, number = key.rpartition(" #")
    return kind, int(number)
