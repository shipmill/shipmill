"""`usage`'s view: a line per window, then whether to fan out"""

from shipmill.commands.usage import Usage
from shipmill.views.base import View


def lines(answer: Usage, asked: tuple[str, ...]) -> list[str]:
    said = "yes" if answer.fanout else "no"
    if not answer.windows:
        return [f"fanout: {said} (no window read)"]
    return [*(f"{window.name}: {window.used}% used" for window in answer.windows), f"fanout: {said}"]


VIEWS = (View(Usage, ("windows", "fanout"), lines),)
