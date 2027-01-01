"""#4028: what the items the gate handed out are now, by the rows of the watch and triage's readings, which alone say
whose step an item is. A hand counts for an item only while an agent's row still names it as the hand does; its labels
say nothing here, since a question whose answer is in keeps its label and is the gate's again"""

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field

from shipmill.domain.gate.item_identity import hand_subject, item_key, subject_key, subjects, whole_number
from shipmill.domain.gate.listing import row_names
from shipmill.domain.gate.taken_again import Again, AgainOn
from shipmill.domain.gate.walk_order import LANDING
from shipmill.domain.gate.watch_row import ISSUES, WatchRow
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.state import WAITING
from shipmill.domain.items.triage_shown import TriageRow


def maintainers_merge(labelled: bool, who: str, maintainers: Collection[str]) -> bool:
    """D-153: whether a pull request the watch parks with the logins of who is the maintainer's to merge: labelled as
    theirs (role:maintainer or human) and assigned one of maintainers. Anyone else's waits on that person"""
    mine = {m.removeprefix("@").casefold() for m in maintainers}
    return labelled and any(w.removeprefix("@").casefold() in mine for w in who.split())


@dataclass(frozen=True, slots=True)
class ItemsNow:
    """keys: the handed.json keys each open item has now, those of the rows the walk takes it under. waits: the items
    that wait on the maintainer, or on the person a row parks them with. known: every item some read here placed"""

    keys: Mapping[int, frozenset[str]] = field(default_factory=dict)
    waits: Mapping[int, Again] = field(default_factory=dict)
    known: frozenset[int] = frozenset()

    def again(self, found: Mapping[str, Again]) -> dict[str, Again]:
        """found, when each hand is taken again, for the items as they are: one that waits on a person waits for
        them, and a hand no row names its item by any more says nothing. An item no read here placed keeps its hand's"""
        kept = {}
        for key, again in found.items():
            subject = hand_subject(key)
            number = None if subject is None else subject[1]
            if number is not None and number in self.waits:
                kept[key] = self.waits[number]
            elif number is None or number not in self.known or key in self.keys.get(number, ()):
                kept[key] = again
        return kept


def items_now(
    rows: Iterable[WatchRow],
    issues: Iterable[TriageRow],
    pulls: Mapping[int, bool],
    maintainers: Callable[[], Collection[str]],
) -> ItemsNow:
    """pulls: the open pull requests, each with whether it is labelled as the maintainer's. maintainers: their logins,
    asked only for a labelled one that a row parks with a person (D-153)"""
    keys: dict[int, set[str]] = {}
    waits: dict[int, Again] = {}
    known, yours, triaged = set(pulls), Again(AgainOn.MAINTAINER), set()
    for issue in issues:
        if issue.closed:
            continue
        triaged.add(issue.number)
        if issue.holder == Holder.MAINTAINER.value:
            waits[issue.number] = yours
        else:
            keys.setdefault(issue.number, set()).add(f"{ISSUES} {issue.state} #{issue.number}")
    for row in rows:
        if row.agent or row.state in LANDING:
            for number in subjects(row) or whole_number(row):
                keys.setdefault(number, set()).update((subject_key(row, number), item_key(row)))
            continue
        for number, logins in row.people:
            who, labelled = " ".join(logins), pulls.get(number, False)
            mine = labelled and maintainers_merge(labelled, who, maintainers())
            waits.setdefault(number, yours if mine else Again(AgainOn.PERSON, who=who or "a person"))
        for number, (name, _) in row_names(row).items():
            if WAITING.get(name) is Holder.MAINTAINER and number not in triaged:  # its reading says an issue's
                waits[number] = yours
    held = {number: frozenset(found) for number, found in keys.items()}
    return ItemsNow(held, waits, frozenset(known | triaged | keys.keys() | waits.keys()))
