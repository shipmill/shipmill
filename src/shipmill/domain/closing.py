"""A closing keyword in a commit message or a pull request's title, read by one module (spec 169
section 5). D-79 gives it three readings, so there are three functions and no default:

- `commit_closes`: a commit message as GitHub closes by it, for the merge gate, which must see
  every issue a merge would close
- `line_closes`: a commit message's keyword at the start of a line, for `state triage` and
  `script shipped`, where a keyword quoted mid-line names no fix (#416)
- `title_closes`: a pull request's title, a keyword anywhere outside code (#987, D-96)

Each takes any text, an outsider's included, and never raises: a number of more than 18 digits
names nothing, and neither does `#0`. A number's leading zeros are dropped, as before (`#09` is 9).
A pull request's body has no reading here: GitHub's closing references give it (spec 160)"""

import re
from dataclasses import dataclass

from shipmill.domain.grammar import NUMBER

_KEYWORD = r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?\s+"
# An issue's number, 18 ASCII digits at most with its leading zeros, whole and not zero
_NUMBER = rf"(?=[0-9]{{1,18}}\b)0*(?a:{NUMBER})\b"
_REPO = r"[\w.-]+/[\w.-]+"
_ANYWHERE = re.compile(
    rf"{_KEYWORD}(?:(?P<repo>{_REPO})?#(?P<number>{_NUMBER})"
    rf"|https://github\.com/(?P<url_repo>{_REPO})/issues/(?P<url_number>{_NUMBER}))",
    re.IGNORECASE,
)
# The indent stops at the line's end: `\s*` there would read a run of blank lines once per line
_LINE_START = re.compile(rf"^[^\S\n]*(?:[-*]\s*)?{_KEYWORD}#(?P<number>{_NUMBER})", re.IGNORECASE | re.MULTILINE)
_IN_TITLE = re.compile(rf"{_KEYWORD}#(?P<number>{_NUMBER})", re.IGNORECASE)
_CODE_SPAN = re.compile(r"`+[^`]*`+")


@dataclass(frozen=True, slots=True)
class Closes:
    """An issue a commit message closes: its number, and the owner/name written before it, as
    written, None for a plain `#N`"""

    repo: str | None
    number: int


def commit_closes(message: str) -> tuple[Closes, ...]:
    """Each issue the message's keywords name, in order and as often as named, as GitHub closes by
    them once the commit is on the default branch (D-79, #988): a keyword as a whole word in any
    case, an optional colon, whitespace, then `#N`, `owner/name#N` or an issue's URL (#993),
    anywhere, in backticks and in a fence too. A pull request's URL names nothing"""
    return tuple(
        Closes(found["repo"] or found["url_repo"], int(found["number"] or found["url_number"]))
        for found in _ANYWHERE.finditer(message)
    )


def line_closes(message: str) -> frozenset[int]:
    """The issues the message's keywords name at the start of a line, after a list bullet or none,
    as `#N` alone (#416)"""
    return frozenset(int(found["number"]) for found in _LINE_START.finditer(message))


def title_closes(title: str) -> frozenset[int]:
    """The issues a pull request's title names, its code spans left out, as `#N` alone: the
    subject of the squash commit it becomes, which closes them once merged (D-96, #987)"""
    return frozenset(int(found["number"]) for found in _IN_TITLE.finditer(_CODE_SPAN.sub("", title)))
