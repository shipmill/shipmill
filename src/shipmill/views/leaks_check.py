"""`leaks check`'s view: the refusal or the warnings as `shipmill gh` prints them, exit 2 on a finding
(spec 169 section 3)"""

from shipmill.commands.leaks_check import LeaksCheck
from shipmill.ops.leak_check import Outcome
from shipmill.views.base import Exits, View

SHOWN = ("outcome", "destination", "findings", "warnings", "fix", "unread")

VIEWS = (
    View(
        LeaksCheck,
        text=SHOWN,
        exception=lambda answer, tree: answer.lines(),
        exits=Exits("outcome", {Outcome.CLEAN: 0, Outcome.FOUND: 2}),
    ),
)
