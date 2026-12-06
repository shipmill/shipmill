"""Spec 088 (#1473): what `shipmill status --item` says beside an item's conditions. The
holder's step, from the item's newest trusted hand-off comment; what waits on the item,
transitively and across repos, from chains.py show's walk (spec 017, the holds spec 086 counts)
and this repo's triage_state.py BLOCKED notes; and the issues its open pull requests close.
Every read here only reads (S-088-12)."""

import json
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from shipmill.errors import ReleaseError
from shipmill.gate import StateRunner, last_line, skills_dir
from shipmill.status import gh_read

HANDOFF_MARKER = "<!-- shipmill:handoff -->"  # triage_state.py's HANDOFF_MARKER
TRUSTED = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})  # triage_state.py's TRUSTED (D-16)
STEP_LIMIT = 200  # a step longer than this is cut, with an ellipsis
TITLE_LIMIT = 80  # S-104-7: a waiter's title longer than this is cut, with an ellipsis
CLOSING_LIMIT = 50  # the closing references read per pull request
REF = re.compile(r"(?P<repo>[\w.-]+/[\w.-]+)#(?P<number>[1-9]\d*)")
# S-104-1: a reference a text names, triage_state.py's DEPENDENCY: owner/name#N, an issue or
# pull request URL (its https://github.com/ optional), or a #N of the text's own repo
REFERENCE = re.compile(
    r"(?:(?:https://github\.com/)?(?P<owner>[\w.-]+)/(?P<name>[\w.-]+)(?:#|/issues/|/pull/)|(?<![\w/])#)(?P<num>\d+)\b"
)
# #2259: the mentions of a waiter that don't say the step needs it first (needed()): the references
# right after a body's `Part of`, one followed by `waits on` or `then takes ... up`, and a check's
REFERENCE_SHAPE = r"(?:(?:https://github\.com/)?[\w.-]+/[\w.-]+(?:#|/issues/|/pull/)|(?<![\w/])#)\d+\b"
PARENT_OF = re.compile(
    rf"(?:^|[.!?]\s+)[\s>*_`-]*part of:?\s+(?:{REFERENCE_SHAPE}(?:,\s*|\s+and\s+|\s+))*$", re.IGNORECASE | re.MULTILINE
)
WAITS_ON_IT = re.compile(r"\s+(?:waits\s+on\b|then\s+takes\b[^.!?,;\n]*\bup\b)", re.IGNORECASE)
CHECK_HEADING = re.compile(r"^##\s+check\s*$", re.IGNORECASE)
CHECK_ENDS = re.compile(r"^#{1,2}\s")
HANDOFF_CHECK = re.compile(r"^when it['’]s done, this must hold:$", re.IGNORECASE)  # comments.md's HANDOFF_DUE
WAIT = re.compile(r"(?P<ref>[\w.-]+/[\w.-]+#\d+):(?P<state>\w+)")  # item_status.py's WAIT
MENTIONS = re.compile(r"^(?:@[\w.-]+(?:/[\w.-]+)?[\s,]*)+")
LIST_MARK = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")  # C0, DEL, and C1: a comment's escape sequence never reaches the terminal
# triage_state.py's notes on a started project (S-106-29): its check issue waits on the head's
# work, and once the work is done the head waits on its due check
PROJECT_WORK = re.compile(r"project #(?P<head>[1-9]\d*): check waits on its work\b")
PROJECT_DUE = re.compile(r"project #[1-9]\d*: check #(?P<check>[1-9]\d*) due\b")
WAITING_STATES = frozenset({"BLOCKED", "CYCLE"})  # chains.py show's open issue held by an open item
CHAIN_BUCKET = {"BLOCKED": "parked", "CYCLE": "to triage"}  # the picture's line for each (ISSUE_LINES)

# S-104-8: a strict Depends on line outside a fence (spec 041), triage_state.py's DEPENDS,
# STRICT_REF, STRICT_DEPENDS, and FENCE (tests/test_status_item_product.py keeps them equal)
DEPENDS = re.compile(r"^[ \t]*(?:[-*][ \t]+)?depends on\b:?(?P<refs>.*)$", re.IGNORECASE | re.MULTILINE)
STRICT_REF = r"(?:https://github\.com/[\w.-]+/[\w.-]+/(?:issues|pull)/\d+|(?:[\w.-]+/[\w.-]+)?#(?:\d+|\{[^{}\s]*\}))"
STRICT_DEPENDS = re.compile(
    rf"[ \t]*(?P<refs>{STRICT_REF}(?:(?:[ \t]|,|\band\b)+{STRICT_REF})*)(?:(?:[ \t]+\(|[ \t]*;|[ \t]+—[ \t]).*)?[ \t]*"
)
FENCE = re.compile(r"^[ \t]*(?:```|~~~)")
# S-104-9: the product's search: at most SEARCH_LIMIT requests per command, each query naming
# items in at most QUERY_TERMS terms (GitHub's five OR operators) of at most QUERY_TEXT
# characters, one page of PAGE_SIZE hits per request
SEARCH_LIMIT = 10
QUERY_TERMS = 6
QUERY_TEXT = 256
PAGE_SIZE = 100
REPO_URL = re.compile(r"https://api\.github\.com/repos/(?P<repo>[\w.-]+/[\w.-]+)")

