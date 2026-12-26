"""`script precheck`'s view: whether the repo moved, and the reads that did; exit 1 when one did"""

from shipmill.commands.script_precheck import Outcome, Prechecked
from shipmill.views.base import Exits, View

EXITS = Exits("outcome", {Outcome.UNCHANGED: 0, Outcome.MOVED: 1})
VIEWS = (View(Prechecked, text=("outcome", "moved", "requests", "not_modified"), exits=EXITS),)
