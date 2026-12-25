"""Spec 073: the history of the files a pull request touches, for its reviewer to check the change
against: the reverts, the settled decisions, the incidents and postmortems, and the other open pull
requests. The rules that pick each item, over what git and GitHub gave; the reads are
`store.area_log` and `forge.area_reads`.

Text from an author who is no OWNER, MEMBER or COLLABORATOR, nor the App, is never kept (D-16):
the item says so in its place"""

import datetime as dt
import posixpath
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from shipmill.domain import author as author_rules
from shipmill.domain.author import Author
from shipmill.domain.grammar import (
    MERGED_PULL,
    NAMED_PULL,
    REVERTS_COMMIT,
    REVERTS_PULL,
    SQUASHED_PULL,
    path_named,
)
from shipmill.domain.items import readings
from shipmill.domain.items.item_marks import HOME
from shipmill.domain.items.readings import Text
from shipmill.domain.marks import agent_marker, codec
from shipmill.domain.marks.question_family import is_decided, is_question

UNTRUSTED = "(untrusted author, text left out)"
ANSWER_CHARS = 600  # an answer's text is cut here, then `…` (S-073-2)
GHOST = "ghost"  # a deleted account, as GitHub names it

# -- what the reads give -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Span:
    """What the history covers: from start to end, which is `--before`'s commit or now"""

    start: dt.datetime
    end: dt.datetime
    before: str | None = None  # the --before commit's full SHA

    def holds(self, at: dt.datetime) -> bool:
        """S-073-7: with --before, only what came strictly before that commit"""
        return at >= self.start and not (self.before is not None and at >= self.end)


@dataclass(frozen=True, slots=True)
class PullText:
    """A pull request a commit's subject or a revert names, with its comments, oldest first"""

    number: int
    title: str
    body: str
    merged: bool
    author: Author
    comments: tuple[Text, ...] = ()


@dataclass(frozen=True, slots=True)
class IncidentIssue:
    """An issue labelled [operate] incident_label; closed None while it is open"""

    number: int
    title: str
    body: str
    created: dt.datetime
    closed: dt.datetime | None
    author: Author


@dataclass(frozen=True, slots=True)
class OpenPull:
    """An open pull request; files is None when it changes more files than are read with it"""

    number: int
    title: str
    head: str
    created: dt.datetime
    author: Author
    files: tuple[str, ...] | None


@dataclass(frozen=True, slots=True)
class PostmortemFile:
    """A file under docs/postmortems/: its newest change in the span, and its text at its end"""

    path: str
    changed: dt.datetime
    text: str


@dataclass(frozen=True, slots=True)
class Logged:
    """A commit on the default branch that changed a touched file"""

    sha: str
    date: dt.datetime
    message: str
    files: tuple[str, ...]  # the touched files it changed

    @property
    def subject(self) -> str:
        return self.message.split("\n", 1)[0].strip()

    @property
    def pull(self) -> int | None:
        """The pull request its squash or merge subject names"""
        found = SQUASHED_PULL.search(self.subject) or MERGED_PULL.match(self.subject)
        return None if found is None else int(found.group(1))

    @property
    def reverted_commits(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(REVERTS_COMMIT.findall(self.message)))

    @property
    def is_revert(self) -> bool:
        return bool(self.reverted_commits) or self.subject.startswith('Revert "')


# -- the items -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True)
class Revert:
    """S-073-1: a commit that reverts another, or whose pull request does"""

    id: str = ""
    kind: Literal["revert"] = "revert"
    commit: str
    pull: int | None
    title: str
    reverts: tuple[str, ...]
    files: tuple[str, ...]
    date: dt.datetime
    author: str | None
    trusted: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class SettledDecision:
    """S-073-2: a question with its answer, or a decided comment with whether a veto followed it"""

    id: str = ""
    kind: Literal["settled decision"] = "settled decision"
    pull: int
    title: str
    decision: Literal["question", "decided"]
    answer: str | None
    vetoed: bool | None
    question: str
    author: str
    files: tuple[str, ...]
    date: dt.datetime
    trusted: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class Incident:
    """S-073-3: an incident issue, or a postmortem, that names a touched file or its directory"""

    id: str = ""
    kind: Literal["incident", "postmortem"]
    issue: int | None
    path: str | None
    title: str
    state: Literal["open", "closed", "postmortem"]
    files: tuple[str, ...]
    date: dt.datetime
    author: str | None
    trusted: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenPullRequest:
    """S-073-4: another open pull request that changes a touched file"""

    id: str = ""
    kind: Literal["open pull request"] = "open pull request"
    pull: int
    title: str
    head: str | None
    author: str | None
    files: tuple[str, ...]
    date: dt.datetime
    trusted: bool