# a check's conclusion or state that failed, or that hasn't finished (item_status.py reads them too)
FAILED = frozenset({"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"})
PENDING = frozenset({"PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED"})
# S-104-3: what pr: says of each mergeStateStatus, {base} the pull request's base branch
MERGEABILITY = {
    "CLEAN": "mergeable",
    "HAS_HOOKS": "mergeable",
    "UNSTABLE": "mergeable",
    "BEHIND": "behind {base}",
    "DIRTY": "conflicts with {base}",
    "BLOCKED": "blocked by branch protection",
    "DRAFT": "a draft",
    "UNKNOWN": "mergeability not computed yet",
}

CLOSING = (
    f"closingIssuesReferences(first: {CLOSING_LIMIT}) " + "{ nodes { number state repository { nameWithOwner } } }"
)
# S-104-3: an open closing pull request's state, for its pr: line (and its merge: line, #1986)
PULL_FIELDS = """title isDraft mergeStateStatus baseRefName
          labels(first: 100) { nodes { name } }
          files(first: 100) { nodes { path } }
          commits(last: 1) { nodes { commit { statusCheckRollup { contexts(first: 100) { nodes {
            __typename ... on CheckRun { name status conclusion } ... on StatusContext { context state }
          } } } } } }"""
ITEM_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issueOrPullRequest(number: $number) {
      __typename
      ... on Issue {
        body authorAssociation author { __typename login }
        comments(last: 100) { nodes { body createdAt authorAssociation author { __typename login } } }
        closedByPullRequestsReferences(first: 20, includeClosedPrs: false) {
          nodes { number state repository { nameWithOwner } CLOSING_FIELDS PULL_FIELDS }
        }
      }
      ... on PullRequest {
        title body authorAssociation author { __typename login }
        comments(last: 100) { nodes { body createdAt authorAssociation author { __typename login } } }
        CLOSING_FIELDS
      }
    }
  }
}
""".replace("CLOSING_FIELDS", CLOSING).replace("PULL_FIELDS", PULL_FIELDS)


@dataclass(frozen=True, slots=True, order=True)
class ItemRef:
    """An issue or pull request as owner/name#N; compared case-blind on its repo"""

    repo: str
    number: int

    @classmethod
    def parse(cls, text: str) -> ItemRef:
        found = REF.fullmatch(text)
        if found is None:
            raise ReleaseError(f"{text!r} is no owner/name#N reference")
        return cls(found["repo"], int(found["number"]))

    @property
    def key(self) -> tuple[str, int]:
        return self.repo.casefold(), self.number

    def __str__(self) -> str:
        return f"{self.repo}#{self.number}"

    def shown(self, home: ItemRef) -> str:
        """#N in home's repo, else owner/name#N"""
        return f"#{self.number}" if self.repo.casefold() == home.repo.casefold() else str(self)


# each open issue held by an open item: its reference, chains.py's state, what holds it, and
# its title as blocks: shows it (S-104-7), None when no read gave one
Holds = dict[tuple[str, int], tuple[ItemRef, str, tuple[ItemRef, ...], str | None]]


@dataclass(frozen=True, slots=True)
class Step:
    """S-088-13: the step a trusted hand-off quotes, and the day it was posted; S-104-1: the
    hand-off whole, uncut, whose references warning: reads"""

    text: str
    date: str  # YYYY-MM-DD
    source: str = ""

    def record(self) -> dict[str, str]:
        return {"text": self.text, "date": self.date}


@dataclass(frozen=True, slots=True)
class Closing:
    """S-088-15: one open pull request and the open issues merging it closes"""

    pull: ItemRef
    issues: tuple[ItemRef, ...]

    def record(self) -> dict[str, object]:
        return {"pull": str(self.pull), "issues": [str(i) for i in self.issues]}


@dataclass(frozen=True, slots=True)
class Waiter:
    """S-088-14: an open issue that waits on the item, its bucket, and the open items it waits on;
    S-104-7: its title from a read already made, None without one"""

    ref: ItemRef
    bucket: str
    waits_on: tuple[ItemRef, ...]
    title: str | None = None

    def record(self) -> dict[str, object]:
        return {
            "ref": str(self.ref),
            "bucket": self.bucket,
            "waits_on": [str(r) for r in self.waits_on],
            "title": self.title,
        }


class MergeSaid(Protocol):
    """S-104-4: who may merge a pull request, as its merge: line reads (item_status.py's
    Merger), and S-104-10: as JSON, the merger or why it is unread"""

    @property
    def reads(self) -> str: ...

    def merger(self) -> dict[str, object] | None: ...

    def merger_error(self) -> str | None: ...


