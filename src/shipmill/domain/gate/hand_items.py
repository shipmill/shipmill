"""#4028: what the items the gate handed out are now, by the rows of the watch and triage's readings, which alone say
whose step an item is. A hand counts for an item only while an agent's row still names it as the hand does; its labels
say nothing here, since a question whose answer is in keeps its label and is the gate's again"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace

from shipmill.domain.gate.item_identity import hand_subject, item_key, subject_key, subjects, whole_number
from shipmill.domain.gate.listing import row_names
from shipmill.domain.gate.taken_again import Again, AgainOn
from shipmill.domain.gate.walk_order import LANDING
from shipmill.domain.gate.watch_row import ISSUES, WatchRow
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.state import WAITING
from shipmill.domain.items.triage_shown import TriageRow

WITH_PERSON = "PRS_PARKED WITH_PERSON"


@dataclass(frozen=True, slots=True)
class ItemsNow:
    """keys: the handed.json keys each open item has now, those of the rows the walk takes it under. yours: the items
    that wait on the maintainer. known: every item some read here placed"""

    keys: Mapping[int, frozenset[str]] = field(default_factory=dict)
    yours: frozenset[int] = frozenset()
    known: frozenset[int] = frozenset()

    def again(self, found: Mapping[str, Again]) -> dict[str, Again]:
        """found, when each hand is taken again, for the items as they are: one that waits on the maintainer waits for
        them, and a hand no row names its item by any more says nothing. An item no read here placed keeps its hand's"""
        kept = {}
        for key, again in found.items():
            subject = hand_subject(key)
            number = None if subject is None else subject[1]
            if number is None or number not in self.known or key in self.keys.get(number, ()):
                kept[key] = again
            elif number in self.yours:
                kept[key] = replace(again, on=AgainOn.MAINTAINER, at=None, held=None)
        return kept


def items_now(
    rows: Iterable[WatchRow], issues: Iterable[TriageRow], pulls: Collection[int], maintainers: Collection[int]
) -> ItemsNow:
    """maintainers: the open pull requests whose merge is the maintainer's by their labels, theirs only once a row parks
    them with a person (D-153)"""
    keys: dict[int, set[str]] = {}
    yours, known = set(), set(pulls)
    for issue in issues:
        if issue.closed:
            continue
        known.add(issue.number)
        if issue.holder == Holder.MAINTAINER.value:
            yours.add(issue.number)
        else:
            keys.setdefault(issue.number, set()).add(f"{ISSUES} {issue.state} #{issue.number}")
    for row in rows:
        if row.agent or row.state in LANDING:
            for number in subjects(row) or whole_number(row):
                keys.setdefault(number, set()).update((subject_key(row, number), item_key(row)))
            continue
        for number, (name, _) in row_names(row).items():
            theirs = name == WITH_PERSON and number in maintainers
            if theirs or WAITING.get(name) is Holder.MAINTAINER:
                yours.add(number)
    held = {number: frozenset(found) for number, found in keys.items()}
    return ItemsNow(held, frozenset(yours), frozenset(known | keys.keys() | yours))