def numbered[T: (Revert, SettledDecision, Incident, OpenPullRequest)](items: Sequence[T], first: int) -> tuple[T, ...]:
    """S-073-5: the items with their ids, `H-<n>` counted from first"""
    return tuple(replace(item, id=f"H-{first + n}") for n, item in enumerate(items))


# -- trust ---------------------------------------------------------------------------------------


def named_login(author: Author) -> str | None:
    """An author's login as an item shows it: a Bot's without `[bot]`; None for a deleted account"""
    return None if author.login.lower() == GHOST else author.login.removesuffix("[bot]")


class Trust:
    """D-16: a trusted author, or the App of [agents] app_id. app_of asks GitHub the id of the App
    with a slug, None when it has none; each is asked once"""

    def __init__(self, app_id: int | None, app_of: Callable[[str], int | None]) -> None:
        self._app_id = app_id
        self._app_of = app_of
        self._apps: dict[str, bool] = {}

    def __call__(self, author: Author) -> bool:
        if author.login.lower() == GHOST:
            return False
        if author_rules.trusted(author.association, author.login, author.bot):
            return True
        if not author.bot or self._app_id is None:
            return False
        slug = author.login.removesuffix("[bot]")
        if slug not in self._apps:
            self._apps[slug] = self._app_of(slug) == self._app_id
        return self._apps[slug]


# -- reverts -------------------------------------------------------------------------------------


def _reverted_pulls(body: str, slug: str) -> tuple[int, ...]:
    """The numbers a body's `Reverts #M` or `Reverts <this repo>#M` lines name"""
    found = [REVERTS_PULL.match(line) for line in body.splitlines()]
    ours = [m for m in found if m is not None and (m[1] is None or m[1].lower() == slug.lower())]
    return tuple(dict.fromkeys(int(m[2]) for m in ours))


def _revert(commit: Logged, pulls: Mapping[int, PullText], slug: str) -> tuple[PullText | None, tuple[int, ...]]:
    """The pull request a commit's subject names, if GitHub has it, and the ones its body reverts"""
    pull = None if commit.pull is None else pulls.get(commit.pull)
    return pull, (() if pull is None or not pull.merged else _reverted_pulls(pull.body, slug))


def named(commits: Sequence[Logged], pulls: Mapping[int, PullText], slug: str, trust: Trust) -> set[int]:
    """The pull requests a trusted revert's title names (`#M`, as `git revert` of a squash commit
    quotes it) or its `Reverts #M` lines do (GitHub's Revert button, whose title quotes the undone
    pull request's): the title takes their authors' trust too (D-16)"""
    numbers: set[int] = set()
    for commit in commits:
        pull, undone = _revert(commit, pulls, slug)
        if (commit.is_revert or undone) and (pull is None or trust(pull.author)):
            title = commit.subject if pull is None else pull.title
            numbers.update(int(n) for n in NAMED_PULL.findall(title))
            numbers.update(undone)
    return numbers


def reverts(commits: Sequence[Logged], pulls: Mapping[int, PullText], slug: str, trust: Trust) -> list[Revert]:
    """S-073-1: a commit whose message reverts a commit, or whose subject starts `Revert "`, and a
    merged pull request whose body has a `Reverts #M` line, one item per commit"""
    items = []
    for commit in commits:
        pull, undone = _revert(commit, pulls, slug)
        if not commit.is_revert and not undone:
            continue
        # a commit no pull request names was pushed to the default branch, by someone who may
        trusted = True if pull is None else trust(pull.author)
        title = commit.subject if pull is None else pull.title
        # a title quoting a pull request it names, or one its body reverts, is that author's text
        quoted = {int(n) for n in NAMED_PULL.findall(title)} | set(undone)
        trusted = trusted and all(trust(pulls[n].author) for n in sorted(quoted) if n in pulls)
        items.append(
            Revert(
                commit=commit.sha,
                pull=None if pull is None else pull.number,
                title=title if trusted else UNTRUSTED,
                reverts=(*(f"#{n}" for n in undone), *(sha[:12] for sha in commit.reverted_commits)),
                files=commit.files,
                date=commit.date,
                author=None if pull is None else named_login(pull.author),
                trusted=trusted,
            )
        )
    return items