@dataclass(frozen=True, slots=True)
class OpenPull:
    """S-104-3: an open pull request that closes the item, as the item's read gives it: checks
    are each check's name and state, a CheckRun's conclusion once completed, else its status, or
    a StatusContext's state"""

    ref: ItemRef
    title: str
    draft: bool
    merge_state: str
    base: str
    labels: tuple[str, ...]
    files: tuple[str, ...]
    checks: tuple[tuple[str, str], ...]

    def _named(self, states: frozenset[str]) -> list[str]:
        return list(dict.fromkeys(name for name, state in self.checks if state in states))

    def checks_state(self) -> str:
        """failing when a check failed, else pending when one hasn't finished, else passing, or
        none with no check"""
        if self._named(FAILED):
            return "failing"
        if self._named(PENDING):
            return "pending"
        return "passing" if self.checks else "none"

    def checks_text(self) -> str:
        """passing, failing: <names>, pending: <names>, or none"""
        state = self.checks_state()
        if state == "failing":
            return "failing: " + ", ".join(self._named(FAILED))
        if state == "pending":
            return "pending: " + ", ".join(self._named(PENDING))
        return state

    def record(self, merge: MergeSaid | None) -> dict[str, object]:
        """S-104-10: its pr: line, and its merge: line's who, or why that is unread, as JSON"""
        return {
            "pull": str(self.ref),
            "title": self.title,
            "checks": {"state": self.checks_state(), "failing": self._named(FAILED), "pending": self._named(PENDING)},
            "merge_state": self.merge_state,
            "merger": None if merge is None else merge.merger(),
            "merger_error": "who may merge it was not read" if merge is None else merge.merger_error(),
        }

    def mergeability(self) -> str:
        """The table's words for its mergeStateStatus; one outside GitHub's enum is said unread"""
        said = MERGEABILITY.get(self.merge_state)
        if said is None:
            return f"mergeability unread: GitHub gave mergeStateStatus {self.merge_state}"
        return said.format(base=self.base)

    def line(self, home: ItemRef) -> str:
        return f'  pr:      {self.ref.shown(home)} "{self.title}": checks {self.checks_text()}, {self.mergeability()}'


@dataclass(frozen=True, slots=True)
class ItemRead:
    """The item's own GraphQL read: its newest trusted hand-off's step, its closing pull
    requests, and the state of each open one that closes it (S-104-3, none for a pull request);
    S-104-2: the item's body when a trusted author wrote it (D-16), else None; S-104-10: a pull
    request item's own title, for its entry in --json's pulls (None for an issue)"""

    step: Step | None
    closes: tuple[Closing, ...]
    pulls: tuple[OpenPull, ...] = ()
    body: str | None = None
    title: str | None = None


class Source(StrEnum):
    """S-104-1, S-104-2: where a loop's reference was read"""

    STEP = "step"
    BODY = "body"
    HOLD = "hold"


@dataclass(frozen=True, slots=True)
class Loop:
    """S-104-1, S-104-2: a waiter of blocks: that the item's step, body, or own hold names, and
    the path of holds from it to the item, the waiter first and the item last"""

    source: Source
    ref: ItemRef
    path: tuple[ItemRef, ...]

    def line(self, item: ItemRef) -> str:
        shown = self.ref.shown(item)
        path = " -> ".join("this" if r.key == item.key else r.shown(item) for r in self.path)
        if self.source is Source.HOLD:
            return f"  warning: this item waits on {shown}, which waits on it ({path}): neither can move"
        return (
            f"  warning: the {self.source} names {shown}, which waits on this item ({path}):"
            " if the step needs it first, neither can move"
        )

    def record(self) -> dict[str, object]:
        """S-104-10: its warning: line as JSON, path from the named waiter to the item"""
        return {"source": self.source.value, "ref": str(self.ref), "path": [str(r) for r in self.path]}


@dataclass(frozen=True, slots=True)
class Links:
    """What --item prints after the conditions: step, each loop it names (S-104-1), each open
    closing pull request's pr:, blocks (or why it can't be read), closes"""

    item: ItemRef
    step: Step | None
    blocks: tuple[Waiter, ...]
    blocks_error: str | None
    closes: tuple[Closing, ...]
    pulls: tuple[OpenPull, ...] = ()
    merges: Mapping[tuple[str, int], MergeSaid] = field(default_factory=dict)  # S-104-4: each pull's merge: line
    loops: tuple[Loop, ...] = ()
    blocks_unread: str | None = None  # S-104-9: why the product's other repos weren't all searched

    def lines(self) -> list[str]:
        found = []
        if self.step is not None:
            found.append(f"  step:    {self.step.text} (handoff, {self.step.date})")
        found += [loop.line(self.item) for loop in self.loops]  # S-104-1: between step: and blocks:
        for p in self.pulls:  # S-104-3, and under each its merge: line when read (S-104-4)
            found.append(p.line(self.item))
            merge = self.merges.get(p.ref.key)
            if merge is not None:
                found.append(f"           merge: {merge.reads}")
        if self.blocks_error is not None:
            found.append(f"  blocks:  unread: {self.blocks_error}")
        elif self.blocks:
            found.append(f"  blocks:  {self._blocks()}")
        if self.blocks_error is None and self.blocks_unread is not None:  # S-104-9: under what was found
            found.append(f"  blocks:  other repos unread: {self.blocks_unread}")
        if self.closes:
            found.append(f"  closes:  {'; '.join(self._closing(c) for c in self.closes)}")
        return found

    def _blocks(self) -> str:
        """Each waiter with its bucket and what it waits on, the item read as this; joined by
        -> when each waits on the one before it alone (a single path), else by commas"""
        entries = []
        for w in self.blocks:
            first = sorted(w.waits_on, key=lambda r: r.key != self.item.key)  # the item first, as this
            held = ", ".join("this" if r.key == self.item.key else r.shown(w.ref) for r in first)
            titled = "" if w.title is None else f' "{w.title}"'  # S-104-7
            entries.append(f"{w.ref}{titled} ({w.bucket}: waits on {held})")
        path = all(
            len(w.waits_on) == 1 and w.waits_on[0].key == (self.blocks[i - 1].ref if i else self.item).key
            for i, w in enumerate(self.blocks)
        )
        return (" -> " if path else ", ").join(entries)

    def _closing(self, closing: Closing) -> str:
        issues = ", ".join(i.shown(self.item) for i in closing.issues)
        return issues if closing.pull.key == self.item.key else f"{issues} (by {closing.pull.shown(self.item)})"

    def record(self) -> dict[str, object]:
        """Spec 088's keys, and S-104-10's, each new key added after them: warnings, pulls,
        blocks_unread (blocks' title is each Waiter's)"""
        return {
            "step": None if self.step is None else self.step.record(),
            "blocks": [w.record() for w in self.blocks],
            "blocks_error": self.blocks_error,
            "closes": [c.record() for c in self.closes],
            "warnings": [loop.record() for loop in self.loops],
            "pulls": [p.record(self.merges.get(p.ref.key)) for p in self.pulls],
            "blocks_unread": self.blocks_unread,
        }


