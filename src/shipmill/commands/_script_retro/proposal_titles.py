"""A proposed issue's title against the repo's issues (D-10), as the weekly retro's `dedupe` reads it:
the open issue whose title matches, ignoring case, punctuation and spacing; else the newest issue
closed as not planned whose title matches, declined; else new. One closed as completed doesn't count"""

from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain import grammar
from shipmill.domain.errors import ShipmillError
from shipmill.domain.measures.measured import Node


@dataclass(frozen=True, slots=True)
class Verdict:
    """A proposed title: the open issue it matches and that issue's title, else the issue closed as not
    planned it matches, declined; both None for a new title"""

    title: str
    duplicate: int | None
    existing: str
    declined: int | None = None


def normal(title: str) -> str:
    """A title without case, punctuation, or extra spacing"""
    return " ".join(grammar.TITLE_NOISE.sub(" ", title.casefold()).split())


def check(titles: Sequence[str]) -> None:
    """Refuses an empty title, and two titles that read as one, which would both open"""
    proposed: dict[str, str] = {}
    for title in titles:
        key = normal(title)
        if not key:
            raise ShipmillError(f"an empty proposal title: {title!r}")
        if key in proposed:
            raise ShipmillError(f"two proposals share a title: {proposed[key]!r} and {title!r}")
        proposed[key] = title


def dedupe(titles: Sequence[str], issues: Sequence[Node], closed: Sequence[Node] = ()) -> list[Verdict]:
    """Each proposed title against the open issues, then the closed ones as not planned"""
    check(titles)
    open_titles = {normal(i["title"]): i for i in sorted(issues, key=lambda i: int(i["number"]))}
    not_planned = [i for i in closed if i["stateReason"] == "NOT_PLANNED"]
    declined_titles = {normal(i["title"]): i for i in sorted(not_planned, key=lambda i: int(i["number"]))}
    verdicts = []
    for title in titles:
        key = normal(title)
        match = open_titles.get(key)
        declined = declined_titles.get(key)
        if match:
            verdicts.append(Verdict(title, int(match["number"]), str(match["title"])))
        elif declined:
            verdicts.append(Verdict(title, None, "", int(declined["number"])))
        else:
            verdicts.append(Verdict(title, None, ""))
    return verdicts