# -- settled decisions ---------------------------------------------------------------------------


# the words `decision ask` and `decision decide` write before the sentence, after the login it asks
ASKED = "Decision needed:"
TAKEN = "Decided without waiting:"


def sentence(body: str) -> str:
    """The first sentence of a question or a decided comment, for a reader that shows what was asked
    or decided (C-5): the text past its opening pairs and without the agent's, from the line that
    says `Decision needed:` or `Decided without waiting:` (a re-ask has a `Relay not counted:` line
    above it), past that label and the logins before it. A text with no such line, a proposal, is
    read from its start; one with no sentence's end is given whole"""
    lines = codec.past_opening(agent_marker.stripped(body)).splitlines()
    start = next((n for n, line in enumerate(lines) if ASKED in line or TAKEN in line), 0)
    words = " ".join(lines[start:]).split()
    while words and words[0].startswith(("@", "`@")):
        words.pop(0)
    text = " ".join(words).removeprefix(ASKED).removeprefix(TAKEN).strip()
    said: list[str] = []
    for word in text.split():
        said.append(word)
        if word.endswith((".", "?", "!")):
            break
    return " ".join(said)


def by_person(text: Text) -> bool:
    """D-16, D-62: a comment that can be a person's answer or veto: a trusted person's, not a Bot's
    or a deleted account's, and not carrying the agent marker"""
    author = text.author
    if author.bot or author.login.lower() == GHOST:
        return False
    return not agent_marker.carries(text.body) and author_rules.trusted(author.association, author.login)


def _cut(text: str) -> str:
    """S-073-2: an answer's text, at most ANSWER_CHARS characters, then `…`"""
    text = text.strip()
    return text if len(text) <= ANSWER_CHARS else text[:ANSWER_CHARS] + "…"


def _answer(later: Sequence[Text], trust: Trust) -> Text | None:
    """A question's answer: the first comment after it by a person (`by_person`) that is no
    question itself, before the next trusted question; None while it waits"""
    for comment in later:
        asks = is_question(comment.body)
        if asks and trust(comment.author):
            return None
        if not asks and by_person(comment):
            return comment
    return None


def _vetoes(comments: Sequence[Text], trust: Trust) -> tuple[bool, ...]:
    """Whether each comment is a person's veto (spec 030): its reading, bound to it by the readings
    comment of the App or, with none, of a trusted author, records `veto=yes` (spec 160 section 3)"""
    app = next(
        (c.author.login for c in comments if c.author.bot and agent_marker.carries(c.body) and trust(c.author)), None
    )
    bound = readings.bound_each(comments, HOME, app, None)
    return tuple(by_person(c) and readings.says(reading, "veto") for c, reading in zip(comments, bound, strict=True))


