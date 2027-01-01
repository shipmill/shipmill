"""Whether a review on record covers the head the merge gate judges (spec 055): the newest record
`shipmill review record` wrote, by another session than any that pushed to the pull request (spec 118), or
a trusted person's approval"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from shipmill.domain import author
from shipmill.domain.gate.merge_verdict import moment
from shipmill.domain.gate.review_facts import GivenReview, PullCommit
from shipmill.domain.grammar import SESSION_TRAILER, SHA
from shipmill.domain.marks import agent_marker, review_marks
from shipmill.ops.gate_reason import Reason
from shipmill.ops.refusal import Code

REVIEW_REFUSALS = (Code.REVIEW_REFUSES, Code.REVIEW_UNCONFIRMED)
"""S-167-2, S-167-4: a record that refuses the judged head keeps the files: lines asked; any other reason it
isn't reviewed yet waits on the review instead"""
NO_REVIEW = "no review of {sha7} on record; review it, then record it with shipmill review record"
REVIEW_REFUSED = (
    "the newest review of {sha7} on record refuses it on {confirmed} confirmed finding(s); fix them, review it "
    "again, then record it with shipmill review record"
)
REVIEW_UNVERIFIED = (
    "the newest review of {sha7} on record refuses it on findings no second reviewer checked; verify them "
    "(reviewer-brief.md, Verify a refusal), then record it again"
)
COMMITS_CAP = 250  # GitHub lists at most 250 commits of a pull request, so a list that long may be cut
NO_WRITER = (
    "the review of {sha7} on record names no writer; review it again, then record it with shipmill review record"
)
TOO_MANY_COMMITS = (
    "#{number} has 250 commits or more, more than the gate reads, so no record shows its review is another "
    "session's; a person's approval of {sha7} lands it"
)
WRITER_PUSHED = (
    "the review of {sha7} on record is by session {writer}, which pushed commit {c7} to it; review it in another "
    "session, then record it with shipmill review record"
)
NO_SESSION = (
    "commit {c7} names no session, so no record shows its review is another session's; a person's approval of "
    "{sha7} lands it"
)

type Commits = Callable[[], tuple[PullCommit, ...]]


@dataclass(frozen=True, slots=True)
class HeadReview:
    """The judged head of pull request number, and what its reviews are read against. covers says whether a
    review of another commit covers it, commits are the pull request's, read only past a record's writer"""

    number: int
    head: str
    bot_login: str | None
    covers: Callable[[str], bool]
    commits: Commits

    def missing(self, reviews: Sequence[GivenReview], approvals: bool = True) -> str:
        """Why no review on record covers the head, "" when one does: the newest record covering it, else, with
        approvals, a trusted person's approval (S-167-2: an accepted scope answer carries only on the record).
        A person's approval they withdrew by a later Request changes counts for nothing (S-055-14). A merge
        record that isn't another session's reads as none, and its line is why"""
        sha7 = self.head[:7]
        records = [
            (review.commit, kind, review)
            for at, review in enumerate(reviews)
            if (kind := record_of(review, self.bot_login)) is not None
            and not (kind == "approved" and withdrawn(review.login, reviews[at + 1 :]))
            and review.commit is not None
            and SHA.fullmatch(review.commit)
        ]
        why: str = Reason(Code.UNREVIEWED_HEAD, NO_REVIEW.format(sha7=sha7))
        for commit, kind, review in reversed(records):
            if kind == "approved" or not self._covers(commit):
                continue
            record = review_marks.read(review.body)
            if kind == "refuse":
                if record is None or record.findings is None:
                    return Reason(Code.REVIEW_UNCONFIRMED, REVIEW_UNVERIFIED.format(sha7=sha7))
                refused = REVIEW_REFUSED.format(sha7=sha7, confirmed=record.findings.confirmed)
                return Reason(Code.REVIEW_REFUSES, refused)
            why = not_independent(None if record is None else record.writer, self.commits, self.number, sha7)
            if not why:
                return ""
            break
        if approvals and any(kind == "approved" and self._covers(commit) for commit, kind, _ in records):
            return ""
        return why

    def _covers(self, commit: str) -> bool:
        return commit == self.head or self.covers(commit)


def by_agent(author_login: str, bot_login: str | None, marked: bool) -> bool:
    """Whether a pull request is an agent's (spec 055, D-62): the --bot-login's own, or one whose body carries
    the agent marker on a line of its own (marked, as the codec's item_text.by_agent reads it, S-160-21),
    whoever opened it. author_login is spelled as --bot-login is"""
    return (bot_login is not None and author_login == bot_login) or marked


