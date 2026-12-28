"""The veto windows a release would ship (spec 059): the notify decisions on the merged pull requests in a
candidate's base and not in the lane's newest tag, and on the issues they close, read from their comments
alone. `reconcile.release_plan` finds those pull requests.

A decided marker counts in a comment carrying the agent marker (spec 160), by the App of
[agents] app_id or an OWNER, MEMBER, or COLLABORATOR (D-29). It holds a lane while its `until` is later than now, or
while a veto after it is unhandled: a person's comment (an OWNER, MEMBER, or COLLABORATOR, not
a bot or a deleted account; without the App, one without the agent marker, and where [agents]
app_id is set, one holding a pasted agent line too, since only the App's own text is the agent's:
D-62, S-171-47, as the triage read and the merge gate read it, #3619) whose reading records
`veto=yes` (spec 160 section 3, the item's readings comment by the App or, without it, a trusted author),
with no newer trusted comment opening
with the `veto-handled` pair (thread_marks), as triage_state.py reads VETOED (S-030-14). A typed
`veto` no reading covers vetoes nothing, but a trusted person's comment after the decided
marker that no reading covers yet (spec 160 section 1's owed rule) holds the lane as unread until a
session reads it or a newer `veto-handled` answers it: it may be a veto, so it fails closed"""

import datetime as dt
from collections.abc import Container, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from shipmill.domain import author as author_rules
from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_marks, item_rules, readings
from shipmill.domain.items.item import LEGACY_CUTOFF, is_legacy
from shipmill.domain.items.label_registry import DECIDED
from shipmill.domain.marks import agent_marker, codec, question_family, thread_marks
from shipmill.domain.marks.codec import CommentRef, Marker
from shipmill.domain.release.hub_items import IssueComment, ShippedPull

ABSENT = "the App, absent from this thread"
"""A login no account can hold, for the App's in a thread it wrote nothing in"""
LONGEST = dt.timedelta(hours=168)  # the longest veto window, veto_hours' ceiling
SLACK = dt.timedelta(hours=1)  # read pull requests updated this much before the range's oldest commit


@dataclass(frozen=True, slots=True)
class Window:
    """A decided marker that holds a lane: its item, zone, until, and whether a veto of it waits"""

    item: str  # "#196", or "owner/repo#12" for an issue of another repository
    zone: str
    until: dt.datetime
    vetoed: bool
    unread: bool = False  # a trusted person's comment after the marker waits for its reading

    def __str__(self) -> str:
        if self.unread and not self.vetoed:
            return f"{self.item} {self.zone} holds an unread comment, until it is read"
        if self.vetoed:
            return f"{self.item} {self.zone} vetoed, until the veto is handled"
        return f"{self.item} {self.zone} until {self.until:%Y-%m-%d %H:%M} UTC"


class AppIds(Protocol):
    """GitHub's id of an App by its slug"""

    def app_id(self, slug: str) -> int: ...


@dataclass
class Trust:
    """Who may write a decided or veto-handled marker: an OWNER, MEMBER, or COLLABORATOR, or the
    App of [agents] app_id, whose id is asked of GitHub once per Bot login (D-29). It is asked
    only of a comment whose pair counts, one carrying the agent marker: spec 160 part 3d narrows
    D-29 to text the agent marked, so a maintainer's hand-typed line counts for nothing (D18)"""

    github: AppIds
    app_id: int | None
    _apps: dict[str, int] = field(default_factory=dict)

    def __call__(self, comment: IssueComment) -> bool:
        if author_rules.trusted(comment.association, comment.author, comment.bot):
            return True
        if not comment.bot or self.app_id is None:
            return False
        if comment.author not in self._apps:
            self._apps[comment.author] = self.github.app_id(comment.author)
        return self._apps[comment.author] == self.app_id


def by_person(comment: IssueComment, app: bool = False) -> bool:
    """A comment that can be a person's veto: an OWNER, MEMBER, or COLLABORATOR's, not a bot's
    or a deleted account's (D-16, D-62), as the triage read and the merge gate read it
    (`item_rules.by_person`, `item_rules.may_veto`). Without the App (``app`` False) one carrying
    the agent marker is an agent's and is none; where [agents] app_id is set only the App's own
    text is the agent's, so a person's comment holding a pasted agent line is still theirs
    (S-171-47, #3619)"""
    if comment.bot:
        return False
    return item_rules.by_person(comment.author, comment.association, "" if app else comment.body, None)