def _login(author: object) -> str:
    """An author's login as --bot-login spells it: a Bot's with [bot], a deleted account's ghost"""
    if not isinstance(author, dict) or not author.get("login"):
        return "ghost"
    name = str(author["login"])
    return f"{name}[bot]" if author.get("__typename") == "Bot" and not name.endswith("[bot]") else name


def _trusted(comment: dict[str, object], bot_login: str | None) -> bool:
    """D-16, as triage_state.py's by_trusted: an OWNER, MEMBER, or COLLABORATOR, or the bot"""
    if str(comment.get("authorAssociation") or "NONE") in TRUSTED:
        return True
    return bot_login is not None and _login(comment.get("author")).casefold() == bot_login.casefold()


def step_of(body: str) -> str | None:
    """S-088-13: the steps a hand-off quotes, its first block of `>` lines with their list marks
    dropped and joined by `; `; without one, its first line after the marker, its mentions
    dropped; whitespace collapsed and cut at STEP_LIMIT. None for a hand-off with no text"""
    lines = body.strip().split("\n")[1:]
    quoted: list[str] = []
    for line in lines:
        if line.lstrip().startswith(">"):
            text = LIST_MARK.sub("", line.lstrip()[1:].strip())
            if text:
                quoted.append(text)
        elif quoted:
            break
    if quoted:
        text = "; ".join(quoted)
    else:
        first = next((line.strip() for line in lines if line.strip()), "")
        text = MENTIONS.sub("", first)
    text = cleaned(text)
    if not text:
        return None
    return text if len(text) <= STEP_LIMIT else text[: STEP_LIMIT - 1].rstrip() + "…"


def cleaned(text: str) -> str:
    """An author's text as a line shows it: its control characters (CONTROL) become spaces and
    its whitespace collapses, so its escape sequences never reach the terminal"""
    return " ".join(CONTROL.sub(" ", text).split())


def title_of(text: str | None) -> str | None:
    """S-104-7: a waiter's title as blocks: shows it, its control characters dropped as a step's
    are and whitespace collapsed, cut at TITLE_LIMIT; None for none, or a title of nothing else"""
    if text is None:
        return None
    shown = cleaned(text)
    if not shown:
        return None
    return shown if len(shown) <= TITLE_LIMIT else shown[: TITLE_LIMIT - 1].rstrip() + "…"


def newest_step(comments: Sequence[dict[str, object]], bot_login: str | None) -> Step | None:
    """S-088-13: the newest trusted hand-off comment's step; a marker by anyone else never counts"""
    for c in reversed(comments):
        body = str(c.get("body") or "")
        if body.lstrip().split("\n", 1)[0].strip() != HANDOFF_MARKER or not _trusted(c, bot_login):
            continue
        text = step_of(body)
        if text is not None:
            return Step(text, str(c["createdAt"])[:10], body)
    return None


def _ref(node: dict[str, object]) -> ItemRef:
    repo = node["repository"]
    assert isinstance(repo, dict)
    return ItemRef(str(repo["nameWithOwner"]), int(str(node["number"])))


def _open_closing(node: dict[str, object]) -> tuple[ItemRef, ...]:
    refs = node["closingIssuesReferences"]
    assert isinstance(refs, dict)
    nodes = refs["nodes"]
    assert isinstance(nodes, list)
    return tuple(sorted({_ref(n).key: _ref(n) for n in nodes if n["state"] == "OPEN"}.values()))


def check_of(raw: dict[str, Any]) -> tuple[str, str]:
    """A check's name and state: a StatusContext's context and state, a CheckRun's name and its
    conclusion once completed, else its status"""
    if raw.get("__typename") == "StatusContext":
        return str(raw["context"]), str(raw["state"])
    status, conclusion = str(raw.get("status") or ""), str(raw.get("conclusion") or "")
    return str(raw["name"]), conclusion if status == "COMPLETED" else status or "PENDING"


