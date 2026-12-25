"""`pr open`'s view: the pull request's URL, or on a dry run the body it would send"""

from shipmill.ops.pr_open import PullOpened
from shipmill.views.base import View


def _opened(answer: PullOpened, asked: tuple[str, ...]) -> list[str]:
    if answer.dry_run:
        return [line for text in answer.lines for line in text.split("\n")]
    return [f"already open: {answer.comment}" if answer.already else str(answer.comment)]


VIEWS = (View(PullOpened, ("comment", "dry_run", "already", "lines"), _opened),)
