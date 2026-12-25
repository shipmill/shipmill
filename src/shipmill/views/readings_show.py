"""How `readings show` prints: a line per text, its reading as the readings comment words it"""

from shipmill.commands.readings_show import OwedText, Texts
from shipmill.domain.marks.codec import READ_KIND, READ_VERSION, CommentRef, Marker
from shipmill.views.base import View


def _line(text: OwedText, repo: str) -> str:
    of = CommentRef.parse(text.of)
    named = f"@{text.author}'s {of.shown} of {text.edited[:10]}"
    if text.reading is None:
        return f"{named}: unread"
    read = Marker.of(READ_KIND, repo, of=of, edited=text.edited, v=READ_VERSION, **text.reading)
    return f"{named}: {read.shown}"


def _lines(answer: Texts, asked: tuple[str, ...]) -> list[str]:
    return [_line(text, answer.item.repo) for text in answer.texts] or [f"{answer.item} has no text owed a reading"]


VIEWS = (View(Texts, text=("item", "texts"), exception=_lines),)
