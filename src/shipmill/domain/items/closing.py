"""A closing keyword in a commit message or a pull request's title, read by one module (spec 169
section 5). D-79 gives it three readings and D-227 a fourth, so there are four functions and no default:

- `commit_closes`: a commit message as GitHub closes by it, for the merge gate, which must see
  every issue a merge would close
- `line_closes`: a commit message's keyword at the start of a line, for `state triage` and
  `script shipped`, where a keyword quoted mid-line names no fix (#416)
- `title_closes`: a pull request's title, a keyword anywhere outside code (#987, D-96)
- `body_closes`: a pull request's body before it is sent, for the credit of who decided it (spec 171)

Each takes any text, an outsider's included, and never raises: a number of more than 18 digits
names nothing, and neither does `#0`. A number's leading zeros are dropped (`#09` is 9), save by
`body_closes`, where such a number names nothing. Once a pull request is open its body has no reading
here: GitHub's closing references give it (spec 160).

`named_issues` puts the last two together for a release: the issues its commits and their merged pull
requests close (spec 021, D-25)"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.domain.grammar import NUMBER
from shipmill.domain.reference import ItemRef

_WORD = r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?"
_KEYWORD = rf"{_WORD}\s+"
# An issue's number, 18 ASCII digits at most with its leading zeros, whole and not zero
_NUMBER = rf"(?=[0-9]{{1,18}}\b)0*(?a:{NUMBER})\b"
_REPO = r"[\w.-]+/[\w.-]+"
_OWNED = r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+"  # a repo as `body_closes` reads it
_ANYWHERE = re.compile(
    rf"{_KEYWORD}(?:(?P<repo>{_REPO})?#(?P<number>{_NUMBER})"
    rf"|https://github\.com/(?P<url_repo>{_REPO})/issues/(?P<url_number>{_NUMBER}))",
    re.IGNORECASE,
)
# The indent stops at the line's end: `\s*` there would read a run of blank lines once per line
_LINE_START = re.compile(rf"^[^\S\n]*(?:[-*]\s*)?{_KEYWORD}#(?P<number>{_NUMBER})", re.IGNORECASE | re.MULTILINE)
_IN_TITLE = re.compile(rf"{_KEYWORD}#(?P<number>{_NUMBER})", re.IGNORECASE)
_IN_BODY = re.compile(
    rf"^\s*(?:[-*]\s*)?{_WORD}[ \t]+"
    rf"(?:(?P<repo>{_OWNED})?#|https://github\.com/(?P<url>{_OWNED})/issues/)(?P<number>(?a:{NUMBER}))\b",
    re.IGNORECASE,
)
_CODE_SPAN = re.compile(r"`+[^`]*`+")
_FENCE = re.compile(r"^[ \t]*(?:```|~~~)")


def commit_closes(message: str, home: str) -> tuple[ItemRef, ...]:
    """Each issue the message's keywords name, in order and as often as named, as GitHub closes by
    them once the commit is on the default branch (D-79, #988): a keyword as a whole word in any
    case, an optional colon, whitespace, then `#N`, `owner/name#N` or an issue's URL (#993),
    anywhere, in backticks and in a fence too. A plain `#N` is an issue of `home`, the commit's
    repo. A pull request's URL names nothing"""
    return tuple(
        ItemRef(found["repo"] or found["url_repo"] or home, int(found["number"] or found["url_number"]))
        for found in _ANYWHERE.finditer(message)
    )


def closing_words(text: str, home: str, number: int) -> str | None:
    """The words with which a text closes issue number of home, as written (`close #12`), to name in a
    refusal; None when no keyword of it does. They decide nothing: what closes is read by the others"""
    for found in _ANYWHERE.finditer(text):
        repo = found["repo"] or found["url_repo"] or home
        if repo.lower() == home.lower() and int(found["number"] or found["url_number"]) == number:
            return " ".join(found[0].split())
    return None


def line_closes(message: str) -> frozenset[int]:
    """The issues the message's keywords name at the start of a line, after a list bullet or none,
    as `#N` alone (#416)"""
    return frozenset(int(found["number"]) for found in _LINE_START.finditer(message))


def title_closes(title: str) -> frozenset[int]:
    """The issues a pull request's title names, its code spans left out, as `#N` alone: the
    subject of the squash commit it becomes, which closes them once merged (D-96, #987)"""
    return frozenset(int(found["number"]) for found in _IN_TITLE.finditer(_CODE_SPAN.sub("", title)))


def body_closes(body: str, home: str) -> tuple[ItemRef, ...]:
    """The issues a pull request's body names before it is sent, when GitHub links none of them yet,
    each once, in order: a keyword at the start of a line, after a list bullet or none, outside a
    fence and code, then `#N`, `owner/name#N` or an issue's URL (D-227, #416). A plain `#N` is an
    issue of `home`"""
    found: dict[ItemRef, None] = {}
    fenced = False
    for line in body.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and (named := _IN_BODY.match(_CODE_SPAN.sub("", line))) is not None:
            found[ItemRef(named["repo"] or named["url"] or home, int(named["number"]))] = None
    return tuple(found)


@dataclass(frozen=True, slots=True)
class Commit:
    """A commit and its whole message"""

    sha: str
    message: str


def pull_closes(repo: str, pull: Mapping[str, Any]) -> frozenset[int]:
    """The issues a merged pull request closes: GitHub's links in the repo, or a closing keyword in the
    title, the squash commit's subject (D-96); a body's keyword only as GitHub links it (spec 160)"""
    linked = {
        int(node["number"])
        for node in pull["closingIssuesReferences"]["nodes"]
        if node["repository"]["nameWithOwner"].lower() == repo.lower()
    }
    return title_closes(pull.get("title") or "") | linked


def named_issues(
    repo: str, commits: Sequence[Commit], pulls: Mapping[str, Sequence[Mapping[str, Any]]]
) -> dict[int, tuple[str, ...]]:
    """Each issue the commits close, by a keyword at the start of a message's line or by a merged pull
    request a commit belongs to, with where it was named: "abc1234" and "PR #12", sorted. pulls gives
    each commit's pull requests"""
    issues: dict[int, set[str]] = {}
    seen: set[int] = set()
    for commit in commits:
        for number in line_closes(commit.message):
            issues.setdefault(number, set()).add(commit.sha[:7])
        for pull in pulls[commit.sha]:
            own = int(pull["number"])
            if own in seen or not pull.get("mergedAt"):
                continue
            seen.add(own)
            for number in pull_closes(repo, pull):
                issues.setdefault(number, set()).add(f"PR #{own}")
    return {number: tuple(sorted(issues[number])) for number in sorted(issues)}
