"""The App's review records of a week (spec 075): the refusals a second look verified or not, the
ones it overturned, and what it found of the first reviewer's findings. A record's `findings` pair
counts only among its opening pairs (spec 160, D16)"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.marks import codec, question_family
from shipmill.domain.marks.codec import Marker, Token
from shipmill.domain.measures.measured import Node, Window, timestamp
from shipmill.domain.measures.thread_answers import from_bot

REVIEW, FINDINGS = "review", "findings"
COUNTS = ("confirmed", "rejected", "minor")
NO_DATA = "no data"


@dataclass(frozen=True, slots=True)
class Record:
    """A review record: whether it refuses, and its second look's confirmed, rejected and minor
    findings, None without one"""

    refuses: bool
    findings: tuple[int, ...] | None


@dataclass(frozen=True, slots=True)
class ReviewsReport:
    """The retro's `reviews`; `first_reviewer_wrong` is the percent of the findings the second look
    rejected, or `no data`"""

    refused: int
    verified: int
    unverified: int
    unverified_pulls: tuple[int, ...]
    overturned: int
    confirmed: int
    rejected: int
    minor: int
    first_reviewer_wrong: int | str


def record_of(body: str) -> Record | None:
    """The record a review's body is, its `review` pair opening it; None for any other review"""
    found = codec.opening(body, question_family.REPO)
    first = found[0] if found else None
    if not isinstance(first, Marker) or first.kind != REVIEW:
        return None
    verdict = first.values["verdict"]
    counted = next((m for m in found[1:] if isinstance(m, Marker) and m.kind == FINDINGS), None)
    findings = None if counted is None else tuple(v for k in COUNTS if isinstance(v := counted.values[k], int))
    return Record(isinstance(verdict, Token) and verdict.text == "refuse", findings)


def report(pulls: Mapping[int, Sequence[Node]], bots: frozenset[str], window: Window) -> ReviewsReport:
    """S-075-8: the --bot logins' review records submitted in the window: refusals verified by a
    second look (a findings pair) or not, merges that overturned a refusal (a findings pair), and
    the findings' totals; anyone else's review, or one outside the window, counts for nothing"""
    verified = unverified = overturned = 0
    unverified_pulls: set[int] = set()
    totals = [0, 0, 0]
    for number, reviews in pulls.items():
        for review in reviews:
            submitted = review.get("submittedAt")
            if review.get("state") == "PENDING" or not submitted or timestamp(submitted) not in window:
                continue
            record = record_of(str(review.get("body") or "")) if from_bot(review, bots) else None
            if record is None:
                continue
            if record.findings is not None:
                totals = [total + count for total, count in zip(totals, record.findings, strict=True)]
            if record.refuses and record.findings is None:
                unverified += 1
                unverified_pulls.add(number)
            elif record.refuses:
                verified += 1
            elif record.findings is not None:
                overturned += 1
    confirmed, rejected, minor = totals
    every = confirmed + rejected + minor
    wrong = rejected * 100 // every if every else NO_DATA
    listed = tuple(sorted(unverified_pulls))
    return ReviewsReport(
        verified + unverified, verified, unverified, listed, overturned, confirmed, rejected, minor, wrong
    )
