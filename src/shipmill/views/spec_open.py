"""`spec open`'s view: the pull request's URL"""

from shipmill.ops.spec_open import SpecOpened
from shipmill.views.base import View


def _opened(answer: SpecOpened, asked: tuple[str, ...]) -> list[str]:
    return [f"already open: {answer.url}" if answer.already else answer.url]


VIEWS = (View(SpecOpened, ("item", "pull", "url", "already"), _opened),)
