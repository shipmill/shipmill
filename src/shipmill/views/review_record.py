"""`review record`'s view: the verdict recorded, for which pull request and head"""

from shipmill.ops.review_record import ReviewRecorded
from shipmill.views.base import View


def lines(answer: ReviewRecorded, asked: tuple[str, ...]) -> list[str]:
    said = f"recorded {answer.verdict} for #{answer.item.number} at {answer.head}"
    return [f"already {said}: {answer.review}" if answer.already else said]


VIEWS = (View(ReviewRecorded, ("item", "head", "verdict", "review", "already"), lines),)