def _open_pull(node: dict[str, Any]) -> OpenPull:
    """S-104-3: an open closing pull request's node; a field of another type fails the read. Its
    title is its author's text, so its control characters never reach the terminal"""
    title, draft, state, base = node["title"], node["isDraft"], node["mergeStateStatus"], node["baseRefName"]
    if not (isinstance(title, str) and isinstance(draft, bool) and isinstance(state, str) and isinstance(base, str)):
        raise ReleaseError(f"gh api graphql gave a malformed pull request {_ref(node)}")
    commits = node["commits"]["nodes"]
    rollup = commits[-1]["commit"]["statusCheckRollup"] if commits else None
    contexts = () if rollup is None else rollup["contexts"]["nodes"]
    return OpenPull(
        _ref(node),
        cleaned(title),
        draft,
        state,
        base,
        tuple(str(label["name"]) for label in node["labels"]["nodes"]),
        tuple(str(f["path"]) for f in node["files"]["nodes"]),
        tuple(check_of(c) for c in contexts),
    )


def parse_item_read(text: str, item: ItemRef, bot_login: str | None) -> ItemRead:
    """The item's GraphQL answer: an issue's open closing pull requests, each with the open
    issues it closes, or a pull request's own; a malformed answer fails the read"""
    raw = json.loads(text)
    if raw.get("errors"):
        raise ReleaseError(f"gh api graphql for {item}: {raw['errors'][0].get('message', raw['errors'][0])}")
    node = raw["data"]["repository"]["issueOrPullRequest"]
    if node is None:
        raise ReleaseError(f"gh api graphql gave no item {item}")
    step = newest_step(node["comments"]["nodes"], bot_login)
    body = trusted_body(node, item, bot_login)
    if node["__typename"] == "PullRequest":
        own = _open_closing(node)
        title = node["title"]
        if not isinstance(title, str):
            raise ReleaseError(f"gh api graphql gave a malformed title of {item}")
        return ItemRead(step, (Closing(item, own),) if own else (), body=body, title=cleaned(title))
    pulls = sorted((p for p in node["closedByPullRequestsReferences"]["nodes"] if p["state"] == "OPEN"), key=_ref)
    closes = tuple(Closing(_ref(p), _open_closing(p)) for p in pulls)
    return ItemRead(step, tuple(c for c in closes if c.issues), tuple(_open_pull(p) for p in pulls), body)


def trusted_body(node: dict[str, Any], item: ItemRef, bot_login: str | None) -> str | None:
    """S-104-2: the item's body when an OWNER, MEMBER, or COLLABORATOR or the bot wrote it
    (D-16), else None; a body or association of another type fails the read"""
    body, association = node["body"], node["authorAssociation"]
    if not isinstance(body, str) or not isinstance(association, str):
        raise ReleaseError(f"gh api graphql gave a malformed body or author of {item}")
    return body if _trusted({"authorAssociation": association, "author": node["author"]}, bot_login) else None


def references(text: str, home: ItemRef) -> tuple[ItemRef, ...]:
    """S-104-1: the items a text names, in REFERENCE's shapes, a #N of home's repo, each once in
    the order named; home itself never"""
    return _named(REFERENCE.finditer(text), home)


def _named(mentions: Iterable[re.Match[str]], home: ItemRef) -> tuple[ItemRef, ...]:
    """The items REFERENCE's mentions name, a #N of home's repo, each once in the order named;
    home itself never"""
    found: dict[tuple[str, int], ItemRef] = {}
    for m in mentions:
        repo = home.repo if m["owner"] is None else f"{m['owner']}/{m['name']}"
        ref = ItemRef(repo, int(m["num"]))
        if ref.key != home.key:
            found.setdefault(ref.key, ref)
    return tuple(found.values())


def checks(text: str) -> tuple[tuple[int, int], ...]:
    """#2259: the spans of a text's checks, each from its first character to its end: a
    `## Check` section up to the next heading of its level or above, and a hand-off's quoted
    check, the `>` and blank lines after `When it's done, this must hold:`"""
    spans: list[tuple[int, int]] = []
    start: int | None = None
    quoted = False
    at = 0
    for line in text.splitlines(keepends=True):
        bare = line.strip()
        if start is not None and (bool(bare) and not bare.startswith(">") if quoted else bool(CHECK_ENDS.match(bare))):
            spans.append((start, at))
            start = None
        if start is None and CHECK_HEADING.match(bare):
            start, quoted = at, False
        elif start is None and HANDOFF_CHECK.match(bare):
            start, quoted = at + len(line), True
        at += len(line)
    if start is not None:
        spans.append((start, len(text)))
    return tuple(spans)


def needed(text: str, home: ItemRef, *, body: bool) -> tuple[ItemRef, ...]:
    """S-104-1, S-104-2 (#2259): the items a text names as the step may need them first, in
    references()'s shapes and order: a mention inside a check, one followed by `waits on` or
    `then takes ... up`, and, in the item's body, one on its `Part of` line counts for nothing,
    while any other mention of the same item counts"""
    spans = checks(text)

    def counts(m: re.Match[str]) -> bool:
        if any(start <= m.start() < end for start, end in spans) or WAITS_ON_IT.match(text, m.end()):
            return False
        return not (body and PARENT_OF.search(text, text.rfind("\n", 0, m.start()) + 1, m.start()))

    return _named((m for m in REFERENCE.finditer(text) if counts(m)), home)


