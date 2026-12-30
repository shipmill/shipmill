"""A pull request's own change to the decisions log, entry by entry, so two heads' changes compare the same whatever
main landed between them. A D-n renumbered since is a change like any other (spec 177 section 5). A log is read at
a commit by the reader handed in, as one file or as a file for each entry, and an entry reads the same in either"""

from collections.abc import Callable, Mapping

from shipmill.domain.gate.decision_log import HEADING, entry_number, log_files

type Read = Callable[[str], Mapping[str, str]]
"""Every file of the log at a commit, by its path: the single files there are and each entry's own"""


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


def whole(files: Mapping[str, str]) -> dict[str, str]:
    """Every entry of the log's files, by its id where a reader of the log finds it, else by its file too, as
    is what stands before a file's first entry. And the log's form"""
    found: dict[str, str] = {}
    for path, text in files.items():
        own = entry_number(path)
        for key, body in log_entries(text).items():
            placed = key == f"D-{own}" if own is not None else key != "" and path in log_files(files)
            if body:
                found[key if placed else f"{path} {key}"] = body
    if any(entry_number(path) for path in files):
        found["form"] = "a file for each entry"
    return found


def log_change(read: Read, merge_base: str, sha: str) -> dict[str, tuple[str | None, str | None]]:
    """The pull request's own change to the decisions log at a head, by entry: each entry it adds,
    edits, or removes, before and after"""
    before, after = whole(read(merge_base)), whole(read(sha))
    return {k: (before.get(k), after.get(k)) for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
