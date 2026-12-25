"""What the operations that compose a whole record from its parts share, a question, a decided comment
and a triage verdict (spec 150): the rules on the words given, an earlier run's record, and the write"""

from collections.abc import Callable, Iterable
from typing import Protocol

from shipmill.domain.author import trusted
from shipmill.domain.grammar import LOGIN
from shipmill.domain.items.answers import opening
from shipmill.domain.items.change import Commented
from shipmill.domain.items.hub import Comments, ItemLabels, Texts, Threads
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.leaks import LeakRefused
from shipmill.domain.marks.agent_marker import BODY_LIMIT, carries, marked, unmarked
from shipmill.domain.marks.codec import marker_like
from shipmill.domain.marks.mention import bare_mention
from shipmill.domain.marks.question_family import NOTE_KIND, RELAY_KIND
from shipmill.ops.done import NOTHING, Done
from shipmill.ops.effect import Writes, reported
from shipmill.ops.refusal import Code, Refusal
from shipmill.policy.decide import ReleaseZone, Zone

ZONES = frozenset(zone.value for zone in (*Zone, *ReleaseZone))
"""Every zone id a record may name"""


class RepoLabels(Protocol):
    def has_label(self, name: str) -> bool: ...

    def ensure_label(self, name: str) -> None: ...


class RecordHub(Threads, Comments, ItemLabels, Protocol):
    """What a composed record is written through"""


# -- the rules on what a record is given ---------------------------------------------------------


def bad(why: str, rule: str | None = None) -> Refusal:
    return Refusal(Code.BAD_ARGUMENTS, why, rule=rule)


def login(to: str) -> str:
    """The login a `--to` names, its `@` left out"""
    return to.removeprefix("@")


def nobody(to: str) -> Refusal | None:
    """The refusal of a `--to` that names no login"""
    if LOGIN.fullmatch(login(to)) is not None:
        return None
    return bad(f"--to names no GitHub login ({to!r}); give the person the record waits on")


def unknown_zone(zone: str | None) -> Refusal | None:
    """The refusal of a zone left out, or of one that is no zone id (D-130)"""
    if zone in ZONES:
        return None
    found = "no --zone is given" if zone is None else f"--zone {zone!r} is no zone id"
    said = f"{found}, so a reader can't tell whose decision it is; zone ids: {', '.join(sorted(ZONES))}"
    return Refusal(Code.UNKNOWN_ZONE, said, "give --zone, `unknown` when none fits")


def in_words(texts: Iterable[str]) -> list[Refusal]:
    """The refusals of the caller's texts, each rule once: a bare mention, and a line that would read as a
    marker, so as another record"""
    given, found = tuple(texts), []
    named = next((who for who in map(bare_mention, given) if who is not None), None)
    if named is not None:
        said = f"the text mentions `@{named}` bare, which GitHub emails; the record mentions the person of --to alone"
        found.append(Refusal(Code.MENTION, said, f"write the login in a code span: `@{named}`"))
    marker = next((line for text in given for line in text.splitlines() if marker_like(line)), None)
    if marker is not None:
        said = (
            f"a line of the text is a shipmill marker ({marker.strip()[:60]!r}), so it would read as another record;"
            " the command writes every marker of its own"
        )
        found.append(Refusal(Code.RECORD_MARKER, said, "quote a marker in prose without its `<!--` line"))
    return found


def unsendable(hub: Texts, body: str) -> list[Refusal]:
    """The refusals of a record GitHub or the leak check wouldn't take, to be told with the others"""
    size = len(marked(body))
    if size > BODY_LIMIT:
        said = f"the record would be {size:,} characters, over GitHub's limit of {BODY_LIMIT:,}"
        return [Refusal(Code.TOO_LONG, said, "shorten the text")]
    try:
        hub.vet(body)
    except LeakRefused as error:
        return list(reported(error).refusals)
    return []


# -- an earlier run's record, and the write ------------------------------------------------------


def by_person(thread: Thread, post: Post) -> bool:
    """Whether a trusted person wrote the comment, and not shipmill in their name"""
    ours = same_login(post.author.login, thread.viewer) and carries(post.body)
    return not ours and trusted(post.author.association, post.author.login, post.author.bot)


def standing(thread: Thread, body: str, same: Callable[[str], str] | None = None) -> Post | None:
    """The record an earlier run posted with this body, while it stands: None once a trusted person wrote
    after it, or shipmill recorded their words or wrote another of its kind. `same`, given a posted text,
    is the body as this run would have written it then, for one that holds a time"""
    ours = opening(marked(body))
    for post in reversed(thread.posts):
        if by_person(thread, post):
            return None
        found = opening(post.body) if same_login(post.author.login, thread.viewer) and carries(post.body) else None
        if found is not None and found.kind in (RELAY_KIND, NOTE_KIND):
            return None
        if found is None or ours is None or found.kind != ours.kind:
            continue
        wanted = body if same is None else same(post.body)
        return post if post.edited is None and unmarked(post.body) == wanted.rstrip() else None
    return None


def write(
    hub: RecordHub, labels: RepoLabels, thread: Thread, body: str, posted: Post | None, label: str | None
) -> tuple[str | None, Done]:
    """The record posted, unless an earlier run left it as posted, then its label put on the item, None
    for one with none. A label the repo lacks is made first, so one that can't be made leaves nothing
    written. The body is vetted by then. Gives the record's URL and what was written"""
    adds = label is not None and label not in thread.labels
    if label is not None and adds and not labels.has_label(label):
        labels.ensure_label(label)
    url = None if posted is None else posted.url
    if posted is not None and not adds:
        return url, NOTHING
    with Writes() as writes:
        if posted is None:
            made: Commented = writes.made(hub.comment(thread.ref, body))
            url = made.url
        if label is not None and adds:
            writes.made(hub.add_label(thread, label))
    return url, writes.done
