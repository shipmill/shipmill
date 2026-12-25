"""The decisions a pull request adds to the log, and the D-n ids a rebase moved (D-49), so two heads'
changes compare the same when only an id differs. A log is read at a commit by the reader handed in"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from shipmill.domain.gate.decision_log import CITED, HEADING, LOGS

type Read = Callable[[str, str], str | None]
"""A file's text at a commit, by the commit and the path; None when the commit hasn't it"""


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


def log_change(
    read: Read, merge_base: str, sha: str, log: str, moved: Mapping[int, int]
) -> dict[str, tuple[str | None, str | None]]:
    """The pull request's own change to a decisions log at a head, by entry: each entry it adds,
    edits, or removes, before and after, its text at the head with the D-n ids moved renumbered"""
    before = log_entries(read(merge_base, log) or "")
    after = log_entries(renumbered(read(sha, log) or "", moved))
    return {k: (before.get(k), after.get(k)) for k in before.keys() | after.keys() if before.get(k) != after.get(k)}


def claimed(base: str, head: str, read: Read) -> dict[int, LoggedDecision]:
    """The decisions the log has at head and not at base: the ones a pull request claims, base its
    merge-base, or the ones that landed between two commits of main"""
    for log in LOGS:
        text = read(head, log)
        if text is None:
            continue
        before = {m.group(1) for m in map(HEADING.match, (read(base, log) or "").splitlines()) if m}
        entries = log_entries(text)
        added = (m for m in map(HEADING.match, text.splitlines()) if m and m.group(1) not in before)
        return {int(m[1]): LoggedDecision(m[2].strip(), entries[f"D-{int(m[1])}"]) for m in added}
    return {}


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
