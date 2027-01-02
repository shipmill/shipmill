"""Who wrote an issue, and the one table of the kinds of issue shipmill's own workflows open (#4027).

`origin` reads both from the issue's author and its marks alone, never its title or prose: a trusted
person (D-16, D-223), shipmill, or an outsider. shipmill is the App, or the Bot github-actions[bot]
where the issue is of a kind of `KINDS`: it carries the kind's label and its body opens with the
kind's pair, each value of which reads. That Bot's login alone proves nothing, since any workflow of
the repository writes as it, so its issue missing the label, the pair or the kind is an outsider's.

Every reader takes the holder, the step and who may take the issue up from its kind's row: the triage
read and the gate's walk, `items show`, `status`, the fleet's queue and the sweep. An operation that
opens an issue of a new kind adds its row here; tests/test_4027_issue_origin.py fails without it.
"""

import datetime as dt
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from shipmill.domain.author import TRUSTED, Author, app_of
from shipmill.domain.grammar import ENVIRONMENT_NAME, RELEASE_TAG, UPGRADE_ID
from shipmill.domain.items import label, label_registry
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item_text import own_text, same_login, text_marks, trusted
from shipmill.domain.items.label import Labels
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import Malformed, Marker, Token

WORKFLOW_BOT = "github-actions[bot]"  # the author of an issue a workflow's own token opens
LANES = frozenset({"dev", "rc", "stable", "hotfix"})  # domain/release's Lane, which this area can't import
PROPOSED = "PROPOSED"
INCIDENT = "INCIDENT"
AUTHOR_UNKNOWN = "AUTHOR_UNKNOWN"
REPO = "shipmill/shipmill"  # the kinds' pairs hold no item ref; the codec asks for a repo all the same


class WrittenBy(StrEnum):
    """Who wrote an issue, as far as its author and its marks say"""

    PERSON = "person"  # an OWNER, MEMBER or COLLABORATOR, or a person with write access
    SHIPMILL = "shipmill"
    OUTSIDER = "outsider"
    UNKNOWN = "unknown"  # a Bot of no trusted association, where the config names an App whose login isn't known here


class Takes(StrEnum):
    """Who may take a kind's issue up"""

    SESSION = "session"  # any session, an unattended one too: the issue reads as a trusted person's does
    ATTENDED = "attended"  # triage gives it to no unattended session; an attended one reads it as a person's
    PERSON = "person"  # no session: the step is a person's


@dataclass(frozen=True, slots=True)
class OpenedKind:
    """A row of KINDS. mark: the kind of the pair its body opens with, and key the key of that pair that tells it
    from another kind of one mark. label: None for the repository's own incident label. state: the state it reads
    as while `takes` keeps a session from it. step: what its holder does, from the opening pairs' values, None
    where a value doesn't read, which makes the issue none of the kind. closes: whether the workflow closes it
    itself once its work is done, so its close is no suspect one"""

    name: str
    mark: str
    key: str
    label: str | None
    state: str | None
    holder: Holder
    takes: Takes
    step: Callable[[Mapping[str, str]], str | None]
    closes: bool = False


def _upgrade(said: Mapping[str, str]) -> str | None:
    return None if UPGRADE_ID.fullmatch(said["upgrade id"]) is None else "apply the config upgrade it offers"


def _release(said: Mapping[str, str]) -> str | None:
    lane, tag = said["propose lane"], said.get("tag name", "")
    if lane not in LANES or RELEASE_TAG.fullmatch(tag) is None:
        return None
    start = f"gh workflow run release.yml -f lane={lane} -f dry-run=false"
    return f"start the release of {tag} on the {lane} lane: {start}; or close the issue to decline it"


def _deploy(said: Mapping[str, str]) -> str | None:
    env, tag = said["propose deploy"], said.get("tag name", "")
    if ENVIRONMENT_NAME.fullmatch(env) is None or RELEASE_TAG.fullmatch(tag) is None:
        return None
    approve = f"gh workflow run operate.yml -f approve={env} -f dry-run=false"
    return f"approve the deploy of {tag} to {env}: {approve}; or close the issue to decline it"


