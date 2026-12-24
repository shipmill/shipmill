"""The weekly retro's rule proposals (spec 077): an issue that is one, read by its opening
`rule-proposal` pair, whose one reader this module is (spec 160 part 3d; `pool_marks` imports it back
beside the pool review's kinds), and the check a proposal's body passes before it is filed: its pair,
its Rule, Raised in and Place, and for a place other than prose the check's Enforced by, Shown failing
and On the default branch sections"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain import agent_marker, codec, grammar
from shipmill.domain.errors import ShipmillError
from shipmill.domain.measured import Node
from shipmill.domain.thread_answers import trusted

KIND = "rule-proposal"
# The pair holds no item ref, so no repo shows in it; the codec asks for one all the same
_REPO = "shipmill/shipmill"
_PLACE = codec.MARKS[KIND].key("place")
if _PLACE is None:
    raise ShipmillError(f"codec.MARKS gives {KIND} no place key")
PLACES = _PLACE.words  # lint, type, import, test, prose: where a rule goes (D15)


@dataclass(frozen=True, slots=True)
class RuleProposal:
    """What a rule proposal's opening pair says: the pull requests its finding was raised on, in
    the order named, and the place its rule goes, one of the registry's words"""

    pulls: tuple[int, ...]
    place: str

    def __post_init__(self) -> None:
        if not self.pulls or any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in self.pulls):
            raise ShipmillError(f"a rule proposal names pull requests by number, got {self.pulls!r}")
        if self.place not in PLACES:
            raise ShipmillError(f"a rule proposal's place is one of {', '.join(PLACES)}, got {self.place!r}")


def _first(body: str) -> codec.Marker | codec.Malformed | None:
    found = codec.opening(body, _REPO)
    return found[0] if found else None


def _rule(marker: codec.Marker) -> RuleProposal:
    pulls = marker.values["pulls"]
    numbers = tuple(n for n in pulls if isinstance(n, int)) if isinstance(pulls, tuple) else ()
    if not isinstance(pulls, tuple) or len(numbers) != len(pulls):
        raise ShipmillError(f"{KIND}'s key pulls holds no numbers: {pulls!r}")
    place = marker.values["place"]
    if not isinstance(place, codec.Token):
        raise ShipmillError(f"{KIND}'s key place holds no token: {place!r}")
    return RuleProposal(numbers, place.text)


def rule_proposal(body: str) -> RuleProposal | None:
    """The rule proposal an issue's body is, its body opening with the `rule-proposal` pair; None
    for none"""
    first = _first(body)
    return _rule(first) if isinstance(first, codec.Marker) and first.kind == KIND else None


def proposal_file(text: str) -> RuleProposal | codec.Malformed | None:
    """A rule proposal's body file as it will read once filed, marked as `shipmill gh` marks it:
    its proposal, the malformed pair it opens with, or None when it opens with no
    `rule-proposal` pair"""
    first = _first(agent_marker.marked(text))
    if isinstance(first, codec.Malformed):
        return first
    return None if first is None or first.kind != KIND else _rule(first)


RULE_LIMIT = 200
OUTPUT_LINES = 30
DECLINED = frozenset({"not_planned", "duplicate"})  # GitHub files "duplicate" under not planned


class State(StrEnum):
    """Where a rule proposal stands: open, accepted (closed as completed) or declined (closed as not
    planned)"""

    OPEN = "open"
    ACCEPTED = "accepted"
    DECLINED = "declined"


@dataclass(frozen=True, slots=True)
class Proposed:
    """A rule proposal: its issue, the pull requests and the place its pair names, and its state"""

    number: int
    title: str
    url: str
    pulls: tuple[int, ...]
    place: str
    state: State


def rest_author(record: Node) -> Node:
    """A REST record's author and association as `trusted` reads a GraphQL comment's: an App's login
    without its "[bot]" suffix, typed Bot; no author when the login can't be read"""
    user = record.get("user") or {}
    login = str(user.get("login") or "")
    bot = user.get("type") == "Bot"
    author = {"__typename": "Bot" if bot else "User", "login": login.removesuffix("[bot]") if bot else login}
    return {"author": author if login else None, "authorAssociation": record.get("author_association")}


def state_of(issue: Node) -> State:
    if issue["state"] == "open":
        return State.OPEN
    return State.DECLINED if issue.get("state_reason") in DECLINED else State.ACCEPTED


def proposed(issue: Node, bots: frozenset[str]) -> Proposed | None:
    """The rule proposal a REST issue is: an issue, not a pull request, by a --bot login or a trusted
    person, whose body opens with the `rule-proposal` pair; None for any other. A proposal in a legacy
    spelling is unread, so one may be filed again (D3)"""
    if "pull_request" in issue or not issue.get("user") or not trusted(rest_author(issue), bots):
        return None
    mark = rule_proposal(str(issue.get("body") or ""))
    if mark is None:
        return None
    url = str(issue.get("html_url") or "")
    return Proposed(int(issue["number"]), str(issue["title"]), url, tuple(mark.pulls), mark.place, state_of(issue))