def owed(
    agent: bool,
    docs: Callable[[], bool],
    at_head: HeadReview,
    reviews: Callable[[], Sequence[GivenReview]],
    pushed: Callable[[], bool] = lambda: False,
) -> str:
    """The gate's review step (spec 055): why an agent's code pull request has no review on record covering its
    head (at_head.missing), or "" when none is owed: a person's (agent false) owes one only when a session pushed
    a commit to it (pushed, D-132, #3956), and one touching documentation alone (docs) owes none; its reviews are
    read only past its files. The merge gate's review and `shipmill state watch`'s read of a shipmill-ready pull
    request under propose (#2857) both ask this"""
    if not (agent or pushed()) or docs():
        return ""
    return at_head.missing(reviews())


LISTED_CAP = 100  # `gh pr view --json commits` lists at most 100 commits, so a list that long may be cut


def pushed_by_session(listed: Sequence[str], commits: Commits) -> bool:
    """D-132, #3956: whether a commit of fewer than two parents names a session on a `Shipmill-Session:` line of
    its own, so the pull request owes the review whoever opened it. listed are the messages `gh pr view` printed
    with the pull request; the commits list, which alone gives each commit's parents, is read only when one of
    them names a session or the list may be cut, the read D-132's writer check takes from the same run"""
    if len(listed) < LISTED_CAP and not any(map(names_session, listed)):
        return False
    return any(commit.parents < 2 and commit.sessions for commit in commits())


def names_session(message: str) -> bool:
    """Whether a commit message names a session on a `Shipmill-Session:` line of its own"""
    return any(SESSION_TRAILER.fullmatch(line.strip()) for line in message.splitlines())


def record_of(review: GivenReview, bot_login: str | None) -> str | None:
    """What a review records: `merge` or `refuse` for the --bot-login's marked review, `approved` for a
    trusted person's APPROVED review without the agent marker, else None"""
    if bot_login is not None and review.login.lower() == bot_login.lower():
        return None if review.state in ("PENDING", "DISMISSED") else review_marks.verdict(review.body)
    if review.state != "APPROVED" or review.bot or not author.trusted(review.association, review.login or None):
        return None
    return None if agent_marker.carries(review.body) else "approved"


def withdrawn(login: str, later: Sequence[GivenReview]) -> bool:
    """Whether login's approval was withdrawn by one of the later reviews (S-055-14): their own Request changes,
    of whatever commit. An agent's, written under their login, is no person's (D-62)"""
    return any(
        review.state == "CHANGES_REQUESTED"
        and review.login.lower() == login.lower()
        and not agent_marker.carries(review.body)
        for review in later
    )


def not_independent(writer: str | None, commits: Commits, number: int, sha7: str) -> str:
    """S-118-9 to S-118-13: why a merge record isn't another session's review, the first check that fails in
    the spec's order, or "" when it passes"""
    if writer is None:
        return Reason(Code.REVIEW_NO_WRITER, NO_WRITER.format(sha7=sha7))
    listed = commits()
    if len(listed) >= COMMITS_CAP:
        return Reason(Code.COMMITS_UNREAD, TOO_MANY_COMMITS.format(number=number, sha7=sha7))
    for commit in listed:
        if writer in commit.sessions:
            pushed = WRITER_PUSHED.format(sha7=sha7, writer=writer, c7=commit.sha[:7])
            return Reason(Code.REVIEWER_PUSHED, pushed)
    for commit in listed:
        if commit.parents < 2 and not commit.sessions:
            return Reason(Code.COMMIT_WITHOUT_SESSION, NO_SESSION.format(c7=commit.sha[:7], sha7=sha7))
    return ""


def recorded_at(number: int, reviews: Sequence[GivenReview], bot_login: str | None) -> tuple[datetime, ...]:
    """S-160-33: when each review record of shipmill's own was submitted: by the --bot-login where it is
    given, else one carrying the agent marker by a trusted person, not a Bot, since without the App a session
    writes as the maintainer (D-16, D-62)"""

    def own(review: GivenReview) -> bool:
        if bot_login is not None:
            return review.login.lower() == bot_login.lower()
        person = not review.bot and author.trusted(review.association, review.login or None)
        return person and agent_marker.carries(review.body)

    return tuple(
        moment(review.submitted, f"a review of #{number}'s submitted_at")
        for review in reviews
        if review.submitted and own(review) and review_marks.verdict(review.body) is not None
    )
