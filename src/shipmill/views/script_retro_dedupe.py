"""`script retro dedupe`'s view: a line per title, DUPLICATE, DECLINED or NEW; exit 1 when one isn't
new"""

from shipmill.commands.script_retro_dedupe import Deduped, Outcome
from shipmill.views.base import Exits, View


def lines(found: Deduped, _asked: tuple[str, ...]) -> list[str]:
    text = []
    for v in found.verdicts:
        if v.duplicate is not None:
            text.append(f"DUPLICATE  {v.title} (open as #{v.duplicate}: {v.existing})")
        elif v.declined is not None:
            text.append(f"DECLINED   {v.title} (closed as not planned as #{v.declined})")
        else:
            text.append(f"NEW        {v.title}")
    return text


VIEWS = (
    View(
        Deduped,
        text=("outcome", "verdicts"),
        exception=lines,
        exits=Exits("outcome", {Outcome.NEW: 0, Outcome.FILED: 1}),
    ),
)
