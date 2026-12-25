"""`revert open`'s view: the pull request's URL and each issue reopened"""

from shipmill.ops.revert_open import RevertOpened
from shipmill.views.base import View


def _opened(answer: RevertOpened, asked: tuple[str, ...]) -> list[str]:
    url = f"already open: {answer.url}" if answer.already else answer.url
    return [url, *(f"reopened: #{number}" for number in answer.reopened)]


VIEWS = (View(RevertOpened, ("url", "already", "reopened"), _opened),)
