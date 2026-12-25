"""`review record` (spec 055): the App's record of a review of a pull request's head, which the merge
gate counts a landing by.

The record is a review on the head: its opening pairs (`domain.marks.review_marks`), the reviewer's
report, and the landing level `decide classify --pr` gives at the head with its evidence"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import REVIEW_WRITER, SHA
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.review_hub import PullReview, PushedCommit, Reviews
from shipmill.domain.marks import review_marks
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.review_marks import Counts
from shipmill.domain.reference import ItemRef
from shipmill.ops.effect import Effect, Writes
from shipmill.ops.progress import pairs_in
from shipmill.ops.refusal import Code, Refusal, Refused, collect, refuse
from shipmill.ops.result import Result

NAME = "review record"
COMMITS_CAP = 250  # GitHub lists no more commits of a pull request, so a list that long may be cut
LANDING = "\n\n## Landing\n\n"
FORM = "--findings is confirmed=N,rejected=N,minor=N, each key once with a whole number of 0 or more"


@dataclass(frozen=True, slots=True, kw_only=True)
class Review:
    """What `review record` is given: the pull request, and the rest as typed; verdict is merge or refuse"""

    number: int
    head: str
    verdict: str
    writer: str
    report: str
    findings: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ReviewRecorded(Result):
    """A pull request's record: its head, the verdict and the review's URL. `already` is true when an
    earlier run had posted it, so this one posted nothing"""

    item: ItemRef
    head: str
    verdict: str
    review: str
    already: bool = False


def counts(text: str) -> Counts:
    """`confirmed=N,rejected=N,minor=N`, the keys in any order"""
    found: dict[str, int] = {}
    for part in text.split(","):
        key, sep, value = part.partition("=")
        if not sep:
            raise ShipmillError(f"{FORM}; {part!r} in {text!r} is not key=N")
        if key not in review_marks.COUNTED:
            raise ShipmillError(f"{FORM}; {key!r} in {text!r} is not one of {', '.join(review_marks.COUNTED)}")
        if key in found:
            raise ShipmillError(f"{FORM}; {key} is given twice in {text!r}")
        if not (value.isascii() and value.isdigit()):
            raise ShipmillError(f"{FORM}; {key}={value!r} in {text!r} is not a whole number of 0 or more")
        found[key] = int(value)
    missing = [key for key in review_marks.COUNTED if key not in found]
    if missing:
        raise ShipmillError(f"{FORM}; {text!r} lacks {', '.join(missing)}")
    return Counts(**found)


def record(hub: Reviews, given: Review, landing: Callable[[str], Sequence[str]]) -> Effect[ReviewRecorded]:
    """The review of the pull request's head, unless an earlier run left it as the App's newest record.
    landing gives the landing level and its evidence at the head, and raises where it can't"""
    head, writer, report = given.head.lower(), given.writer.lower(), given.report.strip("\n")
    found, unread = _counts(given.findings)
    collect(
        _bad(
            SHA.fullmatch(head),
            f"--head is the reviewed head's full SHA, 40 hex characters; got {given.head!r}",
            "S-055-16",
        ),
        _bad(
            REVIEW_WRITER.fullmatch(writer),
            "--writer is the recording session's id, letters, digits, and dashes of 1 to 64 characters; "
            f"got {given.writer!r}",
            "S-118-6",
        ),
        unread or _contradicted(given.verdict, found),
        *pairs_in(report, composed=review_marks.KINDS),
    )
    bot = hub.bot()
    if bot is None:
        said = "a review record is the App's, and .github/shipmill.toml sets no [agents] app_id; nothing was written"
        raise refuse(Code.APP_ALONE, said)
    if report:
        hub.vet(report)  # before any read of the pull request, and by the report's own line numbers
    ref = ItemRef(hub.repo, given.number)
    current = hub.head(given.number)
    if current != head:
        raise head_moved(given.number, head, current)
    collect(_pushed(given.number, writer, hub.commits(given.number)))
    opening = review_marks.pairs(given.verdict, found, writer)
    said = "\n\n".join(part for part in (opening, report) if part)
    body = said + LANDING + "\n".join(f"- {line}" for line in landing(head))
    earlier = _earlier(hub.reviews(given.number), bot, head, body)
    if earlier is not None:
        return Effect(_recorded(given, ref, head, earlier, already=True), Writes().done)
    with Writes() as writes:
        made = writes.made(hub.review(ref, head, body))
    return Effect(_recorded(given, ref, head, made.url), writes.done)


def head_moved(number: int, head: str, current: str) -> Refused:
    """The refusal of a review whose head is no longer the pull request's"""
    said = f"--head {head} is not #{number}'s current head, {current}: the pull request moved since the review, "
    fix = "so review its current head and record that; nothing was written"
    return refuse(Code.HEAD_MOVED, said + fix, rule="S-055-16")


def _recorded(given: Review, ref: ItemRef, head: str, url: str, *, already: bool = False) -> ReviewRecorded:
    return ReviewRecorded(NAME, item=ref, head=head, verdict=given.verdict, review=url, already=already)


def _bad(good: object, message: str, rule: str) -> Refusal | None:
    return None if good else Refusal(Code.BAD_ARGUMENTS, f"{message}; nothing was read or written", rule=rule)


def _counts(text: str | None) -> tuple[Counts | None, Refusal | None]:
    if text is None:
        return None, None
    try:
        return counts(text), None
    except ShipmillError as error:
        return None, Refusal(Code.BAD_ARGUMENTS, str(error), rule="S-075-5")


def _contradicted(verdict: str, found: Counts | None) -> Refusal | None:
    """A refusal stands on a confirmed finding, and a confirmed finding refuses"""
    if found is None or (verdict == "refuse") == (found.confirmed > 0):
        return None
    why = (
        "the second look confirmed no finding, so record --verdict merge with these counts"
        if verdict == "refuse"
        else "a confirmed finding refuses, so record --verdict refuse"
    )
    said = f"--verdict {verdict} with --findings confirmed={found.confirmed}: {why}; nothing was written"
    return Refusal(Code.BAD_ARGUMENTS, said, rule="S-075-5")


def _pushed(number: int, writer: str, commits: Sequence[PushedCommit]) -> Refusal | None:
    """A session that pushed a commit to the pull request records no review of it"""
    if len(commits) >= COMMITS_CAP:
        said = f"#{number} lists {len(commits)} commits, GitHub's cap, so the list may be cut and can't show that "
        return Refusal(Code.COMMITS_UNREAD, f"{said}session {writer} pushed none of them; nothing was written")
    own = next((commit for commit in commits if writer in commit.sessions()), None)
    if own is None:
        return None
    said = f"session {writer} pushed commit {own.sha[:7]} to #{number}, so its review is another session's"
    return Refusal(Code.REVIEWER_PUSHED, f"{said}; nothing was written", rule="S-118-7")


def _earlier(reviews: Sequence[PullReview], bot: str, head: str, body: str) -> str | None:
    """The URL of the App's newest record, when it says the same of the same head, its landing
    included. An older one that does isn't enough: the merge gate reads the newest"""
    own = [r for r in reviews if same_login(r.login, bot) and review_marks.read(r.body) is not None]
    if not own or own[-1].commit != head:
        return None
    return own[-1].url if _lines(own[-1].body) == _lines(marked(body)) else None


def _lines(text: str) -> list[str]:
    return [line.rstrip() for line in text.strip().splitlines()]
