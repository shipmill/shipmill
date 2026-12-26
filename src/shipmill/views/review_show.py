"""`review show`'s view: the rubric as Markdown, for a reviewer's brief, on a terminal or off one, and with
`--json` the rubric's object alone"""

from shipmill.commands.review_show import ReviewShow
from shipmill.views.base import View


def lines(answer: ReviewShow, asked: tuple[str, ...]) -> list[str]:
    rubric = answer.rubric
    out: list[str] = []
    if rubric.important:
        out += ["## Important", "", *(f"- {rule.id}: {rule.text}" for rule in rubric.important), ""]
    out += ["## Nits", "", f"cap: {rubric.cap}", ""]
    if rubric.protected:
        areas = (f"- `{area.glob}`: {area.why} ({area.file})" for area in rubric.protected)
        out += ["## Protected areas", "", *areas, ""]
    for free in rubric.free:
        title = "Before the first heading" if free.heading is None else free.heading
        out += [f"## {title} ({free.file})", "", *([free.text, ""] if free.text else [])]
    return out[:-1]


VIEWS = (View(ReviewShow, text=("rubric",), exception=lines, record="rubric"),)