def _incident(said: Mapping[str, str]) -> str | None:
    env = said["incident env"]
    return None if ENVIRONMENT_NAME.fullmatch(env) is None else f"bring {env} back to health, then close the issue"


KINDS = (
    OpenedKind(
        name="config upgrade",
        mark="upgrade",
        key="id",
        label=label_registry.UPGRADE,
        state=None,
        holder=Holder.AGENT,
        takes=Takes.SESSION,
        step=_upgrade,
    ),
    OpenedKind(
        name="release proposal",
        mark="propose",
        key="lane",
        label=label_registry.PROPOSAL,
        state=PROPOSED,
        holder=Holder.MAINTAINER,
        takes=Takes.PERSON,
        step=_release,
        closes=True,
    ),
    OpenedKind(
        name="deploy proposal",
        mark="propose",
        key="deploy",
        label=label_registry.PROPOSAL,
        state=PROPOSED,
        holder=Holder.MAINTAINER,
        takes=Takes.PERSON,
        step=_deploy,
        closes=True,
    ),
    OpenedKind(
        name="incident",
        mark="incident",
        key="env",
        label=None,
        state=INCIDENT,
        holder=Holder.AGENT,
        takes=Takes.ATTENDED,
        step=_incident,
    ),
)
STATES = frozenset(kind.state for kind in KINDS if kind.state is not None)
"""The states a row of KINDS gives: no text on the issue, and no answer to it, moves it to another"""
LOGIN_UNREAD = "the login of the GitHub App in [agents] app_id isn't known here"


@dataclass(frozen=True, slots=True)
class Wrote:
    """An issue's author as GitHub gives it: the login (a Bot's with `[bot]`), the association, and whether it is
    a Bot, which a User named like one never is. Unlike an `Author` it holds a login or an association the model
    refuses, so that issue still reads as an outsider's (#3092)"""

    login: str
    association: str
    bot: bool

    @property
    def workflow(self) -> bool:
        return self.bot and same_login(self.login, WORKFLOW_BOT)


@dataclass(frozen=True, slots=True)
class Opened:
    """What an issue says of its kind: its labels and the pairs that open its body"""

    labels: Container[str]
    pairs: Sequence[Marker]


@dataclass(frozen=True, slots=True)
class Written:
    """Who wrote an issue and, where shipmill did, the row of its kind and that row's step. Of an UNKNOWN one, the row
    and the step it has if the App wrote it"""

    origin: WrittenBy
    kind: OpenedKind | None = None
    step: str = ""

    @property
    def any_session(self) -> bool:
        """Whether an unattended session may act on the issue, as far as who wrote it says (D-16)"""
        if self.origin is WrittenBy.SHIPMILL:
            return self.kind is None or self.kind.takes is Takes.SESSION
        return self.origin is WrittenBy.PERSON

    def verdict(self, wrote: Wrote, trusted_only: bool) -> tuple[str, str] | None:
        """The state and note the issue reads as before any other rule, None where it reads as any trusted
        issue does. trusted_only: the reader is an unattended gate's (D-16)"""
        if self.origin is WrittenBy.UNKNOWN:  # not known where it turns on whether the App wrote it or an outsider did
            own = replace(self, origin=WrittenBy.SHIPMILL).verdict(wrote, trusted_only)
            if own == replace(self, origin=WrittenBy.OUTSIDER).verdict(wrote, trusted_only):
                return own
            return AUTHOR_UNKNOWN, f"opened by @{wrote.login}, which may be shipmill: {LOGIN_UNREAD}"
        if self.origin is WrittenBy.OUTSIDER:
            note = f"opened by @{wrote.login} ({wrote.association.lower()})"
            return ("UNTRUSTED", note) if trusted_only else None
        if self.kind is None or self.kind.state is None:
            return None
        if self.kind.takes is Takes.ATTENDED and not trusted_only:
            return None
        return self.kind.state, self.step


