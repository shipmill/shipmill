"""`spec adopt`'s view: what the spec names that the base lacks, then what was done"""

from shipmill.ops.spec_adopt import SpecAdopted
from shipmill.views.base import View


def _adopted(answer: SpecAdopted, asked: tuple[str, ...]) -> list[str]:
    said = f"{answer.item} names #{answer.issue.number} as its feature issue"
    if answer.already:
        said = f"{answer.item} names #{answer.issue.number} by its `item spec_for=` pair already; nothing was written"
    elif answer.dry_run:
        said = f"would write into {answer.item}'s body:"
    lines = [f"warning: {line}" for line in "\n".join(answer.warnings).splitlines()]
    return [*lines, said, *(line for text in answer.lines for line in text.split("\n"))]


VIEWS = (View(SpecAdopted, ("item", "issue", "dry_run", "already", "warnings", "lines"), _adopted),)