def labels_of(issue: Node) -> frozenset[str]:
    return frozenset(str(label["name"]) for label in issue.get("labels", []))


# -- the body's check -------------------------------------------------------------------------------


class Twice(Exception):
    """A body names one section twice"""


def closes(line: str, fence: str) -> bool:
    """The line closes a block its opening fence opened: the fence's character, at least as many"""
    found = grammar.BODY_FENCE.match(line)
    return (
        found is not None
        and line.strip() == found.group(1)
        and found.group(1)[0] == fence[0]
        and len(found.group(1)) >= len(fence)
    )


def body_sections(lines: Sequence[str]) -> dict[str, list[str]]:
    """A body's `## <name>` sections, each its lines up to the next level 1 or 2 heading; a heading
    inside a fenced block is the block's text. A section named twice raises `Twice`"""
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    fence: str | None = None
    for line in lines:
        opened = grammar.BODY_FENCE.match(line)
        if fence is None and opened:
            fence = opened.group(1)
        elif fence is not None and closes(line, fence):
            fence = None
        elif fence is None and grammar.ENDS_SECTION.match(line):
            heading = grammar.SECTION_HEADING.match(line)
            current = None
            if heading:
                name = heading.group(1)
                if name in sections:
                    raise Twice(f"the {name} section appears twice; keep one")
                current = sections[name] = []
            continue
        if current is not None:
            current.append(line)
    return sections


def fenced_blocks(lines: Sequence[str]) -> list[list[str]]:
    """The fenced blocks of a section, each its lines between the fences; an unclosed fence is no
    block"""
    blocks: list[list[str]] = []
    inside: list[str] | None = None
    fence = ""
    for line in lines:
        if inside is None:
            opened = grammar.BODY_FENCE.match(line)
            if opened:
                inside, fence = [], opened.group(1)
        elif closes(line, fence):
            blocks.append(inside)
            inside = None
        else:
            inside.append(line)
    return blocks


def text_of(lines: Sequence[str]) -> str:
    return "\n".join(lines).strip()


def fault(body: str, render: str) -> str | None:
    """The first fault of a rule proposal's body as spec 077 writes it, or None; render is the command
    that prints the pair"""
    mark = proposal_file(body)  # read as it will be once filed, marked (D-62)
    if isinstance(mark, codec.Malformed):
        return f"its rule-proposal pair is malformed ({mark.why}); write the pair {render} prints"
    if mark is None:
        return f"the body doesn't open with the rule-proposal pair {render} prints"
    pulls = list(mark.pulls)
    if len(set(pulls)) < 2:
        return "the pair names one distinct pull request; a recurring finding spans at least two"
    try:
        sections = body_sections(codec.past_opening(body).splitlines())
    except Twice as twice:
        return str(twice)
    return _sections_fault(sections, pulls, mark.place)


def _sections_fault(sections: dict[str, list[str]], pulls: list[int], place: str) -> str | None:
    for name in ("Rule", "Raised in", "Place"):
        if not text_of(sections.get(name, [])):
            return f"the {name} section is missing or empty"
    rule = text_of(sections["Rule"])
    if "\n" in rule:
        return "the Rule is more than one line; write it as one sentence on one line"
    if len(rule) > RULE_LIMIT:
        return f"the Rule is {len(rule)} characters; it is at most {RULE_LIMIT}"
    raised = {int(m.group(1)) for line in sections["Raised in"] if (m := grammar.RAISED_LINE.match(line))}
    missing = [n for n in dict.fromkeys(pulls) if n not in raised]
    if missing:
        return f"Raised in has no `- #{missing[0]}` line for a pull request the pair names"
    if place == "prose":
        if not text_of(sections.get("Why prose", [])):
            return "a prose proposal needs a non-empty Why prose section"
        return None
    if not fenced_blocks(sections.get("Enforced by", [])):
        return "Enforced by has no fenced block holding the check"
    return _shown_fault(sections)


def _shown_fault(sections: dict[str, list[str]]) -> str | None:
    shown = sections.get("Shown failing", [])
    if not any(grammar.COMMAND_LINE.match(line) for line in shown):
        return "Shown failing has no `Command:` line"
    if not any(grammar.HEAD_LINE.match(line) for line in shown):
        return "Shown failing has no `Head:` line holding a full 40-character SHA"
    exits = [int(m.group(1)) for line in shown if (m := grammar.EXIT_LINE.match(line))]
    if not exits or exits[0] == 0:
        return "Shown failing has no `Exit:` line holding a non-zero exit code"
    blocks = fenced_blocks(shown)
    output = text_of(blocks[0]).splitlines() if blocks else []
    if not output:
        return "Shown failing has no fenced output of the failing check"
    if len(output) > OUTPUT_LINES:
        return f"Shown failing's output is {len(output)} lines; keep at most {OUTPUT_LINES}"
    if not text_of(sections.get("On the default branch", [])):
        return "the On the default branch section is missing or empty"
    return None


def title(body: str) -> str:
    """The title a well-formed proposal is filed under: `Rule: <the rule>`"""
    return f"Rule: {text_of(body_sections(codec.past_opening(body).splitlines())['Rule'])}"