def origin(
    wrote: Wrote,
    opened: Callable[[], Opened],
    bot_login: str | None,
    incident: str = label.INCIDENT,
    app_unread: bool = False,
) -> Written:
    """Who wrote an issue. opened is asked of the App's and the workflows' Bot's issue alone, so nothing an
    outsider or a person wrote is read for it. incident: the repository's [operate] incident_label. app_unread: the
    config names an App and bot_login is None for want of its login, so any other Bot may be that App, save one an
    OWNER, MEMBER or COLLABORATOR association makes a trusted person's whoever it is (D-16, #4032)"""
    app = app_of(bot_login)
    if app is not None and same_login(wrote.login, app):
        kind, step = kind_of(opened(), incident)
        return Written(WrittenBy.SHIPMILL, kind, step)
    if wrote.workflow:
        kind, step = kind_of(opened(), incident)
        return Written(WrittenBy.OUTSIDER) if kind is None else Written(WrittenBy.SHIPMILL, kind, step)
    if app_unread and wrote.bot and wrote.association not in TRUSTED:  # #4032: a trusted one is a person's (D-16)
        return Written(WrittenBy.UNKNOWN, *kind_of(opened(), incident))
    return Written(WrittenBy.PERSON if trusted(wrote.login, wrote.association, bot_login) else WrittenBy.OUTSIDER)


def kind_of(opened: Opened, incident: str) -> tuple[OpenedKind | None, str]:
    """The row an issue's label and opening pairs name, and its step; no row for an issue of none"""
    if not opened.pairs:
        return None, ""
    said: dict[str, str] = {}
    for pair in opened.pairs:
        for key, value in pair.values.items():
            if isinstance(value, Token):
                said.setdefault(f"{pair.kind} {key}", value.text)
    first = opened.pairs[0]
    named = [k for k in KINDS if k.mark == first.kind and k.key in first.values]
    if len(named) != 1 or (named[0].label or incident) not in opened.labels:
        return None, ""  # a proposal naming both a lane and an environment is neither
    step = named[0].step(said)
    return (None, "") if step is None else (named[0], step)


def _carried(first: Marker, labels: Labels) -> bool:
    """Whether an issue opening with first carries the label of the kind it names; where that is the config's own,
    which a cached read doesn't know, whether it carries any, and `origin`, which knows it, decides"""
    named = [k for k in KINDS if k.mark == first.kind and k.key in first.values]
    return bool(labels) and any(k.label is None or k.label in labels for k in named)


def whole_pairs(pairs: Iterable[Marker | Malformed]) -> tuple[Marker, ...]:
    """The pairs that open a text, as codec.opening gives them, up to the first malformed one"""
    found: list[Marker] = []
    for pair in pairs:
        if isinstance(pair, Malformed):
            break
        found.append(pair)
    return tuple(found)


def fact_pairs(marks: Iterable[Marker]) -> tuple[Marker, ...]:
    """whole_pairs over a text's parsed markers, by where each stood: the first opens the text, and each next one's
    line is two below, its visible line between them"""
    found: list[Marker] = []
    line = 0
    for mark in marks:
        spot = mark.spot
        if spot is None or not (spot.line == line + 2 if found else spot.head):
            break
        line = spot.line
        found.append(mark)
    return tuple(found)


def body_marks(
    body: str, author: Author, labels: Labels, at: dt.datetime, repo: tuple[str, str], app: str | None
) -> tuple[bool, tuple[Marker, ...], tuple[Malformed, ...]]:
    """What an item's facts keep of its body: whether it is shipmill's own (D-62), its markers and its malformed
    lines. Where the App is set, D-62 calls a body the workflows' Bot wrote nobody's own; of that one the facts keep
    a registered kind's pair that opens it, where the issue carries the kind's label, the tag under it and its agent
    marker, and nothing else its text holds"""
    own = own_text(body, author, app)
    marks, malformed = text_marks(body, author, at, repo, app)
    if own or not Wrote(author.login, author.association.value, author.bot).workflow:
        return own, marks, malformed
    said = text_marks(body, author, at, repo)[0]
    found = fact_pairs(said)
    if not found or not _carried(found[0], labels):
        return own, marks, malformed
    kept = [pair for n, pair in enumerate(found) if n == 0 or pair.kind == "tag"]
    return True, (*kept, *(mark for mark in said if mark.kind == codec.AGENT_KIND)), ()
