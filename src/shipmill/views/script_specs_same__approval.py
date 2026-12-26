"""`script specs same-approval`'s view: why the answer covers the head, or each section's changes"""

from shipmill.commands.script_specs_same__approval import Outcome, SameApproval
from shipmill.views.base import Exits, View


def lines(answer: SameApproval, _: tuple[str, ...]) -> list[str]:
    spec, then, now = answer.spec, answer.answered, answer.head
    match answer.outcome:
        case Outcome.SAME:
            return [
                f"{spec}: the pull request's change is the same at {now} as at {then}, save its format and "
                "the sections filled in after the approval (Issues, Verification)"
            ]
        case Outcome.LANDED:
            return [
                f"{spec}: the same text at {now} as at {then}, and its change at {now} is part of the answered one; "
                "main landed the rest"
            ]
        case Outcome.CHANGED:
            return [
                f"{spec}: changed since the answer, at {then}, to {now} (- at the answer, + now):",
                *(line for change in answer.changes for line in (f"## {change.section}", *change.lines)),
            ]


VIEWS = (
    View(
        SameApproval,
        text=("outcome", "spec", "answered", "head", "changes"),
        exception=lines,
        exits=Exits("outcome", {Outcome.SAME: 0, Outcome.LANDED: 0, Outcome.CHANGED: 1}),
    ),
)
