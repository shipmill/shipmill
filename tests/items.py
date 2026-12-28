"""Item bodies as shipmill files them, for tests (spec 160 part 3c): each opens with its `item`
pair, the prose lines under it for people (`Builds part of spec`, `Spec for #N`, `Serves:`, an
`## Evidence` section, a `## Check` section, `Repairs:`), and is marked as `shipmill gh` marks the
body it files, so a reader counts it (D-62). A body a command composes comes from that command's
composer where a test needs it; every other body follows the skills' templates, whose pair a
session gets from `shipmill marker render item` and files through `shipmill gh`"""

import re
from collections.abc import Sequence

from shipmill.domain.items import item_marks
from shipmill.domain.marks.agent_marker import marked

REPO = "o/r"
# how the skills' templates show an item pair a session prints with `shipmill marker render item`
TEMPLATE_PAIR = "{item pair: "
# an item an Evidence list links: #N, owner/name#N, or its github.com URL (an issue, a pull request
# or a discussion), as the request it groups
_LINKED = re.compile(
    r"https://github\.com/(?P<url>[\w.-]+/[\w.-]+)/(?:issues|pull|discussions)/(?P<n>\d+)"
    r"|(?<![\w/])(?P<repo>[\w.-]+/[\w.-]+)?#(?P<num>\d+)"
)


def linked(text: str) -> list[str]:
    """The items an Evidence list links, as an `evidence` key names them: #N, or owner/name#N for
    another repo's or a URL's, each once"""
    found: list[str] = []
    for m in _LINKED.finditer(text):
        ref = f"{m['url']}#{m['n']}" if m["url"] else f"{m['repo'] or ''}#{m['num']}"
        if ref not in found:
            found.append(ref)
    return found


def pair(
    *,
    builds: str | None = None,
    spec_for: str | None = None,
    serves: Sequence[str] = (),
    evidence: Sequence[str] = (),
    check: bool = False,
    repairs: str | None = None,
    part_of: str | None = None,
    depends: Sequence[str] = (),
    repo: str = REPO,
) -> str:
    """The visible line and the marker line of an item, through `item_marks.pair`"""
    keys: dict[str, object] = {}
    for name, one in (("builds", builds), ("spec_for", spec_for), ("repairs", repairs), ("part_of", part_of)):
        if one is not None:
            keys[name] = one
    for name, many in (("serves", list(serves)), ("evidence", list(evidence)), ("depends", list(depends))):
        if many:
            keys[name] = many
    if check:
        keys["check"] = True
    return item_marks.pair(repo, **keys)


def body(
    text: str = "",
    *,
    builds: str | None = None,
    spec_for: str | None = None,
    serves: Sequence[str] = (),
    evidence: Sequence[str] = (),
    check: bool = False,
    repairs: str | None = None,
    part_of: str | None = None,
    depends: Sequence[str] = (),
    repo: str = REPO,
) -> str:
    """A body shipmill files: its pair, then text, marked"""
    head = pair(
        builds=builds,
        spec_for=spec_for,
        serves=serves,
        evidence=evidence,
        check=check,
        repairs=repairs,
        part_of=part_of,
        depends=depends,
        repo=repo,
    )
    return marked(f"{head}\n{text}" if text else head)


def checked(check: str, rest: str = "") -> str:
    """A body shipmill files with a `## Check` section holding check, rest before it"""
    lead = f"{rest}\n\n" if rest else ""
    return body(f"{lead}## Check\n\n{check}\n", check=True)


def build(path: str, rest: str = "the acceptance criteria below.") -> str:
    """A build issue's body as `specs.py split` writes it: `item builds=`, then its first line"""
    number = path.split("/")[-1].split("-", 1)[0]
    return body(f"Builds part of spec S-{number}, `{path}`: {rest}", builds=path)


def spec_pull(issue: str, rest: str = "") -> str:
    """A spec pull request's body as `shipmill spec open` writes it: `item spec_for=`, then its
    `Spec for` line, rest after a blank line"""
    text = f"Spec for {issue}\n\n{rest}" if rest else f"Spec for {issue}"
    return body(text, spec_for=issue)


def repair(url: str, rest: str = "") -> str:
    """A pull request's body that repairs a failed run: `item repairs=`, then its `Repairs:` line"""
    text = f"Repairs: {url}\n\n{rest}" if rest else f"Repairs: {url}"
    return body(text, repairs=url)


def part(issue: str, rest: str = "") -> str:
    """A pull request's body that builds part of an issue, as `shipmill pr open --part-of` writes
    it: `item part_of=`, then rest (E1, spec 160)"""
    return body(rest, part_of=issue)


def opportunity(evidence: Sequence[str] = (), serves: Sequence[str] = (), rest: str = "") -> str:
    """An opportunity's body as product intake files it: `item serves= evidence=`, then its
    `Serves:` line and its `## Evidence` section"""
    lines = [f"Serves: {', '.join(serves)}", ""] if serves else []
    lines += ([rest, ""] if rest else []) + ["## Evidence", "", *(f"- {ref}" for ref in evidence)]
    return body("\n".join(lines), serves=serves, evidence=evidence)