def path_to(start: ItemRef, item: ItemRef, blocks: Sequence[Waiter]) -> tuple[ItemRef, ...] | None:
    """S-104-1: the shortest chain of blocks:'s holds from start to item, start first and item
    last; among the shortest, the first by reference at each step. None when none leads there"""
    held = {w.ref.key: w.waits_on for w in blocks}
    before: dict[tuple[str, int], ItemRef | None] = {start.key: None}
    level = [start]
    while level and item.key not in before:
        later: list[ItemRef] = []
        for ref in level:
            for on in sorted(held.get(ref.key, ()), key=lambda r: r.key):
                if on.key not in before and (on.key == item.key or on.key in held):
                    before[on.key] = ref
                    later.append(on)
        level = later
    if item.key not in before:
        return None
    path = [item]
    while (back := before[path[-1].key]) is not None:
        path.append(back)
    return tuple(reversed(path))


def loops(
    item: ItemRef, blocks: Sequence[Waiter], step: Step | None, body: str | None, holds: Sequence[ItemRef]
) -> tuple[Loop, ...]:
    """S-104-1, S-104-2: each waiter of blocks: that the item's own holds, its step's hand-off,
    or its trusted body names as needed first (needed()), once, by the first of those that names
    it, nearest waiter first (blocks:'s order); the item itself never"""
    named: dict[tuple[str, int], Source] = {}
    for source, refs in (
        (Source.HOLD, tuple(holds)),
        (Source.STEP, () if step is None else needed(step.source, item, body=False)),
        (Source.BODY, () if body is None else needed(body, item, body=True)),
    ):
        for ref in refs:
            if ref.key != item.key:
                named.setdefault(ref.key, source)
    found = []
    for w in blocks:
        by = named.get(w.ref.key)
        path = None if by is None else path_to(w.ref, item, blocks)
        if by is not None and path is not None:
            found.append(Loop(by, w.ref, path))
    return tuple(found)


def read_item(item: ItemRef, bot_login: str | None, run: StateRunner) -> ItemRead:
    """One GraphQL read of the item: its comments and the pull requests that close it"""
    owner, name = item.repo.split("/")
    cmd = ["gh", "api", "graphql", "-f", f"query={ITEM_QUERY}"]
    # -f keeps a repo named 2048 or true a String; -F's typing is for the number alone
    cmd += ["-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={item.number}"]
    return parse_item_read(gh_read(cmd, run, f"gh api graphql for {item}"), item, bot_login)


def chains_command(item: ItemRef, bot_login: str | None) -> list[str]:
    """chains.py show's walk from the item, trusting what its repo trusts (D-16)"""
    script = skills_dir() / "github-issue-triage" / "scripts" / "chains.py"
    bot = [] if bot_login is None else ["--bot-login", bot_login]
    return [sys.executable, str(script), "show", str(item), "--json", "--trusted-only", *bot]


def chain_holds(text: str) -> Holds:
    """chains.py show --json's open issues held by an open item: each with its state and holds.
    An UNTRUSTED or UNREADABLE row, whose holds aren't read, waits on nothing here (spec 086);
    each with its row's title (S-104-7), which chains.py prints only for a trusted item"""
    found: Holds = {}
    for row in json.loads(text)["rows"]:
        if row["state"] in WAITING_STATES:
            ref = ItemRef.parse(row["ref"])
            title = row.get("title")
            if title is not None and not isinstance(title, str):
                raise ReleaseError(f"chains.py show printed a title that isn't a string: {row!r}")
            holds = tuple(ItemRef.parse(h) for h in row["holds"])
            found[ref.key] = (ref, row["state"], holds, title_of(title))
    return found


def local_holds(repo: str, notes: Sequence[tuple[int, str, str, str | None]]) -> Holds:
    """This repo's BLOCKED issues from triage_state.py's notes (`owner/repo#5:open`), the
    Depends on lines a walk from the item can't find, since GitHub records no reverse of one;
    and a started project's (S-106-29): its check issue held on its head until the work is
    done, then the head on its check issue, which no walk reads as the head's hold. Each note
    comes with its row's title (S-104-7)"""
    found: Holds = {}
    for number, state, note, title in notes:
        if state != "BLOCKED":
            continue
        holds = tuple(
            ItemRef.parse(w["ref"])
            for w in WAIT.finditer(note)
            if w["state"].lower() not in ("closed", "merged", "not_planned")
        )
        project = PROJECT_WORK.match(note) or PROJECT_DUE.match(note)
        if project is not None:
            holds += (ItemRef(repo, int(project.group(1))),)
        if holds:
            ref = ItemRef(repo, number)
            found[ref.key] = (ref, state, holds, title_of(title))
    return found


def waiters(
    item: ItemRef,
    holds: Holds,
    local_bucket: Callable[[int], str | None],
) -> tuple[Waiter, ...]:
    """S-088-14: every open issue a path of open holds leads from to the item, nearest first,
    then by reference; the item itself never, so a cycle adds nothing of its own. An issue of
    the item's repo reads its bucket from the picture, any other its walk state's line"""
    held_by: dict[tuple[str, int], list[ItemRef]] = {}
    for ref, _, on, _ in holds.values():
        for hold in on:
            held_by.setdefault(hold.key, []).append(ref)
    found: list[Waiter] = []
    seen = {item.key}
    level = [item]
    while level:
        later: dict[tuple[str, int], ItemRef] = {}
        for ref in level:
            for waiter in held_by.get(ref.key, ()):
                if waiter.key not in seen:
                    later.setdefault(waiter.key, waiter)
        nearest = sorted(later.values(), key=lambda r: r.key)
        for ref in nearest:
            seen.add(ref.key)
            _, state, on, title = holds[ref.key]
            local = ref.repo.casefold() == item.repo.casefold()
            shown = local_bucket(ref.number) if local else None
            found.append(Waiter(ref, shown or CHAIN_BUCKET[state], on, title))
        level = nearest
    return tuple(found)


