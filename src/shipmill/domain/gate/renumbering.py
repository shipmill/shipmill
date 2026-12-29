"""The decisions a pull request adds to the log, and the D-n ids a rebase moved (D-49), so two heads'
changes compare the same when only an id differs. A log is read at a commit by the reader handed in, as one file or
as a file for each entry (spec 177), and an entry reads the same in either"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from shipmill.domain.gate.decision_log import CITED, HEADING, entry_number, log_files, parse

type Read = Callable[[str], Mapping[str, str]]
"""Every file of the log at a commit, by its path: the single files there are and each entry's own"""


@dataclass(frozen=True, slots=True)
class LoggedDecision:
    """A decision as the log states it: its title and its entry's lines, the heading's included"""

    title: str
    text: str


def log_entries(text: str) -> dict[str, str]:
    """A decisions log by entry: each `## D-n: <title>` heading's D-n to its lines, the heading's
    included, and "" to the lines before the first; blank lines at either end of one dropped"""
    found: dict[str, list[str]] = {"": []}
    key = ""
    for line in text.splitlines():
        heading = HEADING.match(line)
        if heading is not None:
            key = f"D-{int(heading.group(1))}"
            found.setdefault(key, [])  # an id twice reads as one entry of both: a change all the same
        found[key].append(line.rstrip())
    return {k: "\n".join(lines).strip("\n") for k, lines in found.items()}


def renumbered(text: str, moved: Mapping[int, int]) -> str:
    """text with each D-n moved names written as the D-n it moved to, in one pass; any other id
    stays as written (a zero-padded D-01 too)"""
    return CITED.sub(lambda m: f"D-{moved[int(m.group(1))]}" if int(m.group(1)) in moved else m.group(0), text)


def whole(files: Mapping[str, str], moved: Mapping[int, int]) -> dict[str, str]:
    """Every entry of the log's files, the D-n ids moved renumbered: by its id where a reader of the log finds it,
    else by its file too, as is what stands before a file's first entry. And the log's form"""
    found: dict[str, str] = {}
    for path, text in ((renumbered(path, moved), renumbered(text, moved)) for path, text in files.items()):
        own = entry_number(path)
        for key, body in log_entries(text).items():
            placed = key == f"D-{own}" if own is not None else key != "" and path in log_files(files)
            if body:
                found[key if placed else f"{path} {key}"] = body
    if any(entry_number(path) for path in files):
        found["form"] = "a file for each entry"
    return found


def log_change(
    read: Read, merge_base: str, sha: str, moved: Mapping[int, int]
) -> dict[str, tuple[str | None, str | None]]:
    """The pull request's own change to the decisions log at a head, by entry: each entry it adds,
    edits, or removes, before and after, its text at the head with the D-n ids moved renumbered"""
    before, after = whole(read(merge_base), {}), whole(read(sha), moved)
    return {k: (before.get(k), after.get(k)) for k in before.keys() | after.keys() if before.get(k) != after.get(k)}


def claimed(base: str, head: str, read: Read) -> dict[int, LoggedDecision]:
    """The decisions the log has at head and not at base: the ones a pull request claims, base its
    merge-base, or the ones that landed between two commits of main"""
    before, after = _logged(read(base)), _logged(read(head))
    return {number: decision for number, decision in after.items() if number not in before}


def _logged(files: Mapping[str, str]) -> dict[int, LoggedDecision]:
    """The log's decisions by number"""
    found: dict[int, LoggedDecision] = {}
    for path in log_files(files):
        entries = log_entries(files[path])
        found |= {e.number: LoggedDecision(e.title, entries[f"D-{e.number}"]) for e in parse(files[path])[0]}
    return found


def renumbering(
    answered: Mapping[int, LoggedDecision],
    now: Mapping[int, LoggedDecision],
    landed: Mapping[int, LoggedDecision],
) -> dict[int, int]:
    """Each D-n the pull request claimed at the answer, to the number the same decision has now, when
    it changed: the one it claims now under the same title, one of a kind on both sides, or, when it
    claims none, the one main landed since with the same title and text, as the base of a stack does
    (#3143)"""
    moved: dict[int, int] = {}
    mains: set[int] = set()
    for number, decision in answered.items():
        then = _titled(answered, decision.title)
        later = _titled(now, decision.title)
        if not later:
            later = _titled(landed, decision.title)
            mains.add(number)
        if len(then) == len(later) == 1 and later[0] != number:
            moved[number] = later[0]
    while changed := [n for n in mains & moved.keys() if renumbered(answered[n].text, moved) != landed[moved[n]].text]:
        for number in changed:  # main landed it with other words: another decision than the answered one
            del moved[number]
    return moved


def _titled(decisions: Mapping[int, LoggedDecision], title: str) -> list[int]:
    return [number for number, decision in decisions.items() if decision.title == title]


def moved_ids(read: Read, answered_base: str, answered: str, head_base: str, head: str) -> dict[int, int]:
    """renumbering between two heads of a pull request, each read against its own merge-base"""
    then = claimed(answered_base, answered, read)
    if not then:
        return {}
    return renumbering(then, claimed(head_base, head, read), claimed(answered_base, head_base, read))