def settled(
    commits: Sequence[Logged], pulls: Mapping[int, PullText], number: int, span: Span, trust: Trust
) -> list[SettledDecision]:
    """S-073-2: on each pull request a squash or merge subject in the log names, other than the one
    under review, a needs-decision question by the App or a trusted person with its first answer by
    the protocol's reply rules (D-62), and each decided comment by the App or a trusted person with
    whether a person's veto followed it; only comments dated before the span's end count
    (S-073-7). Newest first, by the answer's or the decided comment's date"""
    files: dict[int, list[str]] = {}
    for commit in commits:
        if commit.pull is not None and commit.pull != number:
            shared = files.setdefault(commit.pull, [])
            shared.extend(name for name in commit.files if name not in shared)
    items = []
    for pull_number, shared in files.items():
        pull = pulls.get(pull_number)
        if pull is None:
            continue
        comments = [c for c in pull.comments if c.at < span.end]
        vetoes = _vetoes(pull.comments, trust)
        trusted = trust(pull.author)
        for i, comment in enumerate(comments):
            if not trust(comment.author):
                continue
            decision: Literal["question", "decided"]
            if is_question(comment.body):
                found = _answer(comments[i + 1 :], trust)
                if found is None:
                    continue
                decision, answer, vetoed, by = "question", _cut(found.body), None, found
            elif is_decided(comment.body):
                vetoed = any(vetoes[i + 1 : len(comments)])
                decision, answer, by = "decided", None, comment
            else:
                continue
            items.append(
                SettledDecision(
                    pull=pull_number,
                    title=pull.title if trusted else UNTRUSTED,
                    decision=decision,
                    answer=answer,
                    vetoed=vetoed,
                    question=sentence(comment.body),
                    author=by.author.login.removesuffix("[bot]"),
                    files=tuple(shared),
                    date=by.at,
                    trusted=trusted,
                )
            )
    return sorted(items, key=lambda item: item.date, reverse=True)


# -- incidents and postmortems -------------------------------------------------------------------


def names(text: str, touched: Sequence[str]) -> tuple[str, ...]:
    """S-073-3: the touched files text names, and the directories holding them it names (with a
    trailing `/`), in the touched files' order, each once"""
    found: list[str] = []
    for path in touched:
        if path not in found and path_named(path, directory=False).search(text):
            found.append(path)
        folder = posixpath.dirname(path)
        if folder and f"{folder}/" not in found and path_named(folder, directory=True).search(text):
            found.append(f"{folder}/")
    return tuple(found)


def incidents(
    issues: Sequence[IncidentIssue],
    postmortems: Sequence[PostmortemFile],
    touched: Sequence[str],
    span: Span,
    trust: Trust,
) -> list[Incident]:
    """S-073-3: each incident issue, open or closed in the span, whose title or body names a touched
    file or its directory, and each postmortem whose text does, newest first"""
    items = []
    for issue in issues:
        if issue.created >= span.end or (issue.closed is not None and issue.closed < span.start):
            continue
        files = names(f"{issue.title}\n{issue.body}", touched)
        if not files:
            continue
        trusted = trust(issue.author)
        items.append(
            Incident(
                kind="incident",
                issue=issue.number,
                path=None,
                title=issue.title if trusted else UNTRUSTED,
                state="closed" if issue.closed is not None and issue.closed < span.end else "open",
                files=files,
                date=issue.created,
                author=named_login(issue.author),
                trusted=trusted,
            )
        )
    for file in postmortems:
        files = names(file.text, touched)
        if not files:
            continue
        heading = (line[2:].strip() for line in file.text.splitlines() if line.startswith("# "))
        items.append(
            Incident(
                kind="postmortem",
                issue=None,
                path=file.path,
                title=next(heading, file.path),
                state="postmortem",
                files=files,
                date=file.changed,
                author=None,
                trusted=True,
            )
        )
    return sorted(items, key=lambda item: item.date, reverse=True)


# -- open pull requests --------------------------------------------------------------------------


def open_pulls(
    pulls: Sequence[OpenPull],
    number: int,
    touched: Sequence[str],
    span: Span,
    files_of: Callable[[int], Sequence[str]],
    trust: Trust,
) -> list[OpenPullRequest]:
    """S-073-4: every other open pull request that changes a touched file, newest first; with
    --before, only those opened before it. files_of reads the files of one that changes too many to
    be read with it"""
    items = []
    for pull in pulls:
        if pull.number == number or pull.created >= span.end:
            continue
        changed = set(files_of(pull.number) if pull.files is None else pull.files)
        shared = tuple(name for name in touched if name in changed)
        if not shared:
            continue
        trusted = trust(pull.author)
        items.append(
            OpenPullRequest(
                pull=pull.number,
                title=pull.title if trusted else UNTRUSTED,
                head=pull.head if trusted else None,
                author=named_login(pull.author),
                files=shared,
                date=pull.created,
                trusted=trusted,
            )
        )
    return sorted(items, key=lambda item: item.date, reverse=True)