def merged(*found: Holds) -> Holds:
    """The holds of each waiter, a walk's and the notes' together, each hold once, with the
    first title read"""
    out: Holds = {}
    for holds in found:
        for key, (ref, state, on, title) in holds.items():
            if key in out:
                before = out[key]
                on = tuple({r.key: r for r in (*before[2], *on)}.values())
                ref, state = before[0], before[1]
                title = before[3] if before[3] is not None else title
            out[key] = (ref, state, tuple(sorted(on, key=lambda r: r.key)), title)
    return out


# S-104-9: the issue search, given its query and page: the search API's answer as JSON text, or
# a ReleaseError saying why it failed
Search = Callable[[str, int], str]


@dataclass(frozen=True, slots=True)
class ProductSearch:
    """S-104-8, S-104-9: the product's repos other than the item's that blocks: searches, the
    search that reads them, the bot's login a hit's author may be (D-16), and the requests a
    command may make"""

    others: tuple[str, ...]
    search: Search
    bot_login: str | None
    limit: int = SEARCH_LIMIT


@dataclass(frozen=True, slots=True)
class Reach:
    """The reads the three lines come from: the item's own, and chains.py show's walk from it
    (None for a pull request, which no walk starts from) or the first line of why it failed;
    S-104-8: the product's search, None in a repo with no [product] or when the product's repos
    can't be read, product_error then saying why"""

    read: ItemRead
    chain: Holds | None
    chain_error: str | None = None
    product: ProductSearch | None = None
    product_error: str | None = None


def strict_refs(body: str, repo: str) -> tuple[ItemRef, ...]:
    """S-104-8: the items a body's strict Depends on lines name outside a ``` or ~~~ fence, as
    triage_state.py's depends_lines reads them, a #N of repo's own, each once in the order
    named; a malformed line (outside the strict shape) names nothing"""
    found: dict[tuple[str, int], ItemRef] = {}
    fenced = False
    for line in body.replace("\r\n", "\n").split("\n"):
        if FENCE.match(line):
            fenced = not fenced
            continue
        depends = None if fenced else DEPENDS.fullmatch(line)
        strict = None if depends is None else STRICT_DEPENDS.fullmatch(depends["refs"])
        if strict is None:
            continue
        for m in REFERENCE.finditer(strict["refs"]):
            ref = ItemRef(repo if m["owner"] is None else f"{m['owner']}/{m['name']}", int(m["num"]))
            found.setdefault(ref.key, ref)
    return tuple(found.values())


def queries(items: Sequence[ItemRef], others: Sequence[str]) -> list[tuple[str, tuple[ItemRef, ...]]]:
    """S-104-9: the issue searches naming items, each as owner/name#N and as its URL path, in
    others' open issues, split where GitHub's operator or length limit requires; each with the
    items it names"""
    scope = "is:issue is:open " + " ".join(f"repo:{r}" for r in others)
    found: list[tuple[str, tuple[ItemRef, ...]]] = []
    terms: list[str] = []
    named: list[ItemRef] = []
    for ref in items:
        own = [f'"{ref}"', f'"{ref.repo}/issues/{ref.number}"']
        wider = [*terms, *own]
        if named and (len(wider) > QUERY_TERMS or len(" OR ".join(wider)) > QUERY_TEXT):
            found.append((f"{scope} {' OR '.join(terms)}", tuple(named)))
            terms, named = [], []
        terms += own
        named.append(ref)
    if named:
        found.append((f"{scope} {' OR '.join(terms)}", tuple(named)))
    return found


# a counted hit: its reference, its title, and the items its strict Depends on lines name
Hit = tuple[ItemRef, str | None, tuple[ItemRef, ...]]


def search_hits(text: str, others: Sequence[str], bot_login: str | None) -> tuple[list[Hit], int, bool]:
    """S-104-8: one page of the search's answer: each open issue of others by a trusted author
    (D-16) with its title and strict Depends on references, then the answer's total count and
    whether GitHub said it is incomplete. A pull request, a closed issue, a repo outside others,
    and an untrusted author's issue count nothing; a malformed answer fails the read"""
    try:
        raw = json.loads(text)
    except json.JSONDecodeError:
        raise ReleaseError("gh api search/issues printed no JSON") from None
    items = raw.get("items") if isinstance(raw, dict) else None
    total = raw.get("total_count") if isinstance(raw, dict) else None
    incomplete = raw.get("incomplete_results") if isinstance(raw, dict) else None
    if not isinstance(items, list) or not isinstance(total, int) or not isinstance(incomplete, bool):
        raise ReleaseError("gh api search/issues gave no items, total_count, and incomplete_results")
    product = {r.casefold() for r in others}
    found: list[Hit] = []
    for item in items:
        hit = _hit(item)
        if hit is None:
            continue
        ref, state, title, body, by = hit
        if ref.repo.casefold() in product and state == "open" and _trusted(by, bot_login):
            found.append((ref, title_of(title), strict_refs(body, ref.repo)))
    return found, total, incomplete