def _texts(comments: Sequence[IssueComment], trusted: Trust) -> tuple[list[readings.Text | None], str | None]:
    """Each comment as the readings codec reads it (None for one read without its databaseId),
    and the login of the App that trusted names (a Bot's comment carrying the agent marker whose
    app id is [agents] app_id's, D-29). Where [agents] app_id is set and the App wrote none of them, no
    author's text is the App's: the login is ABSENT, so a person's pasted agent line stays theirs (#3645).
    None without [agents] app_id"""
    app = next((f"{c.author}[bot]" for c in comments if c.bot and agent_marker.carries(c.body) and trusted(c)), None)
    if app is None and trusted.app_id is not None:
        app = ABSENT
    texts: list[readings.Text | None] = []
    for c in comments:
        if c.id is None:
            texts.append(None)
            continue
        login = f"{c.author}[bot]" if c.bot else c.author
        author = Author(login, Association(c.association), c.bot)
        texts.append(readings.Text(CommentRef(c.id), author, c.created_at, c.edited, c.body))
    return texts, app


def readings_of(comments: Sequence[IssueComment], trusted: Trust) -> tuple[Marker | None, ...]:
    """Spec 160 section 3: the reading bound to each comment, by its place, from the readings
    comment of the App that trusted names or, with none, of a trusted author; a comment read
    without its databaseId has none"""
    texts, app = _texts(comments, trusted)
    return readings.bound_each(texts, item_marks.HOME, app, None)


def unread_of(comments: Sequence[IssueComment], trusted: Trust, app: bool) -> tuple[bool, ...]:
    """Spec 160 sections 1 and 3: whether each comment is owed a reading none binds
    (readings.unread_each, D-16's owed rule); one read without its databaseId can bind none, so
    a person's (by_person, ``app`` whether [agents] app_id is set) reads unread: it fails closed"""
    texts, login = _texts(comments, trusted)
    owing = readings.unread_each(texts, item_marks.HOME, login, None)
    return tuple(by_person(c, app) if o is None else o for c, o in zip(comments, owing, strict=True))


def vetoes(comment: IssueComment, reading: Marker | None, app: bool) -> bool:
    """A person's veto (spec 030): by_person's comment, ``app`` whether [agents] app_id is set,
    whose reading records `veto=yes`"""
    return by_person(comment, app) and readings.says(reading, "veto")


def _until(item: str, comment: IssueComment, decided: question_family.Decided) -> tuple[str, dt.datetime]:
    """The zone and until of a trusted decided marker; ShipmillError naming the item and the
    comment when its until lies more than LONGEST after the comment"""
    where = f"{item}: the decided marker of @{comment.author}'s comment at {comment.created_at:%Y-%m-%d %H:%M} UTC"
    if decided.until - comment.created_at > LONGEST:
        raise ShipmillError(
            f"{where} has until={decided.until:%Y-%m-%dT%H:%M:%SZ}, more than {LONGEST.days * 24} hours after the "
            "comment"
        )
    return decided.zone, decided.until


# S-160-35 (D-199, D-206): a legacy text may have been a decision taken at notify, which no reader
# reads now; its window can't have outlasted the cutoff by more than the longest window. With the
# cutoff unset (None) the window has no end yet, so every veto of one counts
LEGACY_UNTIL = None if LEGACY_CUTOFF is None else LEGACY_CUTOFF + LONGEST
LEGACY_ZONE = "legacy-decision"