def _hit(item: object) -> tuple[ItemRef, str, str, str, dict[str, object]] | None:
    """A search item's reference, state, title, body, and author as _trusted reads it; None for
    a pull request; a field of another type fails the read"""
    if not isinstance(item, dict):
        raise ReleaseError("gh api search/issues gave an item that isn't an object")
    if "pull_request" in item:
        return None
    url, number, state, title = item.get("repository_url"), item.get("number"), item.get("state"), item.get("title")
    body, association, user = item.get("body"), item.get("author_association"), item.get("user")
    repo = REPO_URL.fullmatch(url) if isinstance(url, str) else None
    if (
        repo is None
        or not isinstance(number, int)
        or not isinstance(state, str)
        or not isinstance(title, str)
        or not isinstance(body, str | None)
        or not isinstance(association, str)
        or not isinstance(user, dict | None)
    ):
        raise ReleaseError(f"gh api search/issues gave a malformed issue: {url!r} #{number!r}")
    login = None if user is None else user.get("login")  # the REST login, a Bot's with [bot] already
    author: dict[str, object] = {
        "authorAssociation": association,
        "author": None if login is None else {"login": login},
    }
    return ItemRef(repo["repo"], number), state, title, body or "", author


def product_holds(item: ItemRef, holds: Holds, product: ProductSearch) -> tuple[Holds, str | None]:
    """S-104-8, S-104-9: the open issues of the product's other repos that wait on the item, or
    on a waiter of it, through a strict Depends on line, each `parked` (BLOCKED) with its title
    and as holds the open items its lines name that the search or the walk saw. Each level of the
    walk searches the items not yet searched, nearest first; past product.limit requests, or on a
    failed or incomplete search, what was found and why the rest is unread"""
    hits: dict[tuple[str, int], Hit] = {}
    searched: set[tuple[str, int]] = set()
    requests = 0
    others = tuple(r for r in product.others if r.casefold() != item.repo.casefold())
    level: tuple[ItemRef, ...] = (item,)
    while level and others:
        for query, named in queries(level, others):
            wanted = {r.key for r in named}
            page = 1
            while True:
                if requests >= product.limit:
                    left = ", ".join(str(r) for r in level if r.key not in searched)
                    why = f"the search stopped at its {product.limit} requests a command, before {left}"
                    return _counted(item, holds, hits), why
                requests += 1
                try:
                    found, total, incomplete = search_hits(product.search(query, page), others, product.bot_login)
                except ReleaseError as exc:
                    first = cleaned((str(exc).strip().splitlines() or ["no reason given"])[0])
                    return _counted(item, holds, hits), f"the search failed: {first}"
                for ref, title, refs in found:
                    if any(r.key in wanted for r in refs):
                        hits.setdefault(ref.key, (ref, title, refs))
                if incomplete:
                    return _counted(item, holds, hits), "GitHub's search gave incomplete results"
                if page * PAGE_SIZE >= total:
                    break
                page += 1
            searched |= wanted
        known = merged(holds, _counted(item, holds, hits))
        level = tuple(w.ref for w in waiters(item, known, lambda _: None) if w.ref.key not in searched)
    return _counted(item, holds, hits), None


def _counted(item: ItemRef, holds: Holds, hits: Mapping[tuple[str, int], Hit]) -> Holds:
    """Each hit as a hold: BLOCKED, its title, and as what it waits on the references of its
    lines the walk, the notes, or the search saw, never itself"""
    known = {item.key, *holds, *hits}
    return {
        key: (
            ref,
            "BLOCKED",
            tuple(sorted((r for r in refs if r.key in known and r.key != key), key=lambda r: r.key)),
            title,
        )
        for key, (ref, title, refs) in hits.items()
    }


def gh_search(run: StateRunner) -> Search:
    """S-104-9: GitHub's issue search through run, the command's own reads (the App's read
    token where one is configured, spec 112); one request a call, never rerun, so the limit
    counts every request; a failure raises its first line"""

    def search(query: str, page: int) -> str:
        cmd = ["gh", "api", "-X", "GET", "search/issues", "-f", f"q={query}"]
        cmd += ["-f", f"per_page={PAGE_SIZE}", "-f", f"page={page}"]
        proc = run(cmd)
        if proc.returncode != 0:
            raise ReleaseError(
                CONTROL.sub(" ", last_line(proc.stderr)).strip() or f"gh api search/issues exited {proc.returncode}"
            )
        return proc.stdout

    return search


def read_chain(item: ItemRef, bot_login: str | None, run: StateRunner) -> tuple[Holds | None, str | None]:
    """chains.py show's walk from an issue: its holds, or the first line of its failure, which
    --item prints on the blocks line rather than ending on (spec 086's CHAIN_UNREADABLE reads so)"""
    proc = run(chains_command(item, bot_login))
    if proc.returncode in (0, 1) and proc.stdout.strip():
        return chain_holds(proc.stdout), None
    return None, (CONTROL.sub(" ", last_line(proc.stderr)).strip() or f"chains.py show exited {proc.returncode}")