def windows(
    item: str,
    comments: Sequence[IssueComment],
    now: dt.datetime,
    trusted: Trust,
    legacy_until: dt.datetime | None = LEGACY_UNTIL,
    labels: Container[str] = (),
) -> list[Window]:
    """The windows an item's comments, oldest first, hold open: each trusted decided marker
    whose until is later than now, or that a veto after it, still unhandled, answers, or that a
    trusted person's comment after it holds unread and unhandled (spec 160 section 1): a typed
    veto no session has read yet holds as unread, never releases. The item's first trusted
    legacy text holds one more (legacy_window), by time where the item is labelled `decided`"""
    found = []
    app = trusted.app_id is not None
    read = readings_of(comments, trusted)
    owing = unread_of(comments, trusted, app)
    first = next((i for i, c in enumerate(comments) if legacy(c, app) and trusted(c)), None)
    if first is not None:
        span = LegacySpan(legacy_until, now, DECIDED in labels)
        found += legacy_window(item, comments, first, read, owing, trusted, span, app)
    for i, comment in enumerate(comments):
        if i == first:
            continue
        decided = question_family.decided(comment.body)
        if decided is None or not trusted(comment):
            continue
        zone, until = _until(item, comment, decided)
        veto, handled, waiting = -1, -1, -1
        for j in range(i + 1, len(comments)):
            later = comments[j]
            if thread_marks.opens(later.body, thread_marks.VETO_HANDLED) and trusted(later):
                handled = j
            elif vetoes(later, read[j], app):
                veto = j
            elif owing[j]:
                waiting = j
        vetoed, unread = veto > handled, waiting > handled
        if vetoed or unread or until > now:
            found.append(Window(item, zone, until, vetoed, unread))
    return found


def legacy(comment: IssueComment, app: bool) -> bool:
    """D-199: whether a comment is a legacy text of shipmill's own (`is_legacy`): the agent
    marker with no agent pair, created and last edited before the cutoff, and, where the App is set
    (``app``), by a Bot, so a person's pasted agent line is no legacy text (S-160-36, D-62)"""
    if not agent_marker.carries(comment.body) or (app and not comment.bot):
        return False
    author = Author(comment.author, Association(comment.association), comment.bot)
    parsed = codec.parse(comment.body, author, comment.created_at, item_marks.HOME)
    marks = [m for m in parsed if isinstance(m, Marker)]
    return is_legacy(True, marks, comment.created_at, comment.edited)


@dataclass(frozen=True, slots=True)
class LegacySpan:
    """When a legacy decision's window ends (LEGACY_UNTIL; None while the cutoff is unset, D-204),
    the time it is read at, and whether its item is labelled `decided`"""

    until: dt.datetime | None
    now: dt.datetime
    decided: bool

    @property
    def end(self) -> dt.datetime:
        """The window's end; with the cutoff unset, never before now plus the longest window, so it
        holds until the cutoff is set"""
        return self.now + LONGEST if self.until is None else self.until

    def open_at(self, moment: dt.datetime) -> bool:
        return self.until is None or moment < self.until


def legacy_window(
    item: str,
    comments: Sequence[IssueComment],
    at: int,
    read: Sequence[Marker | None],
    owing: Sequence[bool],
    trusted: Trust,
    span: LegacySpan,
    app: bool,
) -> list[Window]:
    """S-160-35 (D-199, D-204): the window the item's first trusted legacy text, at ``at``, holds
    open, read as a decision taken at notify whose window ends at ``span.end``. Labelled `decided`,
    its time holds the lane until then. Labelled or not, a trusted person's veto after it and before
    the end (its reading records `veto=yes`; by_person, ``app`` whether [agents] app_id is set), or
    a trusted person's comment after it still unread, with no newer `veto-handled` pair, holds it
    too, as a decided marker's does; a veto after the end vetoes nothing"""
    veto, handled, waiting = -1, -1, -1
    for j in range(at + 1, len(comments)):
        later = comments[j]
        if thread_marks.opens(later.body, thread_marks.VETO_HANDLED) and trusted(later):
            handled = j
        elif span.open_at(later.created_at) and vetoes(later, read[j], app):
            veto = j
        elif owing[j]:
            waiting = j
    vetoed, unread = veto > handled, waiting > handled
    if vetoed or unread or (span.decided and span.end > span.now):
        return [Window(item, LEGACY_ZONE, span.end, vetoed, unread)]
    return []


def holding(pulls: Sequence[ShippedPull], now: dt.datetime, trusted: Trust) -> list[Window]:
    """The windows the pull requests and the issues they close hold open, oldest until first;
    an issue two of them close is read once"""
    found = []
    seen = set()
    for pull in pulls:
        found += windows(pull.name, pull.comments, now, trusted, labels=pull.labels)
        for issue in pull.closes:
            if issue.name not in seen:
                seen.add(issue.name)
                found += windows(issue.name, issue.comments, now, trusted, labels=issue.labels)
    return sorted(found, key=lambda w: (w.until, w.item, w.zone))
